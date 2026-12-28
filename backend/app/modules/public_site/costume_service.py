from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidPublicSiteDataError,
    PublicSlugConflictError,
    PublicStudioNotFoundError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import ProductCategory, ProductVariant, RentalProduct
from app.modules.public_site.costume_schemas import (
    OwnerCostumeSizeOptionView,
    OwnerPublicCostumeListingResponse,
    PublicCostumeCatalogResponse,
    PublicCostumeCategoryView,
    PublicCostumeListingView,
    PublicCostumeSizeOptionView,
    UpsertPublicCostumeListingRequest,
)
from app.modules.public_site.models import (
    PublicCostumeListing,
    PublicPortfolioAsset,
    PublicSiteStatus,
    PublicStudioProfile,
)
from app.modules.public_site.validators import (
    validate_safe_text,
    validate_service_slug,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext

_WS_RE = re.compile(r"\s+")


def normalize_costume_search_text(*parts: str | None) -> str:
    """Fold Vietnamese diacritics & lowercase for accent-insensitive PostgreSQL search."""
    joined = " ".join(p.strip() for p in parts if p and p.strip())
    if not joined:
        return ""
    folded = joined.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", folded)
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return _WS_RE.sub(" ", stripped).strip().lower()


def _public_asset_url(slug: str, asset_id: UUID, *, variant: str = "display") -> str:
    return f"/api/v1/public/studios/{slug}/assets/{asset_id}?variant={variant}"


def _parse_gallery_uuids(raw: object) -> list[UUID]:
    if not isinstance(raw, list):
        return []
    out: list[UUID] = []
    seen: set[UUID] = set()
    for item in raw:
        try:
            u = UUID(str(item))
        except ValueError:
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _get_published_profile_by_slug(db: Session, raw_slug: str) -> PublicStudioProfile:
    cleaned = raw_slug.strip().lower()
    if not cleaned or len(cleaned) > 64:
        raise PublicStudioNotFoundError()
    profile = db.scalar(
        select(PublicStudioProfile).where(
            PublicStudioProfile.published_slug == cleaned,
            PublicStudioProfile.status == PublicSiteStatus.PUBLISHED.value,
            PublicStudioProfile.published_snapshot.is_not(None),
        )
    )
    if profile is None:
        raise PublicStudioNotFoundError()
    return profile


def count_published_costumes_for_tenant(db: Session, *, tenant_id: UUID) -> int:
    """Count active products with an explicitly published public costume listing."""
    return int(
        db.scalar(
            select(func.count(PublicCostumeListing.id))
            .join(
                RentalProduct,
                (RentalProduct.tenant_id == PublicCostumeListing.tenant_id)
                & (RentalProduct.id == PublicCostumeListing.product_id),
            )
            .where(
                PublicCostumeListing.tenant_id == tenant_id,
                PublicCostumeListing.is_published.is_(True),
                RentalProduct.is_active.is_(True),
            )
        )
        or 0
    )


# ---------------------------------------------------------------------------
# Owner Costume Listing Management (/api/v1/public-site/costumes)
# ---------------------------------------------------------------------------


def list_owner_public_costumes(
    db: Session,
    ctx: TenantContext,
) -> list[OwnerPublicCostumeListingResponse]:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    products = list(
        db.scalars(
            select(RentalProduct)
            .where(RentalProduct.tenant_id == ctx.tenant_id)
            .order_by(RentalProduct.created_at.desc())
        )
    )
    if not products:
        return []

    categories_by_id: dict[UUID, ProductCategory] = {
        c.id: c
        for c in db.scalars(
            select(ProductCategory).where(ProductCategory.tenant_id == ctx.tenant_id)
        )
    }
    listings_by_product: dict[UUID, PublicCostumeListing] = {
        row.product_id: row
        for row in db.scalars(
            select(PublicCostumeListing).where(PublicCostumeListing.tenant_id == ctx.tenant_id)
        )
    }
    variants_by_product: dict[UUID, list[OwnerCostumeSizeOptionView]] = {}
    for v in db.scalars(
        select(ProductVariant)
        .where(
            ProductVariant.tenant_id == ctx.tenant_id,
            ProductVariant.is_active.is_(True),
        )
        .order_by(ProductVariant.size_label.asc(), ProductVariant.color.asc())
    ):
        variants_by_product.setdefault(v.product_id, []).append(
            OwnerCostumeSizeOptionView(
                variantId=v.id,
                sizeLabel=v.size_label,
                color=v.color,
            )
        )

    results: list[OwnerPublicCostumeListingResponse] = []
    for prod in products:
        cat = categories_by_id.get(prod.category_id) if prod.category_id else None
        lst = listings_by_product.get(prod.id)
        unit: Literal["per_day", "per_session", "per_event"] = (
            lst.reference_price_unit  # type: ignore[assignment]
            if lst is not None
            else "per_day"
        )
        results.append(
            OwnerPublicCostumeListingResponse(
                productId=prod.id,
                productSku=prod.sku,
                productName=prod.name,
                productIsActive=prod.is_active,
                categoryName=cat.name if cat else None,
                categorySlug=cat.slug if cat else None,
                availableSizes=variants_by_product.get(prod.id, []),
                listingId=lst.id if lst else None,
                publicSlug=lst.public_slug if lst else None,
                isPublished=lst.is_published if lst else False,
                showReferencePrice=lst.show_reference_price if lst else False,
                referencePriceVnd=lst.reference_price_vnd if lst else None,
                referencePriceUnit=unit,
                publicTitle=lst.public_title if lst else None,
                publicDescription=lst.public_description if lst else None,
                coverAssetId=lst.cover_asset_id if lst else None,
                galleryAssetIds=_parse_gallery_uuids(lst.gallery_asset_ids) if lst else [],
                displayOrder=lst.display_order if lst else 0,
                updatedAt=lst.updated_at if lst else None,
            )
        )
    return results


def upsert_owner_public_costume(
    db: Session,
    ctx: TenantContext,
    *,
    product_id: UUID,
    payload: UpsertPublicCostumeListingRequest,
) -> OwnerPublicCostumeListingResponse:
    ctx.require(PermissionCode.PUBLIC_SITE_MANAGE)

    prod = db.scalar(
        select(RentalProduct).where(
            RentalProduct.tenant_id == ctx.tenant_id,
            RentalProduct.id == product_id,
        )
    )
    if prod is None:
        raise ResourceNotFoundError("Rental product not found in this tenant.")

    if payload.is_published and not prod.is_active:
        raise InvalidPublicSiteDataError(
            "Inactive rental products cannot be published to the public catalog."
        )

    slug = validate_service_slug(payload.public_slug)
    public_title = validate_safe_text(
        payload.public_title, field_name="publicTitle", max_length=160
    )
    public_desc = validate_safe_text(
        payload.public_description, field_name="publicDescription", max_length=3000
    )

    if payload.show_reference_price and payload.reference_price_vnd is None:
        raise InvalidPublicSiteDataError(
            "referencePriceVnd is required when showReferencePrice is enabled."
        )

    # Validate coverAssetId and galleryAssetIds belong STRICTLY to this tenant's public portfolio
    dedup_gallery: list[UUID] = []
    seen_ids: set[UUID] = set()
    for aid in payload.gallery_asset_ids:
        if aid not in seen_ids:
            seen_ids.add(aid)
            dedup_gallery.append(aid)

    required_asset_ids = set(dedup_gallery)
    if payload.cover_asset_id is not None:
        required_asset_ids.add(payload.cover_asset_id)

    if required_asset_ids:
        found_assets = list(
            db.scalars(
                select(PublicPortfolioAsset).where(
                    PublicPortfolioAsset.tenant_id == ctx.tenant_id,
                    PublicPortfolioAsset.id.in_(required_asset_ids),
                )
            )
        )
        found_by_id = {a.id: a for a in found_assets}
        if len(found_by_id) != len(required_asset_ids):
            raise InvalidPublicSiteDataError(
                "One or more costume images were not found in this tenant's public image library."
            )
        if payload.is_published:
            unpublished = [aid for aid in required_asset_ids if not found_by_id[aid].is_published]
            if unpublished:
                raise InvalidPublicSiteDataError(
                    "All assigned costume images must be published before publishing the costume."
                )

    cat = (
        db.scalar(
            select(ProductCategory).where(
                ProductCategory.tenant_id == ctx.tenant_id,
                ProductCategory.id == prod.category_id,
            )
        )
        if prod.category_id
        else None
    )

    search_text = normalize_costume_search_text(
        public_title or prod.name,
        prod.name,
        public_desc or prod.description,
        cat.name if cat else None,
        slug.replace("-", " "),
    )

    now = datetime.now(UTC)
    existing = db.scalar(
        select(PublicCostumeListing)
        .where(
            PublicCostumeListing.tenant_id == ctx.tenant_id,
            PublicCostumeListing.product_id == prod.id,
        )
        .with_for_update()
    )
    gallery_json = [str(aid) for aid in dedup_gallery]
    if existing is None:
        existing = PublicCostumeListing(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            product_id=prod.id,
            public_slug=slug,
            is_published=payload.is_published,
            show_reference_price=payload.show_reference_price,
            reference_price_vnd=payload.reference_price_vnd,
            reference_price_unit=payload.reference_price_unit,
            public_title=public_title,
            public_description=public_desc,
            cover_asset_id=payload.cover_asset_id,
            gallery_asset_ids=gallery_json,
            display_order=payload.display_order,
            search_text=search_text,
            updated_by_user_id=ctx.user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.public_slug = slug
        existing.is_published = payload.is_published
        existing.show_reference_price = payload.show_reference_price
        existing.reference_price_vnd = payload.reference_price_vnd
        existing.reference_price_unit = payload.reference_price_unit
        existing.public_title = public_title
        existing.public_description = public_desc
        existing.cover_asset_id = payload.cover_asset_id
        existing.gallery_asset_ids = gallery_json
        existing.display_order = payload.display_order
        existing.search_text = search_text
        existing.updated_by_user_id = ctx.user_id
        existing.updated_at = now

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise PublicSlugConflictError(
                "This public costume slug is already used by another product in your studio."
            ) from None
        raise InvalidPublicSiteDataError("Failed to save public costume listing.") from None

    db.refresh(existing)
    variants = [
        OwnerCostumeSizeOptionView(
            variantId=v.id,
            sizeLabel=v.size_label,
            color=v.color,
        )
        for v in db.scalars(
            select(ProductVariant)
            .where(
                ProductVariant.tenant_id == ctx.tenant_id,
                ProductVariant.product_id == prod.id,
                ProductVariant.is_active.is_(True),
            )
            .order_by(ProductVariant.size_label.asc(), ProductVariant.color.asc())
        )
    ]
    return OwnerPublicCostumeListingResponse(
        productId=prod.id,
        productSku=prod.sku,
        productName=prod.name,
        productIsActive=prod.is_active,
        categoryName=cat.name if cat else None,
        categorySlug=cat.slug if cat else None,
        availableSizes=variants,
        listingId=existing.id,
        publicSlug=existing.public_slug,
        isPublished=existing.is_published,
        showReferencePrice=existing.show_reference_price,
        referencePriceVnd=existing.reference_price_vnd,
        referencePriceUnit=existing.reference_price_unit,  # type: ignore[arg-type]
        publicTitle=existing.public_title,
        publicDescription=existing.public_description,
        coverAssetId=existing.cover_asset_id,
        galleryAssetIds=_parse_gallery_uuids(existing.gallery_asset_ids),
        displayOrder=existing.display_order,
        updatedAt=existing.updated_at,
    )


# ---------------------------------------------------------------------------
# Anonymous Public Costume Catalog Read Endpoints
# ---------------------------------------------------------------------------


def _build_public_costume_views(
    db: Session,
    *,
    tenant_id: UUID,
    studio_slug: str,
    rows: Sequence[tuple[PublicCostumeListing, RentalProduct, ProductCategory | None]],
) -> list[PublicCostumeListingView]:
    if not rows:
        return []

    product_ids = [prod.id for _, prod, _ in rows]
    variants_by_product: dict[UUID, list[PublicCostumeSizeOptionView]] = {}
    seen_size_color: dict[UUID, set[tuple[str, str]]] = {}
    for v in db.scalars(
        select(ProductVariant)
        .where(
            ProductVariant.tenant_id == tenant_id,
            ProductVariant.product_id.in_(product_ids),
            ProductVariant.is_active.is_(True),
        )
        .order_by(ProductVariant.size_label.asc(), ProductVariant.color.asc())
    ):
        key = (v.size_label.strip(), v.color.strip())
        bucket = seen_size_color.setdefault(v.product_id, set())
        if key not in bucket:
            bucket.add(key)
            variants_by_product.setdefault(v.product_id, []).append(
                PublicCostumeSizeOptionView(sizeLabel=key[0], color=key[1])
            )

    # Collect referenced asset IDs & strictly filter to published tenant portfolio assets ONLY
    referenced_asset_ids: set[UUID] = set()
    parsed_galleries: dict[UUID, list[UUID]] = {}
    for lst, _, _ in rows:
        g_ids = _parse_gallery_uuids(lst.gallery_asset_ids)
        parsed_galleries[lst.id] = g_ids
        if lst.cover_asset_id is not None:
            referenced_asset_ids.add(lst.cover_asset_id)
        referenced_asset_ids.update(g_ids)

    published_asset_ids: set[UUID] = set()
    if referenced_asset_ids:
        published_asset_ids = set(
            db.scalars(
                select(PublicPortfolioAsset.id).where(
                    PublicPortfolioAsset.tenant_id == tenant_id,
                    PublicPortfolioAsset.id.in_(referenced_asset_ids),
                    PublicPortfolioAsset.is_published.is_(True),
                )
            )
        )

    views: list[PublicCostumeListingView] = []
    for lst, prod, cat in rows:
        cover_url = (
            _public_asset_url(studio_slug, lst.cover_asset_id, variant="display")
            if lst.cover_asset_id is not None and lst.cover_asset_id in published_asset_ids
            else None
        )
        gallery_urls: list[str] = []
        seen_urls: set[str] = set()
        if cover_url:
            gallery_urls.append(cover_url)
            seen_urls.add(cover_url)
        for aid in parsed_galleries.get(lst.id, []):
            if aid in published_asset_ids:
                u = _public_asset_url(studio_slug, aid, variant="display")
                if u not in seen_urls:
                    seen_urls.add(u)
                    gallery_urls.append(u)

        if cover_url is None and gallery_urls:
            cover_url = gallery_urls[0]

        views.append(
            PublicCostumeListingView(
                publicSlug=lst.public_slug,
                title=lst.public_title or prod.name,
                categoryName=cat.name if cat else None,
                categorySlug=cat.slug if cat else None,
                description=lst.public_description or prod.description,
                availableSizes=variants_by_product.get(prod.id, []),
                referencePriceVnd=(
                    lst.reference_price_vnd if lst.show_reference_price else None
                ),
                referencePriceUnit=lst.reference_price_unit,  # type: ignore[arg-type]
                showReferencePrice=bool(
                    lst.show_reference_price and lst.reference_price_vnd is not None
                ),
                coverImageUrl=cover_url,
                galleryImageUrls=gallery_urls,
                displayOrder=lst.display_order,
            )
        )
    return views


def list_published_costumes_by_slug(
    db: Session,
    *,
    raw_slug: str,
    search: str | None = None,
    category_slug: str | None = None,
    limit: int = 12,
    offset: int = 0,
) -> PublicCostumeCatalogResponse:
    """Server-side paginated, searchable, category-filtered public costume catalog."""
    profile = _get_published_profile_by_slug(db, raw_slug)
    assert profile.published_slug is not None
    assert profile.published_snapshot is not None
    studio_display_name = str(
        profile.published_snapshot.get("displayName")
        or profile.published_snapshot.get("display_name")
        or profile.draft_display_name
    )

    # Category facets across all published active costumes of this studio
    cat_rows = db.execute(
        select(
            ProductCategory.slug,
            ProductCategory.name,
            func.count(PublicCostumeListing.id),
        )
        .join(
            RentalProduct,
            (RentalProduct.tenant_id == ProductCategory.tenant_id)
            & (RentalProduct.category_id == ProductCategory.id),
        )
        .join(
            PublicCostumeListing,
            (PublicCostumeListing.tenant_id == RentalProduct.tenant_id)
            & (PublicCostumeListing.product_id == RentalProduct.id),
        )
        .where(
            PublicCostumeListing.tenant_id == profile.tenant_id,
            PublicCostumeListing.is_published.is_(True),
            RentalProduct.is_active.is_(True),
        )
        .group_by(ProductCategory.slug, ProductCategory.name)
        .order_by(ProductCategory.name.asc())
    ).all()
    categories = [
        PublicCostumeCategoryView(slug=str(r[0]), name=str(r[1]), itemCount=int(r[2]))
        for r in cat_rows
    ]

    base_stmt = (
        select(PublicCostumeListing, RentalProduct, ProductCategory)
        .join(
            RentalProduct,
            (RentalProduct.tenant_id == PublicCostumeListing.tenant_id)
            & (RentalProduct.id == PublicCostumeListing.product_id),
        )
        .outerjoin(
            ProductCategory,
            (ProductCategory.tenant_id == RentalProduct.tenant_id)
            & (ProductCategory.id == RentalProduct.category_id),
        )
        .where(
            PublicCostumeListing.tenant_id == profile.tenant_id,
            PublicCostumeListing.is_published.is_(True),
            RentalProduct.is_active.is_(True),
        )
    )

    if category_slug and category_slug.strip():
        base_stmt = base_stmt.where(ProductCategory.slug == category_slug.strip().lower())

    norm_search = normalize_costume_search_text(search)
    if norm_search:
        for tok in norm_search.split()[:6]:
            escaped = tok.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            base_stmt = base_stmt.where(
                PublicCostumeListing.search_text.ilike(f"%{escaped}%", escape="\\")
            )

    total = int(
        db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    page_rows = list(
        db.execute(
            base_stmt.order_by(
                PublicCostumeListing.display_order.asc(),
                PublicCostumeListing.created_at.desc(),
                PublicCostumeListing.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    typed_rows = [(r[0], r[1], r[2]) for r in page_rows]
    items = _build_public_costume_views(
        db,
        tenant_id=profile.tenant_id,
        studio_slug=profile.published_slug,
        rows=typed_rows,
    )

    return PublicCostumeCatalogResponse(
        studioSlug=profile.published_slug,
        studioDisplayName=studio_display_name,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        categories=categories,
    )


def get_published_costume_detail_by_slug(
    db: Session,
    *,
    raw_slug: str,
    raw_costume_slug: str,
) -> PublicCostumeListingView:
    profile = _get_published_profile_by_slug(db, raw_slug)
    assert profile.published_slug is not None
    cleaned = raw_costume_slug.strip().lower()
    if not cleaned or len(cleaned) > 80:
        raise PublicStudioNotFoundError()

    row = db.execute(
        select(PublicCostumeListing, RentalProduct, ProductCategory)
        .join(
            RentalProduct,
            (RentalProduct.tenant_id == PublicCostumeListing.tenant_id)
            & (RentalProduct.id == PublicCostumeListing.product_id),
        )
        .outerjoin(
            ProductCategory,
            (ProductCategory.tenant_id == RentalProduct.tenant_id)
            & (ProductCategory.id == RentalProduct.category_id),
        )
        .where(
            PublicCostumeListing.tenant_id == profile.tenant_id,
            PublicCostumeListing.public_slug == cleaned,
            PublicCostumeListing.is_published.is_(True),
            RentalProduct.is_active.is_(True),
        )
    ).first()
    if row is None:
        raise PublicStudioNotFoundError()

    views = _build_public_costume_views(
        db,
        tenant_id=profile.tenant_id,
        studio_slug=profile.published_slug,
        rows=[(row[0], row[1], row[2])],
    )
    return views[0]
