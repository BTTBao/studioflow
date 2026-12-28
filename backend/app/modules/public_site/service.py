from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidPublicSiteDataError,
    PublicSlugConflictError,
    PublicStudioNotFoundError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.photo_delivery.storage import PhotoStorageAdapter
from app.modules.public_site.costume_service import count_published_costumes_for_tenant
from app.modules.public_site.image_processor import (
    build_public_portfolio_storage_key,
    process_public_portfolio_image,
)
from app.modules.public_site.models import (
    PublicCostumeListing,
    PublicPortfolioAsset,
    PublicServiceListing,
    PublicSiteStatus,
    PublicStudioProfile,
)
from app.modules.public_site.schemas import (
    OwnerPortfolioAssetResponse,
    OwnerPublicServiceListingResponse,
    OwnerPublicStudioProfileResponse,
    PublicBrandingView,
    PublicContactView,
    PublicPortfolioItemView,
    PublicProfileContent,
    PublicServiceDeliverablesView,
    PublicServicePackageView,
    PublicStudioSiteResponse,
    UpdatePortfolioAssetRequest,
    UpdatePublicStudioProfileRequest,
    UpsertPublicServiceListingRequest,
)
from app.modules.public_site.validators import (
    generate_default_slug,
    generate_service_slug,
    validate_contact_email,
    validate_contact_phone,
    validate_safe_text,
    validate_service_slug,
    validate_social_links,
    validate_studio_slug,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.studio_services.models import (
    ServicePackageItemType,
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServicePackage,
    StudioServicePackageItem,
    StudioServicePackageVersion,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.service import get_tenant_branding_by_id

_PUBLIC_SAFE_ITEM_TYPES: frozenset[str] = frozenset(
    {
        ServicePackageItemType.DELIVERABLE.value,
        ServicePackageItemType.MAKEUP_SERVICE.value,
        ServicePackageItemType.COSTUME_COMPONENT.value,
        ServicePackageItemType.ADDON.value,
    }
)


def _branding_view(db: Session, tenant_id: UUID) -> PublicBrandingView:
    b = get_tenant_branding_by_id(db, tenant_id)
    return PublicBrandingView(
        studioName=b.studio_name,
        logoUrl=b.logo_url,
        primaryColor=b.primary_color,
        accentColor=b.accent_color,
        surfaceColor=b.surface_color,
        primaryForegroundColor=b.primary_foreground_color,
        accentForegroundColor=b.accent_foreground_color,
        surfaceForegroundColor=b.surface_foreground_color,
    )


def _owner_asset_url(asset_id: UUID, *, variant: str = "display") -> str:
    if variant == "thumb":
        return f"/api/v1/public-site/assets/{asset_id}/content?variant=thumb"
    return f"/api/v1/public-site/assets/{asset_id}/content"


def _public_asset_url(slug: str, asset_id: UUID, *, variant: str = "display") -> str:
    if variant == "thumb":
        return f"/api/v1/public/studios/{slug}/assets/{asset_id}?variant=thumb"
    return f"/api/v1/public/studios/{slug}/assets/{asset_id}"


def _to_owner_asset_response(asset: PublicPortfolioAsset) -> OwnerPortfolioAssetResponse:
    return OwnerPortfolioAssetResponse(
        id=asset.id,
        title=asset.title,
        caption=asset.caption,
        category=asset.category,
        altText=asset.alt_text,
        mimeType=asset.mime_type,
        width=asset.width,
        height=asset.height,
        byteSize=asset.byte_size,
        isPublished=asset.is_published,
        displayOrder=asset.display_order,
        previewUrl=_owner_asset_url(asset.id, variant="display"),
        thumbnailUrl=_owner_asset_url(asset.id, variant="thumb"),
        createdAt=asset.created_at,
        updatedAt=asset.updated_at,
    )


def _to_public_portfolio_item(
    asset: PublicPortfolioAsset,
    *,
    slug: str,
    is_preview: bool,
) -> PublicPortfolioItemView:
    img_url = (
        _owner_asset_url(asset.id, variant="display")
        if is_preview
        else _public_asset_url(slug, asset.id, variant="display")
    )
    thumb_url = (
        _owner_asset_url(asset.id, variant="thumb")
        if is_preview
        else _public_asset_url(slug, asset.id, variant="thumb")
    )
    return PublicPortfolioItemView(
        id=asset.id,
        title=asset.title,
        caption=asset.caption,
        category=asset.category,
        altText=asset.alt_text,
        width=asset.width,
        height=asset.height,
        imageUrl=img_url,
        thumbnailUrl=thumb_url,
        displayOrder=asset.display_order,
    )


def _draft_to_content(profile: PublicStudioProfile) -> PublicProfileContent:
    return PublicProfileContent(
        displayName=profile.draft_display_name,
        tagline=profile.draft_tagline,
        description=profile.draft_description,
        aboutStory=profile.draft_about_story,
        contactPhone=profile.draft_contact_phone,
        contactEmail=profile.draft_contact_email,
        businessAddress=profile.draft_business_address,
        openingHours=profile.draft_opening_hours,
        socialLinks=dict(profile.draft_social_links or {}),
        heroAssetId=profile.draft_hero_asset_id,
    )


def _snapshot_dict_to_content(snapshot: dict[str, Any]) -> PublicProfileContent:
    raw_hero = snapshot.get("heroAssetId")
    hero_id: UUID | None = None
    if isinstance(raw_hero, str) and raw_hero:
        hero_id = UUID(raw_hero)
    elif isinstance(raw_hero, UUID):
        hero_id = raw_hero
    return PublicProfileContent(
        displayName=str(snapshot.get("displayName", "")),
        tagline=snapshot.get("tagline"),
        description=snapshot.get("description"),
        aboutStory=snapshot.get("aboutStory"),
        contactPhone=snapshot.get("contactPhone"),
        contactEmail=snapshot.get("contactEmail"),
        businessAddress=snapshot.get("businessAddress"),
        openingHours=snapshot.get("openingHours"),
        socialLinks=dict(snapshot.get("socialLinks") or {}),
        heroAssetId=hero_id,
    )


def _draft_to_snapshot_dict(profile: PublicStudioProfile) -> dict[str, Any]:
    return {
        "displayName": profile.draft_display_name,
        "tagline": profile.draft_tagline,
        "description": profile.draft_description,
        "aboutStory": profile.draft_about_story,
        "contactPhone": profile.draft_contact_phone,
        "contactEmail": profile.draft_contact_email,
        "businessAddress": profile.draft_business_address,
        "openingHours": profile.draft_opening_hours,
        "socialLinks": dict(profile.draft_social_links or {}),
        "heroAssetId": str(profile.draft_hero_asset_id) if profile.draft_hero_asset_id else None,
    }


def _to_owner_response(
    db: Session,
    *,
    tenant_id: UUID,
    profile: PublicStudioProfile | None,
) -> OwnerPublicStudioProfileResponse:
    branding = _branding_view(db, tenant_id)
    if profile is None:
        default_slug = generate_default_slug(branding.studio_name, str(tenant_id)[:6])
        return OwnerPublicStudioProfileResponse(
            configured=False,
            slug=default_slug,
            publishedSlug=None,
            publicUrlPath=f"/s/{default_slug}",
            status=PublicSiteStatus.DRAFT.value,
            publicationVersion=0,
            hasUnpublishedChanges=True,
            draft=PublicProfileContent(
                displayName=branding.studio_name,
                tagline=None,
                description=None,
                aboutStory=None,
                contactPhone=None,
                contactEmail=None,
                businessAddress=None,
                openingHours=None,
                socialLinks={},
                heroAssetId=None,
            ),
            publishedSnapshot=None,
            branding=branding,
            publishedAt=None,
            updatedAt=None,
        )

    draft_dict = _draft_to_snapshot_dict(profile)
    published_content = (
        _snapshot_dict_to_content(profile.published_snapshot)
        if profile.published_snapshot is not None
        else None
    )
    has_unpublished = (
        profile.status != PublicSiteStatus.PUBLISHED.value
        or profile.published_snapshot is None
        or profile.published_slug != profile.slug
        or profile.published_snapshot != draft_dict
    )
    live_or_draft_slug = profile.published_slug or profile.slug
    return OwnerPublicStudioProfileResponse(
        configured=True,
        slug=profile.slug,
        publishedSlug=profile.published_slug,
        publicUrlPath=f"/s/{live_or_draft_slug}",
        status=profile.status,
        publicationVersion=profile.publication_version,
        hasUnpublishedChanges=has_unpublished,
        draft=_draft_to_content(profile),
        publishedSnapshot=published_content,
        branding=branding,
        publishedAt=profile.published_at,
        updatedAt=profile.updated_at,
    )


def _require_tenant_portfolio_asset(
    db: Session,
    *,
    tenant_id: UUID,
    asset_id: UUID,
) -> PublicPortfolioAsset:
    asset = db.execute(
        select(PublicPortfolioAsset).where(
            PublicPortfolioAsset.tenant_id == tenant_id,
            PublicPortfolioAsset.id == asset_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise InvalidPublicSiteDataError(
            "Selected portfolio image does not exist in this studio."
        )
    return asset


def _load_public_services(
    db: Session,
    *,
    tenant_id: UUID,
    slug: str,
    is_preview: bool,
    only_service_slug: str | None = None,
) -> list[PublicServicePackageView]:
    """Load strict customer-facing service package views from published versions only."""
    stmt = (
        select(PublicServiceListing, StudioServicePackage, StudioServicePackageVersion)
        .join(
            StudioServicePackage,
            (StudioServicePackage.tenant_id == PublicServiceListing.tenant_id)
            & (StudioServicePackage.id == PublicServiceListing.package_id),
        )
        .join(
            StudioServicePackageVersion,
            (StudioServicePackageVersion.tenant_id == StudioServicePackage.tenant_id)
            & (StudioServicePackageVersion.id == StudioServicePackage.active_version_id),
        )
        .where(
            PublicServiceListing.tenant_id == tenant_id,
            PublicServiceListing.is_published.is_(True),
            StudioServicePackage.status == ServicePackageStatus.ACTIVE.value,
            StudioServicePackageVersion.status == ServicePackageVersionStatus.PUBLISHED.value,
        )
        .order_by(PublicServiceListing.display_order.asc(), PublicServiceListing.created_at.asc())
    )
    if only_service_slug is not None:
        stmt = stmt.where(PublicServiceListing.public_slug == only_service_slug)

    rows = db.execute(stmt).all()
    if not rows:
        return []

    version_ids = [ver.id for _, _, ver in rows]
    cover_ids = [lst.cover_asset_id for lst, _, _ in rows if lst.cover_asset_id is not None]

    items_by_version: dict[UUID, list[str]] = {vid: [] for vid in version_ids}
    item_rows = (
        db.execute(
            select(StudioServicePackageItem)
            .where(
                StudioServicePackageItem.tenant_id == tenant_id,
                StudioServicePackageItem.package_version_id.in_(version_ids),
            )
            .order_by(StudioServicePackageItem.created_at.asc())
        )
        .scalars()
        .all()
    )
    for item in item_rows:
        if item.item_type not in _PUBLIC_SAFE_ITEM_TYPES:
            continue
        label = item.label.strip()
        if not label:
            continue
        entry = f"{item.quantity}x {label}" if item.quantity > 1 else label
        items_by_version[item.package_version_id].append(entry)

    allowed_covers: set[UUID] = set()
    if cover_ids:
        cover_stmt = select(PublicPortfolioAsset.id).where(
            PublicPortfolioAsset.tenant_id == tenant_id,
            PublicPortfolioAsset.id.in_(cover_ids),
        )
        if not is_preview:
            cover_stmt = cover_stmt.where(PublicPortfolioAsset.is_published.is_(True))
        allowed_covers = set(db.execute(cover_stmt).scalars().all())

    results: list[PublicServicePackageView] = []
    for listing, _pkg, ver in rows:
        cover_url: str | None = None
        if listing.cover_asset_id is not None and listing.cover_asset_id in allowed_covers:
            cover_url = (
                _owner_asset_url(listing.cover_asset_id, variant="display")
                if is_preview
                else _public_asset_url(slug, listing.cover_asset_id, variant="display")
            )
        show_price = listing.show_reference_price
        results.append(
            PublicServicePackageView(
                slug=listing.public_slug,
                name=listing.public_title or ver.name_snapshot,
                category=ver.category_snapshot,
                description=(
                    listing.public_description or ver.customer_description or ver.description
                ),
                imageUrl=cover_url,
                referencePriceVnd=ver.reference_price_vnd if show_price else None,
                currency=ver.currency if show_price else None,
                estimatedDurationMinutes=ver.planned_duration_minutes,
                sessionsCount=ver.required_sessions_count,
                deliverables=PublicServiceDeliverablesView(
                    editedPhotosCount=ver.included_edited_photos_count,
                    deliveredPhotosCount=ver.included_delivered_photos_count,
                    includesMakeup=ver.includes_makeup,
                    includesCostumeRental=ver.includes_costume_rental,
                    costumeAllowanceCount=ver.costume_allowance_count,
                    highlights=items_by_version.get(ver.id, []),
                ),
            )
        )
    return results


# ---------------------------------------------------------------------------
# Owner Management: Profile
# ---------------------------------------------------------------------------


def get_owner_public_profile(
    db: Session,
    ctx: TenantContext,
) -> OwnerPublicStudioProfileResponse:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)
    profile = db.get(PublicStudioProfile, ctx.tenant_id)
    return _to_owner_response(db, tenant_id=ctx.tenant_id, profile=profile)


def upsert_owner_public_profile(
    db: Session,
    ctx: TenantContext,
    payload: UpdatePublicStudioProfileRequest,
) -> OwnerPublicStudioProfileResponse:
    """Create or update editable draft fields without modifying live published snapshot."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    slug = validate_studio_slug(payload.slug)
    display_name = validate_safe_text(
        payload.display_name,
        field_name="displayName",
        max_length=120,
        required=True,
    )
    assert display_name is not None
    tagline = validate_safe_text(payload.tagline, field_name="tagline", max_length=220)
    description = validate_safe_text(
        payload.description,
        field_name="description",
        max_length=4000,
        allow_newlines=True,
    )
    about_story = validate_safe_text(
        payload.about_story,
        field_name="aboutStory",
        max_length=8000,
        allow_newlines=True,
    )
    contact_phone = validate_contact_phone(payload.contact_phone)
    contact_email = validate_contact_email(payload.contact_email)
    business_address = validate_safe_text(
        payload.business_address,
        field_name="businessAddress",
        max_length=300,
    )
    opening_hours = validate_safe_text(
        payload.opening_hours,
        field_name="openingHours",
        max_length=180,
    )
    social_links = validate_social_links(payload.social_links)

    if payload.hero_asset_id is not None:
        _require_tenant_portfolio_asset(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=payload.hero_asset_id,
        )

    existing_slug_owner = db.execute(
        select(PublicStudioProfile.tenant_id).where(
            or_(
                PublicStudioProfile.slug == slug,
                PublicStudioProfile.published_slug == slug,
            ),
            PublicStudioProfile.tenant_id != ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if existing_slug_owner is not None:
        raise PublicSlugConflictError()

    now = datetime.now(UTC)
    profile = db.execute(
        select(PublicStudioProfile)
        .where(PublicStudioProfile.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()

    if profile is None:
        profile = PublicStudioProfile(
            tenant_id=ctx.tenant_id,
            slug=slug,
            draft_display_name=display_name,
            draft_tagline=tagline,
            draft_description=description,
            draft_about_story=about_story,
            draft_contact_phone=contact_phone,
            draft_contact_email=contact_email,
            draft_business_address=business_address,
            draft_opening_hours=opening_hours,
            draft_social_links=social_links,
            draft_hero_asset_id=payload.hero_asset_id,
            status=PublicSiteStatus.DRAFT.value,
            publication_version=0,
            published_snapshot=None,
            updated_by_user_id=ctx.user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(profile)
    else:
        profile.slug = slug
        profile.draft_display_name = display_name
        profile.draft_tagline = tagline
        profile.draft_description = description
        profile.draft_about_story = about_story
        profile.draft_contact_phone = contact_phone
        profile.draft_contact_email = contact_email
        profile.draft_business_address = business_address
        profile.draft_opening_hours = opening_hours
        profile.draft_social_links = social_links
        profile.draft_hero_asset_id = payload.hero_asset_id
        profile.updated_by_user_id = ctx.user_id
        profile.updated_at = now

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise PublicSlugConflictError() from None
        raise InvalidPublicSiteDataError("Failed to persist public studio profile.") from None

    db.refresh(profile)
    return _to_owner_response(db, tenant_id=ctx.tenant_id, profile=profile)


def publish_public_profile(
    db: Session,
    ctx: TenantContext,
) -> OwnerPublicStudioProfileResponse:
    """Snapshot current draft content into the live published website."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    profile = db.execute(
        select(PublicStudioProfile)
        .where(PublicStudioProfile.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if profile is None:
        raise InvalidPublicSiteDataError(
            "Save your studio website profile before publishing."
        )

    validate_studio_slug(profile.slug)
    validate_safe_text(
        profile.draft_display_name,
        field_name="displayName",
        max_length=120,
        required=True,
    )

    now = datetime.now(UTC)
    profile.published_slug = profile.slug
    profile.published_snapshot = _draft_to_snapshot_dict(profile)
    profile.status = PublicSiteStatus.PUBLISHED.value
    profile.publication_version += 1
    profile.published_at = now
    profile.published_by_user_id = ctx.user_id
    profile.updated_by_user_id = ctx.user_id
    profile.updated_at = now

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise PublicSlugConflictError() from None
        raise InvalidPublicSiteDataError("Failed to publish public studio profile.") from None
    db.refresh(profile)
    return _to_owner_response(db, tenant_id=ctx.tenant_id, profile=profile)


def unpublish_public_profile(
    db: Session,
    ctx: TenantContext,
) -> OwnerPublicStudioProfileResponse:
    """Take the studio website offline while preserving draft and last snapshot."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    profile = db.execute(
        select(PublicStudioProfile)
        .where(PublicStudioProfile.tenant_id == ctx.tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if profile is None:
        raise InvalidPublicSiteDataError("Studio website profile has not been configured yet.")

    now = datetime.now(UTC)
    profile.status = PublicSiteStatus.UNPUBLISHED.value
    profile.updated_by_user_id = ctx.user_id
    profile.updated_at = now

    db.commit()
    db.refresh(profile)
    return _to_owner_response(db, tenant_id=ctx.tenant_id, profile=profile)


# ---------------------------------------------------------------------------
# Owner Management: Public Portfolio Assets
# ---------------------------------------------------------------------------


def list_owner_portfolio_assets(
    db: Session,
    ctx: TenantContext,
) -> list[OwnerPortfolioAssetResponse]:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)
    assets = (
        db.execute(
            select(PublicPortfolioAsset)
            .where(PublicPortfolioAsset.tenant_id == ctx.tenant_id)
            .order_by(
                PublicPortfolioAsset.display_order.asc(),
                PublicPortfolioAsset.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [_to_owner_asset_response(a) for a in assets]


def upload_owner_portfolio_asset(
    db: Session,
    ctx: TenantContext,
    *,
    storage: PhotoStorageAdapter,
    raw_bytes: bytes,
    title: str | None,
    caption: str | None,
    category: str | None,
    alt_text: str | None,
    is_published: bool,
    display_order: int,
) -> OwnerPortfolioAssetResponse:
    """Validate, strip EXIF/GPS, and store an owner-authorized public portfolio image."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    clean_title = validate_safe_text(title, field_name="title", max_length=160)
    clean_caption = validate_safe_text(caption, field_name="caption", max_length=400)
    clean_category = validate_safe_text(category, field_name="category", max_length=64)
    clean_alt = validate_safe_text(
        alt_text or clean_title or "Ảnh portfolio studio",
        field_name="altText",
        max_length=240,
        required=True,
    )
    assert clean_alt is not None

    if display_order < 0 or display_order > 9999:
        raise InvalidPublicSiteDataError("displayOrder must be between 0 and 9999.")

    processed = process_public_portfolio_image(raw_bytes)
    asset_id = uuid4()
    display_key = build_public_portfolio_storage_key(
        tenant_id=ctx.tenant_id,
        variant="display",
        asset_id=asset_id,
    )
    thumb_key = build_public_portfolio_storage_key(
        tenant_id=ctx.tenant_id,
        variant="thumb",
        asset_id=asset_id,
    )

    storage.put_bytes(display_key, processed.display_bytes, content_type=processed.mime_type)
    try:
        storage.put_bytes(thumb_key, processed.thumb_bytes, content_type=processed.mime_type)
    except Exception:
        storage.delete(display_key)
        raise

    now = datetime.now(UTC)
    asset = PublicPortfolioAsset(
        id=asset_id,
        tenant_id=ctx.tenant_id,
        title=clean_title,
        caption=clean_caption,
        category=clean_category,
        alt_text=clean_alt,
        mime_type=processed.mime_type,
        width=processed.width,
        height=processed.height,
        byte_size=processed.byte_size,
        sha256_checksum=processed.sha256_checksum,
        storage_key=display_key,
        thumb_storage_key=thumb_key,
        is_published=is_published,
        display_order=display_order,
        uploaded_by_user_id=ctx.user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(asset)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(display_key)
        storage.delete(thumb_key)
        raise

    db.refresh(asset)
    return _to_owner_asset_response(asset)


def update_owner_portfolio_asset(
    db: Session,
    ctx: TenantContext,
    *,
    asset_id: UUID,
    payload: UpdatePortfolioAssetRequest,
) -> OwnerPortfolioAssetResponse:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)
    asset = db.execute(
        select(PublicPortfolioAsset)
        .where(
            PublicPortfolioAsset.tenant_id == ctx.tenant_id,
            PublicPortfolioAsset.id == asset_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if asset is None:
        raise ResourceNotFoundError("Portfolio asset not found.")

    fields = payload.model_fields_set
    if "title" in fields:
        asset.title = validate_safe_text(payload.title, field_name="title", max_length=160)
    if "caption" in fields:
        asset.caption = validate_safe_text(payload.caption, field_name="caption", max_length=400)
    if "category" in fields:
        asset.category = validate_safe_text(
            payload.category, field_name="category", max_length=64
        )
    if "alt_text" in fields and payload.alt_text is not None:
        clean_alt = validate_safe_text(
            payload.alt_text,
            field_name="altText",
            max_length=240,
            required=True,
        )
        assert clean_alt is not None
        asset.alt_text = clean_alt
    if "is_published" in fields and payload.is_published is not None:
        asset.is_published = payload.is_published
    if "display_order" in fields and payload.display_order is not None:
        asset.display_order = payload.display_order

    asset.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(asset)
    return _to_owner_asset_response(asset)


def delete_owner_portfolio_asset(
    db: Session,
    ctx: TenantContext,
    *,
    storage: PhotoStorageAdapter,
    asset_id: UUID,
) -> None:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)
    asset = db.execute(
        select(PublicPortfolioAsset)
        .where(
            PublicPortfolioAsset.tenant_id == ctx.tenant_id,
            PublicPortfolioAsset.id == asset_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if asset is None:
        raise ResourceNotFoundError("Portfolio asset not found.")

    display_key = asset.storage_key
    thumb_key = asset.thumb_storage_key

    # Clear FK references safely before deleting the portfolio asset row
    db.execute(
        update(PublicStudioProfile)
        .where(
            PublicStudioProfile.tenant_id == ctx.tenant_id,
            PublicStudioProfile.draft_hero_asset_id == asset_id,
        )
        .values(draft_hero_asset_id=None)
    )
    db.execute(
        update(PublicServiceListing)
        .where(
            PublicServiceListing.tenant_id == ctx.tenant_id,
            PublicServiceListing.cover_asset_id == asset_id,
        )
        .values(cover_asset_id=None)
    )
    db.execute(
        update(PublicCostumeListing)
        .where(
            PublicCostumeListing.tenant_id == ctx.tenant_id,
            PublicCostumeListing.cover_asset_id == asset_id,
        )
        .values(cover_asset_id=None)
    )
    asset_id_str = str(asset_id)
    costume_rows = list(
        db.scalars(
            select(PublicCostumeListing).where(PublicCostumeListing.tenant_id == ctx.tenant_id)
        )
    )
    for c_row in costume_rows:
        if isinstance(c_row.gallery_asset_ids, list) and asset_id_str in c_row.gallery_asset_ids:
            c_row.gallery_asset_ids = [x for x in c_row.gallery_asset_ids if x != asset_id_str]
    db.delete(asset)
    db.commit()

    storage.delete(display_key)
    storage.delete(thumb_key)


def stream_owner_portfolio_asset(
    db: Session,
    ctx: TenantContext,
    *,
    storage: PhotoStorageAdapter,
    asset_id: UUID,
    variant: str,
) -> tuple[Iterator[bytes], str]:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)
    asset = db.execute(
        select(PublicPortfolioAsset).where(
            PublicPortfolioAsset.tenant_id == ctx.tenant_id,
            PublicPortfolioAsset.id == asset_id,
        )
    ).scalar_one_or_none()
    if asset is None:
        raise ResourceNotFoundError("Portfolio asset not found.")
    key = asset.thumb_storage_key if variant == "thumb" else asset.storage_key
    return storage.open_stream(key), asset.mime_type


# ---------------------------------------------------------------------------
# Owner Management: Public Service Listings
# ---------------------------------------------------------------------------


def list_owner_public_services(
    db: Session,
    ctx: TenantContext,
) -> list[OwnerPublicServiceListingResponse]:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    packages = (
        db.execute(
            select(StudioServicePackage)
            .where(StudioServicePackage.tenant_id == ctx.tenant_id)
            .order_by(StudioServicePackage.created_at.desc())
        )
        .scalars()
        .all()
    )
    if not packages:
        return []

    listings_by_pkg: dict[UUID, PublicServiceListing] = {
        row.package_id: row
        for row in db.execute(
            select(PublicServiceListing).where(PublicServiceListing.tenant_id == ctx.tenant_id)
        )
        .scalars()
        .all()
    }

    active_ver_ids = [p.active_version_id for p in packages if p.active_version_id is not None]
    versions_by_id: dict[UUID, StudioServicePackageVersion] = {}
    if active_ver_ids:
        for ver in (
            db.execute(
                select(StudioServicePackageVersion).where(
                    StudioServicePackageVersion.tenant_id == ctx.tenant_id,
                    StudioServicePackageVersion.id.in_(active_ver_ids),
                )
            )
            .scalars()
            .all()
        ):
            versions_by_id[ver.id] = ver

    out: list[OwnerPublicServiceListingResponse] = []
    for pkg in packages:
        ver = versions_by_id.get(pkg.active_version_id) if pkg.active_version_id else None
        has_pub_ver = (
            ver is not None and ver.status == ServicePackageVersionStatus.PUBLISHED.value
        )
        can_pub = pkg.status == ServicePackageStatus.ACTIVE.value and has_pub_ver
        listing = listings_by_pkg.get(pkg.id)
        default_slug = generate_service_slug(pkg.name, str(pkg.id)[:6])
        out.append(
            OwnerPublicServiceListingResponse(
                packageId=pkg.id,
                packageCode=pkg.code,
                packageName=ver.name_snapshot if ver else pkg.name,
                packageStatus=pkg.status,
                category=ver.category_snapshot if ver else pkg.category,
                hasPublishedVersion=has_pub_ver,
                canPublishToWebsite=can_pub,
                publishedVersionNumber=ver.version_number if has_pub_ver and ver else None,
                referencePriceVnd=ver.reference_price_vnd if has_pub_ver and ver else None,
                estimatedDurationMinutes=(
                    ver.planned_duration_minutes if has_pub_ver and ver else None
                ),
                publicSlug=listing.public_slug if listing else default_slug,
                isPublished=bool(listing.is_published and can_pub) if listing else False,
                showReferencePrice=listing.show_reference_price if listing else False,
                publicTitle=listing.public_title if listing else None,
                publicDescription=listing.public_description if listing else None,
                coverAssetId=listing.cover_asset_id if listing else None,
                displayOrder=listing.display_order if listing else 0,
            )
        )
    return out


def upsert_owner_public_service(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
    payload: UpsertPublicServiceListingRequest,
) -> OwnerPublicServiceListingResponse:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    pkg = db.execute(
        select(StudioServicePackage).where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
    ).scalar_one_or_none()
    if pkg is None:
        raise ResourceNotFoundError("Service package not found for this studio.")

    ver: StudioServicePackageVersion | None = None
    if pkg.active_version_id is not None:
        ver = db.execute(
            select(StudioServicePackageVersion).where(
                StudioServicePackageVersion.tenant_id == ctx.tenant_id,
                StudioServicePackageVersion.id == pkg.active_version_id,
            )
        ).scalar_one_or_none()

    has_pub_ver = ver is not None and ver.status == ServicePackageVersionStatus.PUBLISHED.value
    can_pub = pkg.status == ServicePackageStatus.ACTIVE.value and has_pub_ver
    if payload.is_published and not can_pub:
        raise InvalidPublicSiteDataError(
            "Only active service packages with a published version can be shown on the website."
        )

    if payload.cover_asset_id is not None:
        _require_tenant_portfolio_asset(
            db,
            tenant_id=ctx.tenant_id,
            asset_id=payload.cover_asset_id,
        )

    public_slug = (
        validate_service_slug(payload.public_slug)
        if payload.public_slug is not None
        else generate_service_slug(pkg.name, str(pkg.id)[:6])
    )
    public_title = validate_safe_text(
        payload.public_title, field_name="publicTitle", max_length=160
    )
    public_description = validate_safe_text(
        payload.public_description,
        field_name="publicDescription",
        max_length=4000,
        allow_newlines=True,
    )

    now = datetime.now(UTC)
    listing = db.execute(
        select(PublicServiceListing)
        .where(
            PublicServiceListing.tenant_id == ctx.tenant_id,
            PublicServiceListing.package_id == package_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if listing is None:
        listing = PublicServiceListing(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            package_id=package_id,
            public_slug=public_slug,
            is_published=payload.is_published,
            show_reference_price=payload.show_reference_price,
            public_title=public_title,
            public_description=public_description,
            cover_asset_id=payload.cover_asset_id,
            display_order=payload.display_order,
            updated_by_user_id=ctx.user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(listing)
    else:
        listing.public_slug = public_slug
        listing.is_published = payload.is_published
        listing.show_reference_price = payload.show_reference_price
        listing.public_title = public_title
        listing.public_description = public_description
        listing.cover_asset_id = payload.cover_asset_id
        listing.display_order = payload.display_order
        listing.updated_by_user_id = ctx.user_id
        listing.updated_at = now

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise PublicSlugConflictError(
                "Another service package in this studio already uses that public slug."
            ) from None
        raise InvalidPublicSiteDataError("Failed to save service website visibility.") from None

    db.refresh(listing)
    return OwnerPublicServiceListingResponse(
        packageId=pkg.id,
        packageCode=pkg.code,
        packageName=ver.name_snapshot if ver else pkg.name,
        packageStatus=pkg.status,
        category=ver.category_snapshot if ver else pkg.category,
        hasPublishedVersion=has_pub_ver,
        canPublishToWebsite=can_pub,
        publishedVersionNumber=ver.version_number if has_pub_ver and ver else None,
        referencePriceVnd=ver.reference_price_vnd if has_pub_ver and ver else None,
        estimatedDurationMinutes=ver.planned_duration_minutes if has_pub_ver and ver else None,
        publicSlug=listing.public_slug,
        isPublished=listing.is_published,
        showReferencePrice=listing.show_reference_price,
        publicTitle=listing.public_title,
        publicDescription=listing.public_description,
        coverAssetId=listing.cover_asset_id,
        displayOrder=listing.display_order,
    )


# ---------------------------------------------------------------------------
# Owner Draft Preview & Unauthenticated Public Read-Only Site
# ---------------------------------------------------------------------------


def get_owner_draft_preview(
    db: Session,
    ctx: TenantContext,
) -> PublicStudioSiteResponse:
    """Render an owner-only preview payload from draft profile, portfolio, and listed services."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    profile = db.get(PublicStudioProfile, ctx.tenant_id)
    branding = _branding_view(db, ctx.tenant_id)
    slug = (
        profile.slug
        if profile is not None
        else generate_default_slug(branding.studio_name, str(ctx.tenant_id)[:6])
    )

    assets = (
        db.execute(
            select(PublicPortfolioAsset)
            .where(PublicPortfolioAsset.tenant_id == ctx.tenant_id)
            .order_by(
                PublicPortfolioAsset.display_order.asc(),
                PublicPortfolioAsset.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    portfolio = [_to_public_portfolio_item(a, slug=slug, is_preview=True) for a in assets]
    services = _load_public_services(db, tenant_id=ctx.tenant_id, slug=slug, is_preview=True)

    hero_url: str | None = None
    if profile is not None and profile.draft_hero_asset_id is not None:
        if any(a.id == profile.draft_hero_asset_id for a in assets):
            hero_url = _owner_asset_url(profile.draft_hero_asset_id, variant="display")
    elif assets:
        hero_url = _owner_asset_url(assets[0].id, variant="display")

    if profile is None:
        return PublicStudioSiteResponse(
            slug=slug,
            isPreview=True,
            displayName=branding.studio_name,
            tagline=None,
            description=None,
            aboutStory=None,
            contact=PublicContactView(),
            branding=branding,
            heroImageUrl=hero_url,
            publicationVersion=0,
            publishedAt=None,
            portfolio=portfolio,
            services=services,
        )

    return PublicStudioSiteResponse(
        slug=profile.slug,
        isPreview=True,
        displayName=profile.draft_display_name,
        tagline=profile.draft_tagline,
        description=profile.draft_description,
        aboutStory=profile.draft_about_story,
        contact=PublicContactView(
            phone=profile.draft_contact_phone,
            email=profile.draft_contact_email,
            businessAddress=profile.draft_business_address,
            openingHours=profile.draft_opening_hours,
            socialLinks=dict(profile.draft_social_links or {}),
        ),
        branding=branding,
        heroImageUrl=hero_url,
        publicationVersion=profile.publication_version,
        publishedAt=profile.published_at,
        portfolio=portfolio,
        services=services,
    )


def _get_published_profile_by_slug(db: Session, raw_slug: str) -> PublicStudioProfile:
    cleaned = raw_slug.strip().lower()
    if not cleaned or len(cleaned) > 64:
        raise PublicStudioNotFoundError()

    profile = db.execute(
        select(PublicStudioProfile).where(
            PublicStudioProfile.published_slug == cleaned,
            PublicStudioProfile.status == PublicSiteStatus.PUBLISHED.value,
        )
    ).scalar_one_or_none()
    if profile is None or profile.published_snapshot is None or profile.published_slug is None:
        raise PublicStudioNotFoundError()
    return profile


def get_published_studio_site_by_slug(
    db: Session,
    *,
    raw_slug: str,
) -> PublicStudioSiteResponse:
    """Resolve a live published studio website strictly by globally unique published slug."""
    profile = _get_published_profile_by_slug(db, raw_slug)
    assert profile.published_snapshot is not None
    assert profile.published_slug is not None
    live_slug = profile.published_slug
    snap = _snapshot_dict_to_content(profile.published_snapshot)
    branding = _branding_view(db, profile.tenant_id)

    pub_assets = (
        db.execute(
            select(PublicPortfolioAsset)
            .where(
                PublicPortfolioAsset.tenant_id == profile.tenant_id,
                PublicPortfolioAsset.is_published.is_(True),
            )
            .order_by(
                PublicPortfolioAsset.display_order.asc(),
                PublicPortfolioAsset.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    pub_asset_ids = {a.id for a in pub_assets}

    hero_url: str | None = None
    if snap.hero_asset_id is not None and snap.hero_asset_id in pub_asset_ids:
        hero_url = _public_asset_url(live_slug, snap.hero_asset_id, variant="display")

    portfolio = [
        _to_public_portfolio_item(a, slug=live_slug, is_preview=False) for a in pub_assets
    ]
    services = _load_public_services(
        db,
        tenant_id=profile.tenant_id,
        slug=live_slug,
        is_preview=False,
    )
    costume_count = count_published_costumes_for_tenant(db, tenant_id=profile.tenant_id)

    return PublicStudioSiteResponse(
        slug=live_slug,
        isPreview=False,
        displayName=snap.display_name,
        tagline=snap.tagline,
        description=snap.description,
        aboutStory=snap.about_story,
        contact=PublicContactView(
            phone=snap.contact_phone,
            email=snap.contact_email,
            businessAddress=snap.business_address,
            openingHours=snap.opening_hours,
            socialLinks=snap.social_links,
        ),
        branding=branding,
        heroImageUrl=hero_url,
        publicationVersion=profile.publication_version,
        publishedAt=profile.published_at,
        portfolio=portfolio,
        services=services,
        hasPublicCostumes=costume_count > 0,
        publicCostumeCount=costume_count,
    )


def get_published_service_detail_by_slug(
    db: Session,
    *,
    raw_slug: str,
    raw_service_slug: str,
) -> PublicServicePackageView:
    profile = _get_published_profile_by_slug(db, raw_slug)
    cleaned_service = raw_service_slug.strip().lower()
    if not cleaned_service or len(cleaned_service) > 80:
        raise PublicStudioNotFoundError()
    assert profile.published_slug is not None
    matches = _load_public_services(
        db,
        tenant_id=profile.tenant_id,
        slug=profile.published_slug,
        is_preview=False,
        only_service_slug=cleaned_service,
    )
    if not matches:
        raise PublicStudioNotFoundError()
    return matches[0]


def stream_published_portfolio_asset(
    db: Session,
    *,
    storage: PhotoStorageAdapter,
    raw_slug: str,
    asset_id: UUID,
    variant: str,
) -> tuple[Iterator[bytes], str]:
    """Stream an explicitly published, tenant-verified, EXIF-stripped portfolio image."""
    profile = _get_published_profile_by_slug(db, raw_slug)
    asset = db.execute(
        select(PublicPortfolioAsset).where(
            PublicPortfolioAsset.tenant_id == profile.tenant_id,
            PublicPortfolioAsset.id == asset_id,
            PublicPortfolioAsset.is_published.is_(True),
        )
    ).scalar_one_or_none()
    if asset is None:
        raise PublicStudioNotFoundError()
    key = asset.thumb_storage_key if variant == "thumb" else asset.storage_key
    return storage.open_stream(key), asset.mime_type
