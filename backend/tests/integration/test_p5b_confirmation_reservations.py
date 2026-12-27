from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import httpx
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.modules.catalog.models import Customer
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetOperationalBlock,
    AssetReservation,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import TEST_JWT_SECRET, _run_uvicorn_server


def _setup_sandbox_server(migrated_database_url: str) -> Settings:
    return Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
        DB_POOL_SIZE=25,
        DB_MAX_OVERFLOW=10,
        DB_POOL_TIMEOUT=30,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        ACCESS_TOKEN_TTL_SECONDS=300,
        REFRESH_TOKEN_TTL_SECONDS=3600,
    )


def _create_accepted_draft(
    client: httpx.Client,
    headers: dict[str, str],
    *,
    customer_id: str,
    order_code: str,
    asset_ids: list[str],
    starts_at: str = "2027-07-01T09:00:00+07:00",
    ends_at: str = "2027-07-03T09:00:00+07:00",
) -> tuple[str, int]:
    ord_res = client.post(
        "/api/v1/rental-orders",
        json={
            "customerId": customer_id,
            "orderCode": order_code,
            "startsAt": starts_at,
            "endsAt": ends_at,
        },
        headers=headers,
    )
    assert ord_res.status_code == 201, ord_res.text
    order_id = ord_res.json()["id"]
    ver = ord_res.json()["version"]

    for aid in asset_ids:
        add_res = client.post(
            f"/api/v1/rental-orders/{order_id}/items",
            json={
                "expectedVersion": ver,
                "assetId": aid,
                "unitPriceSnapshotAmount": "1000000.00",
            },
            headers=headers,
        )
        assert add_res.status_code == 201, add_res.text
        ver = add_res.json()["version"]

    q_res = client.post(
        f"/api/v1/rental-orders/{order_id}/quotes",
        json={"expiresInHours": 24},
        headers=headers,
    )
    assert q_res.status_code == 201, q_res.text
    q_id = q_res.json()["id"]

    acc_res = client.post(
        f"/api/v1/rental-orders/{order_id}/quotes/{q_id}/accept",
        json={
            "acceptedByCustomerName": "Sandbox Customer",
            "acceptanceMethod": "in_studio_signature",
            "evidenceReference": f"SBX-{order_code}",
        },
        headers=headers,
    )
    assert acc_res.status_code == 200, acc_res.text
    return order_id, ver


def test_p5b_production_gate_closed_and_sandbox_blocked_in_production_env(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Default app has BOTH production gate AND sandbox gate closed."""
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="Prod Gate Studio")
        db.add(tenant)
        db.commit()
        owner = create_user(
            db,
            email="prod-gate@p5b.vn",
            full_name="Prod Owner",
            plain_password="ConfirmPass#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER
        )
        cust = Customer(id=uuid4(), tenant_id=tenant.id, full_name="Cust", phone="0901112222")
        asset = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="PG-01")
        db.add_all([cust, asset])
        db.commit()
        cust_id, asset_id = str(cust.id), str(asset.id)

    login = http_client.post(
        "/api/v1/auth/login",
        json={"email": "prod-gate@p5b.vn", "password": "ConfirmPass#2026"},
    )
    hdr = {"Authorization": f"Bearer {login.json()['accessToken']}"}

    dpol = http_client.post(
        "/api/v1/rental-policies/drafts", json={"title": "Policy v1"}, headers=hdr
    )
    http_client.post(
        f"/api/v1/rental-policies/drafts/{dpol.json()['id']}/publish", headers=hdr
    )
    order_id, ver = _create_accepted_draft(
        http_client, hdr, customer_id=cust_id, order_code="ORD-PG-1", asset_ids=[asset_id]
    )

    # Production /confirm -> 409 CONFIRMATION_POLICY_NOT_APPROVED
    prod_confirm = http_client.post(
        f"/api/v1/rental-orders/{order_id}/confirm",
        json={"expectedVersion": ver},
        headers=hdr,
    )
    assert prod_confirm.status_code == 409
    assert prod_confirm.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"

    # Sandbox /confirm-sandbox ALSO disabled on default app
    sbx_disabled = http_client.post(
        f"/api/v1/rental-orders/{order_id}/confirm-sandbox",
        json={"expectedVersion": ver},
        headers=hdr,
    )
    assert sbx_disabled.status_code == 409
    assert sbx_disabled.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"

    # Even if RENTAL_SANDBOX_CONFIRMATION_ENABLED=True, APP_ENV=production MUST fail closed!
    prod_settings = Settings(
        APP_ENV="production",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
    )
    assert prod_settings.is_sandbox_confirmation_allowed is False


def test_p5b_atomic_multi_asset_rollback_idempotency_and_operational_checks(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    sandbox_settings = _setup_sandbox_server(migrated_database_url)
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="Sandbox Atomic Studio")
        db.add(tenant)
        db.commit()
        owner = create_user(
            db,
            email="sbx-atomic@p5b.vn",
            full_name="Sandbox Owner",
            plain_password="ConfirmPass#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER
        )
        cust = Customer(id=uuid4(), tenant_id=tenant.id, full_name="Cust", phone="0902223333")
        a_free = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="ATM-FREE")
        a_taken = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="ATM-TAKEN")
        a_maint = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="ATM-MAINT")
        db.add_all([cust, a_free, a_taken, a_maint])
        db.flush()

        # Pre-existing active reservation on a_taken & maintenance block on a_maint
        db.add(
            AssetReservation(
                id=uuid4(),
                tenant_id=tenant.id,
                asset_id=a_taken.id,
                starts_at=datetime(2027, 7, 1, 2, 0, tzinfo=UTC),
                ends_at=datetime(2027, 7, 3, 2, 0, tzinfo=UTC),
                status="active",
            )
        )
        db.add(
            AssetOperationalBlock(
                id=uuid4(),
                tenant_id=tenant.id,
                asset_id=a_maint.id,
                block_type=OperationalBlockType.MAINTENANCE.value,
                status=OperationalBlockStatus.ACTIVE.value,
                starts_at=datetime(2027, 7, 1, 0, 0, tzinfo=UTC),
                ends_at=datetime(2027, 7, 4, 0, 0, tzinfo=UTC),
                notes="Scheduled repair",
                created_by_user_id=owner.id,
            )
        )
        db.commit()
        cust_id = str(cust.id)
        a_free_id, a_taken_id, a_maint_id = str(a_free.id), str(a_taken.id), str(a_maint.id)

    with contextmanager(_run_uvicorn_server)(
        sandbox_settings, include_phase0_spike_router=False
    ) as base_url, httpx.Client(base_url=base_url, timeout=15.0) as cli:
        login = cli.post(
            "/api/v1/auth/login",
            json={"email": "sbx-atomic@p5b.vn", "password": "ConfirmPass#2026"},
        )
        hdr = {"Authorization": f"Bearer {login.json()['accessToken']}"}

        dpol = cli.post(
            "/api/v1/rental-policies/drafts", json={"title": "Policy v1"}, headers=hdr
        )
        cli.post(f"/api/v1/rental-policies/drafts/{dpol.json()['id']}/publish", headers=hdr)

        # 1. Multi-asset rollback: a_free + a_taken -> 409 and ZERO reservations for a_free
        ord_fail, ver_fail = _create_accepted_draft(
            cli,
            hdr,
            customer_id=cust_id,
            order_code="ORD-ATOMIC-FAIL",
            asset_ids=[a_free_id, a_taken_id],
        )
        fail_resp = cli.post(
            f"/api/v1/rental-orders/{ord_fail}/confirm-sandbox",
            json={"expectedVersion": ver_fail},
            headers=hdr,
        )
        assert fail_resp.status_code == 409
        assert fail_resp.json()["error"]["code"] == "RESERVATION_CONFLICT"

        with db_session_factory() as db:
            free_res_count = int(
                db.execute(
                    select(func.count(AssetReservation.id)).where(
                        AssetReservation.asset_id == UUID(a_free_id)
                    )
                ).scalar_one()
            )
        assert free_res_count == 0

        # 2. Maintenance overlap blocks confirmation (409 ASSET_UNAVAILABLE)
        ord_maint, ver_maint = _create_accepted_draft(
            cli,
            hdr,
            customer_id=cust_id,
            order_code="ORD-MAINT-BLOCK",
            asset_ids=[a_maint_id],
        )
        maint_resp = cli.post(
            f"/api/v1/rental-orders/{ord_maint}/confirm-sandbox",
            json={"expectedVersion": ver_maint},
            headers=hdr,
        )
        assert maint_resp.status_code == 409
        assert maint_resp.json()["error"]["code"] == "ASSET_UNAVAILABLE"

        # 3. Successful confirmation + idempotent replay + conflicting payload 409
        ord_ok, ver_ok = _create_accepted_draft(
            cli,
            hdr,
            customer_id=cust_id,
            order_code="ORD-IDEM-OK",
            asset_ids=[a_free_id],
        )
        idem_headers = {**hdr, "Idempotency-Key": "confirm-idem-key-001"}
        first = cli.post(
            f"/api/v1/rental-orders/{ord_ok}/confirm-sandbox",
            json={"expectedVersion": ver_ok},
            headers=idem_headers,
        )
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "confirmed"
        assert first.json()["financialSettlementStatus"] == "pending_settlement"

        # Same idempotency key + same payload -> exact replay (200)
        replay = cli.post(
            f"/api/v1/rental-orders/{ord_ok}/confirm-sandbox",
            json={"expectedVersion": ver_ok},
            headers=idem_headers,
        )
        assert replay.status_code == 200
        assert replay.json() == first.json()

        # Same idempotency key + DIFFERENT payload -> 409 IDEMPOTENCY_KEY_CONFLICT
        conflict = cli.post(
            f"/api/v1/rental-orders/{ord_ok}/confirm-sandbox",
            json={"expectedVersion": ver_ok + 99},
            headers=idem_headers,
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_p5b_20_way_concurrent_confirmation_exact_1_success_19_conflicts(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """20 independent draft orders with accepted quotes concurrently confirm for the
    SAME asset and overlapping slot: PostgreSQL exclusion constraint guarantees
    EXACTLY 1 HTTP 200 and 19 HTTP 409 with EXACTLY 1 active reservation in DB."""
    sandbox_settings = _setup_sandbox_server(migrated_database_url)
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="20-Way Confirm Studio")
        db.add(tenant)
        db.commit()
        owner = create_user(
            db,
            email="concur20@p5b.vn",
            full_name="Concur Owner",
            plain_password="ConfirmPass#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER
        )
        cust = Customer(id=uuid4(), tenant_id=tenant.id, full_name="Cust", phone="0905556666")
        asset = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="RACE-GOWN-01")
        db.add_all([cust, asset])
        db.commit()
        cust_id, asset_id = str(cust.id), str(asset.id)

    with contextmanager(_run_uvicorn_server)(
        sandbox_settings, include_phase0_spike_router=False
    ) as base_url:
        with httpx.Client(base_url=base_url, timeout=20.0) as setup_cli:
            login = setup_cli.post(
                "/api/v1/auth/login",
                json={"email": "concur20@p5b.vn", "password": "ConfirmPass#2026"},
            )
            hdr = {"Authorization": f"Bearer {login.json()['accessToken']}"}

            dpol = setup_cli.post(
                "/api/v1/rental-policies/drafts", json={"title": "Race Policy"}, headers=hdr
            )
            setup_cli.post(
                f"/api/v1/rental-policies/drafts/{dpol.json()['id']}/publish", headers=hdr
            )

            targets: list[tuple[str, int]] = []
            for idx in range(20):
                oid, ver = _create_accepted_draft(
                    setup_cli,
                    hdr,
                    customer_id=cust_id,
                    order_code=f"ORD-RACE-{idx:02d}",
                    asset_ids=[asset_id],
                    starts_at=(
                        datetime(2027, 8, 1, 9, 0, tzinfo=UTC) + timedelta(minutes=idx)
                    ).isoformat(),
                    ends_at=(
                        datetime(2027, 8, 3, 9, 0, tzinfo=UTC) + timedelta(minutes=idx)
                    ).isoformat(),
                )
                targets.append((oid, ver))

        barrier = Barrier(20)

        def _confirm_one(pair: tuple[str, int]) -> int:
            oid, ver = pair
            with httpx.Client(base_url=base_url, timeout=20.0) as cli:
                barrier.wait()
                resp = cli.post(
                    f"/api/v1/rental-orders/{oid}/confirm-sandbox",
                    json={"expectedVersion": ver},
                    headers=hdr,
                )
                return resp.status_code

        with ThreadPoolExecutor(max_workers=20) as pool:
            statuses = list(pool.map(_confirm_one, targets))

        assert statuses.count(200) == 1, f"Expected 1x200, got {statuses}"
        assert statuses.count(409) == 19, f"Expected 19x409, got {statuses}"

        with db_session_factory() as db:
            active_count = int(
                db.execute(
                    select(func.count(AssetReservation.id)).where(
                        AssetReservation.asset_id == UUID(asset_id),
                        AssetReservation.status == "active",
                    )
                ).scalar_one()
            )
        assert active_count == 1
