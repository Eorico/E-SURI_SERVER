"""The rules each entity enforces on itself.

Pure domain tests: no database, no HTTP. If one of these fails, the rule is
wrong wherever it is used, which is the point of keeping it on the entity.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from api.certificates.domain.model import Certificate, CertificateStatus, CertificateType
from api.identity.domain.account import CoordinatorAssignment, Profile
from api.identity.domain.roles import UserRole
from api.reporting.domain.model import ReportTemplate, TemplateStatus
from api.scanning.domain.model import Submission, SubmissionStatus
from api.school.domain import access
from api.school.domain.model import Class, Term, TermStatus
from api.shared.domain.errors import ConflictError

ACTOR = uuid.uuid4()


# --------------------------------------------------------------------------- #
# Term                                                                         #
# --------------------------------------------------------------------------- #
def _open_term() -> Term:
    return Term.open_new(school_id=uuid.uuid4(), school_year="2026-2027", term_no=1)


def test_a_new_term_is_open_and_stamped():
    term = _open_term()
    assert term.is_open and term.opened_at is not None


def test_closing_records_who_and_when():
    term = _open_term()
    term.close(by=ACTOR)
    assert (term.status, term.closed_by) == (TermStatus.closed, ACTOR)
    assert term.closed_at is not None


def test_a_closed_term_cannot_be_closed_again():
    term = _open_term()
    term.close(by=ACTOR)
    with pytest.raises(ConflictError, match="already closed"):
        term.close(by=ACTOR)


def test_reopening_clears_the_close():
    term = _open_term()
    term.close(by=ACTOR)
    term.reopen()
    assert term.is_open and term.closed_at is None and term.closed_by is None


def test_an_open_term_cannot_be_reopened():
    with pytest.raises(ConflictError, match="already open"):
        _open_term().reopen()


# --------------------------------------------------------------------------- #
# Submission                                                                   #
# --------------------------------------------------------------------------- #
def _paper() -> Submission:
    return Submission(assessment_id=uuid.uuid4(), student_id=uuid.uuid4())


def test_a_clean_scan_is_approved_on_the_spot():
    paper = _paper()
    paper.record_scan(image_path="scans/1.png", score=55, flagged=0, by=ACTOR)
    assert paper.status is SubmissionStatus.approved and paper.approved_by == ACTOR


def test_a_flagged_scan_waits_for_a_teacher():
    paper = _paper()
    paper.record_scan(image_path="scans/1.png", score=50, flagged=3, by=ACTOR)
    assert paper.status is SubmissionStatus.review
    assert paper.approved_at is None and paper.flagged_count == 3


def test_approving_accepts_the_flags():
    paper = _paper()
    paper.record_scan(image_path="scans/1.png", score=50, flagged=3, by=ACTOR)
    paper.approve(by=ACTOR)
    assert paper.status is SubmissionStatus.approved and paper.flagged_count == 0


def test_an_unscanned_paper_cannot_be_approved():
    with pytest.raises(ConflictError, match="not been scanned"):
        _paper().approve(by=ACTOR)


# --------------------------------------------------------------------------- #
# Certificate                                                                  #
# --------------------------------------------------------------------------- #
def _certificate() -> Certificate:
    return Certificate(
        student_id=uuid.uuid4(), class_id=uuid.uuid4(), type=CertificateType.participation
    )


def test_releasing_sets_the_kind_earned():
    certificate = _certificate()
    certificate.release(CertificateType.completion, by=ACTOR)
    assert certificate.status is CertificateStatus.released
    assert certificate.type is CertificateType.completion and certificate.issued_at is not None


def test_a_revoked_certificate_cannot_be_revoked_again():
    certificate = _certificate()
    certificate.revoke()
    with pytest.raises(ConflictError):
        certificate.revoke()


# --------------------------------------------------------------------------- #
# Report template                                                              #
# --------------------------------------------------------------------------- #
def _template(passed: bool) -> ReportTemplate:
    return ReportTemplate(
        name="EQWART", original_filename="eqwart.xlsx", storage_path="t/1", checksum="x",
        school_year="2026-2027", dry_run_passed=passed,
    )


def test_a_template_that_failed_its_dry_run_cannot_go_live():
    template = _template(passed=False)
    with pytest.raises(ConflictError, match="dry run"):
        template.activate(by=ACTOR)
    assert template.status is TemplateStatus.draft


def test_a_proven_template_goes_live():
    template = _template(passed=True)
    template.activate(by=ACTOR)
    assert template.is_active and template.activated_by == ACTOR


# --------------------------------------------------------------------------- #
# Account                                                                      #
# --------------------------------------------------------------------------- #
def _account() -> Profile:
    return Profile(last_name="Cruz", first_name="Maria")


def test_the_account_locks_on_the_last_allowed_failure():
    account = _account()
    results = [account.record_failed_sign_in(lock_after=3, lock_for=timedelta(minutes=5))
               for _ in range(3)]
    assert results == [False, False, True]
    assert account.is_locked


def test_signing_in_clears_the_failures():
    account = _account()
    account.record_failed_sign_in(lock_after=3, lock_for=timedelta(minutes=5))
    account.record_sign_in()
    assert account.failed_sign_ins == 0 and account.last_sign_in_at is not None


def test_a_new_password_lifts_a_lock():
    account = _account()
    for _ in range(3):
        account.record_failed_sign_in(lock_after=3, lock_for=timedelta(minutes=5))
    account.change_password("new-hash")
    assert not account.is_locked and account.password_hash == "new-hash"


def test_confirming_twice_keeps_the_first_time():
    account = _account()
    account.confirm_email()
    first = account.email_confirmed_at
    account.confirm_email()
    assert account.email_confirmed_at == first


# --------------------------------------------------------------------------- #
# Who sees a class                                                             #
# --------------------------------------------------------------------------- #
AREA = uuid.uuid4()
OWNER = uuid.uuid4()


def _class() -> Class:
    return Class(
        section_id=uuid.uuid4(), learning_area_id=AREA, teacher_id=OWNER,
        class_code="SCI-1", school_year="2026-2027",
    )


def _viewer(role: UserRole, *, id=None, area=None) -> Profile:
    from api.identity.domain.account import AdministratorProfile
    from api.identity.domain.roles import AdminType

    return Profile(
        id=id or uuid.uuid4(), role=role, last_name="X", first_name="Y",
        coordinator_assignment=CoordinatorAssignment(learning_area_id=area) if area else None,
        administrator_profile=(
            AdministratorProfile(admin_type=AdminType.school_head)
            if role is UserRole.administrator else None
        ),
    )


@pytest.mark.parametrize(
    ("viewer", "may_view", "may_edit"),
    [
        (_viewer(UserRole.subject_teacher, id=OWNER), True, True),
        (_viewer(UserRole.subject_teacher), False, False),
        (_viewer(UserRole.subject_coordinator, area=AREA), True, False),
        (_viewer(UserRole.subject_coordinator, area=uuid.uuid4()), False, False),
        (_viewer(UserRole.administrator), True, True),
    ],
    ids=["owner", "other teacher", "area coordinator", "other coordinator", "administrator"],
)
def test_class_access(viewer, may_view, may_edit):
    record = _class()
    assert access.can_view(viewer, record) is may_view
    assert access.can_edit(viewer, record) is may_edit
