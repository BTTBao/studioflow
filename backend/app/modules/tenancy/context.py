from dataclasses import dataclass
from uuid import UUID

from app.modules.rbac.constants import PermissionCode, RoleCode
from app.modules.rbac.policy import enforce_permission, has_permission


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Server-derived authenticated tenant and authorization context."""

    tenant_id: UUID
    user_id: UUID
    membership_id: UUID
    role_code: RoleCode
    permissions: frozenset[str]

    def can(self, permission: PermissionCode | str) -> bool:
        return has_permission(self.permissions, permission)

    def require(self, permission: PermissionCode | str) -> None:
        enforce_permission(self.permissions, permission)
