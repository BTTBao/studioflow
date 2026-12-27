from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.notifications.adapters import NotificationAdapterRegistry
from app.modules.notifications.models import OutboxEventStatus
from app.modules.notifications.schemas import (
    InAppNotificationFeedResponse,
    NotificationDeliveryResponse,
    NotificationOutboxEventResponse,
    NotificationPreferenceResponse,
    ProcessOutboxResponse,
    UpdateNotificationPreferencesRequest,
)
from app.modules.notifications.service import (
    get_tenant_preferences,
    list_delivery_history,
    list_in_app_notifications,
    list_outbox_events,
    mark_in_app_notification_read,
    requeue_outbox_event_for_resend,
    update_tenant_preferences,
)
from app.modules.notifications.worker import process_outbox_batch
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get(
    "/in-app",
    response_model=InAppNotificationFeedResponse,
    status_code=status.HTTP_200_OK,
)
def get_in_app_notifications(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    unread_only: Annotated[bool, Query(alias="unreadOnly")] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InAppNotificationFeedResponse:
    return list_in_app_notifications(
        db, ctx, unread_only=unread_only, limit=limit, offset=offset
    )


@router.post(
    "/in-app/{delivery_id}/read",
    response_model=NotificationDeliveryResponse,
    status_code=status.HTTP_200_OK,
)
def post_mark_notification_read(
    delivery_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationDeliveryResponse:
    return mark_in_app_notification_read(db, ctx, delivery_id=delivery_id)


@router.get(
    "/preferences",
    response_model=list[NotificationPreferenceResponse],
    status_code=status.HTTP_200_OK,
)
def get_notification_preferences(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[NotificationPreferenceResponse]:
    return get_tenant_preferences(db, ctx)


@router.put(
    "/preferences",
    response_model=list[NotificationPreferenceResponse],
    status_code=status.HTTP_200_OK,
)
def put_notification_preferences(
    payload: UpdateNotificationPreferencesRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[NotificationPreferenceResponse]:
    return update_tenant_preferences(db, ctx, payload=payload)


@router.get(
    "/outbox",
    response_model=dict[str, object],
    status_code=status.HTTP_200_OK,
)
def get_notification_outbox(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[OutboxEventStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, object]:
    items, total = list_outbox_events(
        db, ctx, status_filter=status_filter, limit=limit, offset=offset
    )
    return {
        "items": [i.model_dump(mode="json", by_alias=True) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/deliveries",
    response_model=dict[str, object],
    status_code=status.HTTP_200_OK,
)
def get_notification_deliveries(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, object]:
    items, total = list_delivery_history(db, ctx, limit=limit, offset=offset)
    return {
        "items": [i.model_dump(mode="json", by_alias=True) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post(
    "/outbox/{event_id}/resend",
    response_model=NotificationOutboxEventResponse,
    status_code=status.HTTP_200_OK,
)
def post_resend_notification_event(
    event_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationOutboxEventResponse:
    return requeue_outbox_event_for_resend(db, ctx, event_id=event_id)


@router.post(
    "/worker/process",
    response_model=ProcessOutboxResponse,
    status_code=status.HTTP_200_OK,
)
def post_process_outbox_batch(
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.NOTIFICATION_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    batch_size: Annotated[int, Query(alias="batchSize", ge=1, le=100)] = 20,
) -> ProcessOutboxResponse:
    adapters: NotificationAdapterRegistry = request.app.state.notification_adapters
    return process_outbox_batch(
        db,
        adapters=adapters,
        worker_id=f"api-trigger-{ctx.user_id}",
        batch_size=batch_size,
        tenant_id_filter=ctx.tenant_id,
    )
