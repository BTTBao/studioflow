from datetime import datetime
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):  # noqa: UP046
    model_config = ConfigDict(populate_by_name=True)

    items: list[T]
    total: int
    limit: int
    offset: int


class CreateCustomerRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    full_name: str = Field(alias="fullName", min_length=1, max_length=255)
    phone: str = Field(min_length=6, max_length=50)
    email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)


class UpdateCustomerRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    full_name: str | None = Field(default=None, alias="fullName", min_length=1, max_length=255)
    phone: str | None = Field(default=None, min_length=6, max_length=50)
    email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = Field(default=None, alias="isActive")


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    full_name: str = Field(serialization_alias="fullName")
    phone: str
    email: str | None
    notes: str | None
    is_active: bool = Field(serialization_alias="isActive")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CreateCategoryRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    name: str
    slug: str
    created_at: datetime = Field(serialization_alias="createdAt")


class CreateProductRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    category_id: UUID | None = Field(default=None, alias="categoryId")
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)


class UpdateProductRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    category_id: UUID | None = Field(default=None, alias="categoryId")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = Field(default=None, alias="isActive")


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    category_id: UUID | None = Field(serialization_alias="categoryId")
    sku: str
    name: str
    description: str | None
    is_active: bool = Field(serialization_alias="isActive")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CreateVariantRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    product_id: UUID = Field(alias="productId")
    variant_code: str = Field(alias="variantCode", min_length=1, max_length=100)
    size_label: str = Field(alias="sizeLabel", min_length=1, max_length=50)
    color: str = Field(min_length=1, max_length=80)


class UpdateVariantRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    size_label: str | None = Field(default=None, alias="sizeLabel", min_length=1, max_length=50)
    color: str | None = Field(default=None, min_length=1, max_length=80)
    is_active: bool | None = Field(default=None, alias="isActive")


class VariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    product_id: UUID = Field(serialization_alias="productId")
    variant_code: str = Field(serialization_alias="variantCode")
    size_label: str = Field(serialization_alias="sizeLabel")
    color: str
    is_active: bool = Field(serialization_alias="isActive")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
