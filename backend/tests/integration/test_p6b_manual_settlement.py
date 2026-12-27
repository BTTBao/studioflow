from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.modules.catalog.models import Customer
from app.modules.finance.models import (
    FinancialJournalEntry,
    FinancialManualReceipt,
    FinancialRefundRequest,
    LedgerOperationType,
)
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    RentalAsset,
    RentalIncident,
    RentalOrder,
    RentalOrderItem,
    RentalOrderItemStatus,
    RentalOrderQuote,
    RentalOrderStatus,
    RentalPolicy,
    RentalPolicyVersion,
    RentalPolicyVersionStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import (
    TEST_JWT_SECRET,
    _run_uvicorn_server,
    run_alembic_downgrade,
    run_alembic_upgrade,
)


@pytest.fixture(scope="module")
def settlement_sandbox_server_url(migrated_database_url: str) -> Iterator[str]:
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="test",
        DB_POOL_SIZE=25,
        DB_MAX_OVERFLOW=10,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
        FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER=True,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


@pytest.fixture(scope="module")
def production_fail_closed_server_url(migrated_database_url: str) -> Iterator[str]:
    """Even if sandbox env flags are toggled true, APP_ENV=production MUST fail closed."""
    settings = Settings(
        DATABASE_URL=migrated_database_url,
        APP_ENV="production",
        DB_POOL_SIZE=10,
        DB_MAX_OVERFLOW=5,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        RENTAL_CONFIRMATION_POLICY_APPROVED=False,
        RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
        FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def _login(
    client: httpx.Client,
    *,
    email: str,
    tenant_id: UUID,
    password: str = "SettlePass#2026!",
) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {
        "Authorization": f"Bearer {resp.json()['accessToken']}",
        "X-Tenant-Id": str(tenant_id),
    }


def _seed_quoted_order(
    db: Session,
    *,
    prefix: str,
    order_status: RentalOrderStatus = RentalOrderStatus.RETURNED,
    rental_charge_vnd: int = 2_000_000,
    reservation_deposit_vnd: int = 500_000,
    security_deposit_vnd: int = 1_000_000,
    with_open_incident: bool = False,
) -> tuple[UUID, UUID, UUID | None, dict[RoleCode, str]]:
    tenant = Tenant(id=uuid4(), name=f"Studio {prefix}")
    db.add(tenant)
    db.commit()

    emails: dict[RoleCode, str] = {}
    owner_id: UUID | None = None
    for role in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        email = f"{prefix}-{role.value}@studioflow.vn"
        user = create_user(
            db,
            email=email,
            full_name=f"{prefix} {role.value}",
            plain_password="SettlePass#2026!",
        )
        create_tenant_membership(db, tenant_id=tenant.id, user_id=user.id, role_code=role)
        emails[role] = email
        if role == RoleCode.OWNER:
            owner_id = user.id

    assert owner_id is not None
    customer = Customer(
        id=uuid4(),
        tenant_id=tenant.id,
        full_name=f"Customer {prefix}",
        phone="0909888777",
    )
    asset = RentalAsset(
        id=uuid4(),
        tenant_id=tenant.id,
        asset_code=f"AST-{prefix.upper()}-01",
    )
    policy = RentalPolicy(
        id=uuid4(),
        tenant_id=tenant.id,
        code="default",
        name="Default Rental Policy",
        created_by_user_id=owner_id,
    )
    db.add_all([customer, asset, policy])
    db.flush()

    now = datetime.now(UTC)
    policy_version = RentalPolicyVersion(
        id=uuid4(),
        tenant_id=tenant.id,
        policy_id=policy.id,
        version_number=1,
        status=RentalPolicyVersionStatus.PUBLISHED.value,
        title="Standard v1",
        pricing_mode="per_day",
        duration_rounding_rule="ceiling_24h_block",
        session_duration_hours=4,
        studio_timezone="Asia/Ho_Chi_Minh",
        reservation_deposit_mode="fixed",
        reservation_deposit_fixed_vnd=reservation_deposit_vnd,
        security_deposit_mode="fixed",
        security_deposit_fixed_vnd=security_deposit_vnd,
        rental_prepayment_mode="full_at_handover",
        cancellation_handling_mode="manual_review",
        cancellation_policy_summary="Manual review required.",
        late_return_handling_mode="manual_decision",
        late_return_grace_minutes=30,
        late_return_policy_summary="Manual decision required.",
        damage_handling_mode="manual_inspection_charge",
        damage_policy_summary="Manual inspection required.",
        created_by_user_id=owner_id,
        published_by_user_id=owner_id,
        published_at=now,
    )
    db.add(policy_version)
    db.flush()

    order = RentalOrder(
        id=uuid4(),
        tenant_id=tenant.id,
        customer_id=customer.id,
        order_code=f"ORD-{prefix.upper()}-01",
        status=order_status.value,
        starts_at=now - timedelta(days=3),
        ends_at=now - timedelta(days=1),
        policy_version_id=policy_version.id,
        created_by_user_id=owner_id,
    )
    db.add(order)
    db.flush()

    item = RentalOrderItem(
        id=uuid4(),
        tenant_id=tenant.id,
        order_id=order.id,
        asset_id=asset.id,
        starts_at=order.starts_at,
        ends_at=order.ends_at,
        status=RentalOrderItemStatus.RETURNED.value,
        unit_price_snapshot_amount=Decimal(rental_charge_vnd),
    )
    quote = RentalOrderQuote(
        id=uuid4(),
        tenant_id=tenant.id,
        order_id=order.id,
        policy_version_id=policy_version.id,
        quote_version=1,
        order_version_snapshot=1,
        quote_hash="a" * 64,
        status="accepted",
        expires_at=now + timedelta(days=1),
        billable_units=2,
        rental_charge_vnd=rental_charge_vnd,
        reservation_deposit_vnd=reservation_deposit_vnd,
        rental_prepayment_vnd=rental_charge_vnd - reservation_deposit_vnd,
        remaining_rental_balance_vnd=0,
        refundable_security_deposit_vnd=security_deposit_vnd,
        total_due_before_handover_vnd=rental_charge_vnd + security_deposit_vnd,
        quote_snapshot_json={"source": "test"},
        created_by_user_id=owner_id,
    )
    db.add_all([item, quote])
    db.flush()

    order.confirmed_quote_id = quote.id

    incident_id: UUID | None = None
    if with_open_incident:
        inc = RentalIncident(
            id=uuid4(),
            tenant_id=tenant.id,
            asset_id=asset.id,
            order_id=order.id,
            incident_type=IncidentType.DAMAGE.value,
            status=IncidentStatus.OPEN.value,
            severity=IncidentSeverity.MEDIUM.value,
            description="Minor hem tear noticed on return inspection",
            reported_by_user_id=owner_id,
            reported_at=now,
        )
        db.add(inc)
        db.flush()
        incident_id = inc.id

    db.commit()
    return tenant.id, order.id, incident_id, emails


def test_full_manual_settlement_workflow_and_rbac_and_sod(
    settlement_sandbox_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, order_a, incident_a, emails_a = _seed_quoted_order(
            db, prefix="settle-a", with_open_incident=True
        )
        tenant_b, _, _, emails_b = _seed_quoted_order(db, prefix="settle-b")

    assert incident_a is not None
    with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as client:
        owner_a = _login(client, email=emails_a[RoleCode.OWNER], tenant_id=tenant_a)
        manager_a = _login(client, email=emails_a[RoleCode.MANAGER], tenant_id=tenant_a)
        staff_a = _login(client, email=emails_a[RoleCode.STAFF], tenant_id=tenant_a)
        cashier_a = _login(client, email=emails_a[RoleCode.CASHIER], tenant_id=tenant_a)
        owner_b = _login(client, email=emails_b[RoleCode.OWNER], tenant_id=tenant_b)

        # Cross-tenant isolation on summary
        assert (
            client.get(f"/api/v1/finance/orders/{order_a}/summary", headers=owner_b).status_code
            == 404
        )
        # Staff cannot read full financial summary or record receipts
        assert (
            client.get(f"/api/v1/finance/orders/{order_a}/summary", headers=staff_a).status_code
            == 403
        )

        # 1. Cashier records reservation deposit (500k cash) & bank-transfer security deposit (1M)
        r_res = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "rcpt-res-01"},
            json={
                "category": "reservation_deposit",
                "amountVnd": 500_000,
                "paymentMethod": "cash",
                "evidenceReference": "CASH-SLIP-001",
            },
        )
        assert r_res.status_code == 201, r_res.text
        assert r_res.json()["verificationStatus"] == "manually_recorded_unverified"

        # Overpayment on reservation deposit rejected
        r_over = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "rcpt-res-over"},
            json={
                "category": "reservation_deposit",
                "amountVnd": 100_000,
                "paymentMethod": "cash",
            },
        )
        assert r_over.status_code == 409
        assert r_over.json()["error"]["code"] == "FINANCIAL_OBLIGATION_EXCEEDED"

        # Record 1,500,000 VND rental prepayment + 1,000,000 VND security deposit
        r_prep = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "rcpt-prep-01"},
            json={
                "category": "rental_prepayment",
                "amountVnd": 1_500_000,
                "paymentMethod": "bank_transfer",
                "evidenceReference": "VCB-MANUAL-REF-991",
            },
        )
        assert r_prep.status_code == 201
        assert r_prep.json()["verificationStatus"] == "manually_recorded_unverified"

        r_sec = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "rcpt-sec-01"},
            json={
                "category": "security_deposit",
                "amountVnd": 1_000_000,
                "paymentMethod": "bank_transfer",
                "evidenceReference": "VCB-SEC-DEP-992",
            },
        )
        assert r_sec.status_code == 201

        # 2. Staff proposes a 200,000 VND damage charge linked to the open incident
        r_prop = client.post(
            f"/api/v1/finance/orders/{order_a}/proposed-charges",
            headers=staff_a,
            json={
                "incidentId": str(incident_a),
                "chargeType": "damage_charge",
                "amountVnd": 200_000,
                "description": "Tailor hem repair estimate",
                "evidenceReference": "PHOTO-HEMS-01",
            },
        )
        assert r_prop.status_code == 201, r_prop.text
        charge_id = r_prop.json()["id"]

        # Cashier cannot decide proposed charge (403)
        assert (
            client.post(
                f"/api/v1/finance/proposed-charges/{charge_id}/decide",
                headers={**cashier_a, "Idempotency-Key": "chg-dec-cashier"},
                json={"approve": True, "decisionNotes": "Not allowed"},
            ).status_code
            == 403
        )

        # Manager approves proposed damage charge -> posts AR + Damage Revenue
        # (NEVER auto-deducts from security deposit!)
        r_dec = client.post(
            f"/api/v1/finance/proposed-charges/{charge_id}/decide",
            headers={**manager_a, "Idempotency-Key": "chg-dec-01"},
            json={"approve": True, "decisionNotes": "Approved after inspection with customer"},
        )
        assert r_dec.status_code == 200, r_dec.text
        assert r_dec.json()["status"] == "approved"
        assert r_dec.json()["journalEntryId"] is not None

        # Verify security deposit stays intact at 1,000,000 and unallocated funds do NOT
        # silently reduce outstanding AR before explicit allocation!
        s1 = client.get(f"/api/v1/finance/orders/{order_a}/summary", headers=owner_a).json()
        assert s1["securityDepositRefundableVnd"] == 1_000_000
        assert s1["approvedDamageChargesVnd"] == 200_000
        assert s1["outstandingRentalObligationVnd"] == 2_200_000
        assert s1["reservationDepositAllocatedVnd"] == 0
        assert s1["rentalPrepaymentAppliedVnd"] == 0
        assert s1["canSettle"] is False
        assert len(s1["settlementBlockers"]) >= 3

        # Attempting to settle while blockers exist -> 409 SETTLEMENT_BLOCKED
        r_settle_blocked = client.post(
            f"/api/v1/finance/orders/{order_a}/settle",
            headers=owner_a,
        )
        assert r_settle_blocked.status_code == 409
        assert r_settle_blocked.json()["error"]["code"] == "SETTLEMENT_BLOCKED"

        # 3. Refund request workflow with Separation of Duties (distinct approver)
        # Manager requests 1,000,000 security deposit refund -> cannot self-approve (403)
        r_ref_req = client.post(
            f"/api/v1/finance/orders/{order_a}/refund-requests",
            headers={**manager_a, "Idempotency-Key": "ref-req-sec-01"},
            json={
                "depositCategory": "security_deposit",
                "amountVnd": 1_000_000,
                "reason": "Gown returned; security deposit refundable in full",
            },
        )
        assert r_ref_req.status_code == 201, r_ref_req.text
        refund_id = r_ref_req.json()["id"]

        # Self-approval rejected (403 SELF_APPROVAL_NOT_ALLOWED)
        r_self = client.post(
            f"/api/v1/finance/refund-requests/{refund_id}/approve",
            headers=manager_a,
            json={"decisionNotes": "Trying to self-approve"},
        )
        assert r_self.status_code == 403
        assert r_self.json()["error"]["code"] == "SELF_APPROVAL_NOT_ALLOWED"

        # Cashier cannot approve refund (403)
        assert (
            client.post(
                f"/api/v1/finance/refund-requests/{refund_id}/approve",
                headers=cashier_a,
                json={"decisionNotes": "Cashier cannot approve"},
            ).status_code
            == 403
        )

        # Cannot record disbursement before approval (409)
        assert (
            client.post(
                f"/api/v1/finance/refund-requests/{refund_id}/record",
                headers={**cashier_a, "Idempotency-Key": "ref-rec-early"},
                json={"paymentMethod": "bank_transfer", "evidenceReference": "EARLY"},
            ).status_code
            == 409
        )

        # Distinct Owner approves refund
        r_app = client.post(
            f"/api/v1/finance/refund-requests/{refund_id}/approve",
            headers=owner_a,
            json={"decisionNotes": "Verified return inspection and deposit balance"},
        )
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "approved"

        # Cashier records refund disbursement
        r_rec = client.post(
            f"/api/v1/finance/refund-requests/{refund_id}/record",
            headers={**cashier_a, "Idempotency-Key": "ref-rec-01"},
            json={
                "paymentMethod": "bank_transfer",
                "evidenceReference": "VCB-REFUND-TRX-555",
            },
        )
        assert r_rec.status_code == 200, r_rec.text
        assert r_rec.json()["status"] == "recorded_as_refunded"
        assert r_rec.json()["journalEntryId"] is not None

        # Duplicate recording with DIFFERENT idempotency key -> 409 INVALID_STATE_TRANSITION
        r_dup_rec = client.post(
            f"/api/v1/finance/refund-requests/{refund_id}/record",
            headers={**cashier_a, "Idempotency-Key": "ref-rec-02"},
            json={"paymentMethod": "cash"},
        )
        assert r_dup_rec.status_code == 409

        # 4. Record final 200,000 VND payment for damage charge + resolve open incident
        r_final_pay = client.post(
            f"/api/v1/finance/orders/{order_a}/receipts",
            headers={**cashier_a, "Idempotency-Key": "rcpt-dmg-pay-01"},
            json={
                "category": "rental_prepayment",
                "amountVnd": 200_000,
                "paymentMethod": "cash",
                "evidenceReference": "CASH-DMG-01",
            },
        )
        assert r_final_pay.status_code == 201

        r_res_inc = client.post(
            f"/api/v1/rental-incidents/{incident_a}/resolve",
            headers=owner_a,
            json={"resolutionReason": "Tailoring completed and approved damage fee recorded."},
        )
        assert r_res_inc.status_code == 200

        # Explicitly allocate reservation deposit (500k) and apply rental prepayment (1.7M) to AR
        r_alloc_dep = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "alloc-dep-01"},
            json={
                "sourceCategory": "reservation_deposit",
                "amountVnd": 500_000,
                "reason": "Apply reservation deposit against recognized rental AR",
            },
        )
        assert r_alloc_dep.status_code == 201, r_alloc_dep.text

        r_apply_prep = client.post(
            f"/api/v1/finance/orders/{order_a}/allocations",
            headers={**owner_a, "Idempotency-Key": "apply-prep-01"},
            json={
                "sourceCategory": "rental_prepayment",
                "amountVnd": 1_700_000,
                "reason": "Apply rental prepayment against rental and approved damage AR",
            },
        )
        assert r_apply_prep.status_code == 201, r_apply_prep.text

        # Cashier cannot finalize settlement (403)
        assert (
            client.post(f"/api/v1/finance/orders/{order_a}/settle", headers=cashier_a).status_code
            == 403
        )

        # Owner finalizes settlement -> pending_settlement transitions to settled!
        r_settled = client.post(f"/api/v1/finance/orders/{order_a}/settle", headers=owner_a)
        assert r_settled.status_code == 200, r_settled.text
        final_summary = r_settled.json()
        assert final_summary["financialSettlementStatus"] == "settled"
        assert final_summary["outstandingRentalObligationVnd"] == 0
        assert final_summary["securityDepositRefundableVnd"] == 0
        assert final_summary["settlementBlockers"] == []


def test_concurrent_over_refund_and_overpayment_and_duplicate_refund_recording_protected(
    settlement_sandbox_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_id, order_id, _, emails = _seed_quoted_order(
            db,
            prefix="race-fin",
            security_deposit_vnd=1_000_000,
        )

    with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as client:
        owner = _login(client, email=emails[RoleCode.OWNER], tenant_id=tenant_id)
        manager = _login(client, email=emails[RoleCode.MANAGER], tenant_id=tenant_id)
        cashier = _login(client, email=emails[RoleCode.CASHIER], tenant_id=tenant_id)

    # A. 6 concurrent receipt requests of 600,000 VND each (different keys) against 1,000,000 cap
    def _post_sec_receipt(idx: int) -> int:
        with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as w:
            r = w.post(
                f"/api/v1/finance/orders/{order_id}/receipts",
                headers={**cashier, "Idempotency-Key": f"race-rcpt-{idx}"},
                json={
                    "category": "security_deposit",
                    "amountVnd": 600_000,
                    "paymentMethod": "cash",
                },
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        rcpt_statuses = list(pool.map(_post_sec_receipt, range(6)))

    assert rcpt_statuses.count(201) == 1
    assert rcpt_statuses.count(409) == 5

    # Top up remaining 400,000 VND so security deposit held == 1,000,000 VND
    with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as client:
        assert (
            client.post(
                f"/api/v1/finance/orders/{order_id}/receipts",
                headers={**cashier, "Idempotency-Key": "race-rcpt-topup"},
                json={
                    "category": "security_deposit",
                    "amountVnd": 400_000,
                    "paymentMethod": "cash",
                },
            ).status_code
            == 201
        )

    # B. 6 concurrent refund requests of 700,000 VND each (different keys) against 1,000,000 held
    def _post_refund_req(idx: int) -> tuple[int, str | None]:
        with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as w:
            r = w.post(
                f"/api/v1/finance/orders/{order_id}/refund-requests",
                headers={**manager, "Idempotency-Key": f"race-ref-req-{idx}"},
                json={
                    "depositCategory": "security_deposit",
                    "amountVnd": 700_000,
                    "reason": f"Concurrent refund attempt {idx}",
                },
            )
            rid = r.json().get("id") if r.status_code == 201 else None
            return r.status_code, rid

    with ThreadPoolExecutor(max_workers=6) as pool:
        req_results = list(pool.map(_post_refund_req, range(6)))

    req_statuses = [code for code, _ in req_results]
    assert req_statuses.count(201) == 1
    assert req_statuses.count(409) == 5
    winning_refund_id = next(rid for code, rid in req_results if code == 201 and rid is not None)

    # Owner approves the winning refund request
    with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as client:
        assert (
            client.post(
                f"/api/v1/finance/refund-requests/{winning_refund_id}/approve",
                headers=owner,
                json={"decisionNotes": "Approved for payout"},
            ).status_code
            == 200
        )

    # C. 4 concurrent refund recordings (different keys) on the same approved refund request
    def _record_refund(idx: int) -> int:
        with httpx.Client(base_url=settlement_sandbox_server_url, timeout=15.0) as w:
            r = w.post(
                f"/api/v1/finance/refund-requests/{winning_refund_id}/record",
                headers={**cashier, "Idempotency-Key": f"race-ref-rec-{idx}"},
                json={"paymentMethod": "bank_transfer", "evidenceReference": f"TRX-{idx}"},
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        rec_statuses = list(pool.map(_record_refund, range(4)))

    assert rec_statuses.count(200) == 1
    assert rec_statuses.count(409) == 3

    with db_session_factory() as db:
        refund_entries_count = int(
            db.scalar(
                select(func.count(FinancialJournalEntry.id)).where(
                    FinancialJournalEntry.tenant_id == tenant_id,
                    FinancialJournalEntry.operation_type == LedgerOperationType.RECORD_REFUND.value,
                )
            )
            or 0
        )
        receipts_count = int(
            db.scalar(
                select(func.count(FinancialManualReceipt.id)).where(
                    FinancialManualReceipt.tenant_id == tenant_id
                )
            )
            or 0
        )
        refund_reqs_count = int(
            db.scalar(
                select(func.count(FinancialRefundRequest.id)).where(
                    FinancialRefundRequest.tenant_id == tenant_id
                )
            )
            or 0
        )
        assert refund_entries_count == 1
        assert receipts_count == 2  # 600k + 400k
        assert refund_reqs_count == 1


def test_production_env_fails_closed_even_if_sandbox_flags_enabled(
    production_fail_closed_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_id, order_id, _, emails = _seed_quoted_order(db, prefix="prod-guard")

    with httpx.Client(base_url=production_fail_closed_server_url, timeout=15.0) as client:
        owner = _login(client, email=emails[RoleCode.OWNER], tenant_id=tenant_id)
        r_rcpt = client.post(
            f"/api/v1/finance/orders/{order_id}/receipts",
            headers={**owner, "Idempotency-Key": "prod-blocked-01"},
            json={
                "category": "security_deposit",
                "amountVnd": 100_000,
                "paymentMethod": "cash",
            },
        )
        assert r_rcpt.status_code == 409
        assert r_rcpt.json()["error"]["code"] == "FINANCE_WORKFLOW_DISABLED"

        r_settle = client.post(f"/api/v1/finance/orders/{order_id}/settle", headers=owner)
        assert r_settle.status_code == 409
        assert r_settle.json()["error"]["code"] == "FINANCE_WORKFLOW_DISABLED"


def test_p6b_fresh_migration_0001_to_0015_and_downgrade() -> None:
    with PostgresContainer("postgres:16-alpine") as container:
        db_url = normalize_postgres_url(container.get_connection_url())
        run_alembic_upgrade(db_url, "head")
        run_alembic_downgrade(db_url, "20261227_0013")
        run_alembic_upgrade(db_url, "head")
