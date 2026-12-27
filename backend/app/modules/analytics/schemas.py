from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class AnalyticsBaseSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)


class AnalyticsWindowMeta(AnalyticsBaseSchema):
    start_date: date
    end_date: date
    timezone: str
    window_start_utc: datetime
    window_end_utc: datetime
    working_hours_per_day: int
    utilization_formula: str
    financial_disclaimer: str


class ResourceUtilizationRow(AnalyticsBaseSchema):
    resource_id: UUID
    resource_code: str
    resource_name: str
    resource_type: str
    is_active: bool
    confirmed_session_count: int
    booked_minutes: int
    available_denominator_minutes: int
    utilization_rate: float
    active_unavailability_count: int
    affected_booking_conflict_count: int


class SchedulingAnalyticsResponse(AnalyticsBaseSchema):
    meta: AnalyticsWindowMeta
    studio_sessions_by_status: dict[str, int]
    distinct_service_bookings_count: int
    distinct_service_bookings_by_status: dict[str, int]
    upcoming_confirmed_next_7d: int = Field(serialization_alias="upcomingConfirmedNext7d")
    unavailability_conflict_count: int
    resources: list[ResourceUtilizationRow]


class StaffWorkloadRow(AnalyticsBaseSchema):
    staff_user_id: UUID | None
    staff_name: str
    active_jobs_count: int
    delivered_jobs_count: int


class ProductionAnalyticsResponse(AnalyticsBaseSchema):
    meta: AnalyticsWindowMeta
    jobs_by_status: dict[str, int]
    active_jobs_count: int
    waiting_for_delivery_count: int
    delivered_in_window_count: int
    average_turnaround_hours: float | None
    turnaround_sample_size: int
    albums_by_status: dict[str, int]
    active_access_grants_count: int
    portal_downloads_in_window: int
    customer_favorites_total: int
    staff_workload: list[StaffWorkloadRow]


class RentalHealthAnalyticsResponse(AnalyticsBaseSchema):
    meta: AnalyticsWindowMeta
    assets_by_custody_status: dict[str, int]
    assets_by_lifecycle_status: dict[str, int]
    orders_by_status: dict[str, int]
    overdue_returns_count: int
    open_blocking_incidents_count: int
    affected_future_reservations_count: int
    active_cleaning_blocks_count: int
    active_maintenance_blocks_count: int


class NotificationHealthAnalyticsResponse(AnalyticsBaseSchema):
    meta: AnalyticsWindowMeta
    outbox_by_status: dict[str, int]
    deliveries_by_status: dict[str, int]
    deliveries_by_channel: dict[str, int]
    unread_in_app_count: int
    dead_letter_count: int


class AttentionItemDTO(AnalyticsBaseSchema):
    category: str
    severity: str
    title: str
    detail: str
    target_tab: str
    entity_id: UUID


class PaginatedAttentionItemsResponse(AnalyticsBaseSchema):
    items: list[AttentionItemDTO]
    total: int
    limit: int
    offset: int


class OperationsOverviewResponse(AnalyticsBaseSchema):
    meta: AnalyticsWindowMeta
    scheduling: SchedulingAnalyticsResponse
    production: ProductionAnalyticsResponse
    rental_health: RentalHealthAnalyticsResponse
    notification_health: NotificationHealthAnalyticsResponse
    attention_items_preview: list[AttentionItemDTO]
