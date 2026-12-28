from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidPublicSiteDataError,
    PublicSlugConflictError,
    PublicStudioNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.public_site.models import PublicSiteStatus, PublicStudioProfile
from app.modules.public_site.schemas import (
    OwnerPublicStudioProfileResponse,
    PublicBrandingView,
    PublicContactView,
    PublicProfileContent,
    PublicStudioSiteResponse,
    UpdatePublicStudioProfileRequest,
)
from app.modules.public_site.validators import (
    generate_default_slug,
    validate_contact_email,
    validate_contact_phone,
    validate_safe_text,
    validate_social_links,
    validate_studio_slug,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.service import get_tenant_branding_by_id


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
        or profile.published_snapshot != draft_dict
    )
    return OwnerPublicStudioProfileResponse(
        configured=True,
        slug=profile.slug,
        publicUrlPath=f"/s/{profile.slug}",
        status=profile.status,
        publicationVersion=profile.publication_version,
        hasUnpublishedChanges=has_unpublished,
        draft=_draft_to_content(profile),
        publishedSnapshot=published_content,
        branding=branding,
        publishedAt=profile.published_at,
        updatedAt=profile.updated_at,
    )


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

    existing_slug_owner = db.execute(
        select(PublicStudioProfile.tenant_id).where(
            PublicStudioProfile.slug == slug,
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
    profile.published_snapshot = _draft_to_snapshot_dict(profile)
    profile.status = PublicSiteStatus.PUBLISHED.value
    profile.publication_version += 1
    profile.published_at = now
    profile.published_by_user_id = ctx.user_id
    profile.updated_by_user_id = ctx.user_id
    profile.updated_at = now

    db.commit()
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


def get_owner_draft_preview(
    db: Session,
    ctx: TenantContext,
) -> PublicStudioSiteResponse:
    """Render an owner-only preview payload directly from draft profile content."""
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    profile = db.get(PublicStudioProfile, ctx.tenant_id)
    branding = _branding_view(db, ctx.tenant_id)

    if profile is None:
        slug = generate_default_slug(branding.studio_name, str(ctx.tenant_id)[:6])
        return PublicStudioSiteResponse(
            slug=slug,
            isPreview=True,
            displayName=branding.studio_name,
            tagline=None,
            description=None,
            aboutStory=None,
            contact=PublicContactView(),
            branding=branding,
            heroImageUrl=None,
            publicationVersion=0,
            publishedAt=None,
            portfolio=[],
            services=[],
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
        heroImageUrl=None,
        publicationVersion=profile.publication_version,
        publishedAt=profile.published_at,
        portfolio=[],
        services=[],
    )


def get_published_studio_site_by_slug(
    db: Session,
    *,
    raw_slug: str,
) -> PublicStudioSiteResponse:
    """Resolve a live published studio website strictly by globally unique slug.

    Unpublished, draft, invalid, and unknown slugs all return the exact same 404
    to prevent tenant enumeration.
    """
    cleaned = raw_slug.strip().lower()
    if not cleaned or len(cleaned) > 64:
        raise PublicStudioNotFoundError()

    profile = db.execute(
        select(PublicStudioProfile).where(
            PublicStudioProfile.slug == cleaned,
            PublicStudioProfile.status == PublicSiteStatus.PUBLISHED.value,
        )
    ).scalar_one_or_none()
    if profile is None or profile.published_snapshot is None:
        raise PublicStudioNotFoundError()

    snap = _snapshot_dict_to_content(profile.published_snapshot)
    branding = _branding_view(db, profile.tenant_id)
    return PublicStudioSiteResponse(
        slug=profile.slug,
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
        heroImageUrl=None,
        publicationVersion=profile.publication_version,
        publishedAt=profile.published_at,
        portfolio=[],
        services=[],
    )
