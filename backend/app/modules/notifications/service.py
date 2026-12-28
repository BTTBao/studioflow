from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from string import Formatter
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import InvalidStateTransitionError, ResourceNotFoundError
from app.modules.notifications.models import (
    NotificationChannel,
    NotificationDelivery,
    NotificationEventType,
    NotificationOutboxEvent,
    NotificationTemplate,
    OutboxEventStatus,
    TenantNotificationPreference,
)
from app.modules.notifications.schemas import (
    InAppNotificationFeedResponse,
    NotificationDeliveryResponse,
    NotificationOutboxEventResponse,
    NotificationPreferenceResponse,
    UpdateNotificationPreferencesRequest,
)
from app.modules.tenancy.context import TenantContext

_FORBIDDEN_KEY_FRAGMENTS = (
    "token",
    "grant",
    "secret",
    "password",
    "cookie",
    "jwt",
    "authorization",
    "signature",
    "presigned",
    "email",
    "phone",
    "x-amz-",
)
_SAFE_FORMATTER = Formatter()
_RAW_TOKEN_URL_RE = re.compile(r"(#grant=|Bearer\s+[A-Za-z0-9._-]+)", re.IGNORECASE)

DEFAULT_TEMPLATES: dict[str, tuple[str, str]] = {
    NotificationEventType.STUDIO_BOOKING_CONFIRMED.value: (
        "Studio Booking Confirmed: {bookingCode}",
        "Booking {bookingCode} ({sessionType}) is confirmed for {customerName}. "
        "Note: confirmation records scheduling only and does not verify payment.",
    ),
    NotificationEventType.STUDIO_BOOKING_RESCHEDULED.value: (
        "Studio Booking Rescheduled: {bookingCode}",
        "Booking {bookingCode} for {customerName} was rescheduled. Reason: {reason}.",
    ),
    NotificationEventType.STUDIO_BOOKING_CANCELLED.value: (
        "Studio Booking Cancelled: {bookingCode}",
        "Booking {bookingCode} for {customerName} was cancelled. Reason: {reason}.",
    ),
    NotificationEventType.PHOTO_PRODUCTION_READY_FOR_DELIVERY.value: (
        "Photo Production Ready for Delivery: {bookingCode}",
        "Production job for {bookingCode} ({customerName}) is ready for delivery review.",
    ),
    NotificationEventType.PHOTO_ALBUM_ACCESS_LINK_ISSUED.value: (
        "Customer Album Access Link Issued: {albumTitle}",
        "An authorized customer delivery link was issued for album '{albumTitle}' "
        "(expires {expiresAt}). Link credentials are never stored in notifications.",
    ),
    NotificationEventType.PHOTO_ALBUM_ACCESS_EXPIRING.value: (
        "Photo Album Link Expiring Soon: {albumTitle}",
        "Customer access link for album '{albumTitle}' approaches expiry at {expiresAt}.",
    ),
    NotificationEventType.PHOTO_DELIVERY_COMPLETED.value: (
        "Photo Delivery Completed: {bookingCode}",
        "Permitted photo delivery was finalized for {bookingCode} ({customerName}).",
    ),
    NotificationEventType.RENTAL_RETURN_OVERDUE.value: (
        "Operational Reminder — Overdue Rental Return: {assetCode}",
        "Asset {assetCode} remains in customer custody past scheduled return ({endsAt}). "
        "Operational reminder only; no late fees are automatically assessed.",
    ),
    NotificationEventType.PUBLIC_BOOKING_INQUIRY_RECEIVED.value: (
        "Yêu cầu đặt lịch mới từ Website: {inquiryCode}",
        "Studio vừa nhận yêu cầu đặt lịch {inquiryCode} cho dịch vụ {serviceName} "
        "(ngày dự kiến: {preferredDate}). Mở Hộp thư yêu cầu để tư vấn khách hàng.",
    ),
    NotificationEventType.PUBLIC_RENTAL_INQUIRY_RECEIVED.value: (
        "Yêu cầu thuê trang phục mới: {inquiryCode}",
        "Studio vừa nhận yêu cầu thuê {itemCount} trang phục ({inquiryCode}, "
        "từ {requestedStartDate} đến {requestedEndDate}). "
        "Mở Hộp thư thuê trang phục để kiểm tra tồn kho thực tế.",
    ),
}


def sanitize_notification_payload(raw: dict[str, Any]) -> dict[str, str]:
    """Strip secrets/tokens/PII keys and HTML-escape values so templates cannot execute HTML/JS."""
    safe: dict[str, str] = {}
    for k, v in raw.items():
        lk = str(k).lower()
        if any(frag in lk for frag in _FORBIDDEN_KEY_FRAGMENTS):
            continue
        str_val = "" if v is None else str(v)
        if _RAW_TOKEN_URL_RE.search(str_val):
            str_val = "[REDACTED]"
        safe[str(k)] = html.escape(html.unescape(str_val[:500]), quote=True)
    return safe


def sanitize_error_message(raw_err: str) -> str:
    cleaned = _RAW_TOKEN_URL_RE.sub("[REDACTED]", raw_err)
    return cleaned[:400]


def render_safe_template(template: str, payload: dict[str, Any]) -> str:
    """Safe placeholder interpolation without attribute/index traversal or executable HTML."""
    escaped_payload = sanitize_notification_payload(payload)
    out_parts: list[str] = []
    for literal, field_name, _format_spec, _conv in _SAFE_FORMATTER.parse(template):
        out_parts.append(html.escape(literal, quote=False))
        if field_name is not None:
            key = field_name.strip()
            if "." in key or "[" in key or "]" in key:
                out_parts.append("")
            else:
                out_parts.append(escaped_payload.get(key, ""))
    return "".join(out_parts)


def enqueue_notification_event(
    db: Session,
    *,
    tenant_id: UUID,
    event_type: NotificationEventType,
    dedupe_key: str,
    source_entity_type: str,
    source_entity_id: UUID,
    payload: dict[str, Any],
    recipient_user_id: UUID | None = None,
    recipient_label: str | None = None,
    max_attempts: int = 5,
) -> bool:
    """Insert an idempotent outbox event inside the caller's active PostgreSQL transaction.

    Returns True if inserted, False if deduplicated on `(tenant_id, dedupe_key)`.
    Caller owns transaction commit/rollback so outbox writes are atomic with business state!
    """
    safe_payload = sanitize_notification_payload(payload)
    safe_label = html.escape(recipient_label[:160], quote=True) if recipient_label else None
    now = datetime.now(UTC)

    stmt = (
        pg_insert(NotificationOutboxEvent)
        .values(
            tenant_id=tenant_id,
            event_type=event_type.value,
            dedupe_key=dedupe_key[:160],
            source_entity_type=source_entity_type[:64],
            source_entity_id=source_entity_id,
            recipient_user_id=recipient_user_id,
            recipient_label=safe_label,
            payload_json=safe_payload,
            status=OutboxEventStatus.PENDING.value,
            attempt_count=0,
            max_attempts=max(1, max_attempts),
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_notif_outbox_tenant_dedupe")
        .returning(NotificationOutboxEvent.id)
    )
    inserted_id = db.scalar(stmt)
    return inserted_id is not None


def resolve_rendered_message(
    db: Session,
    *,
    tenant_id: UUID,
    event_type: str,
    channel: NotificationChannel,
    payload: dict[str, Any],
) -> tuple[str, str]:
    custom = db.scalar(
        select(NotificationTemplate).where(
            NotificationTemplate.tenant_id == tenant_id,
            NotificationTemplate.event_type == event_type,
            NotificationTemplate.channel == channel.value,
            NotificationTemplate.is_active.is_(True),
        )
    )
    if custom is not None:
        subj_tpl, body_tpl = custom.subject_template, custom.body_template
    else:
        subj_tpl, body_tpl = DEFAULT_TEMPLATES.get(
            event_type,
            ("StudioFlow Notification", "Operational event recorded."),
        )
    return (
        render_safe_template(subj_tpl, payload)[:240],
        render_safe_template(body_tpl, payload),
    )


def get_tenant_preferences(
    db: Session,
    ctx: TenantContext,
) -> list[NotificationPreferenceResponse]:
    rows = {
        r.event_type: r
        for r in db.scalars(
            select(TenantNotificationPreference).where(
                TenantNotificationPreference.tenant_id == ctx.tenant_id
            )
        ).all()
    }
    results: list[NotificationPreferenceResponse] = []
    for et in NotificationEventType:
        pref = rows.get(et.value)
        results.append(
            NotificationPreferenceResponse(
                event_type=et,
                in_app_enabled=pref.in_app_enabled if pref is not None else True,
                email_enabled=pref.email_enabled if pref is not None else False,
                updated_at=pref.updated_at if pref is not None else None,
            )
        )
    return results


def update_tenant_preferences(
    db: Session,
    ctx: TenantContext,
    *,
    payload: UpdateNotificationPreferencesRequest,
) -> list[NotificationPreferenceResponse]:
    now = datetime.now(UTC)
    for item in payload.preferences:
        existing = db.scalar(
            select(TenantNotificationPreference).where(
                TenantNotificationPreference.tenant_id == ctx.tenant_id,
                TenantNotificationPreference.event_type == item.event_type.value,
            )
        )
        if existing is None:
            db.add(
                TenantNotificationPreference(
                    tenant_id=ctx.tenant_id,
                    event_type=item.event_type.value,
                    in_app_enabled=item.in_app_enabled,
                    email_enabled=item.email_enabled,
                    updated_by_user_id=ctx.user_id,
                    updated_at=now,
                )
            )
        else:
            existing.in_app_enabled = item.in_app_enabled
            existing.email_enabled = item.email_enabled
            existing.updated_by_user_id = ctx.user_id
            existing.updated_at = now
    db.commit()
    return get_tenant_preferences(db, ctx)


def list_in_app_notifications(
    db: Session,
    ctx: TenantContext,
    *,
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> InAppNotificationFeedResponse:
    base_where = [
        NotificationDelivery.tenant_id == ctx.tenant_id,
        NotificationDelivery.channel == NotificationChannel.IN_APP.value,
    ]
    unread_count = int(
        db.scalar(
            select(func.count(NotificationDelivery.id)).where(
                *base_where,
                NotificationDelivery.is_read.is_(False),
            )
        )
        or 0
    )

    stmt = select(NotificationDelivery).where(*base_where)
    count_stmt = select(func.count(NotificationDelivery.id)).where(*base_where)
    if unread_only:
        stmt = stmt.where(NotificationDelivery.is_read.is_(False))
        count_stmt = count_stmt.where(NotificationDelivery.is_read.is_(False))

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(NotificationDelivery.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    event_ids = {r.outbox_event_id for r in rows}
    event_types: dict[UUID, str] = {}
    if event_ids:
        for eid, etype in db.execute(
            select(NotificationOutboxEvent.id, NotificationOutboxEvent.event_type).where(
                NotificationOutboxEvent.tenant_id == ctx.tenant_id,
                NotificationOutboxEvent.id.in_(event_ids),
            )
        ).all():
            event_types[eid] = str(etype)

    items: list[NotificationDeliveryResponse] = []
    for r in rows:
        dto = NotificationDeliveryResponse.model_validate(r)
        dto.event_type = event_types.get(r.outbox_event_id, "")
        items.append(dto)

    return InAppNotificationFeedResponse(
        items=items,
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


def mark_in_app_notification_read(
    db: Session,
    ctx: TenantContext,
    *,
    delivery_id: UUID,
) -> NotificationDeliveryResponse:
    rec = db.scalar(
        select(NotificationDelivery).where(
            NotificationDelivery.tenant_id == ctx.tenant_id,
            NotificationDelivery.id == delivery_id,
            NotificationDelivery.channel == NotificationChannel.IN_APP.value,
        )
    )
    if rec is None:
        raise ResourceNotFoundError("In-app notification not found.")
    if not rec.is_read:
        rec.is_read = True
        rec.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(rec)

    dto = NotificationDeliveryResponse.model_validate(rec)
    ev_type = db.scalar(
        select(NotificationOutboxEvent.event_type).where(
            NotificationOutboxEvent.tenant_id == ctx.tenant_id,
            NotificationOutboxEvent.id == rec.outbox_event_id,
        )
    )
    dto.event_type = str(ev_type or "")
    return dto


def list_outbox_events(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: OutboxEventStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NotificationOutboxEventResponse], int]:
    stmt = select(NotificationOutboxEvent).where(
        NotificationOutboxEvent.tenant_id == ctx.tenant_id
    )
    count_stmt = select(func.count(NotificationOutboxEvent.id)).where(
        NotificationOutboxEvent.tenant_id == ctx.tenant_id
    )
    if status_filter is not None:
        stmt = stmt.where(NotificationOutboxEvent.status == status_filter.value)
        count_stmt = count_stmt.where(NotificationOutboxEvent.status == status_filter.value)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(NotificationOutboxEvent.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [NotificationOutboxEventResponse.model_validate(r) for r in rows], total


def list_delivery_history(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NotificationDeliveryResponse], int]:
    total = int(
        db.scalar(
            select(func.count(NotificationDelivery.id)).where(
                NotificationDelivery.tenant_id == ctx.tenant_id
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(NotificationDelivery)
            .where(NotificationDelivery.tenant_id == ctx.tenant_id)
            .order_by(NotificationDelivery.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    event_ids = {r.outbox_event_id for r in rows}
    ev_map: dict[UUID, str] = {}
    if event_ids:
        for eid, et in db.execute(
            select(NotificationOutboxEvent.id, NotificationOutboxEvent.event_type).where(
                NotificationOutboxEvent.tenant_id == ctx.tenant_id,
                NotificationOutboxEvent.id.in_(event_ids),
            )
        ).all():
            ev_map[eid] = str(et)

    items: list[NotificationDeliveryResponse] = []
    for r in rows:
        dto = NotificationDeliveryResponse.model_validate(r)
        dto.event_type = ev_map.get(r.outbox_event_id, "")
        items.append(dto)
    return items, total


def requeue_outbox_event_for_resend(
    db: Session,
    ctx: TenantContext,
    *,
    event_id: UUID,
) -> NotificationOutboxEventResponse:
    ev = db.scalar(
        select(NotificationOutboxEvent)
        .where(
            NotificationOutboxEvent.tenant_id == ctx.tenant_id,
            NotificationOutboxEvent.id == event_id,
        )
        .with_for_update()
    )
    if ev is None:
        raise ResourceNotFoundError("Notification outbox event not found.")
    if ev.status == OutboxEventStatus.PROCESSING.value:
        raise InvalidStateTransitionError("Outbox event is currently being processed.")

    now = datetime.now(UTC)
    ev.status = OutboxEventStatus.PENDING.value
    ev.attempt_count = 0
    ev.next_attempt_at = now
    ev.lease_owner = None
    ev.lease_expires_at = None
    ev.last_error = None
    ev.updated_at = now
    db.commit()
    db.refresh(ev)
    return NotificationOutboxEventResponse.model_validate(ev)
