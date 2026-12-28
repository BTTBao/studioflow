from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.finance.models import FinancialJournalEntry
from app.modules.identity.service import create_user
from app.modules.notifications.models import NotificationEventType, NotificationOutboxEvent
from app.modules.rbac.constants import RoleCode
from app.modules.rental.models import (
    AssetReservation,
    RentalOrder,
    RentalOrderStatus,
    Tenant,
)
from app.modules.tenancy.service import create_tenant_membership

TEST_JWT_SECRET = "c4-rental-inquiries-jwt-secret-key-minimum-32-chars"
TEST_PASSWORD = "C4InquiryPass#2026!"


def _seed_tenant(db: Session, *, name: str, prefix: str) -> UUID:
    tenant = Tenant(id=uuid4(), name=name)
    db.add(tenant)
    db.flush()
    for role in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        u = create_user(
            db,
            email=f"{prefix}-{role.value}@studioflow.vn",
            full_name=f"{name} {role.value.title()}",
            plain_password=TEST_PASSWORD,
        )
        create_tenant_membership(db, tenant_id=tenant.id, user_id=u.id, role_code=role)
    db.commit()
    return tenant.id


def _login(client: TestClient, email: str, tenant_id: UUID) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert res.status_code == 200, res.text
    return {
        "Authorization": f"Bearer {res.json()['accessToken']}",
        "X-Tenant-Id": str(tenant_id),
    }


def test_c4_rental_inquiries_validation_concurrency_availability_and_safety_gates(
    migrated_database_url: str,
    clean_db: None,
    tmp_path,
) -> None:
    """Prove public rental inquiry lifecycle, abuse protection, availability & atomic conversion."""
    _ = clean_db
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        PUBLIC_INQUIRY_RATE_LIMIT_PER_MINUTE=50,
    )
    app = create_app(settings)
    SessionLocal: sessionmaker[Session] = app.state.session_factory

    with SessionLocal() as db:
        tenant_a = _seed_tenant(db, name="Maison Bridal Rent", prefix="c4ra")
        tenant_b = _seed_tenant(db, name="Studio Rival B", prefix="c4rb")

    with TestClient(app) as client:
        owner_a = _login(client, "c4ra-owner@studioflow.vn", tenant_a)
        staff_a = _login(client, "c4ra-staff@studioflow.vn", tenant_a)
        cashier_a = _login(client, "c4ra-cashier@studioflow.vn", tenant_a)
        owner_b = _login(client, "c4rb-owner@studioflow.vn", tenant_b)

        # Publish Studio A & Studio B
        for hdr, slug, name in (
            (owner_a, "maison-bridal-rent", "Maison Bridal Rent"),
            (owner_b, "studio-rival-b", "Studio Rival B"),
        ):
            assert (
                client.put(
                    "/api/v1/public-site/profile",
                    headers=hdr,
                    json={"slug": slug, "displayName": name, "socialLinks": {}},
                ).status_code
                == 200
            )
            assert client.post("/api/v1/public-site/publish", headers=hdr).status_code == 200

        # Setup Product, Variants, Physical Assets (one free, one reserved/blocked) on Tenant A
        cat = client.post(
            "/api/v1/catalog/categories",
            headers=owner_a,
            json={"name": "Áo dài", "slug": "ao-dai"},
        ).json()
        prod = client.post(
            "/api/v1/catalog/products",
            headers=owner_a,
            json={
                "sku": "AD-C4-01",
                "name": "Áo Dài Lụa Kem Ngọc Trai",
                "categoryId": cat["id"],
            },
        ).json()
        var_s = client.post(
            "/api/v1/catalog/variants",
            headers=owner_a,
            json={
                "productId": prod["id"],
                "variantCode": "AD-C4-01-S",
                "sizeLabel": "S",
                "color": "Kem",
            },
        ).json()
        asset_free = client.post(
            "/api/v1/rental/assets",
            headers=owner_a,
            json={"variantId": var_s["id"], "assetCode": "AD-C4-FREE-01", "sizeLabel": "S"},
        ).json()
        asset_busy = client.post(
            "/api/v1/rental/assets",
            headers=owner_a,
            json={"variantId": var_s["id"], "assetCode": "AD-C4-BUSY-02", "sizeLabel": "S"},
        ).json()

        # Publish costume on Tenant A
        assert (
            client.put(
                f"/api/v1/public-site/costumes/{prod['id']}",
                headers=owner_a,
                json={
                    "publicSlug": "ao-dai-lua-kem",
                    "isPublished": True,
                    "showReferencePrice": True,
                    "referencePriceVnd": 2800000,
                },
            ).status_code
            == 200
        )

        # Put asset_busy into an active reservation overlapping the requested dates!
        start_d = date.today() + timedelta(days=10)
        end_d = start_d + timedelta(days=2)
        res_start = datetime.now(UTC) + timedelta(days=10)
        res_end = res_start + timedelta(days=2)
        assert (
            client.post(
                "/api/v1/rental/reservations",
                headers=owner_a,
                json={
                    "assetId": asset_busy["id"],
                    "startsAt": res_start.isoformat(),
                    "endsAt": res_end.isoformat(),
                },
            ).status_code
            == 201
        )

        # Validation failures: past date, invalid size, cross-tenant slug, honeypot
        assert (
            client.post(
                "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
                json={
                    "items": [{"costumeSlug": "ao-dai-lua-kem", "preferredSizeLabel": "S"}],
                    "requestedStartDate": (date.today() - timedelta(days=1)).isoformat(),
                    "requestedEndDate": date.today().isoformat(),
                    "customerName": "Trần Lan Anh",
                    "customerPhone": "0909111222",
                    "privacyConsentAccepted": True,
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
                json={
                    "items": [{"costumeSlug": "ao-dai-lua-kem", "preferredSizeLabel": "XXXL"}],
                    "requestedStartDate": start_d.isoformat(),
                    "requestedEndDate": end_d.isoformat(),
                    "customerName": "Trần Lan Anh",
                    "customerPhone": "0909111222",
                    "privacyConsentAccepted": True,
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/public/studios/studio-rival-b/rental-inquiries",
                json={
                    "items": [{"costumeSlug": "ao-dai-lua-kem", "preferredSizeLabel": "S"}],
                    "requestedStartDate": start_d.isoformat(),
                    "requestedEndDate": end_d.isoformat(),
                    "customerName": "Trần Lan Anh",
                    "customerPhone": "0909111222",
                    "privacyConsentAccepted": True,
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
                json={
                    "items": [{"costumeSlug": "ao-dai-lua-kem", "preferredSizeLabel": "S"}],
                    "requestedStartDate": start_d.isoformat(),
                    "requestedEndDate": end_d.isoformat(),
                    "customerName": "Bot Spam",
                    "customerPhone": "0909111222",
                    "privacyConsentAccepted": True,
                    "website": "https://spam.example",
                },
            ).status_code
            == 422
        )

        # Valid anonymous submission + idempotent replay + duplicate rejection
        valid_payload = {
            "items": [
                {
                    "costumeSlug": "ao-dai-lua-kem",
                    "preferredSizeLabel": "S",
                    "preferredColor": "Kem",
                    "quantity": 1,
                }
            ],
            "requestedStartDate": start_d.isoformat(),
            "requestedEndDate": end_d.isoformat(),
            "customerName": "Nguyễn Minh Châu",
            "customerPhone": "0908 777 666",
            "customerEmail": "minhchau.private@example.com",
            "customerNotes": "Mình muốn thử đồ trước ngày ăn hỏi.",
            "privacyConsentAccepted": True,
        }
        sub1 = client.post(
            "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
            headers={"Idempotency-Key": "c4-idem-001"},
            json=valid_payload,
        )
        assert sub1.status_code == 201, sub1.text
        # Receipt MUST be strictly PII-free!
        assert "0908" not in sub1.text
        assert "minhchau.private@example.com" not in sub1.text
        assert "AD-C4-FREE-01" not in sub1.text
        inq_code = sub1.json()["inquiryCode"]
        assert inq_code.startswith("RINQ-")

        # Same idempotency key -> 200 replay with identical inquiryCode
        sub_replay = client.post(
            "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
            headers={"Idempotency-Key": "c4-idem-001"},
            json=valid_payload,
        )
        assert sub_replay.status_code == 200
        assert sub_replay.json()["inquiryCode"] == inq_code

        # Same key with different payload -> 409 IDEMPOTENCY_CONFLICT
        bad_replay = client.post(
            "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
            headers={"Idempotency-Key": "c4-idem-001"},
            json={**valid_payload, "customerName": "Tên Khác"},
        )
        assert bad_replay.status_code == 409

        # Different key within 10 min duplicate window -> 409 DUPLICATE_INQUIRY
        dup_res = client.post(
            "/api/v1/public/studios/maison-bridal-rent/rental-inquiries",
            headers={"Idempotency-Key": "c4-idem-different"},
            json=valid_payload,
        )
        assert dup_res.status_code == 409

        # Verify ZERO new reservations, ZERO orders, ZERO financial entries, 1 outbox notification!
        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count(AssetReservation.id)).where(
                        AssetReservation.tenant_id == tenant_a
                    )
                )
                == 1  # only the pre-seeded busy reservation!
            )
            assert (
                db.scalar(
                    select(func.count(RentalOrder.id)).where(RentalOrder.tenant_id == tenant_a)
                )
                == 0
            )
            assert (
                db.scalar(
                    select(func.count(FinancialJournalEntry.id)).where(
                        FinancialJournalEntry.tenant_id == tenant_a
                    )
                )
                == 0
            )
            notif_cnt = db.scalar(
                select(func.count(NotificationOutboxEvent.id)).where(
                    NotificationOutboxEvent.tenant_id == tenant_a,
                    NotificationOutboxEvent.event_type
                    == NotificationEventType.PUBLIC_RENTAL_INQUIRY_RECEIVED.value,
                )
            )
            assert notif_cnt == 1

        # RBAC: Cashier denied (403); Tenant B isolated (0 items / 404)
        assert client.get("/api/v1/rental/inquiries", headers=cashier_a).status_code == 403
        assert client.get("/api/v1/rental/inquiries", headers=owner_b).json()["total"] == 0

        # Staff reviews inquiry & inspects real candidate physical asset availability
        lst = client.get("/api/v1/rental/inquiries", headers=staff_a).json()
        assert lst["total"] == 1
        inq_id = lst["items"][0]["id"]
        assert client.get(f"/api/v1/rental/inquiries/{inq_id}", headers=owner_b).status_code == 404

        detail = client.get(f"/api/v1/rental/inquiries/{inq_id}", headers=staff_a).json()
        by_code = {a["assetCode"]: a for a in detail["candidateAssets"]}
        assert by_code["AD-C4-FREE-01"]["isAvailableForWindow"] is True
        assert by_code["AD-C4-BUSY-02"]["isAvailableForWindow"] is False
        assert "giữ chỗ" in (by_code["AD-C4-BUSY-02"]["unavailableReason"] or "")

        # Update status to contacting
        upd = client.patch(
            f"/api/v1/rental/inquiries/{inq_id}",
            headers=staff_a,
            json={
                "expectedVersion": detail["version"],
                "status": "contacting",
                "consultationNotes": "Đã tư vấn khách thử đồ size S.",
            },
        )
        assert upd.status_code == 200
        inq_ver = upd.json()["version"]

        # 6-way CROSS-KEY concurrent conversion race -> EXACTLY ONE draft RentalOrder created!
        def _race_convert(idx: int) -> int:
            with TestClient(app) as tc:
                r = tc.post(
                    f"/api/v1/rental/inquiries/{inq_id}/convert-to-draft-order",
                    headers={**staff_a, "Idempotency-Key": f"c4-conv-race-{idx}"},
                    json={
                        "expectedVersion": inq_ver,
                        "startsAt": res_start.isoformat(),
                        "endsAt": res_end.isoformat(),
                        "assetIds": [asset_free["id"]],
                        "notes": "Tạo đơn thuê nháp từ tư vấn",
                    },
                )
                return r.status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(_race_convert, range(6)))

        assert statuses.count(200) == 1
        assert all(s in (200, 409) for s in statuses)

        # Verify EXACTLY 1 DRAFT RentalOrder, ZERO new AssetReservations, ZERO financial ledger!
        with SessionLocal() as db:
            orders = list(
                db.scalars(select(RentalOrder).where(RentalOrder.tenant_id == tenant_a))
            )
            assert len(orders) == 1
            assert orders[0].status == RentalOrderStatus.DRAFT.value
            assert orders[0].order_code == f"RO-{inq_code}"
            assert (
                db.scalar(
                    select(func.count(AssetReservation.id)).where(
                        AssetReservation.tenant_id == tenant_a
                    )
                )
                == 1
            )
            assert (
                db.scalar(
                    select(func.count(FinancialJournalEntry.id)).where(
                        FinancialJournalEntry.tenant_id == tenant_a
                    )
                )
                == 0
            )


def test_c4_rental_inquiry_rate_limit_and_migration_0031_roundtrip(
    migrated_database_url: str,
    clean_db: None,
    tmp_path,
) -> None:
    _ = clean_db
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        PHOTO_STORAGE_LOCAL_DIR=str(tmp_path / "storage"),
        PUBLIC_INQUIRY_RATE_LIMIT_PER_MINUTE=3,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        for _ in range(3):
            client.post(
                "/api/v1/public/studios/nonexistent-studio/rental-inquiries",
                json={
                    "items": [{"costumeSlug": "ao-dai"}],
                    "requestedStartDate": (date.today() + timedelta(days=3)).isoformat(),
                    "requestedEndDate": (date.today() + timedelta(days=4)).isoformat(),
                    "customerName": "Test User",
                    "customerPhone": "0909123456",
                    "privacyConsentAccepted": True,
                },
            )
        third = client.post(
            "/api/v1/public/studios/nonexistent-studio/rental-inquiries",
            json={
                "items": [{"costumeSlug": "ao-dai"}],
                "requestedStartDate": (date.today() + timedelta(days=3)).isoformat(),
                "requestedEndDate": (date.today() + timedelta(days=4)).isoformat(),
                "customerName": "Test User",
                "customerPhone": "0909123456",
                "privacyConsentAccepted": True,
            },
        )
        assert third.status_code == 429

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(alembic_cfg, "20261228_0030")
    command.upgrade(alembic_cfg, "head")
