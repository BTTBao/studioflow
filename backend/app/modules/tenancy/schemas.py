from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.tenancy.branding_utils import validate_hex_color, validate_studio_name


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


class TenantBrandingResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    studio_name: str = Field(serialization_alias="studioName")
    logo_url: str | None = Field(default=None, serialization_alias="logoUrl")
    primary_color: str = Field(serialization_alias="primaryColor")
    accent_color: str = Field(serialization_alias="accentColor")
    surface_color: str = Field(serialization_alias="surfaceColor")
    primary_foreground_color: str = Field(serialization_alias="primaryForegroundColor")
    accent_foreground_color: str = Field(serialization_alias="accentForegroundColor")
    surface_foreground_color: str = Field(serialization_alias="surfaceForegroundColor")
    is_default: bool = Field(serialization_alias="isDefault")
    updated_by_user_id: UUID | None = Field(default=None, serialization_alias="updatedByUserId")
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")


class UpdateTenantBrandingRequest(BaseModel):
    """Strict branding update contract (rejects arbitrary CSS/HTML/JS and extra fields)."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    studio_name: str | None = Field(default=None, alias="studioName", min_length=1, max_length=120)
    logo_url: str | None = Field(default=None, alias="logoUrl", max_length=512)
    primary_color: str | None = Field(default=None, alias="primaryColor")
    accent_color: str | None = Field(default=None, alias="accentColor")
    surface_color: str | None = Field(default=None, alias="surfaceColor")

    @field_validator("studio_name")
    @classmethod
    def check_studio_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_studio_name(v)

    @field_validator("primary_color")
    @classmethod
    def check_primary_color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_hex_color(v, field_name="primaryColor")

    @field_validator("accent_color")
    @classmethod
    def check_accent_color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_hex_color(v, field_name="accentColor")

    @field_validator("surface_color")
    @classmethod
    def check_surface_color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_hex_color(v, field_name="surfaceColor")
