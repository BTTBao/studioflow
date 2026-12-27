from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import normalize_postgres_url
from app.core.errors import ReservationConflictError, extract_pg_sqlstate
from app.modules.rental.models import (
    AssetReservation,
    RentalAsset,
    ReservationStatus,
    Tenant,
)
from app.modules.rental.schemas import CreateReservationRequest
from app.modules.rental.service import create_reservation
from tests.conftest import run_alembic_downgrade, run_alembic_upgrade

TZ_VN = timezone(timedelta(hours=7))


def _seed_tenant_and_asset(
    session_factory: sessionmaker[Session],
    *,
    tenant_name: str = "Studio Alpha",
    asset_code: str = "DRESS-001",
) -> tuple[UUID, UUID]:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=tenant_name)
        db.add(tenant)
        db.flush()
        asset = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code=asset_code)
        db.add(asset)
        db.commit()
        return tenant.id, asset.id


def _count_reservations(
    session_factory: sessionmaker[Session],
    *,
    tenant_id: UUID | None = None,
    asset_id: UUID | None = None,
    status: str | None = None,
) -> int:
    with session_factory() as db:
        stmt = select(func.count(AssetReservation.id))
        if tenant_id is not None:
            stmt = stmt.where(AssetReservation.tenant_id == tenant_id)
        if asset_id is not None:
            stmt = stmt.where(AssetReservation.asset_id == asset_id)
        if status is not None:
            stmt = stmt.where(AssetReservation.status == status)
        return int(db.execute(stmt).scalar_one())


def test_01_normal_booking(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-01: Valid request creates exactly one active reservation (HTTP 201)."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)

    response = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-07T09:00:00+07:00",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert UUID(body["id"])
    assert body["tenantId"] == str(tenant_id)
    assert body["assetId"] == str(asset_id)
    assert body["status"] == "active"

    assert (
        _count_reservations(
            db_session_factory,
            tenant_id=tenant_id,
            asset_id=asset_id,
            status=ReservationStatus.ACTIVE.value,
        )
        == 1
    )


def test_02_concurrent_booking_20_requests(
    spike_server_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-02: 20 concurrent bookings yield exactly 1 HTTP 201 and 19 HTTP 409."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)
    concurrency = 20
    barrier = Barrier(concurrency)

    payload = {
        "tenantId": str(tenant_id),
        "assetId": str(asset_id),
        "startsAt": "2027-01-05T09:00:00+07:00",
        "endsAt": "2027-01-07T09:00:00+07:00",
    }

    def send_booking(_index: int) -> tuple[int, str]:
        with httpx.Client(base_url=spike_server_url, timeout=30.0) as client:
            barrier.wait(timeout=15.0)
            resp = client.post("/api/v1/spike/reservations", json=payload)
            return resp.status_code, resp.text

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(send_booking, idx) for idx in range(concurrency)]
        results = [future.result(timeout=30.0) for future in futures]

    status_counts = Counter(code for code, _ in results)
    assert status_counts[201] == 1, f"Expected 1 HTTP 201, got: {dict(status_counts)}"
    assert status_counts[409] == 19, f"Expected 19 HTTP 409, got: {dict(status_counts)}"
    assert set(status_counts.keys()) == {201, 409}

    for status_code, body_text in results:
        if status_code == 409:
            lowered = body_text.lower()
            assert "reservation_conflict" in lowered
            assert "traceback" not in lowered
            assert "psycopg" not in lowered
            assert "excl_asset_reservations_no_overlap" not in lowered

    active_count = _count_reservations(
        db_session_factory,
        tenant_id=tenant_id,
        asset_id=asset_id,
        status=ReservationStatus.ACTIVE.value,
    )
    assert active_count == 1


def test_03_adjacent_time_ranges(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-03: Reservation B starting exactly when Reservation A ends both succeed."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)

    resp_a = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-07T09:00:00+07:00",
        },
    )
    resp_b = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-01-07T09:00:00+07:00",
            "endsAt": "2027-01-09T09:00:00+07:00",
        },
    )

    assert resp_a.status_code == 201
    assert resp_b.status_code == 201
    assert (
        _count_reservations(
            db_session_factory,
            tenant_id=tenant_id,
            asset_id=asset_id,
            status=ReservationStatus.ACTIVE.value,
        )
        == 2
    )


def test_04_different_assets_same_slot(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-04: Two different assets under the same tenant can be booked for the same slot."""
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="Studio Beta")
        db.add(tenant)
        db.flush()
        asset_a = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="DRESS-A")
        asset_b = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="DRESS-B")
        db.add_all([asset_a, asset_b])
        db.commit()
        tenant_id, asset_a_id, asset_b_id = tenant.id, asset_a.id, asset_b.id

    resp_a = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_a_id),
            "startsAt": "2027-02-01T10:00:00+07:00",
            "endsAt": "2027-02-03T10:00:00+07:00",
        },
    )
    resp_b = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_b_id),
            "startsAt": "2027-02-01T10:00:00+07:00",
            "endsAt": "2027-02-03T10:00:00+07:00",
        },
    )

    assert resp_a.status_code == 201
    assert resp_b.status_code == 201
    assert _count_reservations(db_session_factory, tenant_id=tenant_id) == 2


def test_05_different_tenants_same_slot(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-05: Assets belonging to different tenants do not conflict on the same slot."""
    tenant_a, asset_a = _seed_tenant_and_asset(
        db_session_factory,
        tenant_name="Tenant One",
        asset_code="GOWN-001",
    )
    tenant_b, asset_b = _seed_tenant_and_asset(
        db_session_factory,
        tenant_name="Tenant Two",
        asset_code="GOWN-001",
    )

    resp_a = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_a),
            "assetId": str(asset_a),
            "startsAt": "2027-03-10T09:00:00+07:00",
            "endsAt": "2027-03-12T09:00:00+07:00",
        },
    )
    resp_b = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_b),
            "assetId": str(asset_b),
            "startsAt": "2027-03-10T09:00:00+07:00",
            "endsAt": "2027-03-12T09:00:00+07:00",
        },
    )

    assert resp_a.status_code == 201
    assert resp_b.status_code == 201
    assert _count_reservations(db_session_factory, status=ReservationStatus.ACTIVE.value) == 2


def test_06_released_reservation_allows_rebooking(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-06: Releasing a reservation frees the time slot for a new active booking."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)
    payload = {
        "tenantId": str(tenant_id),
        "assetId": str(asset_id),
        "startsAt": "2027-04-01T09:00:00+07:00",
        "endsAt": "2027-04-03T09:00:00+07:00",
    }

    first = spike_http_client.post("/api/v1/spike/reservations", json=payload)
    assert first.status_code == 201
    first_id = UUID(first.json()["id"])

    with db_session_factory() as db:
        row = db.get(AssetReservation, first_id)
        assert row is not None
        row.status = ReservationStatus.RELEASED.value
        db.commit()

    second = spike_http_client.post("/api/v1/spike/reservations", json=payload)
    assert second.status_code == 201
    assert second.json()["id"] != str(first_id)

    assert (
        _count_reservations(
            db_session_factory,
            tenant_id=tenant_id,
            asset_id=asset_id,
            status=ReservationStatus.RELEASED.value,
        )
        == 1
    )
    assert (
        _count_reservations(
            db_session_factory,
            tenant_id=tenant_id,
            asset_id=asset_id,
            status=ReservationStatus.ACTIVE.value,
        )
        == 1
    )


def test_07_invalid_range_rejected(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-07: endsAt <= startsAt is rejected with HTTP 422 and guarded by DB CHECK constraint."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)

    equal_resp = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-05-01T09:00:00+07:00",
            "endsAt": "2027-05-01T09:00:00+07:00",
        },
    )
    reversed_resp = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-05-02T09:00:00+07:00",
            "endsAt": "2027-05-01T09:00:00+07:00",
        },
    )

    assert equal_resp.status_code == 422
    assert reversed_resp.status_code == 422
    assert _count_reservations(db_session_factory) == 0

    # Defense-in-depth: PostgreSQL CHECK (ends_at > starts_at) also blocks invalid rows directly.
    with db_session_factory() as db:
        db.add(
            AssetReservation(
                tenant_id=tenant_id,
                asset_id=asset_id,
                starts_at=datetime(2027, 5, 2, 9, 0, tzinfo=TZ_VN),
                ends_at=datetime(2027, 5, 1, 9, 0, tzinfo=TZ_VN),
                status=ReservationStatus.ACTIVE.value,
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            db.commit()
        db.rollback()
        assert extract_pg_sqlstate(exc_info.value.orig) == "23514"

    assert _count_reservations(db_session_factory) == 0


def test_08_cross_tenant_access_rejected(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-08: Tenant A cannot reserve Tenant B's asset (HTTP 404 + composite FK guard)."""
    tenant_a, _asset_a = _seed_tenant_and_asset(
        db_session_factory,
        tenant_name="Tenant A",
        asset_code="A-001",
    )
    _tenant_b, asset_b = _seed_tenant_and_asset(
        db_session_factory,
        tenant_name="Tenant B",
        asset_code="B-001",
    )

    response = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_a),
            "assetId": str(asset_b),
            "startsAt": "2027-06-01T09:00:00+07:00",
            "endsAt": "2027-06-03T09:00:00+07:00",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ASSET_NOT_FOUND"
    assert _count_reservations(db_session_factory) == 0

    # Defense-in-depth: composite FK (tenant_id, asset_id) blocks cross-tenant rows in PostgreSQL.
    with db_session_factory() as db:
        db.add(
            AssetReservation(
                tenant_id=tenant_a,
                asset_id=asset_b,
                starts_at=datetime(2027, 6, 1, 9, 0, tzinfo=TZ_VN),
                ends_at=datetime(2027, 6, 3, 9, 0, tzinfo=TZ_VN),
                status=ReservationStatus.ACTIVE.value,
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            db.commit()
        db.rollback()
        assert extract_pg_sqlstate(exc_info.value.orig) == "23503"

    assert _count_reservations(db_session_factory) == 0


def test_09_transaction_recovery_after_conflict(
    spike_http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """TEST-09: After exclusion violation, rollback cleans up cleanly for subsequent requests."""
    tenant_id, asset_id = _seed_tenant_and_asset(db_session_factory)

    # 1. HTTP-level recovery across sequential requests
    first = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-07-01T09:00:00+07:00",
            "endsAt": "2027-07-03T09:00:00+07:00",
        },
    )
    conflict = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-07-02T09:00:00+07:00",
            "endsAt": "2027-07-04T09:00:00+07:00",
        },
    )
    recovered_http = spike_http_client.post(
        "/api/v1/spike/reservations",
        json={
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-07-05T09:00:00+07:00",
            "endsAt": "2027-07-07T09:00:00+07:00",
        },
    )

    assert first.status_code == 201
    assert conflict.status_code == 409
    assert recovered_http.status_code == 201

    # 2. Same SQLAlchemy Session recovery after rollback on SQLSTATE 23P01
    with db_session_factory() as db:
        with pytest.raises(ReservationConflictError):
            create_reservation(
                db,
                CreateReservationRequest.model_validate(
                    {
                        "tenantId": str(tenant_id),
                        "assetId": str(asset_id),
                        "startsAt": "2027-07-01T12:00:00+07:00",
                        "endsAt": "2027-07-02T12:00:00+07:00",
                    }
                ),
            )

        recovered_row = create_reservation(
            db,
            CreateReservationRequest.model_validate(
                {
                    "tenantId": str(tenant_id),
                    "assetId": str(asset_id),
                    "startsAt": "2027-07-10T09:00:00+07:00",
                    "endsAt": "2027-07-12T09:00:00+07:00",
                }
            ),
        )
        assert recovered_row.status == ReservationStatus.ACTIVE.value

    assert (
        _count_reservations(
            db_session_factory,
            tenant_id=tenant_id,
            asset_id=asset_id,
            status=ReservationStatus.ACTIVE.value,
        )
        == 3
    )


def test_10_migration_verification_from_empty_database(
    postgres_container: PostgresContainer,
) -> None:
    """TEST-10: Apply Alembic migrations to a brand-new empty DB and verify catalog objects."""
    admin_url = normalize_postgres_url(postgres_container.get_connection_url())
    fresh_db_name = f"phase0_migration_verify_{uuid4().hex[:8]}"
    fresh_db_url = make_url(admin_url).set(database=fresh_db_name).render_as_string(
        hide_password=False
    )

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{fresh_db_name}";'))

        run_alembic_upgrade(fresh_db_url, "head")

        verify_engine = create_engine(fresh_db_url)
        try:
            with verify_engine.connect() as conn:
                ext = conn.execute(
                    text("SELECT extname FROM pg_extension WHERE extname = 'btree_gist';")
                ).scalar_one_or_none()
                assert ext == "btree_gist"

                tables = set(
                    conn.execute(
                        text(
                            "SELECT tablename FROM pg_tables "
                            "WHERE schemaname = 'public';"
                        )
                    )
                    .scalars()
                    .all()
                )
                assert {"tenants", "rental_assets", "asset_reservations", "alembic_version"} <= (
                    tables
                )

                excl_row = conn.execute(
                    text(
                        """
                        SELECT conname, contype, pg_get_constraintdef(oid) AS condef
                        FROM pg_constraint
                        WHERE conname = 'excl_asset_reservations_no_overlap';
                        """
                    )
                ).mappings().one()
                assert excl_row["contype"] == "x"
                assert "EXCLUDE USING gist" in excl_row["condef"]
                assert "tstzrange" in excl_row["condef"]
                assert "active" in excl_row["condef"]

                constraint_names = set(
                    conn.execute(
                        text(
                            """
                            SELECT conname FROM pg_constraint
                            WHERE conrelid IN (
                                'rental_assets'::regclass,
                                'asset_reservations'::regclass
                            );
                            """
                        )
                    )
                    .scalars()
                    .all()
                )
                assert {
                    "uq_rental_assets_tenant_code",
                    "uq_rental_assets_tenant_id_id",
                    "ck_asset_reservations_valid_range",
                    "ck_asset_reservations_status",
                    "fk_asset_reservations_tenant_asset",
                    "excl_asset_reservations_no_overlap",
                } <= constraint_names

                index_names = set(
                    conn.execute(
                        text(
                            """
                            SELECT indexname FROM pg_indexes
                            WHERE tablename = 'asset_reservations';
                            """
                        )
                    )
                    .scalars()
                    .all()
                )
                assert "ix_asset_reservations_availability" in index_names
        finally:
            verify_engine.dispose()

        # Verify downgrade -> upgrade round-trip succeeds cleanly
        run_alembic_downgrade(fresh_db_url, "base")
        run_alembic_upgrade(fresh_db_url, "head")
    finally:
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :db_name AND pid <> pg_backend_pid();
                    """
                ),
                {"db_name": fresh_db_name},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{fresh_db_name}";'))
        admin_engine.dispose()
