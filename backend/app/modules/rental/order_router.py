from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import RentalOrder, RentalOrderItem, RentalOrderStatus
from app.modules.rental.order_schemas import (
    AddDraftOrderItemRequest,
    ConfirmOrderRequest,
    CreateDraftOrderRequest,
    RentalOrderItemResponse,
    RentalOrderResponse,
    UpdateDraftOrderItemRequest,
    UpdateDraftOrderRequest,
)
from app.modules.rental.order_service import (
    add_draft_order_item,
    confirm_order_with_policy_gate,
    create_draft_order,
    get_order_detail,
    list_orders,
    remove_draft_order_item,
    update_draft_order,
    update_draft_order_item,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/rental-orders", tags=["rental-orders"])


def _to_order_response(
    order: RentalOrder,
    items: list[RentalOrderItem],
) -> RentalOrderResponse:
    base = RentalOrderResponse.model_validate(order)
    base.items = [RentalOrderItemResponse.model_validate(item) for item in items]
    return base


@router.get(
    "",
    response_model=PaginatedResponse[RentalOrderResponse],
    status_code=status.HTTP_200_OK,
)
def get_rental_orders(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[RentalOrderStatus | None, Query(alias="status")] = None,
    customer_id: Annotated[UUID | None, Query(alias="customerId")] = None,
) -> PaginatedResponse[RentalOrderResponse]:
    entries, total = list_orders(
        db,
        ctx,
        limit=limit,
        offset=offset,
        status_filter=status_filter,
        customer_id=customer_id,
    )
    return PaginatedResponse(
        items=[_to_order_response(order, items) for order, items in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{order_id}", response_model=RentalOrderResponse, status_code=status.HTTP_200_OK)
def get_rental_order_detail(
    order_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = get_order_detail(db, ctx, order_id)
    return _to_order_response(order, items)


@router.post("", response_model=RentalOrderResponse, status_code=status.HTTP_201_CREATED)
def post_draft_order(
    payload: CreateDraftOrderRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = create_draft_order(db, ctx, payload)
    return _to_order_response(order, items)


@router.patch("/{order_id}", response_model=RentalOrderResponse, status_code=status.HTTP_200_OK)
def patch_draft_order(
    order_id: UUID,
    payload: UpdateDraftOrderRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = update_draft_order(db, ctx, order_id, payload)
    return _to_order_response(order, items)


@router.post(
    "/{order_id}/items",
    response_model=RentalOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_draft_order_item(
    order_id: UUID,
    payload: AddDraftOrderItemRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = add_draft_order_item(db, ctx, order_id, payload)
    return _to_order_response(order, items)


@router.patch(
    "/{order_id}/items/{item_id}",
    response_model=RentalOrderResponse,
    status_code=status.HTTP_200_OK,
)
def patch_draft_order_item(
    order_id: UUID,
    item_id: UUID,
    payload: UpdateDraftOrderItemRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = update_draft_order_item(db, ctx, order_id, item_id, payload)
    return _to_order_response(order, items)


@router.delete(
    "/{order_id}/items/{item_id}",
    response_model=RentalOrderResponse,
    status_code=status.HTTP_200_OK,
)
def delete_draft_order_item(
    order_id: UUID,
    item_id: UUID,
    expected_version: Annotated[int, Query(alias="expectedVersion", ge=1)],
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    order, items = remove_draft_order_item(
        db,
        ctx,
        order_id,
        item_id,
        expected_version=expected_version,
    )
    return _to_order_response(order, items)


@router.post(
    "/{order_id}/confirm",
    response_model=RentalOrderResponse,
    status_code=status.HTTP_200_OK,
)
def post_confirm_order(
    order_id: UUID,
    payload: ConfirmOrderRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ORDER_CONFIRM)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RentalOrderResponse:
    settings: Settings = request.app.state.settings
    order, items = confirm_order_with_policy_gate(
        db,
        ctx,
        settings,
        order_id,
        expected_version=payload.expected_version,
    )
    return _to_order_response(order, items)
