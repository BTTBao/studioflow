from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger("studioflow.http")

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,64}$")
_SENSITIVE_KEY_PARTS = (
    "authorization",
    "cookie",
    "token",
    "password",
    "secret",
    "signature",
    "credential",
    "grant",
    "presigned",
    "x-amz-",
)


def sanitize_request_id(raw: str | None) -> str:
    if raw and _SAFE_ID_RE.match(raw.strip()):
        return raw.strip()
    return str(uuid4())


def redact_sensitive_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys so tokens, cookies, and signed URLs are never logged."""
    redacted: dict[str, Any] = {}
    for key, value in data.items():
        lower_k = key.lower()
        if any(part in lower_k for part in _SENSITIVE_KEY_PARTS):
            redacted[key] = "[REDACTED]"
        elif isinstance(value, dict):
            redacted[key] = redact_sensitive_dict(value)
        else:
            redacted[key] = value
    return redacted


class StudioFlowMetricsRegistry:
    """Thread-safe, low-cardinality operational metrics registry (Prometheus text format).

    NEVER uses high-cardinality labels (customer IDs, access tokens, or object keys).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], int] = defaultdict(int)
        self._latency_count: dict[tuple[str, str], int] = defaultdict(int)
        self._latency_sum_ms: dict[tuple[str, str], float] = defaultdict(float)
        self._latency_max_ms: dict[tuple[str, str], float] = defaultdict(float)

    def inc(self, name: str, labels: dict[str, str] | None = None, amount: int = 1) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        with self._lock:
            self._counters[key] += amount

    def observe_storage_latency_ms(
        self,
        *,
        backend: str,
        operation: str,
        duration_ms: float,
    ) -> None:
        safe_backend = backend if backend in ("local", "s3") else "other"
        allowed_ops = ("put", "get", "delete", "presign", "health")
        safe_op = operation if operation in allowed_ops else "other"
        key = (safe_backend, safe_op)
        with self._lock:
            self._latency_count[key] += 1
            self._latency_sum_ms[key] += max(0.0, duration_ms)
            if duration_ms > self._latency_max_ms[key]:
                self._latency_max_ms[key] = duration_ms

    def snapshot_counters(self) -> dict[str, int]:
        with self._lock:
            result: dict[str, int] = {}
            for (name, labels), value in self._counters.items():
                if labels:
                    lbl = ",".join(f'{k}="{v}"' for k, v in labels)
                    result[f"{name}{{{lbl}}}"] = value
                else:
                    result[name] = value
            return result

    def render_prometheus(
        self,
        *,
        postgres_up: bool,
        migrations_up_to_date: bool,
        storage_backend: str,
        storage_up: bool,
        redis_enabled: bool = False,
        redis_up: bool = False,
        zip_lease_active: int = 0,
    ) -> str:
        lines: list[str] = [
            "# HELP studioflow_postgres_up PostgreSQL database reachability (1=up, 0=down)",
            "# TYPE studioflow_postgres_up gauge",
            f"studioflow_postgres_up {1 if postgres_up else 0}",
            "# HELP studioflow_migrations_up_to_date Alembic head matches expected revision",
            "# TYPE studioflow_migrations_up_to_date gauge",
            f"studioflow_migrations_up_to_date {1 if migrations_up_to_date else 0}",
            "# HELP studioflow_photo_storage_up Configured photo storage reachability",
            "# TYPE studioflow_photo_storage_up gauge",
            f'studioflow_photo_storage_up{{backend="{storage_backend}"}} {1 if storage_up else 0}',
            "# HELP studioflow_redis_enabled Distributed Redis coordination enabled (1=yes, 0=no)",
            "# TYPE studioflow_redis_enabled gauge",
            f"studioflow_redis_enabled {1 if redis_enabled else 0}",
            "# HELP studioflow_redis_up Redis coordination backend reachability (1=up, 0=down)",
            "# TYPE studioflow_redis_up gauge",
            f"studioflow_redis_up {1 if redis_up else 0}",
            "# HELP studioflow_zip_lease_active Currently active ZIP export leases",
            "# TYPE studioflow_zip_lease_active gauge",
            f"studioflow_zip_lease_active {zip_lease_active}",
        ]
        with self._lock:
            for (name, labels), value in sorted(self._counters.items()):
                if labels:
                    lbl = ",".join(f'{k}="{v}"' for k, v in labels)
                    lines.append(f"studioflow_{name}{{{lbl}}} {value}")
                else:
                    lines.append(f"studioflow_{name} {value}")
            for (backend, op), count in sorted(self._latency_count.items()):
                total_ms = self._latency_sum_ms[(backend, op)]
                max_ms = self._latency_max_ms[(backend, op)]
                lines.append(
                    f'studioflow_storage_operation_count{{backend="{backend}",operation="{op}"}} '
                    f"{count}"
                )
                lines.append(
                    f'studioflow_storage_operation_latency_ms_sum{{backend="{backend}",'
                    f'operation="{op}"}} {total_ms:.2f}'
                )
                lines.append(
                    f'studioflow_storage_operation_latency_ms_max{{backend="{backend}",'
                    f'operation="{op}"}} {max_ms:.2f}'
                )
        return "\n".join(lines) + "\n"


def build_http_log_record(
    *,
    request_id: str,
    correlation_id: str,
    method: str,
    path: str,
    status_code: int,
    latency_ms: float,
    tenant_id: str | None = None,
    error_code: str | None = None,
) -> dict[str, Any]:
    if status_code >= 500:
        severity = "ERROR"
        outcome = "server_error"
    elif status_code >= 400:
        severity = "WARNING"
        outcome = "client_error"
    else:
        severity = "INFO"
        outcome = "success"

    # Never include query strings, cookies, authorization headers, or grant tokens
    clean_path = path.split("?", 1)[0].split("#", 1)[0]
    record: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "severity": severity,
        "request_id": request_id,
        "correlation_id": correlation_id,
        "method": method,
        "path": clean_path,
        "status_code": status_code,
        "latency_ms": round(latency_ms, 2),
        "outcome": outcome,
    }
    if tenant_id:
        record["tenant_id"] = tenant_id
    if error_code:
        record["error_code"] = error_code
    return record


class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    """Emit structured JSON request logs with request/correlation IDs and zero secret leakage."""

    def __init__(self, app: Any) -> None:
        super().__init__(app)
        # Ensure Uvicorn's logging dictConfig does not disable structured HTTP logging.
        logger.disabled = False
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = sanitize_request_id(request.headers.get("x-request-id"))
        correlation_id = sanitize_request_id(
            request.headers.get("x-correlation-id") or request_id
        )
        request.state.request_id = request_id
        request.state.correlation_id = correlation_id
        request.state.error_code = None

        started = time.monotonic()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            latency_ms = (time.monotonic() - started) * 1000.0
            tenant_id = getattr(request.state, "tenant_id", None)
            error_code = getattr(request.state, "error_code", None)
            record = build_http_log_record(
                request_id=request_id,
                correlation_id=correlation_id,
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                latency_ms=latency_ms,
                tenant_id=str(tenant_id) if tenant_id else None,
                error_code=str(error_code) if error_code else None,
            )
            log_line = json.dumps(record, separators=(",", ":"))
            if status_code >= 500:
                logger.error(log_line)
            elif status_code >= 400:
                logger.warning(log_line)
            else:
                logger.info(log_line)

        response.headers["X-Request-Id"] = request_id
        response.headers["X-Correlation-Id"] = correlation_id
        return response
