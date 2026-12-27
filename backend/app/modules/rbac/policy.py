from collections.abc import Collection, Iterable

from app.core.errors import AuthorizationError
from app.modules.rbac.constants import PermissionCode


def has_permission(
    granted_permissions: Collection[str],
    required_permission: PermissionCode | str,
) -> bool:
    """Default-deny capability check."""
    if not granted_permissions:
        return False
    return str(required_permission) in granted_permissions


def has_any_permission(
    granted_permissions: Collection[str],
    required_permissions: Iterable[PermissionCode | str],
) -> bool:
    """Default-deny check requiring at least one listed capability."""
    if not granted_permissions:
        return False
    return any(str(perm) in granted_permissions for perm in required_permissions)


def enforce_permission(
    granted_permissions: Collection[str],
    required_permission: PermissionCode | str,
) -> None:
    """Enforce a required capability at the API or service boundary (default deny)."""
    if not has_permission(granted_permissions, required_permission):
        raise AuthorizationError(
            f"Missing required capability: {required_permission!s}."
        )


def enforce_all_permissions(
    granted_permissions: Collection[str],
    required_permissions: Iterable[PermissionCode | str],
) -> None:
    """Enforce that all listed capabilities are granted (default deny)."""
    required_list = [str(p) for p in required_permissions]
    if not required_list:
        raise AuthorizationError("No capabilities specified for authorization check.")
    for perm in required_list:
        enforce_permission(granted_permissions, perm)
