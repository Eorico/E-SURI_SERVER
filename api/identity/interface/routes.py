"""Sign-in, registration, password recovery and the caller's own profile.

This API is the frontend's only credential. The browser is configured with one
value - the address of this service - and holds no database URI and no signing
key, so every exchange happens here with what lives in `backend/.env`. This
service issues the tokens as well as verifying them; see `api/identity/infrastructure/tokens.py`.

Most routes below are on the AUTH rate-limit tier: ten attempts per caller per
five-minute window. Renewing and ending a session are on SESSION instead, which
is far more generous, because a token expiring mid-session is routine while a
sign-in attempt is the thing worth throttling.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials

from api.identity.application.auth_service import AuthService
from api.identity.application.ports import AuthSession
from api.identity.application.staff_service import StaffService
from api.identity.domain.permissions import Permission
from api.identity.domain.roles import AdminType, UserRole
from api.identity.infrastructure.profile_repository import ProfileRepository
from api.identity.interface.dependencies import get_auth_service, get_profiles, get_staff_service
from api.identity.interface.schemas import (
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    ProfileOut,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    ResendCodeRequest,
    SessionOut,
    VerifyCodeRequest,
)
from api.identity.interface.security import (
    Principal,
    Requires,
    bearer_scheme,
    get_principal,
    remember_user,
)
from api.school.infrastructure.school_repository import (
    DepartmentRepository,
    LearningAreaRepository,
    SchoolRepository,
)
from api.school.interface.dependencies import get_departments, get_learning_areas, get_schools
from api.school.interface.schemas import DepartmentOut, LearningAreaOut, SignupOptions
from api.shared.domain.errors import ValidationError
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.storage import StorageService
from api.shared.interface.dependencies import get_storage
from api.shared.interface.schemas import Message

router = APIRouter(prefix="/auth", tags=["auth"])


def _profile_out(
    profile,
    departments: DepartmentRepository | None = None,
    storage: StorageService | None = None,
) -> ProfileOut:
    """A profile, with the department resolved and the photo link signed.

    The document carries a department id and a storage path; neither is any
    use to a browser. The name is looked up rather than denormalised, so
    renaming a department does not leave five profiles claiming the old one,
    and the photo URL is signed per response because it expires within the
    hour.
    """
    dto = ProfileOut.model_validate(profile)
    if departments is not None and dto.department_id is not None:
        dto.department_name = departments.name_for(dto.department_id)
    avatar_path = getattr(profile, "avatar_path", None)
    if storage is not None and avatar_path:
        dto.avatar_url = storage.avatar_url(avatar_path)
    return dto


def _session_response(session: AuthSession, profile, departments=None, storage=None) -> SessionOut:
    """One shape for both grants, so the client has a single thing to parse."""
    return SessionOut(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
        profile=_profile_out(profile, departments, storage),
    )


@router.post("/login", response_model=SessionOut)
def login(
    request: Request,
    payload: LoginRequest,
    service: AuthService = Depends(get_auth_service),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> SessionOut:
    """Exchange credentials for a session.

    Takes an email address, or a username for administrators. Either way the
    password is checked against an Argon2id hash and is never stored in the
    clear, echoed, or logged. A wrong password, an unknown address, an unknown username and
    a deactivated account are reported the same way, so the endpoint cannot be
    used to discover who holds an account at the school.
    """
    session, profile = service.sign_in(
        email=payload.email, username=payload.username, password=payload.password
    )
    remember_user(request, profile.id, profile.username)
    return _session_response(session, profile, departments, storage)


@router.post("/verify-code", response_model=SessionOut)
def verify_code(
    request: Request,
    payload: VerifyCodeRequest,
    service: AuthService = Depends(get_auth_service),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> SessionOut:
    """Finish a registration with the code that was emailed.

    Verifying confirms the address and signs the person in, so there is no
    second step asking for the password they chose a moment ago.
    """
    session, profile = service.verify_signup_code(email=payload.email, code=payload.code)
    remember_user(request, profile.id, profile.username)
    return _session_response(session, profile, departments, storage)


@router.post("/refresh", response_model=SessionOut)
def refresh(
    request: Request,
    payload: RefreshRequest,
    service: AuthService = Depends(get_auth_service),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> SessionOut:
    """Renew an expiring session.

    The profile is re-read on every refresh, so revoking an account takes effect
    within one token lifetime rather than whenever the user next signs in.
    """
    session, profile = service.refresh(refresh_token=payload.refresh_token)
    remember_user(request, profile.id, profile.username)
    return _session_response(session, profile, departments, storage)


@router.post("/logout", response_model=Message)
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    service: AuthService = Depends(get_auth_service),
) -> Message:
    """Revoke the session upstream. Succeeds even without a usable token, so
    signing out is never something the user can get stuck on."""
    if credentials is not None:
        service.sign_out(access_token=credentials.credentials)
    return Message(message="Signed out.")


@router.post("/register", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, service: AuthService = Depends(get_auth_service)) -> ProfileOut:
    """Self-service sign-up, with the role the form asked for.

    The account is created unconfirmed: a six-digit code goes to the address,
    and `/auth/verify-code` is what turns it into a usable account.
    """
    profile = service.register(
        last_name=payload.last_name,
        first_name=payload.first_name,
        middle_initial=payload.middle_initial,
        suffix=payload.suffix,
        username=payload.username,
        email=payload.email,
        password=payload.password,
        sex=payload.sex,
        role=payload.role,
        school_id=payload.school_id,
        learning_area_id=payload.learning_area_id,
        admin_type=payload.admin_type,
        department_id=payload.department_id,
    )
    return ProfileOut.model_validate(profile)


@router.get("/signup-options", response_model=SignupOptions)
def signup_options(
    departments: DepartmentRepository = Depends(get_departments),
    areas: LearningAreaRepository = Depends(get_learning_areas),
    schools: SchoolRepository = Depends(get_schools),
) -> SignupOptions:
    """The departments and subjects the sign-up form offers.

    Unauthenticated, because it is read before the account exists. It returns
    names only - a school's departments and subjects are its published
    curriculum, so this reveals nothing a prospectus does not, while anything
    that would say who works there stays behind authentication.

    It is on the AUTH rate-limit tier like the rest of this router.
    """
    school = schools.current()
    school_id = school.id if school else None
    return SignupOptions(
        departments=[
            DepartmentOut.model_validate(d)
            for d in (departments.ordered(school_id) if school_id else departments.list())
        ],
        learning_areas=[
            LearningAreaOut.model_validate(a)
            for a in (areas.ordered(school_id) if school_id else areas.list())
        ],
    )


@router.post("/password-reset", response_model=Message)
def request_password_reset(
    payload: PasswordResetRequest, service: AuthService = Depends(get_auth_service)
) -> Message:
    """Always reports success, so the endpoint cannot enumerate accounts."""
    service.request_password_reset(payload.email)
    return Message(message="If that account exists, a reset link is on its way.")


@router.post("/password-reset/confirm", response_model=Message)
def confirm_password_reset(
    payload: PasswordResetConfirm, service: AuthService = Depends(get_auth_service)
) -> Message:
    """Set a new password from a reset link.

    The token is single-use and spent whether or not the new password is
    accepted, so a link cannot be replayed. Completing a reset also ends every
    other session on the account: whoever knew the old password may be holding
    a refresh token, and taking the password away has to take that with it.
    """
    service.complete_password_reset(token=payload.token, password=payload.password)
    return Message(message="Your password has been changed. Sign in with it now.")


@router.post("/resend-code", response_model=Message)
def resend_signup_code(
    payload: ResendCodeRequest, service: AuthService = Depends(get_auth_service)
) -> Message:
    """Mail a fresh registration code.

    Reports success whether or not the address is registered, and whether or
    not it is already confirmed - for the same reason `password-reset` does.
    """
    service.resend_signup_code(email=payload.email)
    return Message(message="If that account is awaiting confirmation, a new code is on its way.")


@router.get("/me", response_model=ProfileOut)
def me(
    principal: Principal = Depends(get_principal),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> ProfileOut:
    return _profile_out(principal.profile, departments, storage)


@router.patch("/me", response_model=ProfileOut)
def update_me(
    payload: ProfileUpdate,
    principal: Principal = Depends(get_principal),
    profiles: ProfileRepository = Depends(get_profiles),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> ProfileOut:
    changes = payload.changes()
    updated = profiles.update(principal.profile, **changes) if changes else principal.profile
    return _profile_out(updated, departments, storage)


@router.put("/me/avatar", response_model=ProfileOut)
async def set_avatar(
    file: UploadFile = File(..., description="A JPEG, PNG or WebP photo"),
    principal: Principal = Depends(get_principal),
    profiles: ProfileRepository = Depends(get_profiles),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> ProfileOut:
    """Replace your own profile photo.

    Your own, and only your own: the path is derived from the principal, not
    from anything the request carries, so there is no user id to tamper with.
    Uploading again overwrites the previous one rather than accumulating a
    copy per change.
    """
    # One byte past the limit is enough to know it is over it, and avoids
    # reading a 200MB file into memory to then reject it.
    data = await file.read(settings.MAX_AVATAR_BYTES + 1)
    if len(data) > settings.MAX_AVATAR_BYTES:
        raise ValidationError(
            f"That photo is larger than {settings.MAX_AVATAR_BYTES // (1024 * 1024)}MB."
        )

    path = storage.upload_avatar(
        user_id=principal.id, data=data, content_type=file.content_type
    )
    updated = profiles.update(principal.profile, avatar_path=path)
    return _profile_out(updated, departments, storage)


@router.delete("/me/avatar", response_model=ProfileOut)
def remove_avatar(
    principal: Principal = Depends(get_principal),
    profiles: ProfileRepository = Depends(get_profiles),
    departments: DepartmentRepository = Depends(get_departments),
    storage: StorageService = Depends(get_storage),
) -> ProfileOut:
    """Go back to initials."""
    if principal.profile.avatar_path:
        storage.delete_avatar(user_id=principal.id)
    updated = profiles.update(principal.profile, avatar_path=None)
    return _profile_out(updated, departments, storage)


@router.get("/users", response_model=list[ProfileOut])
def list_users(
    _: Principal = Depends(Requires(Permission.USER_READ)),
    profiles: ProfileRepository = Depends(get_profiles),
    departments: DepartmentRepository = Depends(get_departments),
) -> list[ProfileOut]:
    return [_profile_out(p, departments) for p in profiles.list()]


@router.post("/users/{user_id}/role", response_model=ProfileOut)
def assign_role(
    user_id: uuid.UUID,
    role: UserRole,
    learning_area_id: uuid.UUID | None = None,
    admin_type: AdminType | None = None,
    department_id: uuid.UUID | None = None,
    _: Principal = Depends(Requires(Permission.ROLE_ASSIGN)),
    service: StaffService = Depends(get_staff_service),
) -> ProfileOut:
    """Administrator action: promote a colleague and scope them if needed.

    Making someone an administrator needs `admin_type` - which of the three
    kinds they are - and a master teacher needs `department_id` as well.
    """
    return ProfileOut.model_validate(
        service.assign_role(
            user_id=user_id,
            role=role,
            learning_area_id=learning_area_id,
            admin_type=admin_type,
            department_id=department_id,
        )
    )
