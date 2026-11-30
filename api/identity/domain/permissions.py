"""What each kind of account may do.

Roles say who somebody is; permissions say what they may do. Guarding a route
on the role means every route has to re-derive the rule, and the three kinds of
administrator made that untenable: they share one role and have genuinely
different reach, so `require_admin` was granting a school head the template
manager and the role assigner - neither of which the account spec gives them.

So the grant table below is the single statement of the rules, and a route asks
for the permission it needs rather than for a role. Adding a role, or moving a
capability between administrator types, is an edit here and nowhere else.

The shape follows `docs/REQUIREMENTS.md`:

* A **subject teacher** runs their own classes, tests, scanning and analysis.
* A **subject coordinator** is a teacher who also monitors their learning area
  and encodes its least-mastered competencies.
* An **assessment coordinator** is a teacher who also runs the cycle: opens and
  closes a term, reads every report, manages the workbook template, releases
  certificates, and hands out roles.
* A **master teacher** is a teacher who also reads their department's reports -
  their department, not the school's.
* A **school head** is none of those. They read and download the overall
  workbook and nothing else: no classes, no scanning, no administration. That
  is the narrowest account in the system, and the one the old role check got
  most wrong.
"""

from __future__ import annotations

import enum

from api.identity.domain.roles import AdminType, UserRole


class Permission(str, enum.Enum):
    """One capability. Named for the action, not for who happens to hold it."""

    # --- A teacher's own work ---------------------------------------------
    CLASS_READ = "class:read"
    CLASS_MANAGE = "class:manage"
    ASSESSMENT_READ = "assessment:read"
    ASSESSMENT_MANAGE = "assessment:manage"
    SCAN_MANAGE = "scan:manage"
    ANALYSIS_READ = "analysis:read"
    CERTIFICATE_READ = "certificate:read"

    # --- Coordinating a learning area -------------------------------------
    SUBJECT_MANAGE = "subject:manage"
    REPORT_MANAGE = "report:manage"
    LEAST_MASTERED_ENCODE = "least_mastered:encode"

    # --- Reading other people's results -----------------------------------
    #: The whole school. Held by the assessment coordinator and the school head.
    REPORTS_READ_SCHOOL = "reports:read:school"
    #: One department. Held by a master teacher, and the reason their analytics
    #: are useful rather than school-wide noise.
    REPORTS_READ_DEPARTMENT = "reports:read:department"
    EQWART_EXPORT = "eqwart:export"

    # --- Running the cycle -------------------------------------------------
    TERM_MANAGE = "term:manage"
    CERTIFICATE_RELEASE = "certificate:release"
    TEMPLATE_READ = "template:read"
    TEMPLATE_MANAGE = "template:manage"
    USER_READ = "user:read"
    ROLE_ASSIGN = "role:assign"


#: Everything a subject teacher can do. The three "+++" accounts in the spec
#: build on exactly this, so it is named once rather than repeated.
TEACHER_BASELINE: frozenset[Permission] = frozenset(
    {
        Permission.CLASS_READ,
        Permission.CLASS_MANAGE,
        Permission.ASSESSMENT_READ,
        Permission.ASSESSMENT_MANAGE,
        Permission.SCAN_MANAGE,
        Permission.ANALYSIS_READ,
        Permission.CERTIFICATE_READ,
    }
)

#: A coordinator is a teacher plus their learning area's reporting.
COORDINATOR_EXTRA: frozenset[Permission] = frozenset(
    {
        Permission.SUBJECT_MANAGE,
        Permission.REPORT_MANAGE,
        Permission.LEAST_MASTERED_ENCODE,
        Permission.EQWART_EXPORT,
    }
)


#: Role -> permissions, for the roles that are not subdivided.
_BY_ROLE: dict[UserRole, frozenset[Permission]] = {
    UserRole.subject_teacher: TEACHER_BASELINE,
    UserRole.subject_coordinator: TEACHER_BASELINE | COORDINATOR_EXTRA,
}


#: Administrator type -> permissions. All three hold `administrator`, so the
#: role alone cannot tell them apart and this is what does.
_BY_ADMIN_TYPE: dict[AdminType, frozenset[Permission]] = {
    # Runs the assessment calendar. The only account that opens or closes a
    # term, releases a certificate, changes the workbook template or hands out
    # a role.
    AdminType.assessment_coordinator: TEACHER_BASELINE
    | COORDINATOR_EXTRA
    | frozenset(
        {
            Permission.REPORTS_READ_SCHOOL,
            Permission.TERM_MANAGE,
            Permission.CERTIFICATE_RELEASE,
            Permission.TEMPLATE_READ,
            Permission.TEMPLATE_MANAGE,
            Permission.USER_READ,
            Permission.ROLE_ASSIGN,
        }
    ),
    # Sees their department, and that is the point of the account. Deliberately
    # has no school-wide read: granting it would make the department filter
    # decorative.
    AdminType.master_teacher: TEACHER_BASELINE
    | COORDINATOR_EXTRA
    | frozenset({Permission.REPORTS_READ_DEPARTMENT, Permission.USER_READ}),
    # Reads and downloads the overall workbook. Nothing else - no classes, no
    # scanning, no administration. `require_admin` used to hand this account
    # the template manager and the role assigner, which the spec never does.
    AdminType.school_head: frozenset(
        {
            Permission.REPORTS_READ_SCHOOL,
            Permission.EQWART_EXPORT,
            Permission.TEMPLATE_READ,
        }
    ),
}


def permissions_for(
    role: UserRole, admin_type: AdminType | None = None
) -> frozenset[Permission]:
    """Everything this account may do.

    An administrator with no type gets nothing. That is deliberate: the type is
    what says how far they reach, and defaulting it would either grant the
    school-wide view to someone who should not have it or withhold it from
    someone who should. Registration refuses to create such an account, so this
    only guards against one arriving some other way.
    """
    if role is UserRole.administrator:
        return _BY_ADMIN_TYPE.get(admin_type, frozenset()) if admin_type else frozenset()
    return _BY_ROLE.get(role, frozenset())


def describe(permission: Permission) -> str:
    """A refusal a person can act on, rather than "forbidden"."""
    return _REFUSALS.get(
        permission, "Your account does not have access to this."
    )


#: Why each refusal happened, in the user's terms. A message that says which
#: account does hold the capability turns a dead end into a next step.
_REFUSALS: dict[Permission, str] = {
    Permission.CLASS_READ: "Only teaching staff can see classes.",
    Permission.CLASS_MANAGE: "Only teaching staff can change classes.",
    Permission.ASSESSMENT_READ: "Only teaching staff can see assessments.",
    Permission.ASSESSMENT_MANAGE: "Only teaching staff can create or edit assessments.",
    Permission.SCAN_MANAGE: "Only teaching staff can scan and review answer sheets.",
    Permission.ANALYSIS_READ: "Only teaching staff can see item analysis.",
    Permission.CERTIFICATE_READ: "Only teaching staff can see certificates.",
    Permission.SUBJECT_MANAGE: "Only a coordinator or an administrator can change subjects.",
    Permission.REPORT_MANAGE: "Only a subject coordinator can edit this report.",
    Permission.LEAST_MASTERED_ENCODE: (
        "Only a subject coordinator encodes least-mastered competencies."
    ),
    Permission.REPORTS_READ_SCHOOL: (
        "This covers the whole school; your account is scoped to a department."
    ),
    Permission.REPORTS_READ_DEPARTMENT: "Your account is not scoped to a department.",
    Permission.EQWART_EXPORT: "Your account cannot export the EQWART workbook.",
    Permission.TERM_MANAGE: "Only the assessment coordinator can open or close a term.",
    Permission.CERTIFICATE_RELEASE: (
        "Only the assessment coordinator can release certificates."
    ),
    Permission.TEMPLATE_READ: "Only an administrator can see the report template.",
    Permission.TEMPLATE_MANAGE: (
        "Only the assessment coordinator can change the report template."
    ),
    Permission.USER_READ: "Only an administrator can see the staff list.",
    Permission.ROLE_ASSIGN: "Only the assessment coordinator can change someone's role.",
}
