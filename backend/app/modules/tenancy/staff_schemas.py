from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.rbac.constants import RoleCode


class ProvisionMemberRequest(BaseModel):
    """Owner-controlled staff provisioning for the authenticated studio."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    email: EmailStr
    full_name: str = Field(alias="fullName", min_length=1, max_length=255)
    role: RoleCode
    initial_password: str | None = Field(
        default=None, alias="initialPassword", min_length=12, max_length=256
    )


class CreateInviteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    email: EmailStr
    full_name: str = Field(alias="fullName", min_length=1, max_length=255)
    role: RoleCode
    expires_in_hours: int = Field(default=72, alias="expiresInHours", ge=1, le=336)


class AcceptInviteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    invite_token: str = Field(alias="inviteToken", min_length=16, max_length=256)
    password: str = Field(min_length=12, max_length=256)
    full_name: str | None = Field(default=None, alias="fullName", min_length=1, max_length=255)


class UpdateMemberRoleRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    role: RoleCode
    reason: str | None = Field(default=None, max_length=500)


class MembershipActionReasonRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class InviteResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    email: str
    full_name: str = Field(serialization_alias="fullName")
    role: str
    status: str
    expires_at: datetime = Field(serialization_alias="expiresAt")
    created_at: datetime = Field(serialization_alias="createdAt")
    email_delivery_status: str = Field(
        default="manual_share_required",
        serialization_alias="emailDeliveryStatus",
    )


class InviteCreatedResponse(InviteResponse):
    """Returned ONCE at creation so Owner can share the invite token out-of-band."""

    invite_token: str = Field(serialization_alias="inviteToken")


class MembershipAuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    membership_id: UUID | None = Field(default=None, serialization_alias="membershipId")
    invite_id: UUID | None = Field(default=None, serialization_alias="inviteId")
    target_user_id: UUID | None = Field(default=None, serialization_alias="targetUserId")
    actor_user_id: UUID = Field(serialization_alias="actorUserId")
    action: str
    from_role_code: str | None = Field(default=None, serialization_alias="fromRoleCode")
    to_role_code: str | None = Field(default=None, serialization_alias="toRoleCode")
    from_is_active: bool | None = Field(default=None, serialization_alias="fromIsActive")
    to_is_active: bool | None = Field(default=None, serialization_alias="toIsActive")
    reason: str | None = None
    created_at: datetime = Field(serialization_alias="createdAt")
