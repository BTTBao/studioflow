# StudioFlow — Phase 0 (Repository Bootstrap & Rental Concurrency Technical Spike)

> **Scope Notice:** This repository currently contains **Phase 0 ONLY** — a technical foundation and PostgreSQL concurrency spike for StudioFlow / DressRent.
> It does **not** include production authentication, billing, deposit settlement, photo delivery, mobile apps, or a React UI.

## Stack (Phase 0 Locked Decisions)

- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0 (synchronous), psycopg 3, Alembic
- **Database:** PostgreSQL 16 with `btree_gist` extension and half-open `tstzrange(starts_at, ends_at, '[)')` exclusion constraint
- **Testing:** `pytest`, `httpx`, `testcontainers` (real PostgreSQL container — never SQLite)
- **Tooling:** `uv`, `ruff`, `pyright`, `import-linter`, Docker Compose, GitHub Actions

## Repository Structure

```text
studioflow/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── errors.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   └── session.py
│   │   └── modules/
│   │       └── rental/
│   │           ├── models.py
│   │           ├── schemas.py
│   │           ├── service.py
│   │           └── router.py
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       └── 20261226_0001_phase0_rental_concurrency_spike.py
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── unit/
│   │   └── integration/
│   ├── pyproject.toml
│   └── alembic.ini
├── docs/
│   └── phase-0/
│       └── technical-closure-report.md
├── docker-compose.yml
└── README.md
```

## Quick Start

### 1. Install dependencies

```bash
cd backend
uv sync --python 3.13
```

### 2. Run the full verification suite (Unit + Real PostgreSQL Testcontainers Integration)

Ensure Docker Engine / Docker Desktop is running, then run:

```bash
cd backend
uv run pytest -v
```

Integration tests automatically launch an ephemeral `postgres:16-alpine` container via Testcontainers, run `alembic upgrade head` against the empty database, start a real Uvicorn server, and verify `TEST-01` through `TEST-10` (including 20 concurrent booking requests).

### 3. Run static analysis and architecture checks

```bash
cd backend
uv run ruff check .
uv run pyright
uv run lint-imports
```

### 4. Local PostgreSQL via Docker Compose (Optional manual run)

```bash
docker compose up -d postgres
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

## Spike Endpoint (Internal Verification Only)

- `GET /health` — liveness probe
- `POST /api/v1/spike/reservations` — Phase 0 concurrency spike endpoint (**NOT** a public or production-authenticated API; `tenantId` is passed in the payload solely for Phase 0 spike fixtures)

### Status Code Mapping

| HTTP Status | Meaning |
| --- | --- |
| `201 Created` | Active reservation created |
| `409 Conflict` | Overlapping active reservation rejected by PostgreSQL exclusion constraint (`SQLSTATE 23P01`) |
| `404 Not Found` | Asset does not exist for the specified tenant |
| `422 Unprocessable Content` | Invalid payload or invalid time range (`endsAt <= startsAt` / naive timestamp) |
