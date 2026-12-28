from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    AuthorizationError,
    InvalidPublicSiteDataError,
    InvalidStateTransitionError,
    JourneyAccessDeniedError,
    JourneyAccessExpiredError,
    JourneyAccessRevokedError,
    ResourceNotFoundError,
)
from app.modules.customer_portal.models import (
    CustomerJourneyAccessEvent,
    CustomerJourneyAccessGrant,
    JourneyActorType,
    JourneyEventType,
)
from app.modules.customer_portal.schemas import (
    AuthorizeJourneyAlbumRequest,
    BookingJourneyAccessOverviewResponse,
    CreatedJourneyAccessGrantResponse,
    CreateJourneyAccessGrantRequest,
    JourneyAccessGrantResponse,
    ReplaceJourneyAccessGrantRequest,
    UpdateCustomerPreparationRequest,
)
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAlbumStatus,
)
from app.modules.photo_delivery.service import (
    create_dedicated_album_grant_for_journey,
    revoke_album_grant_in_transaction,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.studio_services.models import PhotoProductionJob, StudioServiceBooking
from app.modules.tenancy.context import TenantContext

_HTML_TAG_RE = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")


@dataclass(frozen=True, slots=True)
class VerifiedJourneySession:
    tenant_id: UUID
    service_booking_id: UUID
    grant_id: UUID


def hash_journey_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_client_ip(client_ip: str | None) -> str | None:
    if not client_ip:
        return None
    return hashlib.sha256(client_ip.strip().encode("utf-8")).hexdigest()


def _journey_jwt_audience(settings: Settings) -> str:
    return f"{settings.jwt_audience}:customer_journey"


def _create_journey_jwt(
    settings: Settings,
    *,
    tenant_id: UUID,
    service_booking_id: UUID,
    grant_id: UUID,
) -> tuple[str, int]:
    now = datetime.now(UTC)
    ttl = settings.customer_journey_session_ttl_seconds
    exp = now + timedelta(seconds=ttl)
    payload = {
        "sub": str(grant_id),
        "typ": "customer_journey",
        "tid": str(tenant_id),
        "sbid": str(service_booking_id),
        "iss": settings.jwt_issuer,
        "aud": _journey_jwt_audience(settings),
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid4()),
    }
    token = jwt.encode(payload, settings.require_jwt_secret(), algorithm=settings.jwt_algorithm)
    return token, ttl


def decode_journey_jwt(settings: Settings, token: str) -> VerifiedJourneySession:
    try:
        payload = jwt.decode(
            token,
            settings.require_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=_journey_jwt_audience(settings),
            options={"require": ["sub", "typ", "tid", "sbid", "exp", "iss", "aud"]},
        )
    except InvalidTokenError as exc:
        raise JourneyAccessDeniedError() from exc

    if payload.get("typ") != "customer_journey":
        raise JourneyAccessDeniedError()

    try:
        return VerifiedJourneySession(
            tenant_id=UUID(str(payload["tid"])),
            service_booking_id=UUID(str(payload["sbid"])),
            grant_id=UUID(str(payload["sub"])),
        )
    except ValueError as exc:
        raise JourneyAccessDeniedError() from exc


def record_journey_event(
    db: Session,
    *,
    tenant_id: UUID,
    service_booking_id: UUID,
    event_type: JourneyEventType,
    actor_type: JourneyActorType,
    grant_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    client_ip: str | None = None,
    details: str | None = None,
) -> None:
    """Append a PII-free, raw-token-free audit event for journey access."""
    db.add(
        CustomerJourneyAccessEvent(
            id=uuid4(),
            tenant_id=tenant_id,
            service_booking_id=service_booking_id,
            grant_id=grant_id,
            event_type=event_type.value,
            actor_type=actor_type.value,
            actor_user_id=actor_user_id,
            client_ip_hash=hash_client_ip(client_ip),
            details=details,
            occurred_at=datetime.now(UTC),
        )
    )


def _to_grant_response(
    grant: CustomerJourneyAccessGrant,
    *,
    now: datetime | None = None,
    album_access_authorized: bool = False,
) -> JourneyAccessGrantResponse:
    ts = now or datetime.now(UTC)
    grant_status: Literal["active", "expired", "revoked"]
    if grant.revoked_at is not None:
        grant_status = "revoked"
    elif grant.expires_at <= ts:
        grant_status = "expired"
    else:
        grant_status = "active"
    return JourneyAccessGrantResponse(
        id=grant.id,
        serviceBookingId=grant.service_booking_id,
        label=grant.label,
        status=grant_status,
        expiresAt=grant.expires_at,
        revokedAt=grant.revoked_at,
        replacedByGrantId=grant.replaced_by_grant_id,
        authorizedAlbumGrantId=grant.authorized_album_grant_id,
        albumAccessAuthorized=album_access_authorized and grant_status == "active",
        createdAt=grant.created_at,
        lastAccessedAt=grant.last_accessed_at,
    )


def _get_published_linked_album(
    db: Session,
    tenant_id: UUID,
    booking_id: UUID,
) -> PhotoAlbum | None:
    job = db.scalar(
        select(PhotoProductionJob).where(
            PhotoProductionJob.tenant_id == tenant_id,
            PhotoProductionJob.service_booking_id == booking_id,
        )
    )
    if job is None or job.photo_album_id is None:
        return None
    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == tenant_id,
            PhotoAlbum.id == job.photo_album_id,
        )
    )
    if album is None or album.status != PhotoAlbumStatus.PUBLISHED.value:
        return None
    return album


def _active_album_grant_ids_for_booking(
    db: Session,
    *,
    tenant_id: UUID,
    published_album: PhotoAlbum | None,
    grants: list[CustomerJourneyAccessGrant],
    now: datetime,
) -> set[UUID]:
    if published_album is None:
        return set()
    token_ids = [
        g.authorized_album_grant_id
        for g in grants
        if g.authorized_album_grant_id is not None
    ]
    if not token_ids:
        return set()
    active_tokens = db.scalars(
        select(PhotoAlbumAccessToken.id).where(
            PhotoAlbumAccessToken.tenant_id == tenant_id,
            PhotoAlbumAccessToken.album_id == published_album.id,
            PhotoAlbumAccessToken.id.in_(token_ids),
            PhotoAlbumAccessToken.revoked_at.is_(None),
            PhotoAlbumAccessToken.expires_at > now,
        )
    )
    return set(active_tokens)


def _get_booking_or_404(
    db: Session,
    tenant_id: UUID,
    booking_id: UUID,
    *,
    for_update: bool = False,
) -> StudioServiceBooking:
    stmt = select(StudioServiceBooking).where(
        StudioServiceBooking.tenant_id == tenant_id,
        StudioServiceBooking.id == booking_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    booking = db.scalar(stmt)
    if booking is None:
        raise ResourceNotFoundError("Service booking was not found for the current tenant.")
    return booking


def _sanitize_optional_text(value: str | None, *, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if _HTML_TAG_RE.search(cleaned):
        raise InvalidPublicSiteDataError(f"{field_name} must not contain HTML tags.")
    return cleaned


# ---------------------------------------------------------------------------
# Staff Management Operations
# ---------------------------------------------------------------------------


def list_booking_journey_access(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
) -> BookingJourneyAccessOverviewResponse:
    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id)
    now = datetime.now(UTC)
    grants = list(
        db.scalars(
            select(CustomerJourneyAccessGrant)
            .where(
                CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
                CustomerJourneyAccessGrant.service_booking_id == booking.id,
            )
            .order_by(CustomerJourneyAccessGrant.created_at.desc())
        )
    )
    published_album = _get_published_linked_album(db, ctx.tenant_id, booking.id)
    active_alb_ids = _active_album_grant_ids_for_booking(
        db,
        tenant_id=ctx.tenant_id,
        published_album=published_album,
        grants=grants,
        now=now,
    )
    return BookingJourneyAccessOverviewResponse(
        serviceBookingId=booking.id,
        bookingCode=booking.booking_code,
        customerPreparationNotes=booking.customer_preparation_notes,
        linkedAlbumReadyToAuthorize=published_album is not None,
        linkedAlbumTitle=published_album.title if published_album else None,
        grants=[
            _to_grant_response(
                g,
                now=now,
                album_access_authorized=(
                    g.authorized_album_grant_id is not None
                    and g.authorized_album_grant_id in active_alb_ids
                ),
            )
            for g in grants
        ],
    )


def create_journey_access_grant(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: CreateJourneyAccessGrantRequest,
) -> CreatedJourneyAccessGrantResponse:
    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id, for_update=True)
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=payload.expires_in_days)
    label = _sanitize_optional_text(payload.label, field_name="label")

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_journey_token(raw_token)
    new_grant = CustomerJourneyAccessGrant(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        token_hash=token_hash,
        label=label,
        expires_at=expires_at,
        created_by_user_id=ctx.user_id,
        created_at=now,
    )
    db.add(new_grant)
    db.flush()

    if payload.replace_active:
        active_grants = list(
            db.scalars(
                select(CustomerJourneyAccessGrant)
                .where(
                    CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
                    CustomerJourneyAccessGrant.service_booking_id == booking.id,
                    CustomerJourneyAccessGrant.id != new_grant.id,
                    CustomerJourneyAccessGrant.revoked_at.is_(None),
                    CustomerJourneyAccessGrant.expires_at > now,
                )
                .with_for_update()
            )
        )
        for old_g in active_grants:
            old_g.revoked_at = now
            old_g.revoked_by_user_id = ctx.user_id
            old_g.replaced_by_grant_id = new_grant.id
            if old_g.authorized_album_grant_id is not None:
                revoke_album_grant_in_transaction(
                    db,
                    tenant_id=ctx.tenant_id,
                    album_grant_id=old_g.authorized_album_grant_id,
                    revoked_by_user_id=ctx.user_id,
                    now=now,
                    reason="Journey grant replaced; dedicated journey album access revoked.",
                )
            record_journey_event(
                db,
                tenant_id=ctx.tenant_id,
                service_booking_id=booking.id,
                grant_id=old_g.id,
                event_type=JourneyEventType.GRANT_REPLACED,
                actor_type=JourneyActorType.STAFF,
                actor_user_id=ctx.user_id,
                details=f"Replaced by grant {new_grant.id}",
            )

    record_journey_event(
        db,
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        grant_id=new_grant.id,
        event_type=JourneyEventType.GRANT_ISSUED,
        actor_type=JourneyActorType.STAFF,
        actor_user_id=ctx.user_id,
        details=f"Expires at {expires_at.isoformat()}",
    )
    db.commit()

    # Fragment-based exchange keeps raw tokens out of HTTP Referer and query logs
    portal_path = f"/portal/journey/{new_grant.id}#grant={raw_token}"
    return CreatedJourneyAccessGrantResponse(
        grant=_to_grant_response(new_grant),
        accessToken=raw_token,
        portalPath=portal_path,
    )


def revoke_journey_access_grant(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    grant_id: UUID,
) -> JourneyAccessGrantResponse:
    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id)
    grant = db.scalar(
        select(CustomerJourneyAccessGrant)
        .where(
            CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
            CustomerJourneyAccessGrant.service_booking_id == booking.id,
            CustomerJourneyAccessGrant.id == grant_id,
        )
        .with_for_update()
    )
    if grant is None:
        raise ResourceNotFoundError("Customer journey access link was not found for this booking.")

    if grant.revoked_at is None:
        now = datetime.now(UTC)
        grant.revoked_at = now
        grant.revoked_by_user_id = ctx.user_id
        if grant.authorized_album_grant_id is not None:
            revoke_album_grant_in_transaction(
                db,
                tenant_id=ctx.tenant_id,
                album_grant_id=grant.authorized_album_grant_id,
                revoked_by_user_id=ctx.user_id,
                now=now,
                reason="Journey grant revoked; dedicated journey album access revoked.",
            )
        record_journey_event(
            db,
            tenant_id=ctx.tenant_id,
            service_booking_id=booking.id,
            grant_id=grant.id,
            event_type=JourneyEventType.GRANT_REVOKED,
            actor_type=JourneyActorType.STAFF,
            actor_user_id=ctx.user_id,
        )
        db.commit()

    return _to_grant_response(grant, album_access_authorized=False)


def replace_journey_access_grant(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    grant_id: UUID,
    payload: ReplaceJourneyAccessGrantRequest,
) -> CreatedJourneyAccessGrantResponse:
    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id, for_update=True)
    old_grant = db.scalar(
        select(CustomerJourneyAccessGrant)
        .where(
            CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
            CustomerJourneyAccessGrant.service_booking_id == booking.id,
            CustomerJourneyAccessGrant.id == grant_id,
        )
        .with_for_update()
    )
    if old_grant is None:
        raise ResourceNotFoundError("Customer journey access link was not found for this booking.")

    now = datetime.now(UTC)
    expires_at = now + timedelta(days=payload.expires_in_days)
    label = _sanitize_optional_text(payload.label or old_grant.label, field_name="label")

    raw_token = secrets.token_urlsafe(32)
    new_grant = CustomerJourneyAccessGrant(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        token_hash=hash_journey_token(raw_token),
        label=label,
        expires_at=expires_at,
        created_by_user_id=ctx.user_id,
        created_at=now,
    )
    db.add(new_grant)
    db.flush()

    if old_grant.revoked_at is None:
        old_grant.revoked_at = now
        old_grant.revoked_by_user_id = ctx.user_id
    if old_grant.authorized_album_grant_id is not None:
        revoke_album_grant_in_transaction(
            db,
            tenant_id=ctx.tenant_id,
            album_grant_id=old_grant.authorized_album_grant_id,
            revoked_by_user_id=ctx.user_id,
            now=now,
            reason="Journey grant replaced; dedicated journey album access revoked.",
        )
    old_grant.replaced_by_grant_id = new_grant.id

    record_journey_event(
        db,
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        grant_id=old_grant.id,
        event_type=JourneyEventType.GRANT_REPLACED,
        actor_type=JourneyActorType.STAFF,
        actor_user_id=ctx.user_id,
        details=f"Replaced by grant {new_grant.id}",
    )
    record_journey_event(
        db,
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        grant_id=new_grant.id,
        event_type=JourneyEventType.GRANT_ISSUED,
        actor_type=JourneyActorType.STAFF,
        actor_user_id=ctx.user_id,
        details=f"Replacement grant expires at {expires_at.isoformat()}",
    )
    db.commit()

    portal_path = f"/portal/journey/{new_grant.id}#grant={raw_token}"
    return CreatedJourneyAccessGrantResponse(
        grant=_to_grant_response(new_grant),
        accessToken=raw_token,
        portalPath=portal_path,
    )


def authorize_journey_album_access(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    grant_id: UUID,
    payload: AuthorizeJourneyAlbumRequest,
) -> JourneyAccessGrantResponse:
    """Explicitly authorize the booking's published linked album for one specific journey grant."""
    if PermissionCode.PHOTO_ACCESS_MANAGE.value not in ctx.permissions:
        raise AuthorizationError(
            "Authorizing album access requires photo.access:manage permission."
        )

    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id, for_update=True)
    grant = db.scalar(
        select(CustomerJourneyAccessGrant)
        .where(
            CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
            CustomerJourneyAccessGrant.service_booking_id == booking.id,
            CustomerJourneyAccessGrant.id == grant_id,
        )
        .with_for_update()
    )
    if grant is None:
        raise ResourceNotFoundError("Customer journey access link was not found for this booking.")

    now = datetime.now(UTC)
    if grant.revoked_at is not None or grant.expires_at <= now:
        raise InvalidStateTransitionError(
            "Cannot authorize album access for a revoked or expired customer journey link."
        )

    published_album = _get_published_linked_album(db, ctx.tenant_id, booking.id)
    if published_album is None:
        raise InvalidStateTransitionError(
            "Booking has no published linked photo album ready for customer authorization."
        )

    target_expiry = grant.expires_at
    if payload.expires_in_hours is not None:
        requested = now + timedelta(hours=payload.expires_in_hours)
        if requested < target_expiry:
            target_expiry = requested

    if grant.authorized_album_grant_id is not None:
        revoke_album_grant_in_transaction(
            db,
            tenant_id=ctx.tenant_id,
            album_grant_id=grant.authorized_album_grant_id,
            revoked_by_user_id=ctx.user_id,
            now=now,
            reason="Replaced by newly authorized journey album grant.",
        )

    dedicated_token = create_dedicated_album_grant_for_journey(
        db,
        ctx,
        album_id=published_album.id,
        expires_at=target_expiry,
        allow_download=payload.allow_download,
        label=f"Journey {booking.booking_code} ({str(grant.id)[:8]})",
    )
    grant.authorized_album_grant_id = dedicated_token.id
    record_journey_event(
        db,
        tenant_id=ctx.tenant_id,
        service_booking_id=booking.id,
        grant_id=grant.id,
        event_type=JourneyEventType.ALBUM_ACCESS_AUTHORIZED,
        actor_type=JourneyActorType.STAFF,
        actor_user_id=ctx.user_id,
        details=f"Authorized dedicated album grant {dedicated_token.id}",
    )
    db.commit()
    return _to_grant_response(grant, now=now, album_access_authorized=True)


def revoke_journey_album_access(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    grant_id: UUID,
) -> JourneyAccessGrantResponse:
    """Revoke ONLY this journey grant's dedicated album authorization."""
    if PermissionCode.PHOTO_ACCESS_MANAGE.value not in ctx.permissions:
        raise AuthorizationError(
            "Revoking album access requires photo.access:manage permission."
        )

    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id, for_update=True)
    grant = db.scalar(
        select(CustomerJourneyAccessGrant)
        .where(
            CustomerJourneyAccessGrant.tenant_id == ctx.tenant_id,
            CustomerJourneyAccessGrant.service_booking_id == booking.id,
            CustomerJourneyAccessGrant.id == grant_id,
        )
        .with_for_update()
    )
    if grant is None:
        raise ResourceNotFoundError("Customer journey access link was not found for this booking.")

    now = datetime.now(UTC)
    if grant.authorized_album_grant_id is not None:
        revoke_album_grant_in_transaction(
            db,
            tenant_id=ctx.tenant_id,
            album_grant_id=grant.authorized_album_grant_id,
            revoked_by_user_id=ctx.user_id,
            now=now,
            reason="Staff revoked journey-specific album authorization.",
        )
        record_journey_event(
            db,
            tenant_id=ctx.tenant_id,
            service_booking_id=booking.id,
            grant_id=grant.id,
            event_type=JourneyEventType.ALBUM_ACCESS_REVOKED,
            actor_type=JourneyActorType.STAFF,
            actor_user_id=ctx.user_id,
        )
        db.commit()

    return _to_grant_response(grant, now=now, album_access_authorized=False)


def update_customer_preparation_notes(
    db: Session,
    ctx: TenantContext,
    *,
    booking_id: UUID,
    payload: UpdateCustomerPreparationRequest,
) -> BookingJourneyAccessOverviewResponse:
    booking = _get_booking_or_404(db, ctx.tenant_id, booking_id, for_update=True)
    cleaned = _sanitize_optional_text(
        payload.customer_preparation_notes,
        field_name="customerPreparationNotes",
    )
    booking.customer_preparation_notes = cleaned
    booking.updated_by_user_id = ctx.user_id
    booking.updated_at = datetime.now(UTC)
    db.commit()
    return list_booking_journey_access(db, ctx, booking_id=booking.id)


# ---------------------------------------------------------------------------
# Customer Session Exchange & Live Verification
# ---------------------------------------------------------------------------


def exchange_journey_token_for_session(
    db: Session,
    *,
    journey_id: UUID,
    raw_access_token: str,
    settings: Settings,
    client_ip: str | None,
) -> tuple[str, UUID, int]:
    """Validate an opaque booking-scoped journey token and issue a dedicated session JWT."""
    cleaned = raw_access_token.strip()
    if not cleaned:
        raise JourneyAccessDeniedError()

    token_hash = hash_journey_token(cleaned)
    grant = db.scalar(
        select(CustomerJourneyAccessGrant).where(
            CustomerJourneyAccessGrant.token_hash == token_hash
        )
    )
    # Never disclose whether another journeyId exists if hash doesn't match this journey_id
    if grant is None or grant.id != journey_id:
        raise JourneyAccessDeniedError()

    now = datetime.now(UTC)
    if grant.revoked_at is not None:
        record_journey_event(
            db,
            tenant_id=grant.tenant_id,
            service_booking_id=grant.service_booking_id,
            grant_id=grant.id,
            event_type=JourneyEventType.ACCESS_DENIED,
            actor_type=JourneyActorType.CUSTOMER,
            client_ip=client_ip,
            details="revoked_grant_exchange",
        )
        db.commit()
        raise JourneyAccessRevokedError()

    if grant.expires_at <= now:
        record_journey_event(
            db,
            tenant_id=grant.tenant_id,
            service_booking_id=grant.service_booking_id,
            grant_id=grant.id,
            event_type=JourneyEventType.ACCESS_DENIED,
            actor_type=JourneyActorType.CUSTOMER,
            client_ip=client_ip,
            details="expired_grant_exchange",
        )
        db.commit()
        raise JourneyAccessExpiredError()

    grant.last_accessed_at = now
    record_journey_event(
        db,
        tenant_id=grant.tenant_id,
        service_booking_id=grant.service_booking_id,
        grant_id=grant.id,
        event_type=JourneyEventType.SESSION_EXCHANGED,
        actor_type=JourneyActorType.CUSTOMER,
        client_ip=client_ip,
    )
    db.commit()

    jwt_token, ttl = _create_journey_jwt(
        settings,
        tenant_id=grant.tenant_id,
        service_booking_id=grant.service_booking_id,
        grant_id=grant.id,
    )
    return jwt_token, grant.id, ttl


def verify_live_journey_session(
    db: Session,
    *,
    session: VerifiedJourneySession,
    requested_journey_id: UUID,
    client_ip: str | None,
) -> CustomerJourneyAccessGrant:
    """Re-verify live PostgreSQL grant state on every protected customer request."""
    if session.grant_id != requested_journey_id:
        raise JourneyAccessDeniedError()

    grant = db.scalar(
        select(CustomerJourneyAccessGrant).where(
            CustomerJourneyAccessGrant.tenant_id == session.tenant_id,
            CustomerJourneyAccessGrant.id == session.grant_id,
            CustomerJourneyAccessGrant.service_booking_id == session.service_booking_id,
        )
    )
    if grant is None:
        raise JourneyAccessDeniedError()

    now = datetime.now(UTC)
    if grant.revoked_at is not None:
        record_journey_event(
            db,
            tenant_id=grant.tenant_id,
            service_booking_id=grant.service_booking_id,
            grant_id=grant.id,
            event_type=JourneyEventType.ACCESS_DENIED,
            actor_type=JourneyActorType.CUSTOMER,
            client_ip=client_ip,
            details="revoked_grant_live_check",
        )
        db.commit()
        raise JourneyAccessRevokedError()

    if grant.expires_at <= now:
        record_journey_event(
            db,
            tenant_id=grant.tenant_id,
            service_booking_id=grant.service_booking_id,
            grant_id=grant.id,
            event_type=JourneyEventType.ACCESS_DENIED,
            actor_type=JourneyActorType.CUSTOMER,
            client_ip=client_ip,
            details="expired_grant_live_check",
        )
        db.commit()
        raise JourneyAccessExpiredError()

    return grant
