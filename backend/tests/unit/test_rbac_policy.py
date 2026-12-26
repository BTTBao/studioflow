import pytest

from app.core.errors import AuthorizationError
from app.modules.rbac.constants import ROLE_PERMISSION_MATRIX, PermissionCode, RoleCode
from app.modules.rbac.policy import (
    enforce_all_permissions,
    enforce_permission,
    has_any_permission,
    has_permission,
)


def test_default_deny_on_empty_or_ungranted_capabilities() -> None:
    assert has_permission(frozenset(), PermissionCode.RENTAL_ASSET_READ) is False
    assert has_any_permission(frozenset(), [PermissionCode.RENTAL_ASSET_READ]) is False

    with pytest.raises(AuthorizationError):
        enforce_permission(frozenset(), PermissionCode.RENTAL_ASSET_READ)

    with pytest.raises(AuthorizationError):
        enforce_all_permissions(frozenset({PermissionCode.RENTAL_ASSET_READ}), [])


def test_role_permission_matrix_boundaries() -> None:
    owner_perms = {str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.OWNER]}
    manager_perms = {str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.MANAGER]}
    staff_perms = {str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.STAFF]}
    cashier_perms = {str(p) for p in ROLE_PERMISSION_MATRIX[RoleCode.CASHIER]}

    # Owner can manage tenant members; Manager/Staff/Cashier cannot.
    assert has_permission(owner_perms, PermissionCode.TENANT_MEMBER_MANAGE) is True
    assert has_permission(manager_perms, PermissionCode.TENANT_MEMBER_MANAGE) is False
    assert has_permission(staff_perms, PermissionCode.TENANT_MEMBER_MANAGE) is False
    assert has_permission(cashier_perms, PermissionCode.TENANT_MEMBER_MANAGE) is False

    # Manager can mutate assets and release reservations; Staff cannot.
    assert has_permission(manager_perms, PermissionCode.RENTAL_ASSET_WRITE) is True
    assert has_permission(manager_perms, PermissionCode.RENTAL_RESERVATION_RELEASE) is True
    assert has_permission(staff_perms, PermissionCode.RENTAL_ASSET_WRITE) is False
    assert has_permission(staff_perms, PermissionCode.RENTAL_RESERVATION_RELEASE) is False

    # Staff can create reservations; Cashier is read-only on reservations in Phase 1.
    assert has_permission(staff_perms, PermissionCode.RENTAL_RESERVATION_WRITE) is True
    assert has_permission(cashier_perms, PermissionCode.RENTAL_RESERVATION_WRITE) is False
    assert has_permission(cashier_perms, PermissionCode.RENTAL_RESERVATION_READ) is True

    with pytest.raises(AuthorizationError):
        enforce_permission(cashier_perms, PermissionCode.RENTAL_RESERVATION_WRITE)
