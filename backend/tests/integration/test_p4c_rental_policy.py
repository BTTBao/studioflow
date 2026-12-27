from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.models import Customer
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import AssetReservation, RentalPolicyVersion, Tenant
from app.modules.tenancy.service import create_tenant_membership


def _seed_studio(
    session_factory: sessionmaker[Session],
    *,
    name: str,
    prefix: str,
) -> UUID:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=name)
        db.add(tenant)
        db.commit()
        tenant_id = tenant.id

    with session_factory() as db:
        for role_code in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
            user = create_user(
                db,
                email=f"{prefix}-{role_code.value}@policy.vn",
                full_name=f"{name} {role_code.value}",
                plain_password="PolicyPassword#2026",
            )
            create_tenant_membership(
                db, tenant_id=tenant_id, user_id=user.id, role_code=role_code
            )
        db.add(
            Customer(
                id=uuid4(),
                tenant_id=tenant_id,
                full_name=f"{name} Customer",
                phone="0901112222",
            )
        )
        db.commit()
    return tenant_id


def _login_headers(client: httpx.Client, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "PolicyPassword#2026"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['accessToken']}"}


def test_p4c_rental_policy_versioning_immutability_quote_preview_and_isolation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    tenant_a = _seed_studio(db_session_factory, name="Studio Policy A", prefix="pol-a")
    _tenant_b = _seed_studio(db_session_factory, name="Studio Policy B", prefix="pol-b")

    owner_a = _login_headers(http_client, "pol-a-owner@policy.vn")
    manager_a = _login_headers(http_client, "pol-a-manager@policy.vn")
    staff_a = _login_headers(http_client, "pol-a-staff@policy.vn")
    cashier_a = _login_headers(http_client, "pol-a-cashier@policy.vn")
    owner_b = _login_headers(http_client, "pol-b-owner@policy.vn")

    # 1. Manager/Staff/Cashier cannot create or publish policies (403)
    for forbidden_hdr in (manager_a, staff_a, cashier_a):
        assert (
            http_client.post(
                "/api/v1/rental-policies/drafts",
                json={"title": "Unauthorized Policy"},
                headers=forbidden_hdr,
            ).status_code
            == 403
        )

    # 2. Validation rejects invalid percentages and negative amounts
    assert (
        http_client.post(
            "/api/v1/rental-policies/drafts",
            json={
                "title": "Bad %",
                "reservationDepositMode": "percentage",
                "reservationDepositPercent": "150.00",
            },
            headers=owner_a,
        ).status_code
        == 422
    )
    assert (
        http_client.post(
            "/api/v1/rental-policies/drafts",
            json={
                "title": "Negative VND",
                "securityDepositMode": "fixed",
                "securityDepositFixedVnd": -100,
            },
            headers=owner_a,
        ).status_code
        == 422
    )

    # 3. Owner A creates draft v1, edits it, and publishes v1
    v1_draft = http_client.post(
        "/api/v1/rental-policies/drafts",
        json={
            "title": "Studio A Standard v1",
            "pricingMode": "per_day",
            "durationRoundingRule": "ceiling_24h_block",
            "reservationDepositMode": "percentage",
            "reservationDepositPercent": "30.00",
            "securityDepositMode": "fixed",
            "securityDepositFixedVnd": 500000,
            "rentalPrepaymentMode": "full_at_handover",
        },
        headers=owner_a,
    )
    assert v1_draft.status_code == 201, v1_draft.text
    v1_id = v1_draft.json()["id"]
    assert v1_draft.json()["status"] == "draft"

    v1_edited = http_client.patch(
        f"/api/v1/rental-policies/drafts/{v1_id}",
        json={"title": "Studio A Bridal v1"},
        headers=owner_a,
    )
    assert v1_edited.status_code == 200
    assert v1_edited.json()["title"] == "Studio A Bridal v1"

    # Manager cannot publish v1 (403)
    assert (
        http_client.post(
            f"/api/v1/rental-policies/drafts/{v1_id}/publish",
            headers=manager_a,
        ).status_code
        == 403
    )

    # Owner A publishes v1
    v1_pub = http_client.post(
        f"/api/v1/rental-policies/drafts/{v1_id}/publish",
        headers=owner_a,
    )
    assert v1_pub.status_code == 200, v1_pub.text
    assert v1_pub.json()["status"] == "published"

    # 4. Published version is STRICTLY IMMUTABLE (409 on PATCH)
    immut = http_client.patch(
        f"/api/v1/rental-policies/drafts/{v1_id}",
        json={"title": "Mutated In Place"},
        headers=owner_a,
    )
    assert immut.status_code == 409

    # 5. Tenant B is completely unaffected by Tenant A's published policy
    cur_b = http_client.get("/api/v1/rental-policies/current", headers=owner_b)
    assert cur_b.status_code == 200
    assert cur_b.json()["hasPublishedPolicy"] is False
    assert cur_b.json()["policy"] is None

    # Tenant B cannot quote using Tenant A's policy version ID
    cross_quote = http_client.post(
        "/api/v1/rental-policies/quotes/preview",
        json={
            "policyVersionId": v1_id,
            "startsAt": "2027-05-01T09:00:00+07:00",
            "endsAt": "2027-05-03T09:00:00+07:00",
            "items": [{"label": "Gown", "unitRateVnd": 1000000, "assetDeclaredValueVnd": 0}],
        },
        headers=owner_b,
    )
    assert cross_quote.status_code == 404

    # 6. Historical draft order created under v1 retains v1 snapshot even after v2 is published
    with db_session_factory() as db:
        customer_a_id = str(
            db.execute(select(Customer.id).where(Customer.tenant_id == tenant_a)).scalar_one()
        )
    order_res = http_client.post(
        "/api/v1/rental-orders",
        json={
            "customerId": customer_a_id,
            "orderCode": "ORD-POL-V1",
            "startsAt": "2027-05-01T09:00:00+07:00",
            "endsAt": "2027-05-03T10:00:00+07:00",
        },
        headers=staff_a,
    )
    assert order_res.status_code == 201, order_res.text
    order_id = order_res.json()["id"]
    assert order_res.json()["policyVersionId"] == v1_id
    assert order_res.json()["policySnapshot"]["versionNumber"] == 1

    # Publishing v2 retires v1, does NOT change ORD-POL-V1's snapshot, and does NOT unlock confirm!
    v2_draft = http_client.post(
        "/api/v1/rental-policies/drafts",
        json={
            "title": "Studio A Bridal v2",
            "pricingMode": "per_day",
            "durationRoundingRule": "ceiling_24h_block",
            "reservationDepositMode": "fixed",
            "reservationDepositFixedVnd": 800000,
            "securityDepositMode": "percentage_asset_value",
            "securityDepositPercent": "20.00",
            "rentalPrepaymentMode": "full_at_handover",
        },
        headers=owner_a,
    )
    assert v2_draft.status_code == 201
    v2_id = v2_draft.json()["id"]
    v2_pub = http_client.post(
        f"/api/v1/rental-policies/drafts/{v2_id}/publish",
        headers=owner_a,
    )
    assert v2_pub.status_code == 200 and v2_pub.json()["status"] == "published"

    # Historical order STILL references v1 snapshot
    fetched_order = http_client.get(f"/api/v1/rental-orders/{order_id}", headers=staff_a)
    assert fetched_order.status_code == 200
    assert fetched_order.json()["policyVersionId"] == v1_id
    assert fetched_order.json()["policySnapshot"]["title"] == "Studio A Bridal v1"

    # Confirmation policy gate MUST STILL be blocked (409 CONFIRMATION_POLICY_NOT_APPROVED)
    confirm_attempt = http_client.post(
        f"/api/v1/rental-orders/{order_id}/confirm",
        json={"expectedVersion": 1},
        headers=owner_a,
    )
    assert confirm_attempt.status_code == 409
    assert confirm_attempt.json()["error"]["code"] == "CONFIRMATION_POLICY_NOT_APPROVED"

    # 7. Exact VND Quote Preview creates ZERO reservations / financial movements
    quote_res = http_client.post(
        "/api/v1/rental-policies/quotes/preview",
        json={
            "policyVersionId": v2_id,
            "startsAt": "2027-05-01T09:00:00+07:00",
            "endsAt": "2027-05-03T10:00:00+07:00",  # 49h -> 3 billable days
            "items": [
                {
                    "label": "Silk Gown",
                    "unitRateVnd": 1000000,
                    "assetDeclaredValueVnd": 5000000,
                    "quantity": 1,
                }
            ],
        },
        headers=cashier_a,
    )
    assert quote_res.status_code == 200, quote_res.text
    qb = quote_res.json()
    assert qb["policyVersionId"] == v2_id
    assert qb["billableUnits"] == 3
    assert qb["breakdown"]["rentalChargeVnd"] == 3_000_000
    assert qb["breakdown"]["reservationDepositVnd"] == 800_000
    assert qb["breakdown"]["rentalPrepaymentVnd"] == 2_200_000
    assert qb["breakdown"]["refundableSecurityDepositVnd"] == 1_000_000
    assert qb["breakdown"]["totalDueBeforeHandoverVnd"] == 4_000_000
    assert qb["isNonFinancialPreview"] is True
    assert qb["financialMovementCreated"] is False
    assert qb["isContractAccepted"] is False

    # Zero reservations created during quote preview
    with db_session_factory() as db:
        assert int(db.execute(select(func.count(AssetReservation.id))).scalar_one()) == 0


def test_p4c_concurrent_policy_publishes_preserve_single_published_invariant(
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Two concurrent publish requests on two drafts of the same tenant serialize safely,
    always leaving EXACTLY ONE published version in PostgreSQL."""
    tenant_id = _seed_studio(db_session_factory, name="Concurrent Policy Studio", prefix="cpol")

    with httpx.Client(base_url=live_server_url, timeout=15.0) as tmp:
        owner_hdr = _login_headers(tmp, "cpol-owner@policy.vn")
        d1 = tmp.post(
            "/api/v1/rental-policies/drafts",
            json={"title": "Concurrent Draft 1"},
            headers=owner_hdr,
        )
        d2 = tmp.post(
            "/api/v1/rental-policies/drafts",
            json={"title": "Concurrent Draft 2"},
            headers=owner_hdr,
        )
        assert d1.status_code == 201 and d2.status_code == 201
        id1, id2 = d1.json()["id"], d2.json()["id"]

    barrier = Barrier(2)

    def _publish(vid: str) -> int:
        with httpx.Client(base_url=live_server_url, timeout=15.0) as cli:
            barrier.wait()
            resp = cli.post(
                f"/api/v1/rental-policies/drafts/{vid}/publish",
                headers=owner_hdr,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_publish, id1)
        f2 = pool.submit(_publish, id2)
        statuses = [f1.result(), f2.result()]

    assert statuses == [200, 200]
    with db_session_factory() as db:
        published_count = int(
            db.execute(
                select(func.count(RentalPolicyVersion.id)).where(
                    RentalPolicyVersion.tenant_id == tenant_id,
                    RentalPolicyVersion.status == "published",
                )
            ).scalar_one()
        )
        retired_count = int(
            db.execute(
                select(func.count(RentalPolicyVersion.id)).where(
                    RentalPolicyVersion.tenant_id == tenant_id,
                    RentalPolicyVersion.status == "retired",
                )
            ).scalar_one()
        )
    assert published_count == 1
    assert retired_count == 1
