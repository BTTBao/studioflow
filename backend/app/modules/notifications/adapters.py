from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from app.modules.notifications.models import NotificationChannel


@dataclass(frozen=True, slots=True)
class NotificationDispatchPayload:
    tenant_id: UUID
    outbox_event_id: UUID
    event_type: str
    channel: NotificationChannel
    idempotency_key: str
    recipient_label: str
    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class AdapterSendResult:
    provider_name: str
    provider_message_id: str


class TransientDeliveryError(RuntimeError):
    """Retryable transport/provider error (triggers exponential backoff)."""


class PermanentDeliveryError(RuntimeError):
    """Non-retryable delivery error (moves straight to dead-letter)."""


class NotificationChannelAdapter(Protocol):
    @property
    def channel(self) -> NotificationChannel: ...

    @property
    def provider_name(self) -> str: ...

    @property
    def supports_idempotency(self) -> bool: ...

    def send(self, payload: NotificationDispatchPayload) -> AdapterSendResult: ...


class InAppNotificationAdapter:
    """In-app notification center adapter (persisted inside PostgreSQL notification_deliveries)."""

    @property
    def channel(self) -> NotificationChannel:
        return NotificationChannel.IN_APP

    @property
    def provider_name(self) -> str:
        return "studioflow_in_app"

    @property
    def supports_idempotency(self) -> bool:
        return True

    def send(self, payload: NotificationDispatchPayload) -> AdapterSendResult:
        return AdapterSendResult(
            provider_name=self.provider_name,
            provider_message_id=f"inapp-{payload.idempotency_key[:32]}",
        )


class MockEmailNotificationAdapter:
    """Non-sending test/staging email adapter with deterministic capture and failure injection.

    NEVER transmits real emails or contacts external providers.
    Supports provider-level idempotency by tracking sent idempotency keys in memory.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sent_messages: list[NotificationDispatchPayload] = []
        self._sent_by_key: dict[str, str] = {}
        self.fail_next_transient_count: int = 0
        self.fail_permanent: bool = False

    @property
    def channel(self) -> NotificationChannel:
        return NotificationChannel.MOCK_EMAIL

    @property
    def provider_name(self) -> str:
        return "studioflow_mock_email"

    @property
    def supports_idempotency(self) -> bool:
        return True

    def reset(self) -> None:
        with self._lock:
            self.sent_messages.clear()
            self._sent_by_key.clear()
            self.fail_next_transient_count = 0
            self.fail_permanent = False

    def send(self, payload: NotificationDispatchPayload) -> AdapterSendResult:
        with self._lock:
            if self.fail_permanent:
                raise PermanentDeliveryError("Mock email provider permanent rejection.")
            if self.fail_next_transient_count > 0:
                self.fail_next_transient_count -= 1
                raise TransientDeliveryError("Mock email provider simulated transient timeout.")
            if payload.idempotency_key in self._sent_by_key:
                return AdapterSendResult(
                    provider_name=self.provider_name,
                    provider_message_id=self._sent_by_key[payload.idempotency_key],
                )
            msg_id = f"mock-email-{uuid4().hex[:16]}"
            self._sent_by_key[payload.idempotency_key] = msg_id
            self.sent_messages.append(payload)
            return AdapterSendResult(
                provider_name=self.provider_name,
                provider_message_id=msg_id,
            )


class SmtpEmailAdapterContract:
    """Future transactional SMTP/API email adapter contract (disabled until approved).

    At-least-once delivery note: standard SMTP servers lack provider-level idempotency keys,
    so retries after ambiguous network timeouts can result in duplicate emails. Future
    transactional APIs (e.g., Postmark/SES/Resend) should pass `payload.idempotency_key`.
    """

    @property
    def channel(self) -> NotificationChannel:
        return NotificationChannel.SMTP_EMAIL

    @property
    def provider_name(self) -> str:
        return "smtp_disabled_stub"

    @property
    def supports_idempotency(self) -> bool:
        return False

    def send(self, payload: NotificationDispatchPayload) -> AdapterSendResult:
        _ = payload
        raise PermanentDeliveryError(
            "External SMTP email delivery is disabled in Batch P11 until authorized."
        )


class NotificationAdapterRegistry:
    def __init__(self) -> None:
        self.in_app = InAppNotificationAdapter()
        self.mock_email = MockEmailNotificationAdapter()
        self.smtp_email = SmtpEmailAdapterContract()

    def get(self, channel: NotificationChannel) -> NotificationChannelAdapter:
        if channel == NotificationChannel.IN_APP:
            return self.in_app
        if channel == NotificationChannel.MOCK_EMAIL:
            return self.mock_email
        return self.smtp_email
