from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.rental.models import (
    AssetConditionGrade,
    AssetCustodyStatus,
    AssetLifecycleStatus,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    ReservationStatus,
)


class AvailabilityState(StrEnum):
    """Distinct operational and booking states (never collapsed into one generic busy flag)."""

    BOOKED = "booked"
    CUSTODY_UNAVAILABLE = "custody_unavailable"
    CLEANING = "cleaning"
    MAINTENANCE = "maintenance"


class CalendarConflictType(StrEnum):
    MAINTENANCE_OVERLAP = "maintenance_overlap"
    CLEANING_OVERLAP = "cleaning_overlap"
    OPEN_INCIDENT_IMPACT = "open_incident_impact"
    CUSTODY_UNAVAILABLE_OVERLAP = "custody_unavailable_overlap"


class CalendarTimelineSourceType(StrEnum):
    RESERVATION = "reservation"
    CUSTODY = "custody"
    OPERATIONAL_BLOCK = "operational_block"
    INCIDENT = "incident"


class CalendarReservationItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    order_item_id: UUID | None = Field(default=None, serialization_alias="orderItemId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    status: ReservationStatus
    state: AvailabilityState = AvailabilityState.BOOKED


class CalendarBlockItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    source_reservation_id: UUID | None = Field(
        default=None, serialization_alias="sourceReservationId"
    )
    block_type: OperationalBlockType = Field(serialization_alias="blockType")
    state: AvailabilityState
    status: OperationalBlockStatus
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    notes: str | None = None


class CalendarIncidentSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    incident_type: IncidentType = Field(serialization_alias="incidentType")
    severity: IncidentSeverity
    status: IncidentStatus
    description: str
    reported_at: datetime = Field(serialization_alias="reportedAt")
    affected_reservation_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="affectedReservationIds",
    )


class CustodyUnavailabilityInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    state: AvailabilityState = AvailabilityState.CUSTODY_UNAVAILABLE
    custody_status: AssetCustodyStatus = Field(serialization_alias="custodyStatus")
    lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="lifecycleStatus")
    condition_grade: AssetConditionGrade = Field(serialization_alias="conditionGrade")
    is_overdue: bool = Field(serialization_alias="isOverdue")
    known_end_at: datetime | None = Field(default=None, serialization_alias="knownEndAt")
    reasons: list[str] = Field(default_factory=list)
    open_incident_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="openIncidentIds",
    )


class CalendarTimelineEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    state: AvailabilityState
    source_type: CalendarTimelineSourceType = Field(serialization_alias="sourceType")
    source_id: UUID = Field(serialization_alias="sourceId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime | None = Field(default=None, serialization_alias="endsAt")
    is_open_ended: bool = Field(default=False, serialization_alias="isOpenEnded")
    label: str


class CalendarConflictItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    conflict_type: CalendarConflictType = Field(serialization_alias="conflictType")
    affected_reservation_id: UUID = Field(serialization_alias="affectedReservationId")
    source_type: CalendarTimelineSourceType = Field(serialization_alias="sourceType")
    source_id: UUID = Field(serialization_alias="sourceId")
    severity: IncidentSeverity
    summary: str


class AssetCalendarRow(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_id: UUID = Field(serialization_alias="assetId")
    asset_code: str = Field(serialization_alias="assetCode")
    variant_id: UUID | None = Field(default=None, serialization_alias="variantId")
    size_label: str | None = Field(default=None, serialization_alias="sizeLabel")
    condition_grade: AssetConditionGrade = Field(serialization_alias="conditionGrade")
    lifecycle_status: AssetLifecycleStatus = Field(serialization_alias="lifecycleStatus")
    custody_status: AssetCustodyStatus = Field(serialization_alias="custodyStatus")
    is_physically_available: bool = Field(serialization_alias="isPhysicallyAvailable")
    active_states: list[AvailabilityState] = Field(
        default_factory=list,
        serialization_alias="activeStates",
    )
    reservations: list[CalendarReservationItem] = Field(default_factory=list)
    blocks: list[CalendarBlockItem] = Field(default_factory=list)
    custody_unavailability: CustodyUnavailabilityInfo | None = Field(
        default=None,
        serialization_alias="custodyUnavailability",
    )
    open_incidents: list[CalendarIncidentSummary] = Field(
        default_factory=list,
        serialization_alias="openIncidents",
    )
    timeline_entries: list[CalendarTimelineEntry] = Field(
        default_factory=list,
        serialization_alias="timelineEntries",
    )
    conflicts: list[CalendarConflictItem] = Field(default_factory=list)


class AvailabilityCalendarResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    starts_at: datetime = Field(serialization_alias="startsAt")
    ends_at: datetime = Field(serialization_alias="endsAt")
    as_of: datetime = Field(serialization_alias="asOf")
    informational_only: bool = Field(default=True, serialization_alias="informationalOnly")
    total: int
    limit: int
    offset: int
    items: list[AssetCalendarRow]
