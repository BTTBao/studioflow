from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.models import Customer
from app.modules.identity.service import create_user
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import AssetReservation, RentalAsset, RentalOrderQuote, Tenant
from app.modules.tenancy.service import create_tenant_membership


def _seed_studio_with_policy_and_draft(
    http_client: httpx.Client,
    session_factory: sessionmaker[Session],
    *,
    name: str,
    prefix: str,
) -> tuple[UUID, dict[str, str], str, str, str]:
    with session_factory() as db:
        tenant = Tenant(id=uuid4(), name=name)
        db.add(tenant)
        db.commit()
        tenant_id = tenant.id

        owner = create_user(
            db,
            email=f"{prefix}-owner@quote.vn",
            full_name=f"{name} Owner",
            plain_password="QuotePassword#2026",
        )
        create_tenant_membership(
            db, tenant_id=tenant_id, user_id=owner.id, role_code=RoleCode.OWNER
        )
        customer = Customer(
            id=uuid4(), tenant_id=tenant_id, full_name="Tran Minh Chau", phone="0903334444"
        )
        asset1 = RentalAsset(id=uuid4(), tenant_id=tenant_id, asset_code=f"{prefix.upper()}-G1")
        asset2 = RentalAsset(id=uuid4(), tenant_id=tenant_id, asset_code=f"{prefix.upper()}-G2")
        db.add_all([customer, asset1, asset2])
        db.commit()
        cust_id, a1_id, a2_id = str(customer.id), str(asset1.id), str(asset2.id)

    login = http_client.post(
        "/api/v1/auth/login",
        json={"email": f"{prefix}-owner@quote.vn", "password": "QuotePassword#2026"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}

    draft_pol = http_client.post(
        "/api/v1/rental-policies/drafts",
        json={
            "title": f"{name} Policy v1",
            "pricingMode": "per_day",
            "durationRoundingRule": "ceiling_24h_block",
            "reservationDepositMode": "percentage",
            "reservationDepositPercent": "30.00",
            "securityDepositMode": "fixed",
            "securityDepositFixedVnd": 500000,
        },
        headers=headers,
    )
    assert draft_pol.status_code == 201
    policy_id = draft_pol.json()["id"]
    pub = http_client.post(
        f"/api/v1/rental-policies/drafts/{policy_id}/publish", headers=headers
    )
    assert pub.status_code == 200

    order = http_client.post(
        "/api/v1/rental-orders",
        json={
            "customerId": cust_id,
            "orderCode": f"ORD-{prefix.upper()}-01",
            "startsAt": "2027-06-01T09:00:00+07:00",
            "endsAt": "2027-06-03T09:00:00+07:00",
        },
        headers=headers,
    )
    assert order.status_code == 201
    order_id = order.json()["id"]

    add_item = http_client.post(
        f"/api/v1/rental-orders/{order_id}/items",
        json={
            "expectedVersion": 1,
            "assetId": a1_id,
            "unitPriceSnapshotAmount": "1000000.00",
        },
        headers=headers,
    )
    assert add_item.status_code == 201
    return tenant_id, headers, policy_id, order_id, a2_id


def test_p5a_quote_immutability_stale_mismatch_expiry_and_cross_tenant_rejection(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    _t_a, hdr_a, pol_a, order_a, asset_a2 = _seed_studio_with_policy_and_draft(
        http_client, db_session_factory, name="Studio Quote A", prefix="qa"
    )
    _t_b, hdr_b, _pol_b, _order_b, _asset_b2 = _seed_studio_with_policy_and_draft(
        http_client, db_session_factory, name="Studio Quote B", prefix="qb"
    )

    # 1. Generate quote v1 (2 days @ 1,000,000 = 2,000,000 VND; 30% res deposit = 600,000)
    q1 = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes",
        json={"expiresInHours": 24},
        headers=hdr_a,
    )
    assert q1.status_code == 201, q1.text
    q1_body = q1.json()
    q1_id = q1_body["id"]
    assert q1_body["quoteVersion"] == 1
    assert q1_body["rentalChargeVnd"] == 2_000_000
    assert q1_body["reservationDepositVnd"] == 600_000
    assert q1_body["refundableSecurityDepositVnd"] == 500_000
    assert q1_body["isReservation"] is False
    assert q1_body["isProofOfPayment"] is False

    # 2. Cross-tenant acceptance attempt MUST be rejected (404)
    cross_accept = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q1_id}/accept",
        json={
            "acceptedByCustomerName": "Attacker",
            "acceptanceMethod": "zalo_confirmed",
            "evidenceReference": "ZALO-SPOOF-1",
        },
        headers=hdr_b,
    )
    assert cross_accept.status_code == 404

    # 3. Version/hash mismatch MUST be rejected (409 QUOTE_MISMATCH)
    mismatch = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q1_id}/accept",
        json={
            "acceptedByCustomerName": "Tran Minh Chau",
            "acceptanceMethod": "in_studio_signature",
            "evidenceReference": "SIGN-001",
            "expectedPolicyVersionId": str(uuid4()),
        },
        headers=hdr_a,
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "QUOTE_MISMATCH"

    # 4. Edit draft order (add 2nd item) -> q1 becomes STALE (409 STALE_QUOTE)
    add2 = http_client.post(
        f"/api/v1/rental-orders/{order_a}/items",
        json={
            "expectedVersion": 2,
            "assetId": asset_a2,
            "unitPriceSnapshotAmount": "500000.00",
        },
        headers=hdr_a,
    )
    assert add2.status_code == 201

    stale_accept = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q1_id}/accept",
        json={
            "acceptedByCustomerName": "Tran Minh Chau",
            "acceptanceMethod": "in_studio_signature",
            "evidenceReference": "SIGN-002",
        },
        headers=hdr_a,
    )
    assert stale_accept.status_code == 409
    assert stale_accept.json()["error"]["code"] == "STALE_QUOTE"

    # 5. Recalculate quote v2 -> expire in DB -> rejected with 409 QUOTE_EXPIRED
    q2 = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes",
        json={"expiresInHours": 1},
        headers=hdr_a,
    )
    assert q2.status_code == 201
    q2_id = q2.json()["id"]
    assert q2.json()["quoteVersion"] == 2
    assert q2.json()["rentalChargeVnd"] == 3_000_000  # 2 days * (1M + 0.5M)

    with db_session_factory() as db:
        q2_row = db.get(RentalOrderQuote, UUID(q2_id))
        assert q2_row is not None
        q2_row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    exp_accept = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q2_id}/accept",
        json={
            "acceptedByCustomerName": "Tran Minh Chau",
            "acceptanceMethod": "zalo_confirmed",
            "evidenceReference": "ZALO-EXP-1",
        },
        headers=hdr_a,
    )
    assert exp_accept.status_code == 409
    assert exp_accept.json()["error"]["code"] == "QUOTE_EXPIRED"

    # 6. Generate quote v3 and accept with exact policy version & hash -> succeeds
    q3 = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes",
        json={"expiresInHours": 24},
        headers=hdr_a,
    )
    assert q3.status_code == 201
    q3_body = q3.json()
    q3_id = q3_body["id"]

    acc = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q3_id}/accept",
        json={
            "acceptedByCustomerName": "Tran Minh Chau",
            "acceptanceMethod": "in_studio_signature",
            "evidenceReference": "FORM-2027-0601-SIGNED",
            "expectedPolicyVersionId": pol_a,
            "expectedQuoteHash": q3_body["quoteHash"],
        },
        headers=hdr_a,
    )
    assert acc.status_code == 200, acc.text
    acc_body = acc.json()
    assert acc_body["status"] == "accepted"
    assert acc_body["acceptance"]["paymentReceivedClaimed"] is False
    assert acc_body["acceptance"]["acceptedPolicyVersionId"] == pol_a

    # 7. Already accepted quote snapshot is IMMUTABLE (re-accept rejected)
    reaccept = http_client.post(
        f"/api/v1/rental-orders/{order_a}/quotes/{q3_id}/accept",
        json={
            "acceptedByCustomerName": "Duplicate",
            "acceptanceMethod": "zalo_confirmed",
            "evidenceReference": "DUP",
        },
        headers=hdr_a,
    )
    assert reaccept.status_code == 409

    # Still ZERO inventory reservations created by quote generation or acceptance!
    with db_session_factory() as db:
        assert int(db.execute(select(func.count(AssetReservation.id))).scalar_one()) == 0
