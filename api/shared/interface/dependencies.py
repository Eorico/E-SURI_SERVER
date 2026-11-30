"""Providers every context shares: storage, the audit trail, and `repository`.

Each context's own `interface/dependencies.py` builds its services from
repositories, so routes depend on a service and never construct their own
collaborators (dependency inversion). Swapping a component - an in-memory
object store for tests, a different scanner - means changing one provider.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Callable, TypeVar

from fastapi import Depends
from pymongo.database import Database

from api.shared.infrastructure.audit_repository import AuditRepository
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.mongo import get_db
from api.shared.infrastructure.storage import GridFsObjectStore, InMemoryObjectStore, StorageService

R = TypeVar("R")


def repository(repository_type: Callable[[Database], R]) -> Callable[..., R]:
    """A request-scoped provider for one repository.

    Written once here instead of a three-line `get_x` function per repository,
    all of them identical but for the class they named.
    """

    def provide(db: Database = Depends(get_db)) -> R:
        return repository_type(db)

    provide.__name__ = f"get_{getattr(repository_type, '__name__', 'repository')}"
    return provide


@lru_cache
def get_storage() -> StorageService:
    """GridFS when a cluster is configured, otherwise an in-memory store.

    The in-memory store is what lets the suite and a bare local run work with
    no database at all. The check is on the URI rather than on reachability:
    deciding at start-up whether the cluster answers would make the choice
    depend on a network call, and a cluster that is briefly unreachable must
    not silently downgrade a real deployment to storing files in a dictionary.
    """
    store = GridFsObjectStore() if settings.MONGODB_URI else InMemoryObjectStore()
    return StorageService(store)


get_audit = repository(AuditRepository)
