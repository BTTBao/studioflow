# ADR-012: Shared Redis Coordination & Failure Modes

**Status:** Accepted  
**Date:** 2026-12-27  
**Batch:** P9-B (`feature/p9-distributed-coordination`)

## Context

In Batch P7/P8, photo portal rate limiting (`SlidingWindowRateLimiter`) and bounded ZIP export concurrency (`ZipExportLimiter`) used in-memory per-process Python locks. Under multi-worker Uvicorn or multi-replica deployments, per-process state allows clients to multiply effective rate limits and ZIP concurrency across workers, and crashed workers must never leak concurrency permits permanently.

## Decision

1. **Shared Redis Coordination Layer (`app/core/coordination.py`)**
   - Controlled by `REDIS_ENABLED` (default `false` for single-worker local dev/test; `true` for multi-worker staging/production).
   - Supports `redis://` and `rediss://` (TLS via `REDIS_TLS_ENABLED=true`) with bounded `REDIS_CONNECT_TIMEOUT_SECONDS` and `REDIS_OPERATION_TIMEOUT_SECONDS`.
   - Remains inside `app.core` with zero `app.db` or `app.modules` imports (preserving all 9 `import-linter` contracts).

2. **Atomic Lua Sliding-Window Rate Limiting**
   - Executes `ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`, and `PEXPIRE` atomically inside a single Redis Lua script per check.
   - Keys use `{REDIS_KEY_PREFIX}:rl:{bucket}:{ip_hash}` — raw portal access tokens, cookies, and client IPs are NEVER stored in Redis keys or values.

3. **Explicit Failure Semantics**
   - **Sensitive buckets (`portal_exchange`, `portal_zip`)**: **Fail-closed** — Redis outage raises `HTTP 503 COORDINATION_UNAVAILABLE` and increments `coordination_redis_error_total`.
   - **Non-sensitive authenticated read buckets (`portal_view`, `portal_asset`, `portal_download`)**: Degrade gracefully to local bounded sliding-window fallback while logging a warning and incrementing `coordination_redis_error_total`.
   - **`/readyz`**: Reports Redis as a required dependency (`503`) whenever `REDIS_ENABLED=true` and Redis is unreachable.

4. **Crash-Safe Distributed ZIP Export Leases**
   - Active ZIP export permits are stored in a Redis sorted set `{REDIS_KEY_PREFIX}:zip:leases` scored by `expires_at_ms` (`PHOTO_ZIP_LEASE_TTL_SECONDS`, default `60s`).
   - Every acquire atomically prunes expired scores (`ZREMRANGEBYSCORE ... -inf now_ms`) before enforcing `ZCARD < PHOTO_ZIP_MAX_CONCURRENT_JOBS`.
   - Normal completion calls `ZREM`; if a worker crashes (SIGKILL/OOM), the lease automatically expires and is reclaimed without manual intervention.
   - Redis outage fails closed (`503`) rather than allowing unbounded ZIP generation.

## Consequences

- Rate limits and ZIP concurrency limits hold globally across arbitrary API workers.
- Zero permanent permit leaks on worker crashes (verified with real `redis:7-alpine` TTL expiry tests).
- Local development and unit tests continue running smoothly without Redis when `REDIS_ENABLED=false`.
