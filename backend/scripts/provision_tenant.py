"""Controlled StudioFlow Tenant & Initial Owner Provisioning CLI (PILOT0-13).

Safe for development, staging, and production databases:
- Verifies Alembic migration head matches EXPECTED_ALEMBIC_HEAD (never drops/resets schema).
- Executes tenant creation, default/initial branding, and Owner onboarding in ONE DB transaction.
- Duplicate-safe: refuses to create duplicate tenant names (case-insensitive).
- Zero hardcoded passwords; NEVER accepts cleartext passwords via CLI flags (process-list safe).
  - Default mode (`invite`): creates a secure hashed one-time Owner invite token (never logged
    to structured app logs; written once to stdout for controlled operator handoff).
  - Optional mode (`password`): reads `STUDIOFLOW_OWNER_INITIAL_PASSWORD` from environment
    (minimum 12 chars) and hashes with Argon2id without echoing it.
- Never sends external emails, SMS, or Zalo messages.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, normalize_postgres_url  # noqa: E402
from app.core.security import hash_refresh_token  # noqa: E402
from app.db.session import create_db_engine, create_session_factory  # noqa: E402
from app.main import EXPECTED_ALEMBIC_HEAD  # noqa: E402
from app.modules.identity.models import User  # noqa: E402
from app.modules.identity.service import create_user  # noqa: E402
from app.modules.rbac.constants import RoleCode  # noqa: E402
from app.modules.rbac.models import Role  # noqa: E402
from app.modules.rental.models import Tenant  # noqa: E402
from app.modules.tenancy.branding_utils import validate_hex_color, validate_studio_name  # noqa: E402
from app.modules.tenancy.models import (  # noqa: E402
    InviteStatus,
    TenantBranding,
    TenantMembershipInvite,
)
from app.modules.tenancy.service import create_tenant_membership  # noqa: E402


class TenantProvisioningError(RuntimeError):
    """Raised when tenant provisioning preconditions or duplicate checks fail."""


@dataclass(frozen=True)
class ProvisionedTenantResult:
    tenant_id: UUID
    tenant_name: str
    studio_name: str
    owner_email: str
    mode: str
    owner_user_id: UUID | None
    invite_id: UUID | None
    invite_token: str | None
    invite_expires_at: datetime | None


def verify_alembic_head(db: Session) -> str:
    rev = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
    rev_str = str(rev) if rev is not None else ""
    if rev_str != EXPECTED_ALEMBIC_HEAD:
        raise TenantProvisioningError(
            f"Database migration head mismatch: found '{rev_str or 'none'}', "
            f"expected '{EXPECTED_ALEMBIC_HEAD}'. Run 'alembic upgrade head' first."
        )
    return rev_str


def provision_studio_tenant(
    db: Session,
    *,
    tenant_name: str,
    owner_email: str,
    owner_full_name: str,
    studio_name: str | None = None,
    primary_color: str = "#1f3a5f",
    accent_color: str = "#b45309",
    surface_color: str = "#f8fafc",
    mode: str = "invite",
    owner_initial_password: str | None = None,
    invite_expires_in_hours: int = 72,
) -> ProvisionedTenantResult:
    """Atomically provision a studio tenant, branding, and initial Owner membership or invite."""
    verify_alembic_head(db)

    clean_tenant_name = validate_studio_name(tenant_name.strip())
    clean_studio_name = validate_studio_name((studio_name or clean_tenant_name).strip())
    clean_email = owner_email.strip().lower()
    clean_owner_name = owner_full_name.strip()

    if "@" not in clean_email or len(clean_email) < 5:
        raise TenantProvisioningError("owner_email must be a valid email address.")
    if not clean_owner_name:
        raise TenantProvisioningError("owner_full_name must not be empty.")
    if mode not in ("invite", "password"):
        raise TenantProvisioningError("mode must be 'invite' or 'password'.")

    p_color = validate_hex_color(primary_color)
    a_color = validate_hex_color(accent_color)
    s_color = validate_hex_color(surface_color)

    if mode == "password" and (
        owner_initial_password is None or len(owner_initial_password) < 12
    ):
        raise TenantProvisioningError(
            "Password mode requires STUDIOFLOW_OWNER_INITIAL_PASSWORD (>= 12 characters)."
        )

    existing_tenant = db.scalar(
        select(Tenant).where(func.lower(Tenant.name) == clean_tenant_name.lower())
    )
    if existing_tenant is not None:
        raise TenantProvisioningError(
            f"Tenant '{clean_tenant_name}' already exists (id={existing_tenant.id}). "
            "Refusing to create duplicate tenant."
        )

    owner_role = db.scalar(select(Role).where(Role.code == RoleCode.OWNER.value))
    if owner_role is None:
        raise TenantProvisioningError(
            "Canonical RBAC 'owner' role is missing. Ensure migrations are complete."
        )

    now = datetime.now(UTC)
    tenant = Tenant(id=uuid4(), name=clean_tenant_name)
    db.add(tenant)
    db.flush()

    owner_user_id: UUID | None = None
    invite_id: UUID | None = None
    raw_invite_token: str | None = None
    invite_expires_at: datetime | None = None

    if mode == "password":
        assert owner_initial_password is not None
        existing_user = db.scalar(select(User).where(func.lower(User.email) == clean_email))
        if existing_user is not None:
            owner_user = existing_user
        else:
            owner_user = create_user(
                db,
                email=clean_email,
                full_name=clean_owner_name,
                plain_password=owner_initial_password,
            )
        create_tenant_membership(
            db,
            tenant_id=tenant.id,
            user_id=owner_user.id,
            role_code=RoleCode.OWNER,
        )
        owner_user_id = owner_user.id
        db.add(
            TenantBranding(
                tenant_id=tenant.id,
                studio_name=clean_studio_name,
                logo_url=None,
                primary_color=p_color,
                accent_color=a_color,
                surface_color=s_color,
                updated_by_user_id=owner_user.id,
                updated_at=now,
            )
        )
    else:
        # Invite-first onboarding: creates a single-use hashed Owner invite token.
        # If the user already exists, accepting the invite links their existing account safely.
        existing_user = db.scalar(select(User).where(func.lower(User.email) == clean_email))
        invited_by_id: UUID | None = existing_user.id if existing_user is not None else None
        if invited_by_id is None:
            # Check if any bootstrap operator user exists for FK attribution; otherwise require
            # password mode on a completely empty database where users table has 0 rows.
            any_user_id = db.scalar(select(User.id).limit(1))
            if any_user_id is None:
                db.rollback()
                raise TenantProvisioningError(
                    "Database has no existing users for invite creator attribution. "
                    "Use --mode password with STUDIOFLOW_OWNER_INITIAL_PASSWORD for the first "
                    "tenant bootstrap, or specify an existing operator email."
                )
            invited_by_id = any_user_id

        raw_invite_token = secrets.token_urlsafe(32)
        invite_expires_at = now + timedelta(hours=max(1, min(336, invite_expires_in_hours)))
        inv = TenantMembershipInvite(
            id=uuid4(),
            tenant_id=tenant.id,
            email=clean_email,
            full_name=clean_owner_name,
            role_id=owner_role.id,
            token_hash=hash_refresh_token(raw_invite_token),
            status=InviteStatus.PENDING.value,
            invited_by_user_id=invited_by_id,
            expires_at=invite_expires_at,
        )
        db.add(inv)
        db.flush()
        invite_id = inv.id
        db.add(
            TenantBranding(
                tenant_id=tenant.id,
                studio_name=clean_studio_name,
                logo_url=None,
                primary_color=p_color,
                accent_color=a_color,
                surface_color=s_color,
                updated_by_user_id=invited_by_id,
                updated_at=now,
            )
        )

    db.commit()
    return ProvisionedTenantResult(
        tenant_id=tenant.id,
        tenant_name=clean_tenant_name,
        studio_name=clean_studio_name,
        owner_email=clean_email,
        mode=mode,
        owner_user_id=owner_user_id,
        invite_id=invite_id,
        invite_token=raw_invite_token,
        invite_expires_at=invite_expires_at,
    )


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Provision a StudioFlow studio tenant & initial Owner safely."
    )
    parser.add_argument("--tenant-name", required=True, help="Legal/display studio tenant name")
    parser.add_argument("--owner-email", required=True, help="Initial studio Owner email")
    parser.add_argument("--owner-name", required=True, help="Initial studio Owner full name")
    parser.add_argument("--studio-name", default=None, help="Branded studio display name")
    parser.add_argument("--primary-color", default="#1f3a5f", help="Hex primary color (#RRGGBB)")
    parser.add_argument("--accent-color", default="#b45309", help="Hex accent color (#RRGGBB)")
    parser.add_argument("--surface-color", default="#f8fafc", help="Hex surface color (#RRGGBB)")
    parser.add_argument(
        "--mode",
        choices=("invite", "password"),
        default="invite",
        help="Owner onboarding mode (invite recommended; password reads env var)",
    )
    parser.add_argument(
        "--invite-hours",
        type=int,
        default=72,
        help="One-time invite expiry window in hours (1-336)",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Explicit target PostgreSQL URL (defaults to DATABASE_URL env var)",
    )
    parser.add_argument(
        "--app-base-url",
        default="https://app.studioflow.vn",
        help="Base frontend URL for formatting the one-time /accept-invite#token= link",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    db_url = args.database_url or os.getenv("DATABASE_URL")
    if not db_url:
        print("ERROR: Specify --database-url or set DATABASE_URL explicitly.", file=sys.stderr)
        return 2

    settings = Settings(DATABASE_URL=normalize_postgres_url(db_url))
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    initial_pw = os.getenv("STUDIOFLOW_OWNER_INITIAL_PASSWORD") if args.mode == "password" else None

    try:
        with session_factory() as db:
            result = provision_studio_tenant(
                db,
                tenant_name=args.tenant_name,
                owner_email=args.owner_email,
                owner_full_name=args.owner_name,
                studio_name=args.studio_name,
                primary_color=args.primary_color,
                accent_color=args.accent_color,
                surface_color=args.surface_color,
                mode=args.mode,
                owner_initial_password=initial_pw,
                invite_expires_in_hours=args.invite_hours,
            )
    except TenantProvisioningError as exc:
        print(f"PROVISIONING_FAILED: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print(f"PROVISIONED_TENANT_ID={result.tenant_id}")
    print(f"TENANT_NAME={result.tenant_name}")
    print(f"OWNER_EMAIL={result.owner_email}")
    print(f"ONBOARDING_MODE={result.mode}")
    if result.invite_token is not None:
        base = args.app_base_url.rstrip("/")
        print(f"ONE_TIME_INVITE_URL={base}/accept-invite#token={result.invite_token}")
        print(
            "SECURITY_NOTE=Share this one-time link securely out-of-band; "
            "it is never stored in plain text or sent automatically."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
