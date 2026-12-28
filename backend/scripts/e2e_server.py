"""Isolated FastAPI + PostgreSQL E2E backend server with deterministic test seed.

Intended ONLY for automated Playwright E2E tests. Never uses production credentials.
If E2E_DATABASE_URL is set, migrates and seeds that isolated database; otherwise starts
an ephemeral Testcontainers PostgreSQL 16 instance for the lifetime of the process.
"""

from __future__ import annotations

import os
import signal
import sys
import tempfile
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from testcontainers.community.postgres import PostgresContainer

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, normalize_postgres_url  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.catalog.models import (  # noqa: E402
    Customer,
    ProductCategory,
    ProductVariant,
    RentalProduct,
)
from app.modules.identity.service import create_user  # noqa: E402
from app.modules.rbac.constants import RoleCode  # noqa: E402
from app.modules.rental.models import (  # noqa: E402
    AssetCustodyStatus,
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    OperationalBlockStatus,
    OperationalBlockType,
    RentalAsset,
    RentalIncident,
    RentalIncidentAffectedReservation,
    ReservationStatus,
    Tenant,
)
from app.modules.tenancy.models import TenantBranding  # noqa: E402
from app.modules.tenancy.service import create_tenant_membership  # noqa: E402

E2E_PASSWORD = os.getenv("E2E_TEST_PASSWORD", "E2eTestPass#2026!")
E2E_JWT_SECRET = os.getenv(
    "E2E_JWT_SECRET",
    "studioflow-e2e-ephemeral-signing-secret-do-not-use-in-prod-32b",
)

TENANT_ALPHA_ID = UUID("11111111-1111-4111-8111-111111111111")
TENANT_BETA_ID = UUID("22222222-2222-4222-8222-222222222222")


def _run_migrations(database_url: str) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["database_url"] = normalize_postgres_url(database_url)
    command.upgrade(cfg, "head")


def _seed_deterministic_data(settings: Settings) -> None:
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    now = datetime.now(UTC)

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE customer_journey_access_events, "
                    "customer_journey_access_grants, public_rental_inquiry_items, "
                    "public_rental_inquiries, public_costume_listings, "
                    "public_booking_inquiries, "
                    "public_service_listings, "
                    "public_studio_profiles, public_portfolio_assets, "
                    "notification_deliveries, notification_outbox_events, "
                    "tenant_notification_preferences, notification_templates, "
                    "photo_production_events, photo_production_tasks, "
                    "photo_production_jobs, studio_service_idempotency_records, "
                    "studio_service_booking_sessions, studio_service_bookings, "
                    "studio_service_package_items, "
                    "studio_service_package_versions, studio_service_packages, "
                    "studio_resource_unavailability, "
                    "studio_booking_resource_assignments, studio_bookings, "
                    "studio_resources, studio_rooms, studio_locations, "
                    "photo_asset_selections, photo_delivery_events, "
                    "photo_album_access_tokens, photo_assets, photo_albums, "
                    "financial_proposed_charges, financial_refund_requests, "
                    "financial_manual_receipts, financial_idempotency_records, "
                    "financial_reversals, financial_journal_lines, financial_journal_entries, "
                    "financial_accounts, "
                    "tenant_membership_audit_logs, tenant_membership_invites, "
                    "tenant_brandings, tenant_memberships, refresh_sessions, "
                    "users, rental_incident_affected_reservations, rental_incidents, "
                    "asset_operational_blocks, asset_custody_events, asset_reservations, "
                    "rental_command_idempotency, rental_quote_acceptances, rental_order_quotes, "
                    "rental_order_items, rental_orders, rental_policy_versions, rental_policies, "
                    "rental_assets, product_variants, "
                    "rental_products, product_categories, customers, tenants RESTART IDENTITY;"
                )
            )

        with session_factory() as db:
            tenant_a = Tenant(id=TENANT_ALPHA_ID, name="Studio Alpha DressRent")
            tenant_b = Tenant(id=TENANT_BETA_ID, name="Studio Beta Couture")
            db.add_all([tenant_a, tenant_b])
            db.commit()

            alpha_users: dict[RoleCode, UUID] = {}
            for role_code in (RoleCode.OWNER, RoleCode.MANAGER, RoleCode.STAFF, RoleCode.CASHIER):
                user = create_user(
                    db,
                    email=f"{role_code.value}-a@e2e.studioflow.vn",
                    full_name=f"Alpha {role_code.value.title()}",
                    plain_password=E2E_PASSWORD,
                )
                create_tenant_membership(
                    db, tenant_id=tenant_a.id, user_id=user.id, role_code=role_code
                )
                alpha_users[role_code] = user.id

            beta_owner = create_user(
                db,
                email="owner-b@e2e.studioflow.vn",
                full_name="Beta Owner",
                plain_password=E2E_PASSWORD,
            )
            create_tenant_membership(
                db, tenant_id=tenant_b.id, user_id=beta_owner.id, role_code=RoleCode.OWNER
            )

            # Custom Studio Beta branding (for tenant-isolation & tenant-switch verification)
            db.add(
                TenantBranding(
                    tenant_id=tenant_b.id,
                    studio_name="Studio Beta Exclusive",
                    logo_url="/assets/demo-logo.png",
                    primary_color="#065f46",
                    accent_color="#d97706",
                    surface_color="#ecfdf5",
                    updated_by_user_id=beta_owner.id,
                    updated_at=now,
                )
            )

            # Studio Alpha catalog & customers
            cat_a = ProductCategory(
                id=uuid4(),
                tenant_id=tenant_a.id,
                name="Bridal Gowns",
                slug="bridal-gowns",
            )
            db.add(cat_a)
            db.flush()

            prod_a = RentalProduct(
                id=uuid4(),
                tenant_id=tenant_a.id,
                category_id=cat_a.id,
                sku="E2E-GOWN-01",
                name="Royal Lace Bridal Gown",
            )
            db.add(prod_a)
            db.flush()

            var_a = ProductVariant(
                id=uuid4(),
                tenant_id=tenant_a.id,
                product_id=prod_a.id,
                variant_code="E2E-GOWN-01-M",
                size_label="M",
                color="Ivory",
            )
            cust_a = Customer(
                id=uuid4(),
                tenant_id=tenant_a.id,
                full_name="Nguyen Minh Anh",
                phone="0901234567",
                email="minh.anh@studioflow.vn",
            )
            cust_b = Customer(
                id=uuid4(),
                tenant_id=tenant_b.id,
                full_name="Tran Thu Ha (Beta)",
                phone="0907654321",
                email="thu.ha@studioflow.vn",
            )
            db.add_all([var_a, cust_a, cust_b])
            db.flush()

            # 4 deterministic Studio Alpha assets demonstrating all 4 availability states
            asset_booked = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-BOOKED-01",
                size_label="M",
            )
            asset_custody = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-CUSTODY-01",
                size_label="M",
                custody_status=AssetCustodyStatus.WITH_CUSTOMER.value,
                lifecycle_status=AssetLifecycleStatus.CHECKED_OUT.value,
            )
            asset_cleaning = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-CLEANING-01",
                size_label="M",
                custody_status=AssetCustodyStatus.IN_LAUNDRY.value,
                lifecycle_status=AssetLifecycleStatus.CLEANING.value,
            )
            asset_maint = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-MAINT-01",
                size_label="M",
                custody_status=AssetCustodyStatus.IN_REPAIR.value,
                lifecycle_status=AssetLifecycleStatus.MAINTENANCE.value,
            )
            asset_beta_secret = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_b.id,
                asset_code="BETA-SECRET-99",
                size_label="S",
            )
            asset_sbx_1 = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-SBX-GOWN-1",
                size_label="M",
            )
            asset_sbx_2 = RentalAsset(
                id=uuid4(),
                tenant_id=tenant_a.id,
                variant_id=var_a.id,
                asset_code="E2E-SBX-GOWN-2",
                size_label="S",
            )
            db.add_all(
                [
                    asset_booked,
                    asset_custody,
                    asset_cleaning,
                    asset_maint,
                    asset_beta_secret,
                    asset_sbx_1,
                    asset_sbx_2,
                ]
            )
            db.flush()

            res_booked = AssetReservation(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_booked.id,
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=3),
                status=ReservationStatus.ACTIVE.value,
            )
            res_custody_overdue = AssetReservation(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_custody.id,
                starts_at=now - timedelta(days=4),
                ends_at=now - timedelta(days=1),
                status=ReservationStatus.ACTIVE.value,
            )
            res_custody_future = AssetReservation(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_custody.id,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=4),
                status=ReservationStatus.ACTIVE.value,
            )
            res_maint_future = AssetReservation(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_maint.id,
                starts_at=now + timedelta(days=3),
                ends_at=now + timedelta(days=6),
                status=ReservationStatus.ACTIVE.value,
            )
            db.add_all(
                [res_booked, res_custody_overdue, res_custody_future, res_maint_future]
            )
            db.flush()

            cleaning_block = AssetOperationalBlock(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_cleaning.id,
                block_type=OperationalBlockType.CLEANING.value,
                status=OperationalBlockStatus.ACTIVE.value,
                starts_at=now + timedelta(hours=2),
                ends_at=now + timedelta(days=1, hours=2),
                notes="Steam cleaning buffer",
                created_by_user_id=alpha_users[RoleCode.OWNER],
            )
            maint_block = AssetOperationalBlock(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_maint.id,
                block_type=OperationalBlockType.MAINTENANCE.value,
                status=OperationalBlockStatus.ACTIVE.value,
                starts_at=now + timedelta(days=2),
                ends_at=now + timedelta(days=5),
                notes="Beadwork restoration",
                created_by_user_id=alpha_users[RoleCode.OWNER],
            )
            maint_incident = RentalIncident(
                id=uuid4(),
                tenant_id=tenant_a.id,
                asset_id=asset_maint.id,
                incident_type=IncidentType.MAINTENANCE_CONFLICT.value,
                status=IncidentStatus.OPEN.value,
                severity=IncidentSeverity.HIGH.value,
                description="Maintenance overlaps upcoming booking",
                reported_by_user_id=alpha_users[RoleCode.OWNER],
                reported_at=now,
            )
            db.add_all([cleaning_block, maint_block, maint_incident])
            db.flush()

            db.add(
                RentalIncidentAffectedReservation(
                    tenant_id=tenant_a.id,
                    incident_id=maint_incident.id,
                    reservation_id=res_maint_future.id,
                )
            )
            db.commit()
    finally:
        engine.dispose()


def main() -> None:
    port = int(os.getenv("E2E_API_PORT", "8100"))
    explicit_db_url = os.getenv("E2E_DATABASE_URL")

    ctx = (
        nullcontext(None)
        if explicit_db_url
        else PostgresContainer("postgres:16-alpine")
    )

    with ctx as container, tempfile.TemporaryDirectory(prefix="sf_e2e_photos_") as photo_dir:
        raw_url = explicit_db_url or container.get_connection_url()  # type: ignore[union-attr]
        db_url = normalize_postgres_url(raw_url)
        _run_migrations(db_url)

        settings = Settings(
            DATABASE_URL=db_url,
            APP_ENV="test",
            JWT_SECRET_KEY=SecretStr(E2E_JWT_SECRET),
            JWT_ISSUER="studioflow.e2e",
            JWT_AUDIENCE="studioflow.e2e.clients",
            CORS_ORIGINS=[
                "http://127.0.0.1:4173",
                "http://localhost:4173",
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            ],
            RENTAL_CONFIRMATION_POLICY_APPROVED=False,
            RENTAL_SANDBOX_CONFIRMATION_ENABLED=True,
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
            FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER=True,
            PHOTO_STORAGE_LOCAL_DIR=photo_dir,
            PHOTO_ZIP_MAX_FILES=2,
        )
        _seed_deterministic_data(settings)

        app = create_app(settings=settings, include_phase0_spike_router=False)
        config = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)

        def _handle_stop(_signum: int, _frame: object) -> None:
            server.should_exit = True

        signal.signal(signal.SIGINT, _handle_stop)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handle_stop)

        print(f"StudioFlow E2E backend ready on http://127.0.0.1:{port}", flush=True)
        server.run()


if __name__ == "__main__":
    main()
