"""Standalone StudioFlow Notification Outbox & Operational Reminder Worker Daemon.

Run with:
    python -m app.worker

Design & Reliability Guarantees:
- Reuses `process_outbox_batch` (`SELECT ... FOR UPDATE SKIP LOCKED` + lease expiration recovery).
- Multiple concurrent worker instances cannot process the same outbox event simultaneously.
- Preserves documented at-least-once delivery semantics (no real external SMTP/SMS/Zalo sending).
- Periodically invokes `scan_all_tenants_operational_reminders` (expiring album links & overdue
  rental returns) using idempotent deduplication keys.
- Handles SIGTERM / SIGINT gracefully so in-flight DB transactions finish before exit.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import threading
import time
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.coordination import build_coordination_components
from app.db.session import create_db_engine, create_session_factory
from app.modules.notifications.adapters import NotificationAdapterRegistry
from app.modules.notifications.worker import process_outbox_batch
from app.modules.studio_services.production_service import (
    scan_all_tenants_operational_reminders,
)

logger = logging.getLogger("studioflow.worker")


def _log_json(level: int, event: str, **fields: object) -> None:
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "event": event,
        **fields,
    }
    logger.log(level, json.dumps(record, default=str))


class NotificationWorkerRunner:
    """Reusable, testable worker loop for notification outbox & operational reminders."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        adapters: NotificationAdapterRegistry | None = None,
        worker_id: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._adapters = adapters or NotificationAdapterRegistry()
        self.worker_id = worker_id or f"sf-worker-{socket.gethostname()}-{os.getpid()}"
        self._stop_event = threading.Event()
        self._last_reminder_scan_monotonic: float = 0.0

    def request_stop(self) -> None:
        self._stop_event.set()

    def run_once(self, *, force_reminder_scan: bool = False) -> dict[str, int]:
        """Execute one bounded cycle: optional periodic reminder scan + outbox batch drain."""
        now_mono = time.monotonic()
        scan_due = force_reminder_scan or (
            self._last_reminder_scan_monotonic == 0.0
            or (now_mono - self._last_reminder_scan_monotonic)
            >= self._settings.notification_reminder_scan_interval_seconds
        )

        enqueued_expiring = 0
        enqueued_overdue = 0
        if scan_due:
            with self._session_factory() as db:
                scan_res = scan_all_tenants_operational_reminders(
                    db,
                    expiring_within_hours=self._settings.notification_expiring_link_horizon_hours,
                )
            self._last_reminder_scan_monotonic = now_mono
            enqueued_expiring = scan_res["enqueuedExpiringAlbumLinks"]
            enqueued_overdue = scan_res["enqueuedOverdueRentals"]
            if enqueued_expiring > 0 or enqueued_overdue > 0:
                _log_json(
                    logging.INFO,
                    "reminder_scan_completed",
                    worker_id=self.worker_id,
                    tenants_scanned=scan_res["tenantsScanned"],
                    enqueued_expiring_links=enqueued_expiring,
                    enqueued_overdue_rentals=enqueued_overdue,
                )

        with self._session_factory() as db:
            batch = process_outbox_batch(
                db,
                adapters=self._adapters,
                worker_id=self.worker_id,
                batch_size=self._settings.notification_worker_batch_size,
                lease_seconds=self._settings.notification_worker_lease_seconds,
            )

        if batch.claimed > 0:
            _log_json(
                logging.INFO,
                "outbox_batch_processed",
                worker_id=self.worker_id,
                claimed=batch.claimed,
                processed=batch.processed,
                retried=batch.retried,
                dead_lettered=batch.dead_lettered,
            )

        return {
            "claimed": batch.claimed,
            "processed": batch.processed,
            "retried": batch.retried,
            "deadLettered": batch.dead_lettered,
            "enqueuedExpiringAlbumLinks": enqueued_expiring,
            "enqueuedOverdueRentals": enqueued_overdue,
        }

    def run_forever(self) -> None:
        _log_json(
            logging.INFO,
            "worker_started",
            worker_id=self.worker_id,
            app_env=self._settings.app_env,
            poll_interval_s=self._settings.notification_worker_poll_interval_seconds,
            reminder_interval_s=self._settings.notification_reminder_scan_interval_seconds,
            batch_size=self._settings.notification_worker_batch_size,
            lease_seconds=self._settings.notification_worker_lease_seconds,
        )
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:
                _log_json(
                    logging.ERROR,
                    "worker_cycle_error",
                    worker_id=self.worker_id,
                    error_type=type(exc).__name__,
                )
            self._stop_event.wait(self._settings.notification_worker_poll_interval_seconds)

        _log_json(logging.INFO, "worker_stopped", worker_id=self.worker_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    redis_coord, _, _ = build_coordination_components(settings)

    # Verify PostgreSQL connectivity & log Redis readiness (never leaks credentials)
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    if redis_coord is not None:
        redis_ok, redis_detail = redis_coord.health_check()
        _log_json(
            logging.INFO,
            "worker_redis_check",
            redis_enabled=settings.redis_enabled,
            ok=redis_ok,
            detail=redis_detail,
        )

    runner = NotificationWorkerRunner(session_factory=session_factory, settings=settings)

    def _handle_signal(signum: int, _frame: object) -> None:
        _log_json(logging.INFO, "worker_signal_received", signal=signum, worker_id=runner.worker_id)
        runner.request_stop()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    try:
        runner.run_forever()
    finally:
        if redis_coord is not None:
            redis_coord.close()
        engine.dispose()


if __name__ == "__main__":
    main()
