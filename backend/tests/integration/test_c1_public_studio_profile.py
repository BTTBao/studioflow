from __future__ import annotations

from uuid import UUID

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD, create_app
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership
from tests.conftest import TEST_JWT_SECRET, run_alembic_downgrade, run_alembic_upgrade


def _seed_tenant(db: Session, *, name: str, prefix: str) -> UUID:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    for rc in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
        u = User(
            email=f"{prefix}-{rc.value}@studioflow.vn",
            full_name=f"{prefix} {rc.value.title()}",
            password_hash=hash_password("StudioPass123!"),
            is_active=True,
        )
        db.add(u)
        db.flush()
        db.add(
            TenantMembership(
                tenant_id=tenant.id,
                user_id=u.id,
                role_id=roles[rc.value].id,
                is_active=True,
            )
        )
    db.commit()
    return tenant.id


def _login(client: httpx.Client, email: str, tenant_id: UUID) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "StudioPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}", "X-Tenant-Id": str(tenant_id)}


def test_c1_profile_draft_publish_unpublish_and_isolation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_a = _seed_tenant(db, name="Maison Lụa Wedding", prefix="puba")
        tenant_b = _seed_tenant(db, name="Vân Sáng Creative", prefix="pubb")

    owner_a = _login(http_client, "puba-owner@studioflow.vn", tenant_a)
    owner_b = _login(http_client, "pubb-owner@studioflow.vn", tenant_b)

    # Configure distinct controlled branding on Tenant A and Tenant B
    br_a = http_client.patch(
        "/api/v1/tenants/current/branding",
        headers=owner_a,
        json={
            "studioName": "Maison Lụa Wedding",
            "primaryColor": "#7B6148",
            "accentColor": "#A68A6D",
            "surfaceColor": "#FAF6F0",
        },
    )
    assert br_a.status_code == 200, br_a.text
    br_b = http_client.patch(
        "/api/v1/tenants/current/branding",
        headers=owner_b,
        json={
            "studioName": "Vân Sáng Creative",
            "primaryColor": "#3C5E73",
            "accentColor": "#5E7B6A",
            "surfaceColor": "#F4F7FA",
        },
    )
    assert br_b.status_code == 200, br_b.text

    # Initial unconfigured profile returns safe default draft
    initial = http_client.get("/api/v1/public-site/profile", headers=owner_a)
    assert initial.status_code == 200, initial.text
    assert initial.json()["configured"] is False
    assert initial.json()["status"] == "draft"

    # Save draft for Tenant A
    saved_a = http_client.put(
        "/api/v1/public-site/profile",
        headers=owner_a,
        json={
            "slug": "maison-lua-wedding",
            "displayName": "Maison Lụa Wedding Atelier",
            "tagline": "Nghệ thuật ảnh cưới tinh giản vượt thời gian",
            "description": "Không gian chụp ảnh cưới ánh sáng tự nhiên tại trung tâm Sài Gòn.",
            "aboutStory": "Thành lập từ 2021, Maison Lụa kể câu chuyện bằng ánh sáng tự nhiên.",
            "contactPhone": "0901 234 567",
            "contactEmail": "hello@maisonlua.vn",
            "businessAddress": "42 Xuân Thủy, Thảo Điền, TP. Thủ Đức",
            "openingHours": "09:00 - 20:00 (Thứ 2 - Chủ nhật)",
            "socialLinks": {
                "instagram": "https://instagram.com/maisonlua.wedding",
                "facebook": "https://facebook.com/maisonlua.wedding",
                "maps": "https://maps.google.com/?q=Thao+Dien",
            },
        },
    )
    assert saved_a.status_code == 200, saved_a.text
    assert saved_a.json()["status"] == "draft"
    assert saved_a.json()["publicationVersion"] == 0

    # Draft profile MUST NOT be publicly accessible (same 404 as unknown slug)
    pub_draft = http_client.get("/api/v1/public/studios/maison-lua-wedding")
    pub_unknown = http_client.get("/api/v1/public/studios/nonexistent-studio-slug")
    assert pub_draft.status_code == 404
    assert pub_unknown.status_code == 404
    assert pub_draft.json() == pub_unknown.json()

    # Owner preview exposes draft content with strict noindex & no-store headers
    preview_a = http_client.get("/api/v1/public-site/preview", headers=owner_a)
    assert preview_a.status_code == 200, preview_a.text
    assert preview_a.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert "no-store" in preview_a.headers["cache-control"]
    assert preview_a.json()["isPreview"] is True
    assert preview_a.json()["displayName"] == "Maison Lụa Wedding Atelier"

    # Publish Tenant A -> immediately available to anonymous visitors without auth
    pub_res = http_client.post("/api/v1/public-site/publish", headers=owner_a)
    assert pub_res.status_code == 200, pub_res.text
    assert pub_res.json()["status"] == "published"
    assert pub_res.json()["publicationVersion"] == 1
    assert pub_res.json()["hasUnpublishedChanges"] is False

    live_a = http_client.get("/api/v1/public/studios/maison-lua-wedding")
    assert live_a.status_code == 200, live_a.text
    live_body = live_a.json()
    assert live_body["slug"] == "maison-lua-wedding"
    assert live_body["isPreview"] is False
    assert live_body["displayName"] == "Maison Lụa Wedding Atelier"
    assert live_body["branding"]["primaryColor"].lower() == "#7b6148"
    assert live_body["branding"]["surfaceColor"].lower() == "#faf6f0"
    assert live_body["contact"]["phone"] == "0901 234 567"
    assert "tenantId" not in live_body

    # Draft edits (including draft slug change!) MUST NOT alter live website routing until publish
    edited_draft = http_client.put(
        "/api/v1/public-site/profile",
        headers=owner_a,
        json={
            "slug": "maison-lua-draft-rename",
            "displayName": "DRAFT UNPUBLISHED TITLE",
            "tagline": "Draft tagline not live yet",
            "description": "Draft description",
            "socialLinks": {},
        },
    )
    assert edited_draft.status_code == 200, edited_draft.text
    assert edited_draft.json()["hasUnpublishedChanges"] is True
    assert edited_draft.json()["slug"] == "maison-lua-draft-rename"
    assert edited_draft.json()["publishedSlug"] == "maison-lua-wedding"

    # Old published slug continues serving v1; new draft slug returns 404 until published!
    live_still_v1 = http_client.get("/api/v1/public/studios/maison-lua-wedding")
    assert live_still_v1.status_code == 200
    assert live_still_v1.json()["displayName"] == "Maison Lụa Wedding Atelier"
    assert live_still_v1.json()["publicationVersion"] == 1
    assert http_client.get("/api/v1/public/studios/maison-lua-draft-rename").status_code == 404

    # Tenant B cannot hijack Tenant A's active published slug OR reserved draft slug
    for taken_slug in ("maison-lua-wedding", "maison-lua-draft-rename"):
        conflict_b = http_client.put(
            "/api/v1/public-site/profile",
            headers=owner_b,
            json={
                "slug": taken_slug,
                "displayName": "Hijack Attempt",
                "socialLinks": {},
            },
        )
        assert conflict_b.status_code == 409
        assert conflict_b.json()["error"]["code"] == "PUBLIC_SLUG_CONFLICT"

    # Restore Tenant A draft slug back to maison-lua-wedding for remaining checks
    assert (
        http_client.put(
            "/api/v1/public-site/profile",
            headers=owner_a,
            json={
                "slug": "maison-lua-wedding",
                "displayName": "DRAFT UNPUBLISHED TITLE",
                "socialLinks": {},
            },
        ).status_code
        == 200
    )

    # Tenant B publishes its own isolated website
    assert (
        http_client.put(
            "/api/v1/public-site/profile",
            headers=owner_b,
            json={
                "slug": "van-sang-creative",
                "displayName": "Vân Sáng Creative Studio",
                "tagline": "Ảnh chân dung & thương hiệu đương đại",
                "socialLinks": {"instagram": "https://instagram.com/vansang.studio"},
            },
        ).status_code
        == 200
    )
    assert http_client.post("/api/v1/public-site/publish", headers=owner_b).status_code == 200

    # Forged X-Tenant-Id header on public route cannot cross-contaminate resolution
    forged_req = http_client.get(
        "/api/v1/public/studios/van-sang-creative",
        headers={"X-Tenant-Id": str(tenant_a)},
    )
    assert forged_req.status_code == 200
    assert forged_req.json()["displayName"] == "Vân Sáng Creative Studio"
    assert forged_req.json()["branding"]["primaryColor"].lower() == "#3c5e73"

    # Unpublish takes Tenant A offline immediately (404)
    unpub_a = http_client.post("/api/v1/public-site/unpublish", headers=owner_a)
    assert unpub_a.status_code == 200
    assert unpub_a.json()["status"] == "unpublished"
    assert http_client.get("/api/v1/public/studios/maison-lua-wedding").status_code == 404


def test_c1_profile_rbac_and_input_security_validation(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        tenant_id = _seed_tenant(db, name="RBAC Studio", prefix="pubsec")

    owner = _login(http_client, "pubsec-owner@studioflow.vn", tenant_id)
    manager = _login(http_client, "pubsec-manager@studioflow.vn", tenant_id)
    staff = _login(http_client, "pubsec-staff@studioflow.vn", tenant_id)
    cashier = _login(http_client, "pubsec-cashier@studioflow.vn", tenant_id)

    # Unauthenticated management endpoints -> 401
    assert http_client.get("/api/v1/public-site/profile").status_code == 401
    assert http_client.post("/api/v1/public-site/publish").status_code == 401

    # Manager, Staff, Cashier cannot read, edit, preview, publish, or unpublish -> 403
    for hdrs in (manager, staff, cashier):
        assert http_client.get("/api/v1/public-site/profile", headers=hdrs).status_code == 403
        assert http_client.get("/api/v1/public-site/preview", headers=hdrs).status_code == 403
        assert http_client.post("/api/v1/public-site/publish", headers=hdrs).status_code == 403
        assert http_client.post("/api/v1/public-site/unpublish", headers=hdrs).status_code == 403
        assert (
            http_client.put(
                "/api/v1/public-site/profile",
                headers=hdrs,
                json={"slug": "rbac-test-studio", "displayName": "Nope", "socialLinks": {}},
            ).status_code
            == 403
        )

    # Reject HTML/script injection, malicious URLs, reserved slugs, and unknown social keys
    malicious_payloads = [
        {"slug": "admin", "displayName": "Reserved Slug", "socialLinks": {}},
        {"slug": "Bad_Slug!", "displayName": "Invalid Slug", "socialLinks": {}},
        {
            "slug": "clean-slug-1",
            "displayName": "<script>alert(1)</script>Studio",
            "socialLinks": {},
        },
        {
            "slug": "clean-slug-2",
            "displayName": "Safe Studio",
            "description": "<img src=x onerror=alert(1)>",
            "socialLinks": {},
        },
        {
            "slug": "clean-slug-3",
            "displayName": "Safe Studio",
            "socialLinks": {"instagram": "javascript:alert(1)"},
        },
        {
            "slug": "clean-slug-4",
            "displayName": "Safe Studio",
            "socialLinks": {"website": "http://insecure.example.com"},
        },
        {
            "slug": "clean-slug-5",
            "displayName": "Safe Studio",
            "socialLinks": {"customCss": "https://evil.example.com/inject.css"},
        },
    ]
    for bad in malicious_payloads:
        res = http_client.put("/api/v1/public-site/profile", headers=owner, json=bad)
        assert res.status_code == 422, f"Expected 422 for {bad}, got {res.status_code}: {res.text}"


def test_c1_public_site_rate_limit_and_migration_roundtrip(
    migrated_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    # Verify rate limiting on public endpoint with bounded limit=10/min
    limited_settings = Settings(
        DATABASE_URL=migrated_database_url,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        PUBLIC_SITE_RATE_LIMIT_PER_MINUTE=10,
    )
    app = create_app(settings=limited_settings, include_phase0_spike_router=False)
    with TestClient(app) as tc:
        statuses = [tc.get("/api/v1/public/studios/does-not-exist").status_code for _ in range(12)]
        assert statuses[:10] == [404] * 10
        assert 429 in statuses[10:]

    # Verify migration 20261228_0026 downgrade -> upgrade round-trip on PostgreSQL 16
    run_alembic_downgrade(migrated_database_url, "20261228_0025")
    with db_session_factory() as db:
        exists_after_down = db.execute(
            text("SELECT to_regclass('public.public_studio_profiles')")
        ).scalar_one()
        assert exists_after_down is None
    run_alembic_upgrade(migrated_database_url, EXPECTED_ALEMBIC_HEAD)
    with db_session_factory() as db:
        exists_after_up = db.execute(
            text("SELECT to_regclass('public.public_studio_profiles')")
        ).scalar_one()
        assert exists_after_up == "public_studio_profiles"
