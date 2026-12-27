from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.rental.models import (
    AssetCustodyStatus,
    AssetLifecycleStatus,
    CustodyEventType,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
)
from app.modules.rental.schemas import AssetResponse


class HandoverAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    order_id: UUID = Field(alias="orderId")
    reservation_id: UUID | None = Field(default=None, alias="reservationId")
    occurred_at: AwareDatetime | None = Field(default=None, alias="occurredAt")
    notes: str | None = Field(default=None, max_length=2000)


class ScheduleCleaningBufferRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    source_reservation_id: UUID | None = Field(default=None, alias="sourceReservationId")
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_range(self) -> "ScheduleCleaningBufferRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class ReturnAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    order_id: UUID | None = Field(default=None, alias="orderId")
    reservation_id: UUID | None = Field(default=None, alias="reservationId")
    returned_at: AwareDatetime = Field(alias="returnedAt")
    cleaning_duration_hours: int = Field(default=24, alias="cleaningDurationHours", ge=1, le=336)
    notes: str | None = Field(default=None, max_length=2000)


class StartMaintenanceRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")
    severity: IncidentSeverity = IncidentSeverity.HIGH
    notes: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_range(self) -> "StartMaintenanceRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be strictly greater than startsAt")
        return self


class CompleteCleaningRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    completed_at: AwareDatetime | None = Field(default=None, alias="completedAt")
    notes: str | None = Field(default=None, max_length=2000)


class CompleteMaintenanceRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    completed_at: AwareDatetime | None = Field(default=None, alias="completedAt")
    restored_condition_grade: str | None = Field(
        default=None,
        alias="restoredConditionGrade",
        pattern=r"^(new|excellent|good|fair)$",
    )
    notes: str | None = Field(default=None, max_length=2000)


class MarkAvailableRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    notes: str | None = Field(default=None, max_length=2000)


class CreateIncidentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    asset_id: UUID = Field(alias="assetId")
    order_id: UUID | None = Field(default=None, alias="orderId")
    reservation_id: UUID | None = Field(default=None, alias="reservationId")
    incident_type: IncidentType = Field(alias="incidentType")
    severity: IncidentSeverity = IncidentSeverity.HIGH
    description: str = Field(min_length=1, max_length=4000)
    reported_at: AwareDatetime | None = Field(default=None, alias="reportedAt")


class ResolveIncidentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    resolution_reason: str = Field(alias="resolutionReason", min_length=1, max_length=4000)
    resolved_at: AwareDatetime | None = Field(default=None, alias="resolvedAt")


class CustodyEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    asset_id: UUID = Field(serialization_alias="assetId")
    order_id: UUID | None = Field(serialization_alias="orderId")
    reservation_id: UUID | None = Field(serialization_alias="reservationId")
    event_type: CustodyEventType = Field(serialization_alias="eventType")
    from_custody_status: AssetCustodyStatus = Field(serialization_alias="fromCustodyStatus")
    to_custody_status: AssetCustodyStatus = Field(serialization_alias="toCustodyStatus")
    from_lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="fromLifecycleStatus")
    to_lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="toLifecycleStatus")
    actor_user_id: UUID = Field(serialization_alias="actorUserId")
    occurred_at: datetime = Field(serialization_alias="occurredAt")
    notes: str | None


class OperationalBlockResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    asset_id: UUID = Field(serialization_alias="assetId")
    source_reservation_id: UUID | None = Field(serialization_alias="sourceReservationId")
    block_type: OperationalBlockType = Field(serialization_alias="blockType")
    status: OperationalBlockStatus
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    notes: str | None
    created_by_user_id: UUID = Field(serialization_alias="createdByUserId")


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    asset_id: UUID = Field(serialization_alias="assetId")
    order_id: UUID | None = Field(serialization_alias="orderId")
    reservation_id: UUID | None = Field(serialization_alias="reservationId")
    incident_type: IncidentType = Field(serialization_alias="incidentType")
    status: IncidentStatus
    severity: IncidentSeverity
    description: str
    reported_by_user_id: UUID = Field(serialization_alias="reportedByUserId")
    reported_at: datetime = Field(serialization_alias="reportedAt")
    resolved_by_user_id: UUID | None = Field(serialization_alias="resolvedByUserId")
    resolution_reason: str | None = Field(serialization_alias="resolutionReason")
    resolved_at: datetime | None = Field(serialization_alias="resolvedAt")
    affected_reservation_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="affectedReservationIds",
    )


class AssetReturnOutcomeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset: AssetResponse
    custody_event: CustodyEventResponse = Field(serialization_alias="custodyEvent")
    cleaning_block: OperationalBlockResponse = Field(serialization_alias="cleaningBlock")
    incident: IncidentResponse | None = None


class MaintenanceOutcomeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset: AssetResponse
    maintenance_block: OperationalBlockResponse = Field(serialization_alias="maintenanceBlock")
    conflict_incident: IncidentResponse | None = Field(
        default=None,
        serialization_alias="conflictIncident",
    )


class AssetConflictsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_id: UUID = Field(serialization_alias="assetId")
    custody_status: AssetCustodyStatus = Field(serialization_alias="custodyStatus")
    lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="lifecycleStatus")
    active_blocks: list[OperationalBlockResponse] = Field(serialization_alias="activeBlocks")
    open_incidents: list[IncidentResponse] = Field(serialization_alias="openIncidents")
    impacted_future_reservation_ids: list[UUID] = Field(
        serialization_alias="impactedFutureReservationIds"
    )
