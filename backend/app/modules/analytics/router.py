from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.analytics.schemas import (
    NotificationHealthAnalyticsResponse,
    OperationsOverviewResponse,
    PaginatedAttentionItemsResponse,
    ProductionAnalyticsResponse,
    RentalHealthAnalyticsResponse,
    SchedulingAnalyticsResponse,
)
from app.modules.analytics.service import (
    DEFAULT_TENANT_TIMEZONE,
    get_notification_health_analytics,
    get_operations_overview,
    get_production_analytics,
    get_rental_health_analytics,
    get_scheduling_analytics,
    list_attention_items,
    resolve_analytics_window,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get(
    "/overview",
    response_model=OperationsOverviewResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_overview(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    start_date: Annotated[date | None, Query(alias="startDate")] = None,
    end_date: Annotated[date | None, Query(alias="endDate")] = None,
    timezone: Annotated[str, Query(max_length=64)] = DEFAULT_TENANT_TIMEZONE,
    working_hours_per_day: Annotated[int, Query(alias="workingHoursPerDay", ge=1, le=24)] = 8,
    resource_type: Annotated[str | None, Query(alias="resourceType", max_length=32)] = None,
) -> OperationsOverviewResponse:
    meta = resolve_analytics_window(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
        working_hours_per_day=working_hours_per_day,
    )
    return get_operations_overview(db, ctx, meta=meta, resource_type=resource_type)


@router.get(
    "/scheduling-utilization",
    response_model=SchedulingAnalyticsResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_scheduling(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    start_date: Annotated[date | None, Query(alias="startDate")] = None,
    end_date: Annotated[date | None, Query(alias="endDate")] = None,
    timezone: Annotated[str, Query(max_length=64)] = DEFAULT_TENANT_TIMEZONE,
    working_hours_per_day: Annotated[int, Query(alias="workingHoursPerDay", ge=1, le=24)] = 8,
    resource_type: Annotated[str | None, Query(alias="resourceType", max_length=32)] = None,
) -> SchedulingAnalyticsResponse:
    meta = resolve_analytics_window(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
        working_hours_per_day=working_hours_per_day,
    )
    return get_scheduling_analytics(db, ctx, meta=meta, resource_type=resource_type)


@router.get(
    "/production-workload",
    response_model=ProductionAnalyticsResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_production(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    start_date: Annotated[date | None, Query(alias="startDate")] = None,
    end_date: Annotated[date | None, Query(alias="endDate")] = None,
    timezone: Annotated[str, Query(max_length=64)] = DEFAULT_TENANT_TIMEZONE,
) -> ProductionAnalyticsResponse:
    meta = resolve_analytics_window(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
    )
    return get_production_analytics(db, ctx, meta=meta)


@router.get(
    "/rental-health",
    response_model=RentalHealthAnalyticsResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_rental_health(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    start_date: Annotated[date | None, Query(alias="startDate")] = None,
    end_date: Annotated[date | None, Query(alias="endDate")] = None,
    timezone: Annotated[str, Query(max_length=64)] = DEFAULT_TENANT_TIMEZONE,
) -> RentalHealthAnalyticsResponse:
    meta = resolve_analytics_window(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
    )
    return get_rental_health_analytics(db, ctx, meta=meta)


@router.get(
    "/notification-health",
    response_model=NotificationHealthAnalyticsResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_notification_health(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    start_date: Annotated[date | None, Query(alias="startDate")] = None,
    end_date: Annotated[date | None, Query(alias="endDate")] = None,
    timezone: Annotated[str, Query(max_length=64)] = DEFAULT_TENANT_TIMEZONE,
) -> NotificationHealthAnalyticsResponse:
    meta = resolve_analytics_window(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
    )
    return get_notification_health_analytics(db, ctx, meta=meta)


@router.get(
    "/attention-items",
    response_model=PaginatedAttentionItemsResponse,
    status_code=status.HTTP_200_OK,
)
def get_analytics_attention_items(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.ANALYTICS_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedAttentionItemsResponse:
    return list_attention_items(db, ctx, limit=limit, offset=offset)
