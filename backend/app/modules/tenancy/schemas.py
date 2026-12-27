from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TenantContextResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    user_id: UUID = Field(serialization_alias="userId")
    membership_id: UUID = Field(serialization_alias="membershipId")
    role: str
    permissions: list[str]


class TenantMemberResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    membership_id: UUID = Field(serialization_alias="membershipId")
    tenant_id: UUID = Field(serialization_alias="tenantId")
    user_id: UUID = Field(serialization_alias="userId")
    email: str
    full_name: str = Field(serialization_alias="fullName")
    role: str
    is_active: bool = Field(serialization_alias="isActive")
