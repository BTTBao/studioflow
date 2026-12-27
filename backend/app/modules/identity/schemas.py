from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    refresh_token: str | None = Field(
        default=None, alias="refreshToken", min_length=16, max_length=512
    )


class LogoutRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    refresh_token: str | None = Field(
        default=None, alias="refreshToken", min_length=16, max_length=512
    )


class TokenPairResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    access_token: str = Field(serialization_alias="accessToken")
    refresh_token: str | None = Field(default=None, serialization_alias="refreshToken")
    token_type: str = Field(default="bearer", serialization_alias="tokenType")
    expires_in: int = Field(serialization_alias="expiresIn")
    csrf_token: str | None = Field(default=None, serialization_alias="csrfToken")
    session_family_id: UUID | None = Field(default=None, serialization_alias="sessionFamilyId")


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    email: str
    full_name: str = Field(serialization_alias="fullName")
    is_active: bool = Field(serialization_alias="isActive")


class ActiveSessionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    family_id: UUID = Field(serialization_alias="familyId")
    created_at: datetime = Field(serialization_alias="createdAt")
    last_used_at: datetime | None = Field(default=None, serialization_alias="lastUsedAt")
    expires_at: datetime = Field(serialization_alias="expiresAt")
    user_agent: str | None = Field(default=None, serialization_alias="userAgent")
    ip_address: str | None = Field(default=None, serialization_alias="ipAddress")
    is_current: bool = Field(default=False, serialization_alias="isCurrent")


class RevokeOtherSessionsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    revoked_count: int = Field(serialization_alias="revokedCount")
