from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.availability_schemas import AvailabilityCalendarResponse
from app.modules.rental.availability_service import get_availability_calendar
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/rental/availability", tags=["availability-calendar"])


@router.get(
    "/calendar",
    response_model=AvailabilityCalendarResponse,
    status_code=status.HTTP_200_OK,
)
def get_rental_availability_calendar(
    starts_at: Annotated[AwareDatetime, Query(alias="startsAt")],
    ends_at: Annotated[AwareDatetime, Query(alias="endsAt")],
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_RESERVATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    asset_id: Annotated[UUID | None, Query(alias="assetId")] = None,
    variant_id: Annotated[UUID | None, Query(alias="variantId")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AvailabilityCalendarResponse:
    return get_availability_calendar(
        db=db,
        ctx=ctx,
        starts_at=starts_at,
        ends_at=ends_at,
        asset_id=asset_id,
        variant_id=variant_id,
        limit=limit,
        offset=offset,
    )
