from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import AssetCustodyStatus, AssetLifecycleStatus
from app.modules.rental.schemas import (
    AssetResponse,
    CreateAssetRequest,
    CreateTenantReservationRequest,
    ReservationResponse,
    UpdateAssetRequest,
)
from app.modules.rental.service import (
    create_asset_for_tenant,
    create_reservation_for_tenant,
    delete_asset_for_tenant,
    get_asset_for_tenant,
    get_reservation_for_tenant,
    list_assets_for_tenant,
    list_assets_paginated_for_tenant,
    list_reservations_for_tenant,
    release_reservation_for_tenant,
    update_asset_for_tenant,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1", tags=["rental"])


@router.get("/rental/assets", response_model=list[AssetResponse], status_code=status.HTTP_200_OK)
def list_assets(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[AssetResponse]:
    assets = list_assets_for_tenant(db=db, ctx=ctx)
    return [AssetResponse.model_validate(a) for a in assets]


@router.get(
    "/rental/assets/{asset_id}",
    response_model=AssetResponse,
    status_code=status.HTTP_200_OK,
)
def get_asset(
    asset_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetResponse:
    asset = get_asset_for_tenant(db=db, ctx=ctx, asset_id=asset_id)
    return AssetResponse.model_validate(asset)


@router.post("/rental/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: CreateAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetResponse:
    asset = create_asset_for_tenant(db=db, ctx=ctx, payload=payload)
    return AssetResponse.model_validate(asset)


@router.get(
    "/inventory/assets",
    response_model=PaginatedResponse[AssetResponse],
    status_code=status.HTTP_200_OK,
)
def list_inventory_assets(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    variant_id: Annotated[UUID | None, Query(alias="variantId")] = None,
    lifecycle_status: Annotated[AssetLifecycleStatus | None, Query(alias="lifecycleStatus")] = None,
    custody_status: Annotated[AssetCustodyStatus | None, Query(alias="custodyStatus")] = None,
) -> PaginatedResponse[AssetResponse]:
    items, total = list_assets_paginated_for_tenant(
        db=db,
        ctx=ctx,
        limit=limit,
        offset=offset,
        variant_id=variant_id,
        lifecycle_status=lifecycle_status,
        custody_status=custody_status,
    )
    return PaginatedResponse(
        items=[AssetResponse.model_validate(a) for a in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/inventory/assets/{asset_id}",
    response_model=AssetResponse,
    status_code=status.HTTP_200_OK,
)
def get_inventory_asset(
    asset_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetResponse:
    return AssetResponse.model_validate(get_asset_for_tenant(db=db, ctx=ctx, asset_id=asset_id))


@router.post("/inventory/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED)
def create_inventory_asset(
    payload: CreateAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetResponse:
    return AssetResponse.model_validate(create_asset_for_tenant(db=db, ctx=ctx, payload=payload))


@router.patch(
    "/inventory/assets/{asset_id}",
    response_model=AssetResponse,
    status_code=status.HTTP_200_OK,
)
def update_inventory_asset(
    asset_id: UUID,
    payload: UpdateAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetResponse:
    return AssetResponse.model_validate(
        update_asset_for_tenant(db=db, ctx=ctx, asset_id=asset_id, payload=payload)
    )


@router.delete("/inventory/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_inventory_asset(
    asset_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_asset_for_tenant(db=db, ctx=ctx, asset_id=asset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/rental/reservations",
    response_model=list[ReservationResponse],
    status_code=status.HTTP_200_OK,
)
def list_reservations(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_RESERVATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[ReservationResponse]:
    rows = list_reservations_for_tenant(db=db, ctx=ctx)
    return [ReservationResponse.model_validate(r) for r in rows]


@router.get(
    "/rental/reservations/{reservation_id}",
    response_model=ReservationResponse,
    status_code=status.HTTP_200_OK,
)
def get_reservation(
    reservation_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_RESERVATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ReservationResponse:
    row = get_reservation_for_tenant(db=db, ctx=ctx, reservation_id=reservation_id)
    return ReservationResponse.model_validate(row)


@router.post(
    "/rental/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_tenant_reservation(
    payload: CreateTenantReservationRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_RESERVATION_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ReservationResponse:
    row = create_reservation_for_tenant(db=db, ctx=ctx, payload=payload)
    return ReservationResponse.model_validate(row)


@router.post(
    "/rental/reservations/{reservation_id}/release",
    response_model=ReservationResponse,
    status_code=status.HTTP_200_OK,
)
def release_tenant_reservation(
    reservation_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_RESERVATION_RELEASE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ReservationResponse:
    row = release_reservation_for_tenant(db=db, ctx=ctx, reservation_id=reservation_id)
    return ReservationResponse.model_validate(row)
