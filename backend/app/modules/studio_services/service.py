from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    PackageVersionImmutableError,
    ResourceConflictError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import ProductVariant
from app.modules.studio_services.models import (
    ServicePackageItemType,
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServicePackage,
    StudioServicePackageItem,
    StudioServicePackageVersion,
)
from app.modules.studio_services.schemas import (
    CreateServicePackageRequest,
    ServicePackageItemInput,
    ServicePackageItemResponse,
    ServicePackagePreviewResponse,
    ServicePackageResponse,
    ServicePackageVersionResponse,
    UpdateServicePackageDraftRequest,
)
from app.modules.tenancy.context import TenantContext

PRICE_DISCLAIMER = (
    "Reference price in VND is informational only and does not constitute a confirmed invoice "
    "or payment obligation until financial policy approval."
)
COSTUME_NOTICE = (
    "Costume components included in a service package are template entitlements only and do "
    "not automatically create or confirm a DressRent physical asset reservation."
)


def _validate_item_variants(
    db: Session,
    tenant_id: UUID,
    items: list[ServicePackageItemInput],
) -> None:
    variant_ids = {i.rental_variant_id for i in items if i.rental_variant_id is not None}
    if not variant_ids:
        return
    found = set(
        db.scalars(
            select(ProductVariant.id).where(
                ProductVariant.tenant_id == tenant_id,
                ProductVariant.id.in_(variant_ids),
            )
        ).all()
    )
    if found != variant_ids:
        raise ResourceNotFoundError(
            "One or more referenced DressRent product variants do not exist in this tenant."
        )


def _build_version_response(
    db: Session,
    tenant_id: UUID,
    version_row: StudioServicePackageVersion,
) -> ServicePackageVersionResponse:
    items = list(
        db.scalars(
            select(StudioServicePackageItem)
            .where(
                StudioServicePackageItem.tenant_id == tenant_id,
                StudioServicePackageItem.package_version_id == version_row.id,
            )
            .order_by(StudioServicePackageItem.created_at.asc())
        ).all()
    )
    resp = ServicePackageVersionResponse.model_validate(version_row)
    resp.items = [ServicePackageItemResponse.model_validate(item) for item in items]
    return resp


def _build_package_response(
    db: Session,
    tenant_id: UUID,
    pkg: StudioServicePackage,
) -> ServicePackageResponse:
    versions = list(
        db.scalars(
            select(StudioServicePackageVersion)
            .where(
                StudioServicePackageVersion.tenant_id == tenant_id,
                StudioServicePackageVersion.package_id == pkg.id,
            )
            .order_by(StudioServicePackageVersion.version_number.desc())
        ).all()
    )
    resp = ServicePackageResponse.model_validate(pkg)
    resp.versions = [_build_version_response(db, tenant_id, v) for v in versions]
    return resp


def list_service_packages(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: ServicePackageStatus | None = None,
    category_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ServicePackageResponse], int]:
    stmt = select(StudioServicePackage).where(StudioServicePackage.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(StudioServicePackage.id)).where(
        StudioServicePackage.tenant_id == ctx.tenant_id
    )
    if status_filter is not None:
        stmt = stmt.where(StudioServicePackage.status == status_filter.value)
        count_stmt = count_stmt.where(StudioServicePackage.status == status_filter.value)
    if category_filter is not None:
        stmt = stmt.where(StudioServicePackage.category == category_filter)
        count_stmt = count_stmt.where(StudioServicePackage.category == category_filter)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(StudioServicePackage.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [_build_package_response(db, ctx.tenant_id, r) for r in rows], total


def get_service_package(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
) -> ServicePackageResponse:
    pkg = db.scalar(
        select(StudioServicePackage).where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")
    return _build_package_response(db, ctx.tenant_id, pkg)


def create_service_package_draft(
    db: Session,
    ctx: TenantContext,
    *,
    payload: CreateServicePackageRequest,
) -> ServicePackageResponse:
    _validate_item_variants(db, ctx.tenant_id, payload.items)

    pkg = StudioServicePackage(
        tenant_id=ctx.tenant_id,
        code=payload.code,
        name=payload.name,
        category=payload.category.value,
        description=payload.description,
        customer_description=payload.customer_description,
        status=ServicePackageStatus.DRAFT.value,
        version=1,
        created_by_user_id=ctx.user_id,
        updated_by_user_id=ctx.user_id,
    )
    db.add(pkg)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505":
            raise ResourceConflictError(
                f"Studio service package code '{payload.code}' already exists in this tenant."
            ) from exc
        raise

    ver = StudioServicePackageVersion(
        tenant_id=ctx.tenant_id,
        package_id=pkg.id,
        version_number=1,
        status=ServicePackageVersionStatus.DRAFT.value,
        name_snapshot=payload.name,
        category_snapshot=payload.category.value,
        description=payload.description,
        customer_description=payload.customer_description,
        planned_duration_minutes=payload.planned_duration_minutes,
        required_sessions_count=payload.required_sessions_count,
        included_edited_photos_count=payload.included_edited_photos_count,
        included_delivered_photos_count=payload.included_delivered_photos_count,
        includes_makeup=payload.includes_makeup,
        includes_costume_rental=payload.includes_costume_rental,
        costume_allowance_count=payload.costume_allowance_count,
        reference_price_vnd=payload.reference_price_vnd,
        currency="VND",
        notes=payload.notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(ver)
    db.flush()

    for item in payload.items:
        db.add(
            StudioServicePackageItem(
                tenant_id=ctx.tenant_id,
                package_version_id=ver.id,
                item_type=item.item_type.value,
                resource_type=item.resource_type.value if item.resource_type else None,
                rental_variant_id=item.rental_variant_id,
                label=item.label,
                quantity=item.quantity,
                is_required=item.is_required,
                notes=item.notes,
            )
        )

    db.commit()
    db.refresh(pkg)
    return _build_package_response(db, ctx.tenant_id, pkg)


def create_next_draft_version(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
) -> ServicePackageVersionResponse:
    """Create a new editable draft version cloned from the latest version."""
    pkg = db.scalar(
        select(StudioServicePackage)
        .where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
        .with_for_update()
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")
    if pkg.status == ServicePackageStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Cannot create a draft version for an archived package.")

    existing_draft = db.scalar(
        select(StudioServicePackageVersion).where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.package_id == pkg.id,
            StudioServicePackageVersion.status == ServicePackageVersionStatus.DRAFT.value,
        )
    )
    if existing_draft is not None:
        raise ResourceConflictError(
            "An active draft version already exists for this package. Edit or publish it first."
        )

    latest = db.scalar(
        select(StudioServicePackageVersion)
        .where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.package_id == pkg.id,
        )
        .order_by(StudioServicePackageVersion.version_number.desc())
        .limit(1)
    )
    if latest is None:
        raise ResourceNotFoundError("No source package version found.")

    new_draft = StudioServicePackageVersion(
        tenant_id=ctx.tenant_id,
        package_id=pkg.id,
        version_number=latest.version_number + 1,
        status=ServicePackageVersionStatus.DRAFT.value,
        name_snapshot=latest.name_snapshot,
        category_snapshot=latest.category_snapshot,
        description=latest.description,
        customer_description=latest.customer_description,
        planned_duration_minutes=latest.planned_duration_minutes,
        required_sessions_count=latest.required_sessions_count,
        included_edited_photos_count=latest.included_edited_photos_count,
        included_delivered_photos_count=latest.included_delivered_photos_count,
        includes_makeup=latest.includes_makeup,
        includes_costume_rental=latest.includes_costume_rental,
        costume_allowance_count=latest.costume_allowance_count,
        reference_price_vnd=latest.reference_price_vnd,
        currency="VND",
        notes=latest.notes,
        created_by_user_id=ctx.user_id,
    )
    db.add(new_draft)
    db.flush()

    source_items = list(
        db.scalars(
            select(StudioServicePackageItem).where(
                StudioServicePackageItem.tenant_id == ctx.tenant_id,
                StudioServicePackageItem.package_version_id == latest.id,
            )
        ).all()
    )
    for src in source_items:
        db.add(
            StudioServicePackageItem(
                tenant_id=ctx.tenant_id,
                package_version_id=new_draft.id,
                item_type=src.item_type,
                resource_type=src.resource_type,
                rental_variant_id=src.rental_variant_id,
                label=src.label,
                quantity=src.quantity,
                is_required=src.is_required,
                notes=src.notes,
            )
        )

    pkg.version += 1
    pkg.updated_by_user_id = ctx.user_id
    pkg.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(new_draft)
    return _build_version_response(db, ctx.tenant_id, new_draft)


def update_service_package_draft(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
    version_id: UUID,
    payload: UpdateServicePackageDraftRequest,
) -> ServicePackageResponse:
    pkg = db.scalar(
        select(StudioServicePackage)
        .where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
        .with_for_update()
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")
    if pkg.version != payload.expected_version:
        raise OptimisticConcurrencyError(
            "Service package was modified concurrently. Refresh and retry."
        )

    ver = db.scalar(
        select(StudioServicePackageVersion)
        .where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.package_id == pkg.id,
            StudioServicePackageVersion.id == version_id,
        )
        .with_for_update()
    )
    if ver is None:
        raise ResourceNotFoundError("Service package version not found.")
    if ver.status != ServicePackageVersionStatus.DRAFT.value:
        raise PackageVersionImmutableError()

    if payload.items is not None:
        _validate_item_variants(db, ctx.tenant_id, payload.items)

    new_edited = (
        payload.included_edited_photos_count
        if payload.included_edited_photos_count is not None
        else ver.included_edited_photos_count
    )
    new_delivered = (
        payload.included_delivered_photos_count
        if payload.included_delivered_photos_count is not None
        else ver.included_delivered_photos_count
    )
    if new_delivered < new_edited:
        raise InvalidStateTransitionError(
            "includedDeliveredPhotosCount must be >= includedEditedPhotosCount."
        )
    new_includes_costume = (
        payload.includes_costume_rental
        if payload.includes_costume_rental is not None
        else ver.includes_costume_rental
    )
    new_allowance = (
        payload.costume_allowance_count
        if payload.costume_allowance_count is not None
        else ver.costume_allowance_count
    )
    if not new_includes_costume and new_allowance > 0:
        raise InvalidStateTransitionError(
            "costumeAllowanceCount must be 0 when includesCostumeRental is false."
        )

    now = datetime.now(UTC)
    if payload.name is not None:
        ver.name_snapshot = payload.name.strip()
        if pkg.status == ServicePackageStatus.DRAFT.value:
            pkg.name = ver.name_snapshot
    if payload.category is not None:
        ver.category_snapshot = payload.category.value
        if pkg.status == ServicePackageStatus.DRAFT.value:
            pkg.category = ver.category_snapshot
    if payload.description is not None:
        ver.description = payload.description
    if payload.customer_description is not None:
        ver.customer_description = payload.customer_description
    if payload.planned_duration_minutes is not None:
        ver.planned_duration_minutes = payload.planned_duration_minutes
    if payload.required_sessions_count is not None:
        ver.required_sessions_count = payload.required_sessions_count
    ver.included_edited_photos_count = new_edited
    ver.included_delivered_photos_count = new_delivered
    if payload.includes_makeup is not None:
        ver.includes_makeup = payload.includes_makeup
    ver.includes_costume_rental = new_includes_costume
    ver.costume_allowance_count = new_allowance
    if payload.reference_price_vnd is not None:
        ver.reference_price_vnd = payload.reference_price_vnd
    if payload.notes is not None:
        ver.notes = payload.notes
    ver.updated_at = now

    if payload.items is not None:
        db.execute(
            delete(StudioServicePackageItem).where(
                StudioServicePackageItem.tenant_id == ctx.tenant_id,
                StudioServicePackageItem.package_version_id == ver.id,
            )
        )
        for item in payload.items:
            db.add(
                StudioServicePackageItem(
                    tenant_id=ctx.tenant_id,
                    package_version_id=ver.id,
                    item_type=item.item_type.value,
                    resource_type=item.resource_type.value if item.resource_type else None,
                    rental_variant_id=item.rental_variant_id,
                    label=item.label,
                    quantity=item.quantity,
                    is_required=item.is_required,
                    notes=item.notes,
                )
            )

    pkg.version += 1
    pkg.updated_by_user_id = ctx.user_id
    pkg.updated_at = now
    db.commit()
    db.refresh(pkg)
    return _build_package_response(db, ctx.tenant_id, pkg)


def publish_service_package_version(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
    version_id: UUID,
) -> ServicePackageResponse:
    """Atomically publish a draft package version, freezing it immutably."""
    pkg = db.scalar(
        select(StudioServicePackage)
        .where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
        .with_for_update()
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")
    if pkg.status == ServicePackageStatus.ARCHIVED.value:
        raise InvalidStateTransitionError("Archived packages cannot be published.")

    ver = db.scalar(
        select(StudioServicePackageVersion)
        .where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.package_id == pkg.id,
            StudioServicePackageVersion.id == version_id,
        )
        .with_for_update()
    )
    if ver is None:
        raise ResourceNotFoundError("Service package version not found.")
    if ver.status != ServicePackageVersionStatus.DRAFT.value:
        raise InvalidStateTransitionError(
            f"Only draft versions can be published (current status: '{ver.status}')."
        )

    now = datetime.now(UTC)
    # Mark any previously published version as superseded (retaining full immutable history)
    prev_published = list(
        db.scalars(
            select(StudioServicePackageVersion).where(
                StudioServicePackageVersion.tenant_id == ctx.tenant_id,
                StudioServicePackageVersion.package_id == pkg.id,
                StudioServicePackageVersion.status == ServicePackageVersionStatus.PUBLISHED.value,
            )
        ).all()
    )
    for prev in prev_published:
        prev.status = ServicePackageVersionStatus.SUPERSEDED.value
        prev.updated_at = now

    ver.status = ServicePackageVersionStatus.PUBLISHED.value
    ver.published_by_user_id = ctx.user_id
    ver.published_at = now
    ver.updated_at = now

    pkg.name = ver.name_snapshot
    pkg.category = ver.category_snapshot
    pkg.description = ver.description
    pkg.customer_description = ver.customer_description
    pkg.status = ServicePackageStatus.ACTIVE.value
    pkg.active_version_id = ver.id
    pkg.version += 1
    pkg.updated_by_user_id = ctx.user_id
    pkg.updated_at = now

    db.commit()
    db.refresh(pkg)
    return _build_package_response(db, ctx.tenant_id, pkg)


def archive_service_package(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
) -> ServicePackageResponse:
    pkg = db.scalar(
        select(StudioServicePackage)
        .where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
        .with_for_update()
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")

    now = datetime.now(UTC)
    pkg.status = ServicePackageStatus.ARCHIVED.value
    pkg.version += 1
    pkg.updated_by_user_id = ctx.user_id
    pkg.updated_at = now
    db.commit()
    db.refresh(pkg)
    return _build_package_response(db, ctx.tenant_id, pkg)


def get_published_package_version(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
) -> ServicePackageVersionResponse:
    pkg = db.scalar(
        select(StudioServicePackage).where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
    )
    if pkg is None or pkg.active_version_id is None:
        raise ResourceNotFoundError("No published version exists for this service package.")
    ver = db.scalar(
        select(StudioServicePackageVersion).where(
            StudioServicePackageVersion.tenant_id == ctx.tenant_id,
            StudioServicePackageVersion.id == pkg.active_version_id,
        )
    )
    if ver is None:
        raise ResourceNotFoundError("Published package version not found.")
    return _build_version_response(db, ctx.tenant_id, ver)


def preview_service_package(
    db: Session,
    ctx: TenantContext,
    *,
    package_id: UUID,
    version_id: UUID | None = None,
) -> ServicePackagePreviewResponse:
    pkg = db.scalar(
        select(StudioServicePackage).where(
            StudioServicePackage.tenant_id == ctx.tenant_id,
            StudioServicePackage.id == package_id,
        )
    )
    if pkg is None:
        raise ResourceNotFoundError("Studio service package not found.")

    target_vid = version_id or pkg.active_version_id
    if target_vid is not None:
        ver = db.scalar(
            select(StudioServicePackageVersion).where(
                StudioServicePackageVersion.tenant_id == ctx.tenant_id,
                StudioServicePackageVersion.package_id == pkg.id,
                StudioServicePackageVersion.id == target_vid,
            )
        )
    else:
        ver = db.scalar(
            select(StudioServicePackageVersion)
            .where(
                StudioServicePackageVersion.tenant_id == ctx.tenant_id,
                StudioServicePackageVersion.package_id == pkg.id,
            )
            .order_by(StudioServicePackageVersion.version_number.desc())
            .limit(1)
        )
    if ver is None:
        raise ResourceNotFoundError("Package version not found.")

    ver_resp = _build_version_response(db, ctx.tenant_id, ver)
    req_resources = sorted(
        {
            item.resource_type.value
            for item in ver_resp.items
            if item.item_type == ServicePackageItemType.RESOURCE_REQUIREMENT
            and item.resource_type is not None
        }
    )
    return ServicePackagePreviewResponse(
        package_id=pkg.id,
        package_code=pkg.code,
        version_id=ver.id,
        version_number=ver.version_number,
        version_status=ServicePackageVersionStatus(ver.status),
        name=ver.name_snapshot,
        category=ver_resp.category_snapshot,
        customer_description=ver.customer_description,
        planned_duration_minutes=ver.planned_duration_minutes,
        required_sessions_count=ver.required_sessions_count,
        included_edited_photos_count=ver.included_edited_photos_count,
        included_delivered_photos_count=ver.included_delivered_photos_count,
        includes_makeup=ver.includes_makeup,
        includes_costume_rental=ver.includes_costume_rental,
        costume_allowance_count=ver.costume_allowance_count,
        reference_price_vnd=ver.reference_price_vnd,
        currency=ver.currency,
        price_disclaimer=PRICE_DISCLAIMER,
        costume_reservation_notice=COSTUME_NOTICE,
        required_resource_types=req_resources,
        items=ver_resp.items,
    )
