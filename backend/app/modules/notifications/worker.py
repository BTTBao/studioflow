from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.modules.notifications.adapters import (
    NotificationAdapterRegistry,
    NotificationDispatchPayload,
    PermanentDeliveryError,
    TransientDeliveryError,
)
from app.modules.notifications.models import (
    DeliveryStatus,
    NotificationChannel,
    NotificationDelivery,
    NotificationOutboxEvent,
    OutboxEventStatus,
    TenantNotificationPreference,
)
from app.modules.notifications.schemas import ProcessOutboxResponse
from app.modules.notifications.service import (
    resolve_rendered_message,
    sanitize_error_message,
)


def _enabled_channels_for_event(
    db: Session,
    *,
    tenant_id: UUID,
    event_type: str,
) -> list[NotificationChannel]:
    pref = db.scalar(
        select(TenantNotificationPreference).where(
            TenantNotificationPreference.tenant_id == tenant_id,
            TenantNotificationPreference.event_type == event_type,
        )
    )
    in_app_on = pref.in_app_enabled if pref is not None else True
    email_on = pref.email_enabled if pref is not None else False

    channels: list[NotificationChannel] = []
    if in_app_on:
        channels.append(NotificationChannel.IN_APP)
    if email_on:
        channels.append(NotificationChannel.MOCK_EMAIL)
    return channels


def _backoff_seconds(attempt_count: int) -> int:
    # Exponential backoff: 15s, 30s, 60s, 120s, capped at 3600s
    return min(3600, 15 * (2 ** max(0, attempt_count - 1)))


def process_outbox_batch(
    db: Session,
    *,
    adapters: NotificationAdapterRegistry,
    worker_id: str = "studioflow-worker-1",
    batch_size: int = 20,
    lease_seconds: int = 30,
    tenant_id_filter: UUID | None = None,
    now_override: datetime | None = None,
) -> ProcessOutboxResponse:
    """Claim and process due or lease-expired outbox events with crash-safe recovery.

    Delivery semantics: at-least-once with provider-level idempotency keys where supported.
    Already-sent per-channel deliveries are never re-dispatched during partial retries.
    """
    now = now_override or datetime.now(UTC)
    lease_until = now + timedelta(seconds=max(5, lease_seconds))

    eligibility = or_(
        and_(
            NotificationOutboxEvent.status.in_(
                [OutboxEventStatus.PENDING.value, OutboxEventStatus.FAILED_RETRYABLE.value]
            ),
            NotificationOutboxEvent.next_attempt_at <= now,
        ),
        and_(
            NotificationOutboxEvent.status == OutboxEventStatus.PROCESSING.value,
            NotificationOutboxEvent.lease_expires_at.is_not(None),
            NotificationOutboxEvent.lease_expires_at <= now,
        ),
    )

    stmt = select(NotificationOutboxEvent).where(eligibility)
    if tenant_id_filter is not None:
        stmt = stmt.where(NotificationOutboxEvent.tenant_id == tenant_id_filter)

    claimed_rows = list(
        db.scalars(
            stmt.order_by(NotificationOutboxEvent.next_attempt_at.asc())
            .limit(max(1, min(100, batch_size)))
            .with_for_update(skip_locked=True)
        ).all()
    )

    for ev in claimed_rows:
        ev.status = OutboxEventStatus.PROCESSING.value
        ev.lease_owner = worker_id
        ev.lease_expires_at = lease_until
        ev.attempt_count += 1
        ev.updated_at = now
    db.commit()

    processed = 0
    retried = 0
    dead_lettered = 0

    for ev in claimed_rows:
        channels = _enabled_channels_for_event(
            db, tenant_id=ev.tenant_id, event_type=ev.event_type
        )
        all_ok = True
        permanent_failure = False
        last_err: str | None = None

        for channel in channels:
            idem_key = f"{ev.id}:{channel.value}"
            existing = db.scalar(
                select(NotificationDelivery).where(
                    NotificationDelivery.tenant_id == ev.tenant_id,
                    NotificationDelivery.idempotency_key == idem_key,
                )
            )
            if existing is not None and existing.status == DeliveryStatus.SENT.value:
                continue

            subject, body = resolve_rendered_message(
                db,
                tenant_id=ev.tenant_id,
                event_type=ev.event_type,
                channel=channel,
                payload=ev.payload_json,
            )
            adapter = adapters.get(channel)
            dispatch_payload = NotificationDispatchPayload(
                tenant_id=ev.tenant_id,
                outbox_event_id=ev.id,
                event_type=ev.event_type,
                channel=channel,
                idempotency_key=idem_key,
                recipient_label=ev.recipient_label or "Studio Team",
                subject=subject,
                body=body,
            )
            try:
                res = adapter.send(dispatch_payload)
                if existing is None:
                    db.add(
                        NotificationDelivery(
                            tenant_id=ev.tenant_id,
                            outbox_event_id=ev.id,
                            channel=channel.value,
                            recipient_user_id=ev.recipient_user_id,
                            subject=subject,
                            body=body,
                            status=DeliveryStatus.SENT.value,
                            provider_name=res.provider_name,
                            provider_message_id=res.provider_message_id,
                            idempotency_key=idem_key,
                            attempt_number=ev.attempt_count,
                            is_read=False,
                            delivered_at=now,
                        )
                    )
                else:
                    existing.status = DeliveryStatus.SENT.value
                    existing.provider_name = res.provider_name
                    existing.provider_message_id = res.provider_message_id
                    existing.attempt_number = ev.attempt_count
                    existing.sanitized_error = None
                    existing.delivered_at = now
            except PermanentDeliveryError as exc:
                all_ok = False
                permanent_failure = True
                last_err = sanitize_error_message(str(exc))
                if existing is None:
                    db.add(
                        NotificationDelivery(
                            tenant_id=ev.tenant_id,
                            outbox_event_id=ev.id,
                            channel=channel.value,
                            recipient_user_id=ev.recipient_user_id,
                            subject=subject,
                            body=body,
                            status=DeliveryStatus.DEAD_LETTER.value,
                            provider_name=adapter.provider_name,
                            idempotency_key=idem_key,
                            attempt_number=ev.attempt_count,
                            sanitized_error=last_err,
                        )
                    )
                else:
                    existing.status = DeliveryStatus.DEAD_LETTER.value
                    existing.attempt_number = ev.attempt_count
                    existing.sanitized_error = last_err
            except (TransientDeliveryError, RuntimeError) as exc:
                all_ok = False
                last_err = sanitize_error_message(str(exc))
                if existing is None:
                    db.add(
                        NotificationDelivery(
                            tenant_id=ev.tenant_id,
                            outbox_event_id=ev.id,
                            channel=channel.value,
                            recipient_user_id=ev.recipient_user_id,
                            subject=subject,
                            body=body,
                            status=DeliveryStatus.FAILED.value,
                            provider_name=adapter.provider_name,
                            idempotency_key=idem_key,
                            attempt_number=ev.attempt_count,
                            sanitized_error=last_err,
                        )
                    )
                else:
                    existing.status = DeliveryStatus.FAILED.value
                    existing.attempt_number = ev.attempt_count
                    existing.sanitized_error = last_err

        ev.lease_owner = None
        ev.lease_expires_at = None
        ev.updated_at = now
        if all_ok:
            ev.status = OutboxEventStatus.PROCESSED.value
            ev.processed_at = now
            ev.last_error = None
            processed += 1
        elif permanent_failure or ev.attempt_count >= ev.max_attempts:
            ev.status = OutboxEventStatus.DEAD_LETTER.value
            ev.last_error = last_err
            dead_lettered += 1
        else:
            ev.status = OutboxEventStatus.FAILED_RETRYABLE.value
            ev.last_error = last_err
            ev.next_attempt_at = now + timedelta(seconds=_backoff_seconds(ev.attempt_count))
            retried += 1
        db.commit()

    return ProcessOutboxResponse(
        claimed=len(claimed_rows),
        processed=processed,
        retried=retried,
        dead_lettered=dead_lettered,
    )
