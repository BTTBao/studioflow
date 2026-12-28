from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.catalog.schemas import (
    CategoryResponse,
    CreateCategoryRequest,
    CreateCustomerRequest,
    CreateProductRequest,
    CreateVariantRequest,
    CustomerResponse,
    PaginatedResponse,
    ProductResponse,
    UpdateCustomerRequest,
    UpdateProductRequest,
    UpdateVariantRequest,
    VariantResponse,
)
from app.modules.catalog.service import (
    create_category,
    create_customer,
    create_product,
    create_variant,
    get_customer,
    get_product,
    list_categories,
    list_customers,
    list_products,
    list_variants,
    update_customer,
    update_product,
    update_variant,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get(
    "/customers",
    response_model=PaginatedResponse[CustomerResponse],
    status_code=status.HTTP_200_OK,
)
def get_customers(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTOMER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    search: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedResponse[CustomerResponse]:
    effective_search = search if search is not None else q
    items, total = list_customers(db, ctx, limit=limit, offset=offset, search=effective_search)
    return PaginatedResponse(
        items=[CustomerResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
)
def get_customer_detail(
    customer_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTOMER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerResponse:
    return CustomerResponse.model_validate(get_customer(db, ctx, customer_id))


@router.post(
    "/customers",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_customer(
    payload: CreateCustomerRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTOMER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerResponse:
    return CustomerResponse.model_validate(create_customer(db, ctx, payload))


@router.patch(
    "/customers/{customer_id}",
    response_model=CustomerResponse,
    status_code=status.HTTP_200_OK,
)
def patch_customer(
    customer_id: UUID,
    payload: UpdateCustomerRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTOMER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerResponse:
    return CustomerResponse.model_validate(update_customer(db, ctx, customer_id, payload))


@router.get(
    "/catalog/categories",
    response_model=PaginatedResponse[CategoryResponse],
    status_code=status.HTTP_200_OK,
)
def get_categories(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[CategoryResponse]:
    items, total = list_categories(db, ctx, limit=limit, offset=offset)
    return PaginatedResponse(
        items=[CategoryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/catalog/categories",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_category(
    payload: CreateCategoryRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryResponse:
    return CategoryResponse.model_validate(create_category(db, ctx, payload))


@router.get(
    "/catalog/products",
    response_model=PaginatedResponse[ProductResponse],
    status_code=status.HTTP_200_OK,
)
def get_products(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    category_id: Annotated[UUID | None, Query(alias="categoryId")] = None,
) -> PaginatedResponse[ProductResponse]:
    items, total = list_products(db, ctx, limit=limit, offset=offset, category_id=category_id)
    return PaginatedResponse(
        items=[ProductResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/catalog/products/{product_id}",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
)
def get_product_detail(
    product_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ProductResponse:
    return ProductResponse.model_validate(get_product(db, ctx, product_id))


@router.post(
    "/catalog/products",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_product(
    payload: CreateProductRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ProductResponse:
    return ProductResponse.model_validate(create_product(db, ctx, payload))


@router.patch(
    "/catalog/products/{product_id}",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
)
def patch_product(
    product_id: UUID,
    payload: UpdateProductRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ProductResponse:
    return ProductResponse.model_validate(update_product(db, ctx, product_id, payload))


@router.get(
    "/catalog/variants",
    response_model=PaginatedResponse[VariantResponse],
    status_code=status.HTTP_200_OK,
)
def get_variants(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    product_id: Annotated[UUID | None, Query(alias="productId")] = None,
) -> PaginatedResponse[VariantResponse]:
    items, total = list_variants(db, ctx, limit=limit, offset=offset, product_id=product_id)
    return PaginatedResponse(
        items=[VariantResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/catalog/variants",
    response_model=VariantResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_variant(
    payload: CreateVariantRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> VariantResponse:
    return VariantResponse.model_validate(create_variant(db, ctx, payload))


@router.patch(
    "/catalog/variants/{variant_id}",
    response_model=VariantResponse,
    status_code=status.HTTP_200_OK,
)
def patch_variant(
    variant_id: UUID,
    payload: UpdateVariantRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CATALOG_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> VariantResponse:
    return VariantResponse.model_validate(update_variant(db, ctx, variant_id, payload))
