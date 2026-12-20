"""Permission model.

A role stores a list of permission strings. Wildcards are expanded at check time
so a stored ``documents:*`` grants every current and future ``documents:``
permission without a migration:

    "*"             everything
    "documents:*"   every permission that starts with "documents:"

Expansion happens here, never in the database: the rows stay readable, and the
set of valid permissions stays defined in :class:`Permission`.
"""

from __future__ import annotations

from app.db.models.enums import Permission, RoleName

#: Seeded roles, their permissions and what they are for. Copied into every new
#: organization so a tenant can edit its own copy without touching others.
ROLE_TEMPLATES: dict[RoleName, tuple[str, list[str]]] = {
    RoleName.OWNER: (
        "Full control of the organization, including roles and security settings.",
        ["*"],
    ),
    RoleName.ADMIN: (
        "Manages documents, people and roles. Cannot transfer ownership.",
        [
            "documents:*",
            "users:*",
            "roles:*",
            "organization:read",
            "organization:write",
            "audit:read",
            "chat:use",
            "risks:*",
            "evaluation:*",
        ],
    ),
    RoleName.ANALYST: (
        "Works with documents, questions and risk analysis.",
        [
            "documents:read",
            "documents:write",
            "organization:read",
            "chat:use",
            "risks:read",
            "risks:write",
            "evaluation:read",
            "evaluation:run",
        ],
    ),
    RoleName.VIEWER: (
        "Reads documents and risk results. Cannot change anything.",
        ["documents:read", "organization:read", "risks:read", "evaluation:read"],
    ),
}

VALID_PERMISSIONS: frozenset[str] = frozenset(permission.value for permission in Permission)


def is_valid_permission(value: str) -> bool:
    """True for a concrete permission or a wildcard over a real namespace."""
    if value in VALID_PERMISSIONS:
        return True
    if value == "*":
        return True
    if value.endswith(":*"):
        namespace = value[:-2]
        return any(permission.startswith(f"{namespace}:") for permission in VALID_PERMISSIONS)
    return False


def granted_permissions(stored: list[str]) -> frozenset[str]:
    """Expand stored role permissions into the concrete set they grant."""
    granted: set[str] = set()
    for value in stored:
        if value == "*":
            return VALID_PERMISSIONS
        if value.endswith(":*"):
            namespace = value[:-2]
            granted.update(p for p in VALID_PERMISSIONS if p.startswith(f"{namespace}:"))
        elif value in VALID_PERMISSIONS:
            granted.add(value)
    return frozenset(granted)
