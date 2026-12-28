from __future__ import annotations

from uuid import UUID, uuid4

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.main import EXPECTED_ALEMBIC_HEAD
from app.modules.catalog.models import Customer
from app.modules.identity.models import User
from app.modules.rbac.constants import RoleCode
from app.modules.rbac.models import Role
from app.modules.rental.models import Tenant
from app.modules.tenancy.models import TenantMembership


def _seed_tenant_with_users(db: Session, *, name: str, prefix: str) -> UUID:
    tenant = Tenant(name=name)
    db.add(tenant)
    db.flush()
    roles = {r.code: r for r in db.query(Role).all()}
    for rc in (RoleCode.OWNER, RoleCode.STAFF):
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


def test_v03_customer_search_1050_records_vn_diacritics_phone_email_pagination_and_isolation(
    clean_db: None,
    db_session_factory: sessionmaker[Session],
    http_client: httpx.Client,
) -> None:
    with db_session_factory() as db:
        tenant_a = _seed_tenant_with_users(db, name="Large Studio A", prefix="lsa")
        tenant_b = _seed_tenant_with_users(db, name="Large Studio B", prefix="lsb")

        # Bulk-insert 1,040 deterministic customers in Tenant A (names starting with 'An ')
        # so any customer starting with 'Đào ' / 'Vũ ' sits well beyond page 1 (offset > 1000).
        batch: list[Customer] = []
        for i in range(1040):
            batch.append(
                Customer(
                    id=uuid4(),
                    tenant_id=tenant_a,
                    full_name=f"An Khách Hàng {i:04d}",
                    phone=f"0900{i:06d}",
                    email=f"cust{i:04d}@studio-a.vn",
                )
            )
        # 10 target customers with Vietnamese diacritics, formatted phones, and shared surnames
        batch.append(
            Customer(
                id=uuid4(),
                tenant_id=tenant_a,
                full_name="Đào Thị Minh Nguyệt",
                phone="+84 918-777-888",
                email="minhnguyet.target@atelier.vn",
            )
        )
        for j in range(9):
            batch.append(
                Customer(
                    id=uuid4(),
                    tenant_id=tenant_a,
                    full_name=f"Vũ Hoàng Phương Thảo {j:02d}",
                    phone=f"0977 555 0{j:02d}",
                    email=f"phuongthao.{j:02d}@example.vn",
                )
            )

        # Identical target name & phone in Tenant B to prove strict cross-tenant isolation
        batch.append(
            Customer(
                id=uuid4(),
                tenant_id=tenant_b,
                full_name="Đào Thị Minh Nguyệt",
                phone="+84 918-777-888",
                email="minhnguyet.target@atelier.vn",
            )
        )
        db.add_all(batch)
        db.commit()

    owner_a = _login(http_client, "lsa-owner@studioflow.vn", tenant_a)
    staff_a = _login(http_client, "lsa-staff@studioflow.vn", tenant_a)
    owner_b = _login(http_client, "lsb-owner@studioflow.vn", tenant_b)

    # 1. Page 1 (limit=50) does NOT contain Đào Thị Minh Nguyệt (proving target is outside page 1)
    p1 = http_client.get("/api/v1/customers", headers=owner_a, params={"limit": 50, "offset": 0})
    assert p1.status_code == 200, p1.text
    assert p1.json()["total"] == 1050
    assert all(c["fullName"] != "Đào Thị Minh Nguyệt" for c in p1.json()["items"])

    # 2. Accentless Vietnamese search (including đ -> d) finds customer beyond page 1
    r_vn = http_client.get(
        "/api/v1/customers",
        headers=owner_a,
        params={"search": "dao thi minh nguyet"},
    )
    assert r_vn.status_code == 200, r_vn.text
    assert r_vn.json()["total"] == 1
    assert r_vn.json()["items"][0]["fullName"] == "Đào Thị Minh Nguyệt"
    assert r_vn.json()["items"][0]["tenantId"] == str(tenant_a)

    # 3. Search via 'q' alias with accented Vietnamese & partial tokens works identically
    r_q = http_client.get(
        "/api/v1/customers",
        headers=staff_a,
        params={"q": "Đào Nguyệt"},
    )
    assert r_q.status_code == 200
    assert r_q.json()["total"] == 1
    assert r_q.json()["items"][0]["fullName"] == "Đào Thị Minh Nguyệt"

    # 4. Phone normalization: 0918777888, +84 918 777 888, and 777888 find +84 918-777-888
    for phone_query in ("0918777888", "+84 918 777 888", "777888"):
        r_ph = http_client.get(
            "/api/v1/customers",
            headers=owner_a,
            params={"search": phone_query},
        )
        assert r_ph.status_code == 200, r_ph.text
        assert r_ph.json()["total"] == 1
        assert r_ph.json()["items"][0]["fullName"] == "Đào Thị Minh Nguyệt"

    # 5. Email substring search finds customer beyond page 1
    r_em = http_client.get(
        "/api/v1/customers",
        headers=owner_a,
        params={"search": "minhnguyet.target@atelier.vn"},
    )
    assert r_em.status_code == 200
    assert r_em.json()["total"] == 1
    assert r_em.json()["items"][0]["phone"] == "+84 918-777-888"

    # 6. Stable deterministic pagination over multi-match search results (9 matches, page size 4)
    collected_ids: list[str] = []
    collected_names: list[str] = []
    for offset in (0, 4, 8):
        rp = http_client.get(
            "/api/v1/customers",
            headers=owner_a,
            params={"search": "vu hoang phuong thao", "limit": 4, "offset": offset},
        )
        assert rp.status_code == 200
        assert rp.json()["total"] == 9
        for item in rp.json()["items"]:
            collected_ids.append(item["id"])
            collected_names.append(item["fullName"])
    assert len(collected_ids) == 9
    assert len(set(collected_ids)) == 9
    assert collected_names == sorted(collected_names)

    # 7. Parameterized LIKE wildcard safety: '%' and '_' do not match arbitrary customers
    r_wild = http_client.get("/api/v1/customers", headers=owner_a, params={"search": "%_\\'"})
    assert r_wild.status_code == 200
    assert r_wild.json()["total"] == 0

    # 8. Query length bound (> 100 chars rejected 422)
    r_long = http_client.get("/api/v1/customers", headers=owner_a, params={"search": "a" * 101})
    assert r_long.status_code == 422

    # 9. Tenant B only sees its own 1 customer (zero leakage of Tenant A's 1,050 customers)
    r_b = http_client.get("/api/v1/customers", headers=owner_b, params={"search": "khach hang"})
    assert r_b.status_code == 200
    assert r_b.json()["total"] == 0


def test_v03_migration_0025_downgrade_and_upgrade_round_trip(
    migrated_database_url: str,
) -> None:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", migrated_database_url)
    command.downgrade(cfg, "20261228_0024")

    idx_query = text(
        "SELECT COUNT(*) FROM pg_indexes WHERE indexname IN ("
        "'ix_customers_search_text_trgm', "
        "'ix_customers_phone_norm_trgm', "
        "'ix_customers_tenant_name_id')"
    )
    engine = create_engine(migrated_database_url)
    with sessionmaker(bind=engine)() as s:
        assert s.execute(idx_query).scalar_one() == 0

    command.upgrade(cfg, "head")
    with sessionmaker(bind=engine)() as s:
        rev = s.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == EXPECTED_ALEMBIC_HEAD
        assert s.execute(idx_query).scalar_one() == 3
    engine.dispose()
