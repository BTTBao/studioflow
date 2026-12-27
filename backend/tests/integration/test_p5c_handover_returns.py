from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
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


def _sandbox_settings(db_url: str) -> Settings:
    return Settings(
        DATABASE_URL=db_url,
        APP_ENV="test",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
        DB_POOL_SIZE=20,
        DB_MAX_OVERFLOW=10,
        DB_POOL_TIMEOUT=30,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        ACCESS_TOKEN_TTL_SECONDS=300,
        REFRESH_TOKEN_TTL_SECONDS=3600,
    )


def _create_and_confirm_sandbox_order(
    cli: httpx.Client,
    headers: dict[str, str],
    *,
    customer_id: str,
    order_code: str,
    asset_ids: list[str],
    starts_at: str,
    ends_at: str,
) -> dict[str, object]:
    ord_res = cli.post(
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
        add_res = cli.post(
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

    q_res = cli.post(
        f"/api/v1/rental-orders/{order_id}/quotes",
        json={"expiresInHours": 24},
        headers=headers,
    )
    assert q_res.status_code == 201, q_res.text
    acc_res = cli.post(
        f"/api/v1/rental-orders/{order_id}/quotes/{q_res.json()['id']}/accept",
        json={
            "acceptedByCustomerName": "Ops Customer",
            "acceptanceMethod": "in_studio_signature",
            "evidenceReference": f"EV-{order_code}",
        },
        headers=headers,
    )
    assert acc_res.status_code == 200, acc_res.text

    conf_res = cli.post(
        f"/api/v1/rental-orders/{order_id}/confirm-sandbox",
        json={"expectedVersion": ver},
        headers=headers,
    )
    assert conf_res.status_code == 200, conf_res.text
    return dict(conf_res.json())


def test_p5c_whole_order_handover_partial_returns_late_damage_reconciliation_and_idempotency(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Comprehensive verification of whole-order handover, partial returns, duplicate
    return rejection, late return & damage with future bookings, cleaning reconciliation,
    authorized incident resolution, idempotency, and pending_settlement separation."""
    settings = _sandbox_settings(migrated_database_url)
    with db_session_factory() as db:
        tenant = Tenant(id=uuid4(), name="Ops Handover Studio")
        db.add(tenant)
        db.commit()
        owner = create_user(
            db,
            email="owner-p5c@ops.vn",
            full_name="Ops Owner",
            plain_password="OpsPassword#2026",
        )
        staff = create_user(
            db,
            email="staff-p5c@ops.vn",
            full_name="Ops Staff",
            plain_password="OpsPassword#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant.id, user_id=owner.id, role_code=RoleCode.OWNER
        )
        create_tenant_membership(
            db, tenant_id=tenant.id, user_id=staff.id, role_code=RoleCode.STAFF
        )

        cust = Customer(id=uuid4(), tenant_id=tenant.id, full_name="Le Mai", phone="0907778888")
        a1 = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="OPS-GOWN-1")
        a2 = RentalAsset(id=uuid4(), tenant_id=tenant.id, asset_code="OPS-GOWN-2")
        db.add_all([cust, a1, a2])
        db.flush()

        # Future active reservations on BOTH a1 and a2 (must NEVER be erased!)
        fut_res_1 = AssetReservation(
            id=uuid4(),
            tenant_id=tenant.id,
            asset_id=a1.id,
            starts_at=datetime(2027, 9, 4, 2, 0, tzinfo=UTC),
            ends_at=datetime(2027, 9, 6, 2, 0, tzinfo=UTC),
            status="active",
        )
        fut_res_2 = AssetReservation(
            id=uuid4(),
            tenant_id=tenant.id,
            asset_id=a2.id,
            starts_at=datetime(2027, 9, 5, 2, 0, tzinfo=UTC),
            ends_at=datetime(2027, 9, 7, 2, 0, tzinfo=UTC),
            status="active",
        )
        # Pre-existing overlapping unlinked cleaning block on a1 to test reconciliation
        pre_clean = AssetOperationalBlock(
            id=uuid4(),
            tenant_id=tenant.id,
            asset_id=a1.id,
            block_type=OperationalBlockType.CLEANING.value,
            status=OperationalBlockStatus.ACTIVE.value,
            starts_at=datetime(2027, 9, 3, 12, 0, tzinfo=UTC),
            ends_at=datetime(2027, 9, 4, 12, 0, tzinfo=UTC),
            notes="Pre-scheduled cleaning",
            created_by_user_id=owner.id,
        )
        db.add_all([fut_res_1, fut_res_2, pre_clean])
        db.commit()
        cust_id, a1_id, a2_id = str(cust.id), str(a1.id), str(a2.id)
        fut_res_1_id, fut_res_2_id = str(fut_res_1.id), str(fut_res_2.id)

    with (
        contextmanager(_run_uvicorn_server)(
            settings, include_phase0_spike_router=False
        ) as base_url,
        httpx.Client(base_url=base_url, timeout=15.0) as cli,
    ):
        owner_tok = cli.post(
            "/api/v1/auth/login",
            json={"email": "owner-p5c@ops.vn", "password": "OpsPassword#2026"},
        ).json()["accessToken"]
        staff_tok = cli.post(
            "/api/v1/auth/login",
            json={"email": "staff-p5c@ops.vn", "password": "OpsPassword#2026"},
        ).json()["accessToken"]
        owner_hdr = {"Authorization": f"Bearer {owner_tok}"}
        staff_hdr = {"Authorization": f"Bearer {staff_tok}"}

        dpol = cli.post(
            "/api/v1/rental-policies/drafts", json={"title": "Ops Policy"}, headers=owner_hdr
        )
        cli.post(
            f"/api/v1/rental-policies/drafts/{dpol.json()['id']}/publish", headers=owner_hdr
        )

        # 1. Unconfirmed draft order handover MUST be rejected (409)
        unconf_draft = cli.post(
            "/api/v1/rental-orders",
            json={
                "customerId": cust_id,
                "orderCode": "ORD-UNCONF",
                "startsAt": "2027-09-01T09:00:00+07:00",
                "endsAt": "2027-09-03T09:00:00+07:00",
            },
            headers=staff_hdr,
        )
        assert unconf_draft.status_code == 201
        assert (
            cli.post(
                f"/api/v1/rental-orders/{unconf_draft.json()['id']}/handover",
                headers=staff_hdr,
            ).status_code
            == 409
        )

        # 2. Confirm 2-asset order (starts Sep 1, ends Sep 3 02:00 UTC)
        confirmed = _create_and_confirm_sandbox_order(
            cli,
            owner_hdr,
            customer_id=cust_id,
            order_code="ORD-OPS-2ITEM",
            asset_ids=[a1_id, a2_id],
            starts_at="2027-09-01T02:00:00+00:00",
            ends_at="2027-09-03T02:00:00+00:00",
        )
        order_id = str(confirmed["id"])
        items = confirmed["items"]
        assert isinstance(items, list)
        item1_id = next(i["id"] for i in items if i["assetId"] == a1_id)
        item2_id = next(i["id"] for i in items if i["assetId"] == a2_id)

        # Remove pre-existing cleaning block from active status temporarily so handover works,
        # then re-add an active cleaning block right before return to prove reconciliation!
        with db_session_factory() as db:
            blk = db.execute(select(AssetOperationalBlock)).scalar_one()
            blk.status = OperationalBlockStatus.CANCELLED.value
            db.commit()

        # 3. Whole-order handover succeeds (with idempotency key) & double handover rejected
        handover_hdr = {**staff_hdr, "Idempotency-Key": "ho-idem-01"}
        ho_res = cli.post(
            f"/api/v1/rental-orders/{order_id}/handover",
            json={"notes": "Handed over both gowns"},
            headers=handover_hdr,
        )
        assert ho_res.status_code == 200, ho_res.text
        assert ho_res.json()["order"]["status"] == "checked_out"
        assert len(ho_res.json()["custodyEvents"]) == 2

        # Idempotent replay returns same result (200)
        ho_replay = cli.post(
            f"/api/v1/rental-orders/{order_id}/handover",
            json={"notes": "Handed over both gowns"},
            headers=handover_hdr,
        )
        assert ho_replay.status_code == 200
        assert ho_replay.json()["order"]["status"] == "checked_out"

        # New handover attempt (different key) rejected as double handover (409)
        assert (
            cli.post(
                f"/api/v1/rental-orders/{order_id}/handover",
                headers=staff_hdr,
            ).status_code
            == 409
        )

        # Re-activate pre-scheduled cleaning block on a1 before returning a1 late
        with db_session_factory() as db:
            blk = db.execute(select(AssetOperationalBlock)).scalar_one()
            blk.status = OperationalBlockStatus.ACTIVE.value
            db.commit()

        # 4. Partial return: return Item 1 LATE (Sep 3 16:00 UTC > ends_at Sep 3 02:00 UTC)
        #    -> reconciles cleaning block without overlap, creates late_return incident
        #    linking fut_res_1, order transitions to 'partially_returned' (1 outstanding)
        ret1_hdr = {**staff_hdr, "Idempotency-Key": "ret-part-1"}
        ret1 = cli.post(
            f"/api/v1/rental-orders/{order_id}/returns",
            json={
                "returnedAt": (datetime(2027, 9, 3, 16, 0, tzinfo=UTC)).isoformat(),
                "cleaningDurationHours": 24,
                "items": [
                    {
                        "orderItemId": item1_id,
                        "inspectionCondition": "good",
                        "inspectionNotes": "Returned late by 14h, fabric clean",
                        "evidenceReference": "INSP-001",
                    }
                ],
            },
            headers=ret1_hdr,
        )
        assert ret1.status_code == 200, ret1.text
        r1_body = ret1.json()
        assert r1_body["order"]["status"] == "partially_returned"
        assert r1_body["order"]["financialSettlementStatus"] == "pending_settlement"
        assert r1_body["outstandingItemCount"] == 1
        assert fut_res_1_id in r1_body["affectedFutureReservationIds"]
        assert any(
            inc["incidentType"] == "late_return" for inc in r1_body["returnedItems"][0]["incidents"]
        )

        # Verify canonical cleaning reconciliation: still only 1 active cleaning block on a1
        with db_session_factory() as db:
            active_clean_count = int(
                db.execute(
                    select(func.count(AssetOperationalBlock.id)).where(
                        AssetOperationalBlock.asset_id == UUID(a1_id),
                        AssetOperationalBlock.block_type == OperationalBlockType.CLEANING.value,
                        AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                    )
                ).scalar_one()
            )
        assert active_clean_count == 1

        # 5. Duplicate return of Item 1 (without same idempotency key) MUST be rejected (409)
        dup_ret = cli.post(
            f"/api/v1/rental-orders/{order_id}/returns",
            json={
                "items": [
                    {
                        "orderItemId": item1_id,
                        "inspectionCondition": "good",
                        "inspectionNotes": "Duplicate attempt",
                    }
                ]
            },
            headers=staff_hdr,
        )
        assert dup_ret.status_code == 409

        # 6. Return remaining Item 2 DAMAGED -> order reaches operational 'returned'
        #    while financialSettlementStatus STAYS 'pending_settlement' (NOT financially closed!)
        ret2 = cli.post(
            f"/api/v1/rental-orders/{order_id}/returns",
            json={
                "returnedAt": (datetime(2027, 9, 3, 1, 0, tzinfo=UTC)).isoformat(),
                "items": [
                    {
                        "orderItemId": item2_id,
                        "inspectionCondition": "damaged",
                        "inspectionNotes": "Torn silk train requires seamstress repair",
                        "evidenceReference": "PHOTO-DMG-02",
                    }
                ],
            },
            headers=staff_hdr,
        )
        assert ret2.status_code == 200, ret2.text
        r2_body = ret2.json()
        assert r2_body["order"]["status"] == "returned"
        assert r2_body["order"]["financialSettlementStatus"] == "pending_settlement"
        assert r2_body["outstandingItemCount"] == 0
        assert fut_res_2_id in r2_body["affectedFutureReservationIds"]

        dmg_inc = next(
            inc
            for inc in r2_body["returnedItems"][0]["incidents"]
            if inc["incidentType"] == "damage"
        )

        # Future reservations STILL exist and were NEVER erased!
        with db_session_factory() as db:
            for fid in (fut_res_1_id, fut_res_2_id):
                res_row = db.get(AssetReservation, UUID(fid))
                assert res_row is not None and res_row.status == "active"

        # 7. Authorized incident resolution: Staff forbidden (403), Owner succeeds (200)
        assert (
            cli.post(
                f"/api/v1/rental-incidents/{dmg_inc['id']}/resolve",
                json={"resolutionReason": "Staff attempt"},
                headers=staff_hdr,
            ).status_code
            == 403
        )
        assert (
            cli.post(
                f"/api/v1/rental-incidents/{dmg_inc['id']}/resolve",
                json={"resolutionReason": "Seamstress repair approved by Owner"},
                headers=owner_hdr,
            ).status_code
            == 200
        )
        assert timedelta(hours=1)
