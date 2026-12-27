from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.notifications.models import (
    DeliveryStatus,
    NotificationChannel,
    NotificationEventType,
    OutboxEventStatus,
)


class NotificationPreferenceItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    event_type: NotificationEventType = Field(alias="eventType")
    in_app_enabled: bool = Field(alias="inAppEnabled")
    email_enabled: bool = Field(alias="emailEnabled")


class UpdateNotificationPreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    preferences: list[NotificationPreferenceItemInput] = Field(min_length=1, max_length=20)


class NotificationPreferenceResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    event_type: NotificationEventType = Field(serialization_alias="eventType")
    in_app_enabled: bool = Field(serialization_alias="inAppEnabled")
    email_enabled: bool = Field(serialization_alias="emailEnabled")
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")


class NotificationDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    outbox_event_id: UUID = Field(serialization_alias="outboxEventId")
    event_type: str = Field(default="", serialization_alias="eventType")
    channel: NotificationChannel
    recipient_user_id: UUID | None = Field(default=None, serialization_alias="recipientUserId")
    subject: str
    body: str
    status: DeliveryStatus
    provider_name: str = Field(serialization_alias="providerName")
    provider_message_id: str | None = Field(default=None, serialization_alias="providerMessageId")
    attempt_number: int = Field(serialization_alias="attemptNumber")
    sanitized_error: str | None = Field(default=None, serialization_alias="sanitizedError")
    is_read: bool = Field(serialization_alias="isRead")
    read_at: datetime | None = Field(default=None, serialization_alias="readAt")
    delivered_at: datetime | None = Field(default=None, serialization_alias="deliveredAt")
    created_at: datetime = Field(serialization_alias="createdAt")


class InAppNotificationFeedResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[NotificationDeliveryResponse] = Field(default_factory=list)
    total: int
    unread_count: int = Field(serialization_alias="unreadCount")
    limit: int
    offset: int


class NotificationOutboxEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    event_type: NotificationEventType = Field(serialization_alias="eventType")
    dedupe_key: str = Field(serialization_alias="dedupeKey")
    source_entity_type: str = Field(serialization_alias="sourceEntityType")
    source_entity_id: UUID = Field(serialization_alias="sourceEntityId")
    recipient_label: str | None = Field(default=None, serialization_alias="recipientLabel")
    payload_json: dict[str, Any] = Field(serialization_alias="payload")
    status: OutboxEventStatus
    attempt_count: int = Field(serialization_alias="attemptCount")
    max_attempts: int = Field(serialization_alias="maxAttempts")
    next_attempt_at: datetime = Field(serialization_alias="nextAttemptAt")
    last_error: str | None = Field(default=None, serialization_alias="lastError")
    processed_at: datetime | None = Field(default=None, serialization_alias="processedAt")
    created_at: datetime = Field(serialization_alias="createdAt")


class ProcessOutboxResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    claimed: int
    processed: int
    retried: int
    dead_lettered: int = Field(serialization_alias="deadLettered")
