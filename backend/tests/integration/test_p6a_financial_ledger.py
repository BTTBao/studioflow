from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.modules.catalog.models import Customer
from app.modules.finance.models import (
    FinancialAccountCode,
    FinancialCategory,
    FinancialIdempotencyRecord,
    FinancialIdempotencyStatus,
    FinancialJournalEntry,
    LedgerDirection,
    LedgerOperationType,
    PaymentVerificationStatus,
)
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import RentalOrder, RentalOrderStatus, Tenant
from app.modules.tenancy.service import create_tenant_membership
from tests.conftest import (
    TEST_JWT_SECRET,
    _run_uvicorn_server,
    run_alembic_downgrade,
    run_alembic_upgrade,
)


@pytest.fixture(scope="module")
def finance_sandbox_server_url(migrated_database_url: str) -> Iterator[str]:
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
    )
    yield from _run_uvicorn_server(settings, include_phase0_spike_router=False)


def _login_headers(
    client: httpx.Client,
    *,
    email: str,
    password: str,
    tenant_id: UUID,
) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["accessToken"]
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": str(tenant_id)}


def _seed_studio_and_order(
    db: Session,
    *,
    prefix: str,
) -> tuple[UUID, UUID, dict[RoleCode, str]]:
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
            plain_password="LedgerPass#2026!",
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
        phone="0901234567",
    )
    db.add(customer)
    db.flush()

    now = datetime.now(UTC)
    order = RentalOrder(
        id=uuid4(),
        tenant_id=tenant.id,
        customer_id=customer.id,
        order_code=f"ORD-{prefix.upper()}-001",
        status=RentalOrderStatus.CONFIRMED.value,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=3),
        created_by_user_id=owner_id,
    )
    db.add(order)
    db.commit()
    return tenant.id, order.id, emails


def _deposit_payload(order_id: UUID, amount_vnd: int = 500_000) -> dict[str, object]:
    return {
        "orderId": str(order_id),
        "operationType": LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT.value,
        "businessReference": f"RCPT-{order_id.hex[:6]}",
        "verificationStatus": PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED.value,
        "description": "Manual security deposit recorded at studio desk",
        "lines": [
            {
                "accountCode": FinancialAccountCode.CASH_CLEARING.value,
                "direction": LedgerDirection.DEBIT.value,
                "amountVnd": amount_vnd,
                "financialCategory": FinancialCategory.SECURITY_DEPOSIT.value,
                "memo": "Cash received manually (unverified external)",
            },
            {
                "accountCode": FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value,
                "direction": LedgerDirection.CREDIT.value,
                "amountVnd": amount_vnd,
                "financialCategory": FinancialCategory.SECURITY_DEPOSIT.value,
                "memo": "Refundable security deposit liability",
            },
        ],
    }


def test_ledger_balanced_posting_idempotency_conflict_and_immutability(
    finance_sandbox_server_url: str,
    db_session_factory: sessionmaker[Session],
    db_engine: Engine,
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_a, order_a, emails_a = _seed_studio_and_order(db, prefix="fin-a")
        tenant_b, order_b, emails_b = _seed_studio_and_order(db, prefix="fin-b")

    with httpx.Client(base_url=finance_sandbox_server_url, timeout=15.0) as client:
        owner_a = _login_headers(
            client, email=emails_a[RoleCode.OWNER], password="LedgerPass#2026!", tenant_id=tenant_a
        )
        staff_a = _login_headers(
            client, email=emails_a[RoleCode.STAFF], password="LedgerPass#2026!", tenant_id=tenant_a
        )
        cashier_a = _login_headers(
            client,
            email=emails_a[RoleCode.CASHIER],
            password="LedgerPass#2026!",
            tenant_id=tenant_a,
        )
        owner_b = _login_headers(
            client, email=emails_b[RoleCode.OWNER], password="LedgerPass#2026!", tenant_id=tenant_b
        )

        # RBAC: Staff cannot read ledger or post entries
        assert client.get("/api/v1/finance/accounts", headers=staff_a).status_code == 403
        assert (
            client.post(
                "/api/v1/finance/journal-entries",
                headers={**staff_a, "Idempotency-Key": "staff-denied-01"},
                json=_deposit_payload(order_a),
            ).status_code
            == 403
        )

        # Unbalanced entry rejected with 422
        unbalanced = _deposit_payload(order_a, 500_000)
        lines = unbalanced["lines"]
        assert isinstance(lines, list)
        lines[1]["amountVnd"] = 400_000
        resp_unbal = client.post(
            "/api/v1/finance/journal-entries",
            headers={**cashier_a, "Idempotency-Key": "unbal-01"},
            json=unbalanced,
        )
        assert resp_unbal.status_code == 422
        assert resp_unbal.json()["error"]["code"] == "LEDGER_UNBALANCED"

        # Valid balanced posting by Cashier (manually_recorded_unverified)
        payload = _deposit_payload(order_a, 500_000)
        resp_1 = client.post(
            "/api/v1/finance/journal-entries",
            headers={**cashier_a, "Idempotency-Key": "dep-key-001"},
            json=payload,
        )
        assert resp_1.status_code == 201, resp_1.text
        entry_1 = resp_1.json()
        assert entry_1["totalDebitVnd"] == 500_000
        assert entry_1["totalCreditVnd"] == 500_000
        assert entry_1["verificationStatus"] == "manually_recorded_unverified"
        assert len(entry_1["lines"]) == 2

        # Duplicate idempotency key + identical payload -> replays same entry without duplicate
        resp_replay = client.post(
            "/api/v1/finance/journal-entries",
            headers={**cashier_a, "Idempotency-Key": "dep-key-001"},
            json=payload,
        )
        assert resp_replay.status_code == 201
        assert resp_replay.json()["id"] == entry_1["id"]

        # Same idempotency key + different payload -> 409 IDEMPOTENCY_KEY_CONFLICT
        resp_conflict = client.post(
            "/api/v1/finance/journal-entries",
            headers={**cashier_a, "Idempotency-Key": "dep-key-001"},
            json=_deposit_payload(order_a, 600_000),
        )
        assert resp_conflict.status_code == 409
        assert resp_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

        # Cross-tenant isolation: Tenant B cannot read Tenant A's entry or post against Order A
        assert (
            client.get(
                f"/api/v1/finance/journal-entries/{entry_1['id']}",
                headers=owner_b,
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/finance/journal-entries",
                headers={**owner_b, "Idempotency-Key": "xtenant-order-01"},
                json=_deposit_payload(order_a, 100_000),
            ).status_code
            == 404
        )
        assert order_b != order_a

        # DB-level immutability: UPDATE and DELETE on posted journal entries/lines fail in Postgres
        with pytest.raises(DBAPIError), db_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE financial_journal_entries SET total_debit_vnd = 999 "
                    "WHERE id = :eid"
                ),
                {"eid": entry_1["id"]},
            )
        with pytest.raises(DBAPIError), db_engine.begin() as conn:
            conn.execute(
                text("DELETE FROM financial_journal_lines WHERE journal_entry_id = :eid"),
                {"eid": entry_1["id"]},
            )

        # Cashier cannot reverse (Owner only)
        assert (
            client.post(
                f"/api/v1/finance/journal-entries/{entry_1['id']}/reverse",
                headers={**cashier_a, "Idempotency-Key": "rev-cashier-01"},
                json={"reason": "Entered wrong amount"},
            ).status_code
            == 403
        )

        # Owner posts balanced reversal; original stays untouched; double reversal rejected
        resp_rev = client.post(
            f"/api/v1/finance/journal-entries/{entry_1['id']}/reverse",
            headers={**owner_a, "Idempotency-Key": "rev-owner-01"},
            json={"reason": "Duplicate counter cash receipt entry"},
        )
        assert resp_rev.status_code == 201, resp_rev.text
        rev_data = resp_rev.json()
        assert rev_data["originalEntryId"] == entry_1["id"]
        assert rev_data["reversalEntry"]["totalDebitVnd"] == 500_000
        assert rev_data["reversalEntry"]["totalCreditVnd"] == 500_000

        # Double reversal with a new idempotency key -> 409 LEDGER_REVERSAL_REJECTED
        resp_rev_2 = client.post(
            f"/api/v1/finance/journal-entries/{entry_1['id']}/reverse",
            headers={**owner_a, "Idempotency-Key": "rev-owner-02"},
            json={"reason": "Attempt second reversal"},
        )
        assert resp_rev_2.status_code == 409
        assert resp_rev_2.json()["error"]["code"] == "LEDGER_REVERSAL_REJECTED"


def test_ledger_reversal_blocked_when_partially_refunded_and_abandoned_idempotency_recovery(
    finance_sandbox_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_id, order_id, emails = _seed_studio_and_order(db, prefix="revneg")

    with httpx.Client(base_url=finance_sandbox_server_url, timeout=15.0) as client:
        owner = _login_headers(
            client, email=emails[RoleCode.OWNER], password="LedgerPass#2026!", tenant_id=tenant_id
        )

        # 1. Record 1,000,000 VND security deposit
        r_dep = client.post(
            "/api/v1/finance/journal-entries",
            headers={**owner, "Idempotency-Key": "sdep-1m"},
            json=_deposit_payload(order_id, 1_000_000),
        )
        assert r_dep.status_code == 201
        dep_entry_id = r_dep.json()["id"]

        # 2. Post partial refund of 400,000 VND from security deposit liability
        r_ref = client.post(
            "/api/v1/finance/journal-entries",
            headers={**owner, "Idempotency-Key": "sref-400k"},
            json={
                "orderId": str(order_id),
                "operationType": LedgerOperationType.RECORD_REFUND.value,
                "businessReference": "REF-PARTIAL-01",
                "verificationStatus": PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED.value,
                "description": "Partial security deposit refund",
                "lines": [
                    {
                        "accountCode": FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value,
                        "direction": LedgerDirection.DEBIT.value,
                        "amountVnd": 400_000,
                        "financialCategory": FinancialCategory.REFUND.value,
                    },
                    {
                        "accountCode": FinancialAccountCode.CASH_CLEARING.value,
                        "direction": LedgerDirection.CREDIT.value,
                        "amountVnd": 400_000,
                        "financialCategory": FinancialCategory.REFUND.value,
                    },
                ],
            },
        )
        assert r_ref.status_code == 201

        # 3. Attempting to reverse the full 1,000,000 deposit would yield -400,000 liability -> 409!
        r_rev_fail = client.post(
            f"/api/v1/finance/journal-entries/{dep_entry_id}/reverse",
            headers={**owner, "Idempotency-Key": "rev-neg-01"},
            json={"reason": "Should fail due to partial refund"},
        )
        assert r_rev_fail.status_code == 409
        assert r_rev_fail.json()["error"]["code"] == "LEDGER_REVERSAL_REJECTED"

        # 4. Simulate an expired abandoned 'processing' idempotency record and verify recovery!
        abandoned_payload = _deposit_payload(order_id, 250_000)
        with db_session_factory() as db:
            from app.modules.finance.ledger_service import compute_request_fingerprint

            owner_user_id = db.scalar(
                select(FinancialJournalEntry.posted_by_user_id).where(
                    FinancialJournalEntry.id == UUID(dep_entry_id)
                )
            )
            assert owner_user_id is not None
            manual_unverified = PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED.value
            fp = compute_request_fingerprint(
                {
                    "order_id": str(order_id),
                    "operation_type": LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT.value,
                    "business_reference": abandoned_payload["businessReference"],
                    "verification_status": manual_unverified,
                    "description": abandoned_payload["description"],
                    "lines": [
                        {
                            "account_code": FinancialAccountCode.CASH_CLEARING.value,
                            "direction": LedgerDirection.DEBIT.value,
                            "amount_vnd": 250_000,
                            "financial_category": FinancialCategory.SECURITY_DEPOSIT.value,
                            "memo": "Cash received manually (unverified external)",
                        },
                        {
                            "account_code": FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value,
                            "direction": LedgerDirection.CREDIT.value,
                            "amount_vnd": 250_000,
                            "financial_category": FinancialCategory.SECURITY_DEPOSIT.value,
                            "memo": "Refundable security deposit liability",
                        },
                    ],
                }
            )
            db.add(
                FinancialIdempotencyRecord(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    operation=f"ledger.post.{LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT.value}",
                    idempotency_key="abandoned-key-01",
                    request_hash=fp,
                    status=FinancialIdempotencyStatus.PROCESSING.value,
                    actor_user_id=owner_user_id,
                    started_at=datetime.now(UTC) - timedelta(minutes=15),
                    updated_at=datetime.now(UTC) - timedelta(minutes=15),
                    expires_at=datetime.now(UTC) - timedelta(minutes=10),
                )
            )
            db.commit()

        r_recovered = client.post(
            "/api/v1/finance/journal-entries",
            headers={**owner, "Idempotency-Key": "abandoned-key-01"},
            json=abandoned_payload,
        )
        assert r_recovered.status_code == 201, r_recovered.text
        assert r_recovered.json()["totalDebitVnd"] == 250_000


def test_ledger_concurrent_same_idempotency_key_posts_exactly_once(
    finance_sandbox_server_url: str,
    db_session_factory: sessionmaker[Session],
    clean_db: None,
) -> None:
    with db_session_factory() as db:
        tenant_id, order_id, emails = _seed_studio_and_order(db, prefix="conc-idem")

    with httpx.Client(base_url=finance_sandbox_server_url, timeout=15.0) as client:
        owner = _login_headers(
            client, email=emails[RoleCode.OWNER], password="LedgerPass#2026!", tenant_id=tenant_id
        )

    payload = _deposit_payload(order_id, 750_000)

    def _fire(_idx: int) -> tuple[int, str | None]:
        with httpx.Client(base_url=finance_sandbox_server_url, timeout=15.0) as worker:
            r = worker.post(
                "/api/v1/finance/journal-entries",
                headers={**owner, "Idempotency-Key": "conc-ledger-key-01"},
                json=payload,
            )
            entry_id = r.json().get("id") if r.status_code == 201 else None
            return r.status_code, entry_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_fire, range(8)))

    entry_ids = {eid for code, eid in results if code == 201 and eid is not None}
    assert len(entry_ids) == 1
    assert all(code in (201, 409) for code, _ in results)

    with db_session_factory() as db:
        count = int(
            db.scalar(
                select(func.count(FinancialJournalEntry.id)).where(
                    FinancialJournalEntry.tenant_id == tenant_id
                )
            )
            or 0
        )
        assert count == 1


def test_ledger_default_app_blocks_mutations_when_sandbox_disabled(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_id, order_id, emails = _seed_studio_and_order(db, prefix="gate-off")

    owner = _login_headers(
        http_client,
        email=emails[RoleCode.OWNER],
        password="LedgerPass#2026!",
        tenant_id=tenant_id,
    )
    resp = http_client.post(
        "/api/v1/finance/journal-entries",
        headers={**owner, "Idempotency-Key": "blocked-default-01"},
        json=_deposit_payload(order_id, 200_000),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "FINANCE_WORKFLOW_DISABLED"


def test_p6a_fresh_migration_upgrade_and_downgrade() -> None:
    with PostgresContainer("postgres:16-alpine") as container:
        db_url = normalize_postgres_url(container.get_connection_url())
        run_alembic_upgrade(db_url, "20261227_0014")
        run_alembic_downgrade(db_url, "20261227_0013")
        run_alembic_upgrade(db_url, "20261227_0014")
