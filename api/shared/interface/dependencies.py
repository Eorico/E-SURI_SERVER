"""Dependency wiring.

Every service is built here from repositories, so routes depend on an
abstraction and never construct their own collaborators (DIP). Swapping a
component — an in-memory object store for tests, a different scanner — means
changing one provider.
"""

from __future__ import annotations

from functools import lru_cache

from fastapi import Depends
from pymongo.database import Database

from api.shared.infrastructure.audit_repository import AuditRepository
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.mongo import get_db
from api.shared.infrastructure.storage import GridFsObjectStore, InMemoryObjectStore, StorageService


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


def get_audit(db: Database = Depends(get_db)) -> AuditRepository:
    return AuditRepository(db)
