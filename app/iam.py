"""S2-IAM interface stub (the real IAM ticket is not delivered yet).

The space-unit API only needs a verified actor: subject id, organisation,
optional site scope and roles. Until S2-IAM lands we read that contract from
trusted request headers set by the API gateway:

    X-Actor-Id:       subject id of the signed-in employee
    X-Actor-Org-Id:   organisation (tenant) the actor belongs to
    X-Actor-Roles:    comma separated role codes
    X-Actor-Site-Ids: optional comma separated site scope

Integration point: replace `get_actor` with the S2-IAM JWT verification
dependency and keep `Actor`, `require_reader`, `require_writer` and the role
codes unchanged, so no route code has to change.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from fastapi import Depends, Header

from app.errors import ApiError

ROLE_OPS_SUPERVISOR = "ops_supervisor"   # 运营主管
ROLE_LEASING_LEAD = "leasing_lead"       # 招商负责人
ROLE_EMPLOYEE = "employee"               # 普通员工（只读）
ROLE_MEMBER = "member"                   # 会员端用户（不可访问后台接口）

KNOWN_ROLES = frozenset(
    {ROLE_OPS_SUPERVISOR, ROLE_LEASING_LEAD, ROLE_EMPLOYEE, ROLE_MEMBER}
)
WRITE_ROLES = frozenset({ROLE_OPS_SUPERVISOR, ROLE_LEASING_LEAD})


@dataclass(frozen=True)
class Actor:
    """A verified caller of the back-office API."""

    subject_id: str
    org_id: uuid.UUID
    roles: frozenset[str]
    site_ids: frozenset[uuid.UUID] = field(default_factory=frozenset)

    def has_role(self, *names: str) -> bool:
        return bool(self.roles.intersection(names))

    @property
    def can_write(self) -> bool:
        return bool(self.roles.intersection(WRITE_ROLES))


def _parse_uuid(raw: str, field_name: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw.strip())
    except (ValueError, AttributeError):
        raise ApiError(
            401,
            "invalid_actor_context",
            "{} is not a valid UUID".format(field_name),
        )


def _parse_uuid_set(raw: str | None) -> frozenset[uuid.UUID]:
    if not raw:
        return frozenset()
    values = {item.strip() for item in raw.split(",") if item.strip()}
    return frozenset(_parse_uuid(item, "X-Actor-Site-Ids") for item in values)


def get_actor(
    x_actor_id: str | None = Header(default=None, alias="X-Actor-Id"),
    x_actor_org_id: str | None = Header(default=None, alias="X-Actor-Org-Id"),
    x_actor_roles: str | None = Header(default=None, alias="X-Actor-Roles"),
    x_actor_site_ids: str | None = Header(default=None, alias="X-Actor-Site-Ids"),
) -> Actor:
    """Resolve the caller from the IAM stub headers; 401 when incomplete."""
    if not x_actor_id or not x_actor_org_id or not x_actor_roles:
        raise ApiError(
            401,
            "unauthenticated",
            "X-Actor-Id, X-Actor-Org-Id and X-Actor-Roles are required",
        )

    roles = frozenset(
        item.strip().lower() for item in x_actor_roles.split(",") if item.strip()
    )
    if not roles:
        raise ApiError(401, "unauthenticated", "X-Actor-Roles is empty")
    unknown = roles - KNOWN_ROLES
    if unknown:
        raise ApiError(
            403,
            "role_not_permitted",
            "unknown role code(s): {}".format(", ".join(sorted(unknown))),
        )

    return Actor(
        subject_id=x_actor_id.strip(),
        org_id=_parse_uuid(x_actor_org_id, "X-Actor-Org-Id"),
        roles=roles,
        site_ids=_parse_uuid_set(x_actor_site_ids),
    )


def require_reader(actor: Actor = Depends(get_actor)) -> Actor:
    """Any back-office role may read; the member portal may not."""
    if ROLE_MEMBER in actor.roles:
        raise ApiError(
            403,
            "member_portal_not_allowed",
            "the member portal has no access to back-office space-unit APIs",
        )
    return actor


def require_writer(actor: Actor = Depends(require_reader)) -> Actor:
    """Only the operations supervisor and the leasing lead may write."""
    if not actor.can_write:
        raise ApiError(
            403,
            "read_only_role",
            "write access requires the ops_supervisor or leasing_lead role",
        )
    return actor
