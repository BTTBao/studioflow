from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.custody_schemas import (
    AssetConflictsResponse,
    AssetReturnOutcomeResponse,
    CompleteCleaningRequest,
    CompleteMaintenanceRequest,
    CreateIncidentRequest,
    CustodyEventResponse,
    HandoverAssetRequest,
    IncidentResponse,
    MaintenanceOutcomeResponse,
    MarkAvailableRequest,
    OperationalBlockResponse,
    ResolveIncidentRequest,
    ReturnAssetRequest,
    ScheduleCleaningBufferRequest,
    StartMaintenanceRequest,
)
from app.modules.rental.custody_service import (
    complete_cleaning,
    complete_maintenance,
    create_incident,
    get_asset_conflicts,
    handover_asset,
    list_incidents,
    list_operational_blocks,
    mark_asset_available,
    resolve_incident,
    return_asset,
    schedule_cleaning_buffer,
    start_maintenance,
)
from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    IncidentStatus,
    RentalIncident,
)
from app.modules.rental.schemas import AssetResponse
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1", tags=["custody-blocks-incidents"])


def _to_incident_response(
    incident: RentalIncident,
    affected_ids: list[UUID],
) -> IncidentResponse:
    dto = IncidentResponse.model_validate(incident)
    dto.affected_reservation_ids = affected_ids
    return dto


@router.post(
    "/rental/assets/{asset_id}/handover",
    response_model=CustodyEventResponse,
    status_code=status.HTTP_200_OK,
)
def post_asset_handover(
    asset_id: UUID,
    payload: HandoverAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustodyEventResponse:
    _asset, event = handover_asset(db, ctx, asset_id, payload)
    return CustodyEventResponse.model_validate(event)


@router.post(
    "/rental/assets/{asset_id}/cleaning-buffer",
    response_model=OperationalBlockResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_schedule_cleaning_buffer(
    asset_id: UUID,
    payload: ScheduleCleaningBufferRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OperationalBlockResponse:
    block = schedule_cleaning_buffer(db, ctx, asset_id, payload)
    return OperationalBlockResponse.model_validate(block)


@router.post(
    "/rental/assets/{asset_id}/return",
    response_model=AssetReturnOutcomeResponse,
    status_code=status.HTTP_200_OK,
)
def post_asset_return(
    asset_id: UUID,
    payload: ReturnAssetRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetReturnOutcomeResponse:
    asset, event, cleaning_block, incident_bundle = return_asset(db, ctx, asset_id, payload)
    return AssetReturnOutcomeResponse(
        asset=AssetResponse.model_validate(asset),
        custody_event=CustodyEventResponse.model_validate(event),
        cleaning_block=OperationalBlockResponse.model_validate(cleaning_block),
        incident=(
            _to_incident_response(incident_bundle[0], incident_bundle[1])
            if incident_bundle is not None
            else None
        ),
    )


@router.post(
    "/rental/assets/{asset_id}/maintenance",
    response_model=MaintenanceOutcomeResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_start_maintenance(
    asset_id: UUID,
    payload: StartMaintenanceRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> MaintenanceOutcomeResponse:
    asset, block, conflict_bundle = start_maintenance(db, ctx, asset_id, payload)
    return MaintenanceOutcomeResponse(
        asset=AssetResponse.model_validate(asset),
        maintenance_block=OperationalBlockResponse.model_validate(block),
        conflict_incident=(
            _to_incident_response(conflict_bundle[0], conflict_bundle[1])
            if conflict_bundle is not None
            else None
        ),
    )


@router.post(
    "/rental/assets/{asset_id}/cleaning-complete",
    response_model=CustodyEventResponse,
    status_code=status.HTTP_200_OK,
)
def post_cleaning_complete(
    asset_id: UUID,
    payload: CompleteCleaningRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustodyEventResponse:
    _asset, event = complete_cleaning(db, ctx, asset_id, payload)
    return CustodyEventResponse.model_validate(event)


@router.post(
    "/rental/assets/{asset_id}/maintenance-complete",
    response_model=CustodyEventResponse,
    status_code=status.HTTP_200_OK,
)
def post_maintenance_complete(
    asset_id: UUID,
    payload: CompleteMaintenanceRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustodyEventResponse:
    _asset, event = complete_maintenance(db, ctx, asset_id, payload)
    return CustodyEventResponse.model_validate(event)


@router.post(
    "/rental/assets/{asset_id}/mark-available",
    response_model=CustodyEventResponse,
    status_code=status.HTTP_200_OK,
)
def post_mark_available(
    asset_id: UUID,
    payload: MarkAvailableRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_CUSTODY_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> CustodyEventResponse:
    _asset, event = mark_asset_available(db, ctx, asset_id, payload)
    return CustodyEventResponse.model_validate(event)


@router.get(
    "/rental/assets/{asset_id}/conflicts",
    response_model=AssetConflictsResponse,
    status_code=status.HTTP_200_OK,
)
def get_asset_operational_conflicts(
    asset_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> AssetConflictsResponse:
    asset, blocks, incidents, impacted_ids = get_asset_conflicts(db, ctx, asset_id)
    return AssetConflictsResponse(
        asset_id=asset.id,
        custody_status=AssetCustodyStatus(asset.custody_status),
        lifecycle_status=AssetLifecycleStatus(asset.lifecycle_status),
        active_blocks=[OperationalBlockResponse.model_validate(b) for b in blocks],
        open_incidents=[_to_incident_response(inc, rids) for inc, rids in incidents],
        impacted_future_reservation_ids=impacted_ids,
    )


@router.get(
    "/rental/operational-blocks",
    response_model=list[OperationalBlockResponse],
    status_code=status.HTTP_200_OK,
)
def get_operational_blocks(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_ASSET_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    asset_id: Annotated[UUID | None, Query(alias="assetId")] = None,
    active_only: Annotated[bool, Query(alias="activeOnly")] = False,
) -> list[OperationalBlockResponse]:
    blocks = list_operational_blocks(db, ctx, asset_id=asset_id, active_only=active_only)
    return [OperationalBlockResponse.model_validate(b) for b in blocks]


@router.get(
    "/rental-incidents",
    response_model=PaginatedResponse[IncidentResponse],
    status_code=status.HTTP_200_OK,
)
def get_rental_incidents(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INCIDENT_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    asset_id: Annotated[UUID | None, Query(alias="assetId")] = None,
) -> PaginatedResponse[IncidentResponse]:
    entries, total = list_incidents(
        db,
        ctx,
        limit=limit,
        offset=offset,
        status_filter=status_filter,
        asset_id=asset_id,
    )
    return PaginatedResponse(
        items=[_to_incident_response(inc, rids) for inc, rids in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/rental-incidents",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_rental_incident(
    payload: CreateIncidentRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INCIDENT_WRITE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident, affected_ids = create_incident(db, ctx, payload)
    return _to_incident_response(incident, affected_ids)


@router.post(
    "/rental-incidents/{incident_id}/resolve",
    response_model=IncidentResponse,
    status_code=status.HTTP_200_OK,
)
def post_resolve_rental_incident(
    incident_id: UUID,
    payload: ResolveIncidentRequest,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.RENTAL_INCIDENT_RESOLVE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident, affected_ids = resolve_incident(db, ctx, incident_id, payload)
    return _to_incident_response(incident, affected_ids)
