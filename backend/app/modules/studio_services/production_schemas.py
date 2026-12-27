from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.studio_services.models import (
    PhotoProductionStatus,
    PhotoProductionTaskStatus,
    PhotoProductionTaskType,
)


class CreateProductionJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    service_booking_id: UUID = Field(alias="serviceBookingId")
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    notes: str | None = Field(default=None, max_length=2000)


class UpdateProductionJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")
    edited_photos_completed_count: int | None = Field(
        default=None, alias="editedPhotosCompletedCount", ge=0, le=5000
    )
    notes: str | None = Field(default=None, max_length=2000)


class LinkProductionAlbumRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    photo_album_id: UUID = Field(alias="photoAlbumId")


class TransitionProductionStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    target_status: PhotoProductionStatus = Field(alias="targetStatus")
    notes: str | None = Field(default=None, max_length=1000)


class ReopenProductionJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean(cls, v: str) -> str:
        c = v.strip()
        if len(c) < 3:
            raise ValueError("Reopen reason must contain at least 3 characters.")
        return c


class RecordProductionDeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int = Field(alias="expectedVersion", ge=1)
    delivery_notes: str | None = Field(default=None, alias="deliveryNotes", max_length=2000)


class CreateProductionTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    title: str = Field(min_length=2, max_length=180)
    task_type: PhotoProductionTaskType = Field(alias="taskType")
    assigned_staff_user_id: UUID | None = Field(default=None, alias="assignedStaffUserId")


class UpdateProductionTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    status: PhotoProductionTaskStatus


class PhotoProductionTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    title: str
    task_type: PhotoProductionTaskType = Field(serialization_alias="taskType")
    status: PhotoProductionTaskStatus
    assigned_staff_user_id: UUID | None = Field(
        default=None, serialization_alias="assignedStaffUserId"
    )
    completed_at: datetime | None = Field(default=None, serialization_alias="completedAt")
    created_at: datetime = Field(serialization_alias="createdAt")


class PhotoProductionEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    event_type: str = Field(serialization_alias="eventType")
    from_status: str | None = Field(default=None, serialization_alias="fromStatus")
    to_status: str | None = Field(default=None, serialization_alias="toStatus")
    actor_user_id: UUID = Field(serialization_alias="actorUserId")
    notes: str | None = None
    occurred_at: datetime = Field(serialization_alias="occurredAt")


class PhotoProductionJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    service_booking_id: UUID = Field(serialization_alias="serviceBookingId")
    service_booking_code: str = Field(default="", serialization_alias="serviceBookingCode")
    service_booking_status: str = Field(default="", serialization_alias="serviceBookingStatus")
    operational_completion_status: str = Field(
        default="pending", serialization_alias="operationalCompletionStatus"
    )
    financial_settlement_status: str = Field(
        default="unbilled_reference_only", serialization_alias="financialSettlementStatus"
    )
    customer_id: UUID = Field(serialization_alias="customerId")
    customer_name: str = Field(default="", serialization_alias="customerName")
    assigned_staff_user_id: UUID | None = Field(
        default=None, serialization_alias="assignedStaffUserId"
    )
    assigned_staff_name: str | None = Field(default=None, serialization_alias="assignedStaffName")
    photo_album_id: UUID | None = Field(default=None, serialization_alias="photoAlbumId")
    album_title: str | None = Field(default=None, serialization_alias="albumTitle")
    album_status: str | None = Field(default=None, serialization_alias="albumStatus")
    visible_album_assets_count: int = Field(
        default=0, serialization_alias="visibleAlbumAssetsCount"
    )
    active_access_grants_count: int = Field(
        default=0, serialization_alias="activeAccessGrantsCount"
    )
    customer_favorites_count: int = Field(default=0, serialization_alias="customerFavoritesCount")
    status: PhotoProductionStatus
    required_edited_photos_count: int = Field(serialization_alias="requiredEditedPhotosCount")
    required_delivered_photos_count: int = Field(
        serialization_alias="requiredDeliveredPhotosCount"
    )
    edited_photos_completed_count: int = Field(serialization_alias="editedPhotosCompletedCount")
    delivery_ready: bool = Field(default=False, serialization_alias="deliveryReady")
    delivery_blockers: list[str] = Field(
        default_factory=list, serialization_alias="deliveryBlockers"
    )
    version: int
    notes: str | None = None
    delivery_notes: str | None = Field(default=None, serialization_alias="deliveryNotes")
    delivered_by_user_id: UUID | None = Field(
        default=None, serialization_alias="deliveredByUserId"
    )
    delivered_at: datetime | None = Field(default=None, serialization_alias="deliveredAt")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    tasks: list[PhotoProductionTaskResponse] = Field(default_factory=list)
    events: list[PhotoProductionEventResponse] = Field(default_factory=list)


class PortalDeliveryStatusResponse(BaseModel):
    """Customer-facing delivery status for a published album (zero staff/internal metadata)."""

    model_config = ConfigDict(populate_by_name=True)

    album_id: UUID = Field(serialization_alias="albumId")
    has_production_job: bool = Field(serialization_alias="hasProductionJob")
    production_status: PhotoProductionStatus | None = Field(
        default=None, serialization_alias="productionStatus"
    )
    edited_photos_target: int = Field(default=0, serialization_alias="editedPhotosTarget")
    delivered_photos_target: int = Field(default=0, serialization_alias="deliveredPhotosTarget")
    visible_photos_count: int = Field(default=0, serialization_alias="visiblePhotosCount")
    is_delivered: bool = Field(default=False, serialization_alias="isDelivered")
    delivered_at: datetime | None = Field(default=None, serialization_alias="deliveredAt")
