from __future__ import annotations

import contextlib
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import jwt
from jwt import InvalidTokenError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.coordination import ZipLeaseLimiterProtocol
from app.core.errors import (
    InvalidStateTransitionError,
    PortalAccessDeniedError,
    ResourceNotFoundError,
    ZipExportLimitExceededError,
)
from app.modules.catalog.models import Customer
from app.modules.notifications.models import NotificationEventType
from app.modules.notifications.service import enqueue_notification_event
from app.modules.photo_delivery.image_processor import validate_and_process_photo
from app.modules.photo_delivery.models import (
    PhotoAlbum,
    PhotoAlbumAccessToken,
    PhotoAlbumStatus,
    PhotoAsset,
    PhotoAssetSelection,
    PhotoDeliveryEvent,
    PhotoDeliveryEventType,
    PhotoEventActorType,
    PhotoSelectionType,
)
from app.modules.photo_delivery.schemas import (
    CreateAccessLinkRequest,
    CreatedAccessLinkResponse,
    CreatePhotoAlbumRequest,
    PhotoAlbumAccessTokenResponse,
    PhotoAlbumResponse,
    PhotoAssetResponse,
    PhotoDeliveryEventResponse,
    PortalAlbumViewResponse,
    PortalFavoritesResponse,
    PortalPhotoAssetResponse,
    PortalZipExportRequest,
    PortalZipLimitsResponse,
    UpdatePhotoAlbumRequest,
    UpdatePhotoAssetRequest,
)
from app.modules.photo_delivery.storage import PhotoStorageAdapter, build_tenant_object_key
from app.modules.photo_delivery.zip_exporter import (
    ZipExportItem,
    ZipExportLimits,
    build_bounded_zip_tempfile,
    sanitize_zip_download_filename,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.service import get_tenant_branding_by_id


@dataclass(frozen=True, slots=True)
class VerifiedPortalSession:
    tenant_id: UUID
    album_id: UUID
    access_token_id: UUID


def hash_secret_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_client_ip(client_ip: str | None) -> str | None:
    if not client_ip:
        return None
    return hashlib.sha256(client_ip.strip().encode("utf-8")).hexdigest()


def _create_portal_jwt(
    settings: Settings,
    *,
    tenant_id: UUID,
    album_id: UUID,
    access_token_id: UUID,
    max_ttl_seconds: int | None = None,
) -> tuple[str, int]:
    now = datetime.now(UTC)
    ttl = settings.photo_portal_session_ttl_seconds
    if max_ttl_seconds is not None:
        ttl = max(1, min(ttl, max_ttl_seconds))
    exp = now + timedelta(seconds=ttl)
    payload = {
        "sub": str(access_token_id),
        "typ": "photo_portal",
        "tid": str(tenant_id),
        "aid": str(album_id),
        "iss": settings.jwt_issuer,
        "aud": f"{settings.jwt_audience}:portal",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid4()),
    }
    token = jwt.encode(payload, settings.require_jwt_secret(), algorithm=settings.jwt_algorithm)
    return token, ttl


def decode_portal_jwt(settings: Settings, token: str) -> VerifiedPortalSession:
    try:
        payload = jwt.decode(
            token,
            settings.require_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=f"{settings.jwt_audience}:portal",
            options={"require": ["sub", "typ", "tid", "aid", "exp", "iss", "aud"]},
        )
    except InvalidTokenError as exc:
        raise PortalAccessDeniedError() from exc

    if payload.get("typ") != "photo_portal":
        raise PortalAccessDeniedError()

    try:
        return VerifiedPortalSession(
            tenant_id=UUID(str(payload["tid"])),
            album_id=UUID(str(payload["aid"])),
            access_token_id=UUID(str(payload["sub"])),
        )
    except ValueError as exc:
        raise PortalAccessDeniedError() from exc


def _record_event(
    db: Session,
    *,
    tenant_id: UUID,
    album_id: UUID,
    event_type: PhotoDeliveryEventType,
    actor_type: PhotoEventActorType,
    actor_user_id: UUID | None = None,
    asset_id: UUID | None = None,
    access_token_id: UUID | None = None,
    client_ip: str | None = None,
    details: str | None = None,
) -> None:
    db.add(
        PhotoDeliveryEvent(
            id=uuid4(),
            tenant_id=tenant_id,
            album_id=album_id,
            asset_id=asset_id,
            access_token_id=access_token_id,
            event_type=event_type.value,
            actor_type=actor_type.value,
            actor_user_id=actor_user_id,
            client_ip_hash=hash_client_ip(client_ip),
            details=details,
            occurred_at=datetime.now(UTC),
        )
    )


def _get_album_or_404(db: Session, tenant_id: UUID, album_id: UUID) -> PhotoAlbum:
    album = db.scalar(
        select(PhotoAlbum).where(PhotoAlbum.tenant_id == tenant_id, PhotoAlbum.id == album_id)
    )
    if album is None:
        raise ResourceNotFoundError("Photo album was not found for the current tenant.")
    return album


def _to_grant_response(grant: PhotoAlbumAccessToken) -> PhotoAlbumAccessTokenResponse:
    now = datetime.now(UTC)
    resp = PhotoAlbumAccessTokenResponse.model_validate(grant)
    resp.is_active = grant.revoked_at is None and grant.expires_at > now
    return resp


def _build_album_response(
    db: Session,
    tenant_id: UUID,
    album: PhotoAlbum,
    *,
    include_details: bool = True,
) -> PhotoAlbumResponse:
    customer_name = (
        db.scalar(
            select(Customer.full_name).where(
                Customer.tenant_id == tenant_id,
                Customer.id == album.customer_id,
            )
        )
        or ""
    )
    asset_count = int(
        db.scalar(
            select(func.count(PhotoAsset.id)).where(
                PhotoAsset.tenant_id == tenant_id,
                PhotoAsset.album_id == album.id,
            )
        )
        or 0
    )
    now = datetime.now(UTC)
    active_grant_count = int(
        db.scalar(
            select(func.count(PhotoAlbumAccessToken.id)).where(
                PhotoAlbumAccessToken.tenant_id == tenant_id,
                PhotoAlbumAccessToken.album_id == album.id,
                PhotoAlbumAccessToken.revoked_at.is_(None),
                PhotoAlbumAccessToken.expires_at > now,
            )
        )
        or 0
    )

    resp = PhotoAlbumResponse.model_validate(album)
    resp.customer_name = customer_name
    resp.asset_count = asset_count
    resp.active_grant_count = active_grant_count

    if include_details:
        assets = list(
            db.scalars(
                select(PhotoAsset)
                .where(PhotoAsset.tenant_id == tenant_id, PhotoAsset.album_id == album.id)
                .order_by(PhotoAsset.sort_order.asc(), PhotoAsset.created_at.asc())
            ).all()
        )
        grants = list(
            db.scalars(
                select(PhotoAlbumAccessToken)
                .where(
                    PhotoAlbumAccessToken.tenant_id == tenant_id,
                    PhotoAlbumAccessToken.album_id == album.id,
                )
                .order_by(PhotoAlbumAccessToken.created_at.desc())
            ).all()
        )
        events = list(
            db.scalars(
                select(PhotoDeliveryEvent)
                .where(
                    PhotoDeliveryEvent.tenant_id == tenant_id,
                    PhotoDeliveryEvent.album_id == album.id,
                )
                .order_by(PhotoDeliveryEvent.occurred_at.desc())
                .limit(50)
            ).all()
        )
        resp.assets = [PhotoAssetResponse.model_validate(a) for a in assets]
        resp.access_grants = [_to_grant_response(g) for g in grants]
        resp.recent_events = [PhotoDeliveryEventResponse.model_validate(e) for e in events]

    return resp


def list_albums(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: PhotoAlbumStatus | None = None,
    customer_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[PhotoAlbumResponse], int]:
    filters = [PhotoAlbum.tenant_id == ctx.tenant_id]
    if status_filter is not None:
        filters.append(PhotoAlbum.status == status_filter.value)
    if customer_id is not None:
        filters.append(PhotoAlbum.customer_id == customer_id)

    total = int(db.scalar(select(func.count(PhotoAlbum.id)).where(*filters)) or 0)
    rows = list(
        db.scalars(
            select(PhotoAlbum)
            .where(*filters)
            .order_by(PhotoAlbum.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [
        _build_album_response(db, ctx.tenant_id, album, include_details=False) for album in rows
    ], total


def get_album_detail(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
) -> PhotoAlbumResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    return _build_album_response(db, ctx.tenant_id, album, include_details=True)


def create_album(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreatePhotoAlbumRequest,
) -> PhotoAlbumResponse:
    customer = db.scalar(
        select(Customer).where(
            Customer.tenant_id == ctx.tenant_id,
            Customer.id == payload.customer_id,
        )
    )
    if customer is None:
        raise ResourceNotFoundError("Customer was not found for the current tenant.")

    now = datetime.now(UTC)
    album = PhotoAlbum(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        customer_id=customer.id,
        title=payload.title,
        description=payload.description,
        status=PhotoAlbumStatus.DRAFT.value,
        allow_full_res_download=payload.allow_full_res_download,
        created_by_user_id=ctx.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(album)
    db.commit()
    return _build_album_response(db, ctx.tenant_id, album, include_details=True)


def update_album(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    payload: UpdatePhotoAlbumRequest,
) -> PhotoAlbumResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Archived albums cannot be modified.")

    if payload.title is not None:
        album.title = payload.title
    if payload.description is not None:
        album.description = payload.description
    if payload.allow_full_res_download is not None:
        album.allow_full_res_download = payload.allow_full_res_download
    if payload.cover_asset_id is not None:
        asset = db.scalar(
            select(PhotoAsset).where(
                PhotoAsset.tenant_id == ctx.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.id == payload.cover_asset_id,
            )
        )
        if asset is None:
            raise ResourceNotFoundError("Cover asset was not found in this album.")
        album.cover_asset_id = asset.id

    album.updated_at = datetime.now(UTC)
    db.commit()
    return _build_album_response(db, ctx.tenant_id, album, include_details=True)


def upload_photo_asset(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    raw_bytes: bytes,
    original_filename: str | None,
    is_customer_visible: bool,
    allow_download: bool,
    storage: PhotoStorageAdapter,
    settings: Settings,
) -> PhotoAssetResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Cannot upload photos to an archived album.")

    processed = validate_and_process_photo(
        raw_bytes,
        original_filename=original_filename,
        max_upload_bytes=settings.photo_max_upload_bytes,
        max_image_pixels=settings.photo_max_image_pixels,
    )

    asset_id = uuid4()
    orig_key = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="original",
        asset_id=asset_id,
        extension=processed.extension,
    )
    preview_key = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="preview",
        asset_id=asset_id,
        extension="jpg",
    )
    thumb_key = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="thumb",
        asset_id=asset_id,
        extension="jpg",
    )

    uploaded_keys: list[str] = []
    try:
        storage.put_bytes(
            orig_key,
            processed.original_bytes,
            content_type=processed.detected_mime_type,
        )
        uploaded_keys.append(orig_key)
        storage.put_bytes(preview_key, processed.preview_bytes, content_type="image/jpeg")
        uploaded_keys.append(preview_key)
        storage.put_bytes(thumb_key, processed.thumbnail_bytes, content_type="image/jpeg")
        uploaded_keys.append(thumb_key)

        next_order = int(
            db.scalar(
                select(func.coalesce(func.max(PhotoAsset.sort_order), -1)).where(
                    PhotoAsset.tenant_id == ctx.tenant_id,
                    PhotoAsset.album_id == album.id,
                )
            )
            or -1
        ) + 1

        now = datetime.now(UTC)
        asset = PhotoAsset(
            id=asset_id,
            tenant_id=ctx.tenant_id,
            album_id=album.id,
            display_filename=processed.display_filename,
            detected_mime_type=processed.detected_mime_type,
            width=processed.width,
            height=processed.height,
            byte_size=processed.byte_size,
            sha256_checksum=processed.sha256_checksum,
            original_storage_key=orig_key,
            preview_storage_key=preview_key,
            thumbnail_storage_key=thumb_key,
            is_customer_visible=is_customer_visible,
            allow_download=allow_download,
            sort_order=next_order,
            uploaded_by_user_id=ctx.user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(asset)
        if album.cover_asset_id is None and is_customer_visible:
            album.cover_asset_id = asset.id
            album.updated_at = now
        db.commit()
    except Exception:
        db.rollback()
        for orphan_key in uploaded_keys:
            with contextlib.suppress(Exception):
                storage.delete(orphan_key)
        raise
    return PhotoAssetResponse.model_validate(asset)


def replace_unpublished_photo_asset(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    asset_id: UUID,
    raw_bytes: bytes,
    original_filename: str | None,
    storage: PhotoStorageAdapter,
    settings: Settings,
) -> PhotoAssetResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == ctx.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Photo asset was not found in this album.")

    if album.status == PhotoAlbumStatus.PUBLISHED.value and asset.is_customer_visible:
        raise InvalidStateTransitionError(
            "Published customer-visible assets cannot be replaced in place; hide or draft first."
        )
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Cannot replace photos in an archived album.")

    processed = validate_and_process_photo(
        raw_bytes,
        original_filename=original_filename,
        max_upload_bytes=settings.photo_max_upload_bytes,
        max_image_pixels=settings.photo_max_image_pixels,
    )

    old_keys = (asset.original_storage_key, asset.preview_storage_key, asset.thumbnail_storage_key)
    new_key_id = uuid4()
    new_orig = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="original",
        asset_id=new_key_id,
        extension=processed.extension,
    )
    new_prev = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="preview",
        asset_id=new_key_id,
        extension="jpg",
    )
    new_thumb = build_tenant_object_key(
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        variant="thumb",
        asset_id=new_key_id,
        extension="jpg",
    )
    uploaded_keys: list[str] = []
    try:
        storage.put_bytes(
            new_orig,
            processed.original_bytes,
            content_type=processed.detected_mime_type,
        )
        uploaded_keys.append(new_orig)
        storage.put_bytes(new_prev, processed.preview_bytes, content_type="image/jpeg")
        uploaded_keys.append(new_prev)
        storage.put_bytes(new_thumb, processed.thumbnail_bytes, content_type="image/jpeg")
        uploaded_keys.append(new_thumb)

        asset.display_filename = processed.display_filename
        asset.detected_mime_type = processed.detected_mime_type
        asset.width = processed.width
        asset.height = processed.height
        asset.byte_size = processed.byte_size
        asset.sha256_checksum = processed.sha256_checksum
        asset.original_storage_key = new_orig
        asset.preview_storage_key = new_prev
        asset.thumbnail_storage_key = new_thumb
        asset.updated_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        for orphan_key in uploaded_keys:
            with contextlib.suppress(Exception):
                storage.delete(orphan_key)
        raise

    for old_key in old_keys:
        with contextlib.suppress(Exception):
            storage.delete(old_key)

    return PhotoAssetResponse.model_validate(asset)


def update_photo_asset_metadata(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    asset_id: UUID,
    payload: UpdatePhotoAssetRequest,
) -> PhotoAssetResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Archived albums cannot be modified.")
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == ctx.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Photo asset was not found in this album.")

    if payload.is_customer_visible is not None:
        asset.is_customer_visible = payload.is_customer_visible
    if payload.allow_download is not None:
        asset.allow_download = payload.allow_download
    if payload.sort_order is not None:
        asset.sort_order = payload.sort_order
    asset.updated_at = datetime.now(UTC)
    db.commit()
    return PhotoAssetResponse.model_validate(asset)


def delete_unpublished_photo_asset(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    asset_id: UUID,
    storage: PhotoStorageAdapter,
) -> None:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == ctx.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Photo asset was not found in this album.")

    if album.status == PhotoAlbumStatus.PUBLISHED.value and asset.is_customer_visible:
        raise InvalidStateTransitionError(
            "Published customer-visible assets cannot be deleted directly; hide or archive first."
        )
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Cannot delete photos from an archived album.")

    keys = (asset.original_storage_key, asset.preview_storage_key, asset.thumbnail_storage_key)
    if album.cover_asset_id == asset.id:
        album.cover_asset_id = None
    db.delete(asset)
    db.commit()

    for key in keys:
        storage.delete(key)


def publish_album(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
) -> PhotoAlbumResponse:
    """Publish album metadata without automatically generating a customer access grant."""
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status == PhotoAlbumStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Archived albums cannot be re-published.")

    visible_count = int(
        db.scalar(
            select(func.count(PhotoAsset.id)).where(
                PhotoAsset.tenant_id == ctx.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.is_customer_visible.is_(True),
            )
        )
        or 0
    )
    if visible_count == 0:
        raise InvalidStateTransitionError(
            "Album must contain at least one customer-visible photo before publishing."
        )

    now = datetime.now(UTC)
    if album.status != PhotoAlbumStatus.PUBLISHED.value:
        album.status = PhotoAlbumStatus.PUBLISHED.value
        album.published_by_user_id = ctx.user_id
        album.published_at = now
        album.updated_at = now
        _record_event(
            db,
            tenant_id=ctx.tenant_id,
            album_id=album.id,
            event_type=PhotoDeliveryEventType.ALBUM_PUBLISHED,
            actor_type=PhotoEventActorType.STAFF,
            actor_user_id=ctx.user_id,
            details=f"Published with {visible_count} customer-visible photo(s).",
        )
        db.commit()

    return _build_album_response(db, ctx.tenant_id, album, include_details=True)


def archive_album(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
) -> PhotoAlbumResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    now = datetime.now(UTC)
    album.status = PhotoAlbumStatus.ARCHIVED.value
    album.archived_at = now
    album.updated_at = now
    _record_event(
        db,
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        event_type=PhotoDeliveryEventType.ALBUM_ARCHIVED,
        actor_type=PhotoEventActorType.STAFF,
        actor_user_id=ctx.user_id,
    )
    db.commit()
    return _build_album_response(db, ctx.tenant_id, album, include_details=True)


def create_album_access_link(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    payload: CreateAccessLinkRequest,
) -> CreatedAccessLinkResponse:
    """Explicitly grant customer access to a published album using a hashed high-entropy token."""
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status != PhotoAlbumStatus.PUBLISHED.value:
        raise InvalidStateTransitionError(
            "Album must be published before generating a customer access link."
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_secret_token(raw_token)
    now = datetime.now(UTC)
    expires_at = now + timedelta(hours=payload.expires_in_hours)

    grant = PhotoAlbumAccessToken(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        token_hash=token_hash,
        label=(payload.label.strip() if payload.label else None),
        allow_download=payload.allow_download and album.allow_full_res_download,
        expires_at=expires_at,
        created_by_user_id=ctx.user_id,
        created_at=now,
    )
    db.add(grant)
    db.flush()
    _record_event(
        db,
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        event_type=PhotoDeliveryEventType.ACCESS_GRANTED,
        actor_type=PhotoEventActorType.STAFF,
        actor_user_id=ctx.user_id,
        details=f"Expires at {expires_at.isoformat()}",
    )
    # Transactional outbox notification — NEVER include raw_token or portal_path!
    enqueue_notification_event(
        db,
        tenant_id=ctx.tenant_id,
        event_type=NotificationEventType.PHOTO_ALBUM_ACCESS_LINK_ISSUED,
        dedupe_key=f"album_grant:{grant.id}:issued",
        source_entity_type="photo_album_access_token",
        source_entity_id=grant.id,
        payload={
            "albumTitle": album.title,
            "expiresAt": expires_at.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime(
                "%d/%m/%Y %H:%M (+07:00)"
            ),
        },
        recipient_label=grant.label or "Customer",
    )
    db.commit()

    # Use URL hash fragment (#grant=...) so raw access tokens are never sent in HTTP Referer headers
    portal_path = f"/portal/albums/{album.id}#grant={raw_token}"
    return CreatedAccessLinkResponse(
        grant=_to_grant_response(grant),
        access_token=raw_token,
        portal_path=portal_path,
    )


def revoke_album_access_link(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    grant_id: UUID,
) -> PhotoAlbumAccessTokenResponse:
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    grant = db.scalar(
        select(PhotoAlbumAccessToken).where(
            PhotoAlbumAccessToken.tenant_id == ctx.tenant_id,
            PhotoAlbumAccessToken.album_id == album.id,
            PhotoAlbumAccessToken.id == grant_id,
        )
    )
    if grant is None:
        raise ResourceNotFoundError("Album access link was not found for the current tenant.")

    if grant.revoked_at is None:
        now = datetime.now(UTC)
        grant.revoked_at = now
        grant.revoked_by_user_id = ctx.user_id
        _record_event(
            db,
            tenant_id=ctx.tenant_id,
            album_id=album.id,
            access_token_id=grant.id,
            event_type=PhotoDeliveryEventType.ACCESS_REVOKED,
            actor_type=PhotoEventActorType.STAFF,
            actor_user_id=ctx.user_id,
        )
        db.commit()

    return _to_grant_response(grant)


def get_staff_asset_bytes(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    asset_id: UUID,
    variant: str,
    storage: PhotoStorageAdapter,
) -> tuple[bytes, str, str]:
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == ctx.tenant_id,
            PhotoAsset.album_id == album_id,
            PhotoAsset.id == asset_id,
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Photo asset was not found for the current tenant.")

    if variant == "thumb":
        return storage.get_bytes(asset.thumbnail_storage_key), "image/jpeg", asset.display_filename
    if variant == "preview":
        return storage.get_bytes(asset.preview_storage_key), "image/jpeg", asset.display_filename
    return (
        storage.get_bytes(asset.original_storage_key),
        asset.detected_mime_type,
        asset.display_filename,
    )


# ---------------------------------------------------------------------------
# Customer Portal (Album-Scoped Short-Lived Session & Protected Delivery)
# ---------------------------------------------------------------------------


def exchange_access_token_for_portal_session(
    db: Session,
    *,
    raw_access_token: str,
    settings: Settings,
    client_ip: str | None,
) -> tuple[str, UUID, int, bool]:
    token_hash = hash_secret_token(raw_access_token.strip())
    grant = db.scalar(
        select(PhotoAlbumAccessToken).where(PhotoAlbumAccessToken.token_hash == token_hash)
    )
    now = datetime.now(UTC)
    if grant is None:
        raise PortalAccessDeniedError()

    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == grant.tenant_id,
            PhotoAlbum.id == grant.album_id,
        )
    )
    if (
        album is None
        or grant.revoked_at is not None
        or grant.expires_at <= now
        or album.status != PhotoAlbumStatus.PUBLISHED.value
    ):
        if album is not None:
            _record_event(
                db,
                tenant_id=album.tenant_id,
                album_id=album.id,
                access_token_id=grant.id,
                event_type=PhotoDeliveryEventType.ACCESS_DENIED,
                actor_type=PhotoEventActorType.CUSTOMER,
                client_ip=client_ip,
                details="Token expired, revoked, or album not published.",
            )
            db.commit()
        raise PortalAccessDeniedError()

    grant.last_accessed_at = now
    _record_event(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        event_type=PhotoDeliveryEventType.PORTAL_SESSION_EXCHANGED,
        actor_type=PhotoEventActorType.CUSTOMER,
        client_ip=client_ip,
    )
    db.commit()

    portal_jwt, ttl = _create_portal_jwt(
        settings,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
    )
    allow_dl = bool(album.allow_full_res_download and grant.allow_download)
    return portal_jwt, album.id, ttl, allow_dl


def create_dedicated_album_grant_for_journey(
    db: Session,
    ctx: TenantContext,
    *,
    album_id: UUID,
    expires_at: datetime,
    allow_download: bool,
    label: str,
) -> PhotoAlbumAccessToken:
    """Create a dedicated PhotoAlbumAccessToken bound exclusively to one journey grant.

    Caller owns the outer DB transaction so authorization/revocation stays atomic.
    """
    album = _get_album_or_404(db, ctx.tenant_id, album_id)
    if album.status != PhotoAlbumStatus.PUBLISHED.value:
        raise InvalidStateTransitionError(
            "Album must be published before authorizing customer journey access."
        )
    now = datetime.now(UTC)
    if expires_at <= now:
        raise InvalidStateTransitionError("Album authorization expiry must be in the future.")

    raw_secret = secrets.token_urlsafe(32)
    token = PhotoAlbumAccessToken(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        token_hash=hash_secret_token(raw_secret),
        label=label[:120],
        allow_download=bool(allow_download and album.allow_full_res_download),
        expires_at=expires_at,
        created_by_user_id=ctx.user_id,
        created_at=now,
    )
    db.add(token)
    db.flush()
    _record_event(
        db,
        tenant_id=ctx.tenant_id,
        album_id=album.id,
        access_token_id=token.id,
        event_type=PhotoDeliveryEventType.ACCESS_GRANTED,
        actor_type=PhotoEventActorType.STAFF,
        actor_user_id=ctx.user_id,
        details="Dedicated album grant explicitly authorized for customer journey.",
    )
    return token


def revoke_album_grant_in_transaction(
    db: Session,
    *,
    tenant_id: UUID,
    album_grant_id: UUID,
    revoked_by_user_id: UUID,
    now: datetime,
    reason: str,
) -> None:
    """Revoke ONLY the specified PhotoAlbumAccessToken inside an existing transaction."""
    token = db.scalar(
        select(PhotoAlbumAccessToken)
        .where(
            PhotoAlbumAccessToken.tenant_id == tenant_id,
            PhotoAlbumAccessToken.id == album_grant_id,
        )
        .with_for_update()
    )
    if token is None or token.revoked_at is not None:
        return
    token.revoked_at = now
    token.revoked_by_user_id = revoked_by_user_id
    _record_event(
        db,
        tenant_id=tenant_id,
        album_id=token.album_id,
        access_token_id=token.id,
        event_type=PhotoDeliveryEventType.ACCESS_REVOKED,
        actor_type=PhotoEventActorType.STAFF,
        actor_user_id=revoked_by_user_id,
        details=reason,
    )


def issue_portal_session_for_active_grant(
    db: Session,
    *,
    tenant_id: UUID,
    album_id: UUID,
    grant_id: UUID,
    settings: Settings,
    client_ip: str | None,
    max_session_expires_at: datetime | None = None,
) -> tuple[str, UUID, int, bool]:
    """Issue a standard ADR-009 album-scoped portal JWT for a verified active album grant.

    Used by the Customer Journey Portal bridge only after verifying explicit booking-album linkage,
    explicit per-journey album authorization, and live album + grant validity.
    """
    now = datetime.now(UTC)
    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == tenant_id,
            PhotoAlbum.id == album_id,
        )
    )
    grant = db.scalar(
        select(PhotoAlbumAccessToken).where(
            PhotoAlbumAccessToken.tenant_id == tenant_id,
            PhotoAlbumAccessToken.album_id == album_id,
            PhotoAlbumAccessToken.id == grant_id,
        )
    )
    if (
        album is None
        or grant is None
        or grant.revoked_at is not None
        or grant.expires_at <= now
        or album.status != PhotoAlbumStatus.PUBLISHED.value
    ):
        raise PortalAccessDeniedError()

    effective_end = grant.expires_at
    if max_session_expires_at is not None and max_session_expires_at < effective_end:
        effective_end = max_session_expires_at
    remaining_seconds = int((effective_end - now).total_seconds())
    if remaining_seconds <= 0:
        raise PortalAccessDeniedError()

    grant.last_accessed_at = now
    _record_event(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        event_type=PhotoDeliveryEventType.PORTAL_SESSION_EXCHANGED,
        actor_type=PhotoEventActorType.CUSTOMER,
        client_ip=client_ip,
        details="Issued via authorized customer journey session.",
    )
    db.commit()

    portal_jwt, ttl = _create_portal_jwt(
        settings,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        max_ttl_seconds=remaining_seconds,
    )
    allow_dl = bool(album.allow_full_res_download and grant.allow_download)
    return portal_jwt, album.id, ttl, allow_dl


def _validate_live_portal_grant(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    client_ip: str | None,
) -> tuple[PhotoAlbum, PhotoAlbumAccessToken]:
    """Re-verify live DB grant, album status, and strict album/tenant scope on EVERY request."""
    if session.album_id != requested_album_id:
        raise PortalAccessDeniedError(
            "Portal session is not authorized to access the requested album."
        )

    grant = db.scalar(
        select(PhotoAlbumAccessToken).where(
            PhotoAlbumAccessToken.tenant_id == session.tenant_id,
            PhotoAlbumAccessToken.album_id == session.album_id,
            PhotoAlbumAccessToken.id == session.access_token_id,
        )
    )
    album = db.scalar(
        select(PhotoAlbum).where(
            PhotoAlbum.tenant_id == session.tenant_id,
            PhotoAlbum.id == session.album_id,
        )
    )
    now = datetime.now(UTC)
    if (
        grant is None
        or album is None
        or grant.revoked_at is not None
        or grant.expires_at <= now
        or album.status != PhotoAlbumStatus.PUBLISHED.value
    ):
        if album is not None:
            _record_event(
                db,
                tenant_id=album.tenant_id,
                album_id=album.id,
                access_token_id=grant.id if grant else None,
                event_type=PhotoDeliveryEventType.ACCESS_DENIED,
                actor_type=PhotoEventActorType.CUSTOMER,
                client_ip=client_ip,
                details="Portal session denied after revocation/expiry/archive.",
            )
            db.commit()
        raise PortalAccessDeniedError()

    return album, grant


def get_portal_album_view(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    client_ip: str | None,
    settings: Settings | None = None,
) -> PortalAlbumViewResponse:
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    visible_assets = list(
        db.scalars(
            select(PhotoAsset)
            .where(
                PhotoAsset.tenant_id == album.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.is_customer_visible.is_(True),
            )
            .order_by(PhotoAsset.sort_order.asc(), PhotoAsset.created_at.asc())
        ).all()
    )
    visible_ids = {a.id for a in visible_assets}

    fav_ids = set(
        db.scalars(
            select(PhotoAssetSelection.asset_id).where(
                PhotoAssetSelection.tenant_id == album.tenant_id,
                PhotoAssetSelection.album_id == album.id,
                PhotoAssetSelection.access_token_id == grant.id,
                PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
            )
        ).all()
    ) & visible_ids

    branding = get_tenant_branding_by_id(db, album.tenant_id)
    album_can_download = bool(album.allow_full_res_download and grant.allow_download)

    grant.last_accessed_at = datetime.now(UTC)
    _record_event(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        event_type=PhotoDeliveryEventType.ALBUM_VIEWED,
        actor_type=PhotoEventActorType.CUSTOMER,
        client_ip=client_ip,
    )
    db.commit()

    portal_assets: list[PortalPhotoAssetResponse] = []
    for a in visible_assets:
        can_dl = album_can_download and a.allow_download
        portal_assets.append(
            PortalPhotoAssetResponse(
                id=a.id,
                display_filename=a.display_filename,
                detected_mime_type=a.detected_mime_type,
                width=a.width,
                height=a.height,
                byte_size=a.byte_size,
                can_download=can_dl,
                is_favorite=a.id in fav_ids,
                thumbnail_url=f"/api/v1/portal/albums/{album.id}/assets/{a.id}/thumbnail",
                preview_url=f"/api/v1/portal/albums/{album.id}/assets/{a.id}/preview",
                download_url=(
                    f"/api/v1/portal/albums/{album.id}/assets/{a.id}/download" if can_dl else None
                ),
            )
        )

    cover_id = album.cover_asset_id if album.cover_asset_id in visible_ids else None
    if cover_id is None and portal_assets:
        cover_id = portal_assets[0].id

    zip_limits = (
        PortalZipLimitsResponse(
            max_files=settings.photo_zip_max_files,
            max_source_bytes=settings.photo_zip_max_source_bytes,
            max_archive_bytes=settings.photo_zip_max_archive_bytes,
        )
        if settings is not None
        else None
    )

    return PortalAlbumViewResponse(
        album_id=album.id,
        title=album.title,
        description=album.description,
        published_at=album.published_at,
        allow_download=album_can_download,
        cover_asset_id=cover_id,
        favorite_count=len(fav_ids),
        zip_limits=zip_limits,
        branding=branding,
        assets=portal_assets,
    )


def stream_portal_asset_bytes(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    asset_id: UUID,
    variant: str,
    storage: PhotoStorageAdapter,
    client_ip: str | None,
) -> tuple[bytes, str, str]:
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == album.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
            PhotoAsset.is_customer_visible.is_(True),
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Requested photo is not available in this album.")

    if variant == "download":
        if not (album.allow_full_res_download and grant.allow_download and asset.allow_download):
            raise PortalAccessDeniedError("Full-resolution download is disabled for this photo.")
        data = storage.get_bytes(asset.original_storage_key)
        mime = asset.detected_mime_type
        _record_event(
            db,
            tenant_id=album.tenant_id,
            album_id=album.id,
            asset_id=asset.id,
            access_token_id=grant.id,
            event_type=PhotoDeliveryEventType.ASSET_DOWNLOADED,
            actor_type=PhotoEventActorType.CUSTOMER,
            client_ip=client_ip,
            details=asset.display_filename,
        )
        db.commit()
        return data, mime, asset.display_filename

    if variant == "preview":
        data = storage.get_bytes(asset.preview_storage_key)
        _record_event(
            db,
            tenant_id=album.tenant_id,
            album_id=album.id,
            asset_id=asset.id,
            access_token_id=grant.id,
            event_type=PhotoDeliveryEventType.ASSET_PREVIEWED,
            actor_type=PhotoEventActorType.CUSTOMER,
            client_ip=client_ip,
        )
        db.commit()
        return data, "image/jpeg", asset.display_filename

    # Thumbnail
    data = storage.get_bytes(asset.thumbnail_storage_key)
    return data, "image/jpeg", asset.display_filename


def create_portal_download_descriptor(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    asset_id: UUID,
    storage: PhotoStorageAdapter,
    settings: Settings,
    client_ip: str | None,
) -> dict[str, object]:
    """Authorize and return either a protected proxy path or short-lived S3 presigned URL.

    Presigned URLs are NEVER logged. When issued, they remain valid until short TTL expiry
    even if the underlying grant is subsequently revoked; proxy mode guarantees immediate
    revocation on every request.
    """
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == album.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
            PhotoAsset.is_customer_visible.is_(True),
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Requested photo is not available in this album.")
    if not (album.allow_full_res_download and grant.allow_download and asset.allow_download):
        raise PortalAccessDeniedError("Full-resolution download is disabled for this photo.")

    if settings.photo_portal_download_mode == "presigned":
        ttl = settings.photo_presigned_url_ttl_seconds
        signed = storage.generate_presigned_get_url(
            asset.original_storage_key,
            expires_in_seconds=ttl,
            download_filename=asset.display_filename,
            content_type=asset.detected_mime_type,
        )
        if signed is not None:
            _record_event(
                db,
                tenant_id=album.tenant_id,
                album_id=album.id,
                asset_id=asset.id,
                access_token_id=grant.id,
                event_type=PhotoDeliveryEventType.ASSET_DOWNLOADED,
                actor_type=PhotoEventActorType.CUSTOMER,
                client_ip=client_ip,
                details=f"presigned_issued:{asset.display_filename}",
            )
            db.commit()
            return {
                "mode": "presigned",
                "url": signed,
                "expires_in_seconds": ttl,
                "immediate_revocation_guaranteed": False,
            }

    return {
        "mode": "proxy",
        "url": f"/api/v1/portal/albums/{album.id}/assets/{asset.id}/download",
        "expires_in_seconds": None,
        "immediate_revocation_guaranteed": True,
    }


def _list_grant_favorite_ids(
    db: Session,
    *,
    tenant_id: UUID,
    album_id: UUID,
    access_token_id: UUID,
) -> list[UUID]:
    return list(
        db.scalars(
            select(PhotoAssetSelection.asset_id)
            .join(
                PhotoAsset,
                (PhotoAsset.tenant_id == PhotoAssetSelection.tenant_id)
                & (PhotoAsset.album_id == PhotoAssetSelection.album_id)
                & (PhotoAsset.id == PhotoAssetSelection.asset_id),
            )
            .where(
                PhotoAssetSelection.tenant_id == tenant_id,
                PhotoAssetSelection.album_id == album_id,
                PhotoAssetSelection.access_token_id == access_token_id,
                PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
                PhotoAsset.is_customer_visible.is_(True),
            )
            .order_by(PhotoAsset.sort_order.asc(), PhotoAsset.created_at.asc())
        ).all()
    )


def list_portal_favorites(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    client_ip: str | None,
) -> PortalFavoritesResponse:
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    ids = _list_grant_favorite_ids(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
    )
    return PortalFavoritesResponse(
        album_id=album.id,
        favorite_count=len(ids),
        asset_ids=ids,
    )


def add_portal_favorite(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    asset_id: UUID,
    client_ip: str | None,
) -> PortalFavoritesResponse:
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    asset = db.scalar(
        select(PhotoAsset).where(
            PhotoAsset.tenant_id == album.tenant_id,
            PhotoAsset.album_id == album.id,
            PhotoAsset.id == asset_id,
            PhotoAsset.is_customer_visible.is_(True),
        )
    )
    if asset is None:
        raise ResourceNotFoundError("Photo asset is not visible in this album.")

    now = datetime.now(UTC)
    stmt = (
        pg_insert(PhotoAssetSelection)
        .values(
            id=uuid4(),
            tenant_id=album.tenant_id,
            album_id=album.id,
            asset_id=asset.id,
            access_token_id=grant.id,
            selection_type=PhotoSelectionType.FAVORITE.value,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(
            index_elements=[
                "tenant_id",
                "album_id",
                "access_token_id",
                "asset_id",
                "selection_type",
            ]
        )
    )
    db.execute(stmt)
    db.commit()
    ids = _list_grant_favorite_ids(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
    )
    return PortalFavoritesResponse(
        album_id=album.id,
        favorite_count=len(ids),
        asset_ids=ids,
    )


def remove_portal_favorite(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    asset_id: UUID,
    client_ip: str | None,
) -> PortalFavoritesResponse:
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    db.execute(
        delete(PhotoAssetSelection).where(
            PhotoAssetSelection.tenant_id == album.tenant_id,
            PhotoAssetSelection.album_id == album.id,
            PhotoAssetSelection.access_token_id == grant.id,
            PhotoAssetSelection.asset_id == asset_id,
            PhotoAssetSelection.selection_type == PhotoSelectionType.FAVORITE.value,
        )
    )
    db.commit()
    ids = _list_grant_favorite_ids(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
    )
    return PortalFavoritesResponse(
        album_id=album.id,
        favorite_count=len(ids),
        asset_ids=ids,
    )


def prepare_portal_zip_export(
    db: Session,
    *,
    session: VerifiedPortalSession,
    requested_album_id: UUID,
    payload: PortalZipExportRequest,
    storage: PhotoStorageAdapter,
    limiter: ZipLeaseLimiterProtocol,
    settings: Settings,
    client_ip: str | None,
) -> tuple[object, str, int]:
    """Authorize and build a bounded temporary ZIP archive for selected/favorite/all photos."""
    album, grant = _validate_live_portal_grant(
        db,
        session=session,
        requested_album_id=requested_album_id,
        client_ip=client_ip,
    )
    if not (album.allow_full_res_download and grant.allow_download):
        raise PortalAccessDeniedError("Full-resolution ZIP downloads are disabled for this link.")

    eligible_assets = list(
        db.scalars(
            select(PhotoAsset)
            .where(
                PhotoAsset.tenant_id == album.tenant_id,
                PhotoAsset.album_id == album.id,
                PhotoAsset.is_customer_visible.is_(True),
                PhotoAsset.allow_download.is_(True),
            )
            .order_by(PhotoAsset.sort_order.asc(), PhotoAsset.created_at.asc())
        ).all()
    )
    eligible_by_id = {a.id: a for a in eligible_assets}

    selected_assets: list[PhotoAsset]
    if payload.mode == "selected":
        if not payload.asset_ids:
            raise ZipExportLimitExceededError("Select at least one photo to export as ZIP.")
        dedup_ids: list[UUID] = []
        seen: set[UUID] = set()
        for aid in payload.asset_ids:
            if aid not in seen:
                seen.add(aid)
                dedup_ids.append(aid)
        # Reject any hidden, non-downloadable, cross-album, or cross-tenant asset ID!
        for aid in dedup_ids:
            if aid not in eligible_by_id:
                raise ResourceNotFoundError(
                    "One or more requested photos are not eligible for download in this album."
                )
        selected_assets = [eligible_by_id[aid] for aid in dedup_ids]
    elif payload.mode == "favorites":
        fav_ids = _list_grant_favorite_ids(
            db,
            tenant_id=album.tenant_id,
            album_id=album.id,
            access_token_id=grant.id,
        )
        selected_assets = [eligible_by_id[aid] for aid in fav_ids if aid in eligible_by_id]
        if not selected_assets:
            raise ZipExportLimitExceededError(
                "No downloadable favorite photos are currently selected."
            )
    else:
        selected_assets = eligible_assets
        if not selected_assets:
            raise ZipExportLimitExceededError("This album has no downloadable photos.")

    items = [
        ZipExportItem(
            display_filename=a.display_filename,
            storage_key=a.original_storage_key,
            expected_byte_size=a.byte_size,
        )
        for a in selected_assets
    ]
    limits = ZipExportLimits(
        max_files=settings.photo_zip_max_files,
        max_source_bytes=settings.photo_zip_max_source_bytes,
        max_archive_bytes=settings.photo_zip_max_archive_bytes,
        max_duration_seconds=settings.photo_zip_max_duration_seconds,
    )

    try:
        zip_path, zip_size = build_bounded_zip_tempfile(
            items=items,
            storage=storage,
            limits=limits,
            limiter=limiter,
        )
    except ZipExportLimitExceededError:
        _record_event(
            db,
            tenant_id=album.tenant_id,
            album_id=album.id,
            access_token_id=grant.id,
            event_type=PhotoDeliveryEventType.ZIP_DENIED,
            actor_type=PhotoEventActorType.CUSTOMER,
            client_ip=client_ip,
            details=f"mode={payload.mode};count={len(items)}",
        )
        db.commit()
        raise

    _record_event(
        db,
        tenant_id=album.tenant_id,
        album_id=album.id,
        access_token_id=grant.id,
        event_type=PhotoDeliveryEventType.ZIP_DOWNLOADED,
        actor_type=PhotoEventActorType.CUSTOMER,
        client_ip=client_ip,
        details=f"mode={payload.mode};files={len(items)};bytes={zip_size}",
    )
    db.commit()

    download_filename = sanitize_zip_download_filename(album.title)
    return zip_path, download_filename, zip_size
