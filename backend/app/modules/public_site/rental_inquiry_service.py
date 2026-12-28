from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    DuplicateInquiryError,
    IdempotencyConflictError,
    InvalidPublicSiteDataError,
    InvalidStateTransitionError,
    OptimisticConcurrencyError,
    PublicStudioNotFoundError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.catalog.models import Customer, ProductVariant, RentalProduct
from app.modules.catalog.schemas import CreateCustomerRequest
from app.modules.catalog.service import create_customer, normalize_phone_digits
from app.modules.identity.models import User
from app.modules.notifications.models import NotificationEventType
from app.modules.notifications.service import enqueue_notification_event
from app.modules.public_site.inquiry_schemas import MatchingCustomerCandidateView
from app.modules.public_site.models import (
    BookingInquiryStatus,
    PublicCostumeListing,
    PublicRentalInquiry,
    PublicRentalInquiryItem,
    PublicSiteStatus,
    PublicStudioProfile,
)
from app.modules.public_site.rental_inquiry_schemas import (
    CandidatePhysicalAssetView,
    ConvertRentalInquiryToDraftOrderRequest,
    ConvertRentalInquiryToDraftOrderResponse,
    CreatePublicRentalInquiryRequest,
    PublicRentalInquiryReceiptItemView,
    PublicRentalInquiryReceiptResponse,
    StaffRentalInquiryItemView,
    StaffRentalInquiryListResponse,
    StaffRentalInquiryResponse,
    UpdateRentalInquiryRequest,
)
from app.modules.public_site.validators import (
    validate_contact_email,
    validate_contact_phone,
    validate_safe_text,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.rental.models import (
    AssetLifecycleStatus,
    AssetOperationalBlock,
    AssetReservation,
    OperationalBlockStatus,
    RentalAsset,
    RentalOrder,
    ReservationStatus,
)
from app.modules.rental.order_service import create_draft_order_with_items_in_transaction
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership

_RENTAL_INQUIRY_DISCLAIMER_VI = (
    "Yêu cầu thuê trang phục của bạn đã được ghi nhận. Đây chưa phải là đơn thuê đã xác nhận "
    "hay giữ trang phục; studio sẽ kiểm tra thực tế từng bộ đồ và liên hệ tư vấn trực tiếp."
)
_DUPLICATE_WINDOW_MINUTES = 10
_MAX_RENTAL_SPAN_DAYS = 30
_MAX_ADVANCE_DAYS = 365
_STUDIO_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    BookingInquiryStatus.NEW.value: frozenset(
        {
            BookingInquiryStatus.NEW.value,
            BookingInquiryStatus.CONTACTING.value,
            BookingInquiryStatus.REJECTED.value,
            BookingInquiryStatus.CANCELLED.value,
        }
    ),
    BookingInquiryStatus.CONTACTING.value: frozenset(
        {
            BookingInquiryStatus.CONTACTING.value,
            BookingInquiryStatus.REJECTED.value,
            BookingInquiryStatus.CANCELLED.value,
        }
    ),
    BookingInquiryStatus.CONVERTED.value: frozenset(),
    BookingInquiryStatus.REJECTED.value: frozenset(),
    BookingInquiryStatus.CANCELLED.value: frozenset(),
}

_INELIGIBLE_ASSET_STATUSES = frozenset(
    {
        AssetLifecycleStatus.DAMAGED.value,
        AssetLifecycleStatus.LOST.value,
        AssetLifecycleStatus.RETIRED.value,
    }
)


def _sha256_canonical(data: dict[str, Any]) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _generate_rental_inquiry_code(now: datetime) -> str:
    return f"RINQ-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _date_window_to_utc(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    start_local = datetime.combine(start_date, time(9, 0), tzinfo=_STUDIO_TZ)
    end_local = datetime.combine(end_date, time(19, 0), tzinfo=_STUDIO_TZ)
    if end_local <= start_local:
        end_local = start_local + timedelta(hours=8)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def _receipt_from_inquiry(
    inquiry: PublicRentalInquiry,
    items: list[PublicRentalInquiryItem],
    *,
    studio_display_name: str,
) -> PublicRentalInquiryReceiptResponse:
    """Strictly PII-free confirmation receipt returned to anonymous visitors."""
    return PublicRentalInquiryReceiptResponse(
        inquiryCode=inquiry.inquiry_code,
        status=inquiry.status,
        studioDisplayName=studio_display_name,
        items=[
            PublicRentalInquiryReceiptItemView(
                costumeSlug=it.public_slug_snapshot,
                productName=it.product_name_snapshot,
                preferredSizeLabel=it.preferred_size_label,
                preferredColor=it.preferred_color,
                quantity=it.quantity,
            )
            for it in items
        ],
        requestedStartDate=inquiry.requested_start_date,
        requestedEndDate=inquiry.requested_end_date,
        createdAt=inquiry.created_at,
        disclaimer=_RENTAL_INQUIRY_DISCLAIMER_VI,
    )


# ---------------------------------------------------------------------------
# Anonymous Public Rental Inquiry Submission
# ---------------------------------------------------------------------------


def submit_public_rental_inquiry(
    db: Session,
    *,
    raw_slug: str,
    payload: CreatePublicRentalInquiryRequest,
    idempotency_key: str | None = None,
) -> tuple[PublicRentalInquiryReceiptResponse, bool]:
    """Accept a non-binding DressRent rental inquiry against a published studio website.

    NEVER creates customers, physical reservations, rental orders, quotes, or financial entries.
    """
    if payload.website and payload.website.strip():
        raise InvalidPublicSiteDataError("Invalid form submission.")
    if not payload.privacy_consent_accepted:
        raise InvalidPublicSiteDataError(
            "Vui lòng xác nhận đồng ý để studio liên hệ tư vấn yêu cầu thuê trang phục."
        )

    cleaned_slug = raw_slug.strip().lower()
    if not cleaned_slug or len(cleaned_slug) > 64:
        raise PublicStudioNotFoundError()
    profile = db.scalar(
        select(PublicStudioProfile).where(
            PublicStudioProfile.published_slug == cleaned_slug,
            PublicStudioProfile.status == PublicSiteStatus.PUBLISHED.value,
            PublicStudioProfile.published_snapshot.is_not(None),
        )
    )
    if profile is None or profile.published_snapshot is None:
        raise PublicStudioNotFoundError()

    studio_display_name = str(
        profile.published_snapshot.get("displayName")
        or profile.published_snapshot.get("display_name")
        or profile.draft_display_name
    )

    today_vn = datetime.now(_STUDIO_TZ).date()
    if payload.requested_start_date < today_vn:
        raise InvalidPublicSiteDataError("Ngày bắt đầu thuê không thể nằm trong quá khứ.")
    if payload.requested_start_date > today_vn + timedelta(days=_MAX_ADVANCE_DAYS):
        raise InvalidPublicSiteDataError(
            f"Ngày bắt đầu thuê không được quá {_MAX_ADVANCE_DAYS} ngày kể từ hôm nay."
        )
    span_days = (payload.requested_end_date - payload.requested_start_date).days
    if span_days > _MAX_RENTAL_SPAN_DAYS:
        raise InvalidPublicSiteDataError(
            f"Thời gian thuê dự kiến tối đa {_MAX_RENTAL_SPAN_DAYS} ngày cho mỗi yêu cầu."
        )

    customer_name = validate_safe_text(
        payload.customer_name, field_name="customerName", max_length=160, required=True
    )
    assert customer_name is not None
    customer_phone = validate_contact_phone(payload.customer_phone)
    if not customer_phone:
        raise InvalidPublicSiteDataError("Số điện thoại không hợp lệ.")
    phone_norm = normalize_phone_digits(customer_phone)
    if len(phone_norm) < 8:
        raise InvalidPublicSiteDataError("Số điện thoại cần ít nhất 8 chữ số.")
    customer_email = validate_contact_email(payload.customer_email)
    customer_notes = validate_safe_text(
        payload.customer_notes, field_name="customerNotes", max_length=1500
    )

    # Validate EVERY requested costume belongs to THIS tenant, is PUBLISHED, and active!
    requested_slugs = [it.costume_slug.strip().lower() for it in payload.items]
    rows = list(
        db.execute(
            select(PublicCostumeListing, RentalProduct)
            .join(
                RentalProduct,
                (RentalProduct.tenant_id == PublicCostumeListing.tenant_id)
                & (RentalProduct.id == PublicCostumeListing.product_id),
            )
            .where(
                PublicCostumeListing.tenant_id == profile.tenant_id,
                PublicCostumeListing.public_slug.in_(set(requested_slugs)),
                PublicCostumeListing.is_published.is_(True),
                RentalProduct.is_active.is_(True),
            )
        ).all()
    )
    by_slug: dict[str, tuple[PublicCostumeListing, RentalProduct]] = {
        lst.public_slug: (lst, prod) for lst, prod in rows
    }
    for req_slug in requested_slugs:
        if req_slug not in by_slug:
            raise InvalidPublicSiteDataError(
                f"Trang phục '{req_slug}' không tồn tại hoặc hiện chưa công khai tại studio này."
            )

    # Validate requested sizes against active ProductVariants of each product
    prod_ids = {prod.id for _, prod in by_slug.values()}
    variants_by_prod: dict[UUID, set[str]] = {}
    for v in db.scalars(
        select(ProductVariant).where(
            ProductVariant.tenant_id == profile.tenant_id,
            ProductVariant.product_id.in_(prod_ids),
            ProductVariant.is_active.is_(True),
        )
    ):
        variants_by_prod.setdefault(v.product_id, set()).add(v.size_label.strip().lower())

    normalized_items: list[dict[str, Any]] = []
    for it in payload.items:
        c_slug = it.costume_slug.strip().lower()
        lst, prod = by_slug[c_slug]
        pref_size = validate_safe_text(
            it.preferred_size_label, field_name="preferredSizeLabel", max_length=50
        )
        pref_color = validate_safe_text(
            it.preferred_color, field_name="preferredColor", max_length=80
        )
        allowed_sizes = variants_by_prod.get(prod.id, set())
        if pref_size and allowed_sizes and pref_size.lower() not in allowed_sizes:
            item_title = lst.public_title or prod.name
            raise InvalidPublicSiteDataError(
                f"Size '{pref_size}' không có trong danh sách size của '{item_title}'."
            )
        normalized_items.append(
            {
                "listing": lst,
                "product": prod,
                "costumeSlug": c_slug,
                "productName": lst.public_title or prod.name,
                "preferredSizeLabel": pref_size,
                "preferredColor": pref_color,
                "quantity": it.quantity,
            }
        )

    cleaned_idem: str | None = None
    if idempotency_key and idempotency_key.strip():
        cleaned_idem = idempotency_key.strip()[:128]

    fp_payload = {
        "slug": cleaned_slug,
        "phone": phone_norm,
        "name": customer_name.lower(),
        "email": (customer_email or "").lower(),
        "startDate": payload.requested_start_date.isoformat(),
        "endDate": payload.requested_end_date.isoformat(),
        "items": [
            {
                "slug": x["costumeSlug"],
                "size": (x["preferredSizeLabel"] or "").lower(),
                "color": (x["preferredColor"] or "").lower(),
                "qty": x["quantity"],
            }
            for x in normalized_items
        ],
    }
    req_fingerprint = _sha256_canonical(fp_payload)
    dedupe_hash = _sha256_canonical(
        {
            "phone": phone_norm,
            "startDate": payload.requested_start_date.isoformat(),
            "endDate": payload.requested_end_date.isoformat(),
            "slugs": sorted(x["costumeSlug"] for x in normalized_items),
        }
    )

    # Idempotency check
    if cleaned_idem is not None:
        existing = db.scalar(
            select(PublicRentalInquiry).where(
                PublicRentalInquiry.tenant_id == profile.tenant_id,
                PublicRentalInquiry.idempotency_key == cleaned_idem,
            )
        )
        if existing is not None:
            if existing.request_fingerprint != req_fingerprint:
                raise IdempotencyConflictError()
            existing_items = list(
                db.scalars(
                    select(PublicRentalInquiryItem).where(
                        PublicRentalInquiryItem.tenant_id == profile.tenant_id,
                        PublicRentalInquiryItem.inquiry_id == existing.id,
                    )
                )
            )
            return _receipt_from_inquiry(
                existing, existing_items, studio_display_name=studio_display_name
            ), False

    # Duplicate submission guard (10-minute rolling window)
    now = datetime.now(UTC)
    dup_cutoff = now - timedelta(minutes=_DUPLICATE_WINDOW_MINUTES)
    recent_dup = db.scalar(
        select(PublicRentalInquiry).where(
            PublicRentalInquiry.tenant_id == profile.tenant_id,
            PublicRentalInquiry.dedupe_hash == dedupe_hash,
            PublicRentalInquiry.created_at >= dup_cutoff,
        )
    )
    if recent_dup is not None:
        raise DuplicateInquiryError(
            "Bạn vừa gửi yêu cầu thuê cho các trang phục này gần đây. "
            "Vui lòng đợi studio liên hệ hoặc kiểm tra mã yêu cầu đã nhận."
        )

    inquiry = PublicRentalInquiry(
        id=uuid4(),
        tenant_id=profile.tenant_id,
        inquiry_code=_generate_rental_inquiry_code(now),
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_phone_normalized=phone_norm,
        customer_email=customer_email,
        requested_start_date=payload.requested_start_date,
        requested_end_date=payload.requested_end_date,
        customer_notes=customer_notes,
        status=BookingInquiryStatus.NEW.value,
        idempotency_key=cleaned_idem,
        request_fingerprint=req_fingerprint,
        dedupe_hash=dedupe_hash,
        privacy_consent_accepted=True,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(inquiry)
    db.flush()

    created_items: list[PublicRentalInquiryItem] = []
    for entry in normalized_items:
        row_item = PublicRentalInquiryItem(
            id=uuid4(),
            tenant_id=profile.tenant_id,
            inquiry_id=inquiry.id,
            costume_listing_id=entry["listing"].id,
            product_id=entry["product"].id,
            public_slug_snapshot=entry["costumeSlug"],
            product_name_snapshot=entry["productName"],
            preferred_size_label=entry["preferredSizeLabel"],
            preferred_color=entry["preferredColor"],
            quantity=entry["quantity"],
            created_at=now,
        )
        db.add(row_item)
        created_items.append(row_item)

    # Enqueue PII-safe in-app notification for staff
    enqueue_notification_event(
        db,
        tenant_id=profile.tenant_id,
        event_type=NotificationEventType.PUBLIC_RENTAL_INQUIRY_RECEIVED,
        dedupe_key=f"pub_rental_inq:{inquiry.id}",
        source_entity_type="public_rental_inquiry",
        source_entity_id=inquiry.id,
        payload={
            "inquiryCode": inquiry.inquiry_code,
            "itemCount": str(len(created_items)),
            "requestedStartDate": inquiry.requested_start_date.isoformat(),
            "requestedEndDate": inquiry.requested_end_date.isoformat(),
        },
        recipient_label="Studio Rental Staff",
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505" and cleaned_idem is not None:
            replayed = db.scalar(
                select(PublicRentalInquiry).where(
                    PublicRentalInquiry.tenant_id == profile.tenant_id,
                    PublicRentalInquiry.idempotency_key == cleaned_idem,
                )
            )
            if replayed is not None:
                if replayed.request_fingerprint != req_fingerprint:
                    raise IdempotencyConflictError() from None
                rep_items = list(
                    db.scalars(
                        select(PublicRentalInquiryItem).where(
                            PublicRentalInquiryItem.tenant_id == profile.tenant_id,
                            PublicRentalInquiryItem.inquiry_id == replayed.id,
                        )
                    )
                )
                return _receipt_from_inquiry(
                    replayed, rep_items, studio_display_name=studio_display_name
                ), False
        raise

    return _receipt_from_inquiry(
        inquiry, created_items, studio_display_name=studio_display_name
    ), True


# ---------------------------------------------------------------------------
# Staff Rental Inquiry Inbox, Availability Inspection & Atomic Draft Conversion
# ---------------------------------------------------------------------------


def _build_candidate_assets_for_inquiry(
    db: Session,
    *,
    tenant_id: UUID,
    inquiry: PublicRentalInquiry,
    items: list[PublicRentalInquiryItem],
) -> list[CandidatePhysicalAssetView]:
    product_ids = list({it.product_id for it in items})
    if not product_ids:
        return []

    variants = list(
        db.scalars(
            select(ProductVariant).where(
                ProductVariant.tenant_id == tenant_id,
                ProductVariant.product_id.in_(product_ids),
            )
        )
    )
    variant_by_id = {v.id: v for v in variants}
    if not variant_by_id:
        return []

    assets = list(
        db.scalars(
            select(RentalAsset)
            .where(
                RentalAsset.tenant_id == tenant_id,
                RentalAsset.variant_id.in_(list(variant_by_id.keys())),
            )
            .order_by(RentalAsset.asset_code.asc())
        )
    )
    if not assets:
        return []

    win_start, win_end = _date_window_to_utc(
        inquiry.requested_start_date, inquiry.requested_end_date
    )
    asset_ids = [a.id for a in assets]

    reserved_ids = set(
        db.scalars(
            select(AssetReservation.asset_id).where(
                AssetReservation.tenant_id == tenant_id,
                AssetReservation.asset_id.in_(asset_ids),
                AssetReservation.status == ReservationStatus.ACTIVE.value,
                AssetReservation.starts_at < win_end,
                AssetReservation.ends_at > win_start,
            )
        )
    )
    blocked_rows = list(
        db.execute(
            select(AssetOperationalBlock.asset_id, AssetOperationalBlock.block_type).where(
                AssetOperationalBlock.tenant_id == tenant_id,
                AssetOperationalBlock.asset_id.in_(asset_ids),
                AssetOperationalBlock.status == OperationalBlockStatus.ACTIVE.value,
                AssetOperationalBlock.starts_at < win_end,
                AssetOperationalBlock.ends_at > win_start,
            )
        ).all()
    )
    blocked_by_asset: dict[UUID, str] = {r[0]: str(r[1]) for r in blocked_rows}

    out: list[CandidatePhysicalAssetView] = []
    for a in assets:
        if a.variant_id is None or a.variant_id not in variant_by_id:
            continue
        v = variant_by_id[a.variant_id]
        reason: str | None = None
        if a.lifecycle_status in _INELIGIBLE_ASSET_STATUSES:
            reason = f"Trạng thái tài sản: {a.lifecycle_status}"
        elif a.id in reserved_ids:
            reason = "Đã có lịch giữ chỗ trùng khoảng ngày yêu cầu"
        elif a.id in blocked_by_asset:
            reason = f"Đang khóa vận hành ({blocked_by_asset[a.id]}) trong khoảng ngày yêu cầu"

        out.append(
            CandidatePhysicalAssetView(
                assetId=a.id,
                productId=v.product_id,
                assetCode=a.asset_code,
                sizeLabel=a.size_label or v.size_label,
                color=v.color,
                conditionGrade=a.condition_grade,
                lifecycleStatus=a.lifecycle_status,
                custodyStatus=a.custody_status,
                isAvailableForWindow=reason is None,
                unavailableReason=reason,
            )
        )
    return out


def _to_staff_inquiry_response(
    db: Session,
    *,
    tenant_id: UUID,
    inquiry: PublicRentalInquiry,
    include_detail_lookups: bool = False,
) -> StaffRentalInquiryResponse:
    items = list(
        db.scalars(
            select(PublicRentalInquiryItem)
            .where(
                PublicRentalInquiryItem.tenant_id == tenant_id,
                PublicRentalInquiryItem.inquiry_id == inquiry.id,
            )
            .order_by(PublicRentalInquiryItem.created_at.asc())
        )
    )

    staff_name: str | None = None
    if inquiry.assigned_staff_user_id is not None:
        staff_name = db.scalar(
            select(User.full_name).where(User.id == inquiry.assigned_staff_user_id)
        )

    order_code: str | None = None
    if inquiry.linked_rental_order_id is not None:
        order_code = db.scalar(
            select(RentalOrder.order_code).where(
                RentalOrder.tenant_id == tenant_id,
                RentalOrder.id == inquiry.linked_rental_order_id,
            )
        )

    matching_customers: list[MatchingCustomerCandidateView] = []
    candidate_assets: list[CandidatePhysicalAssetView] = []
    if include_detail_lookups:
        conds = [Customer.phone_normalized == inquiry.customer_phone_normalized]
        if inquiry.customer_email:
            conds.append(func.lower(Customer.email) == inquiry.customer_email.lower())
        matches = list(
            db.scalars(
                select(Customer)
                .where(
                    Customer.tenant_id == tenant_id,
                    or_(*conds),
                )
                .limit(5)
            )
        )
        matching_customers = [
            MatchingCustomerCandidateView(
                id=c.id,
                fullName=c.full_name,
                phone=c.phone,
                email=c.email,
            )
            for c in matches
        ]
        candidate_assets = _build_candidate_assets_for_inquiry(
            db, tenant_id=tenant_id, inquiry=inquiry, items=items
        )

    return StaffRentalInquiryResponse(
        id=inquiry.id,
        inquiryCode=inquiry.inquiry_code,
        customerName=inquiry.customer_name,
        customerPhone=inquiry.customer_phone,
        customerEmail=inquiry.customer_email,
        requestedStartDate=inquiry.requested_start_date,
        requestedEndDate=inquiry.requested_end_date,
        customerNotes=inquiry.customer_notes,
        status=inquiry.status,  # type: ignore[arg-type]
        assignedStaffUserId=inquiry.assigned_staff_user_id,
        assignedStaffName=staff_name,
        consultationNotes=inquiry.consultation_notes,
        rejectionReason=inquiry.rejection_reason,
        linkedCustomerId=inquiry.linked_customer_id,
        linkedRentalOrderId=inquiry.linked_rental_order_id,
        linkedRentalOrderCode=order_code,
        version=inquiry.version,
        createdAt=inquiry.created_at,
        updatedAt=inquiry.updated_at,
        items=[
            StaffRentalInquiryItemView(
                id=it.id,
                productId=it.product_id,
                publicSlugSnapshot=it.public_slug_snapshot,
                productNameSnapshot=it.product_name_snapshot,
                preferredSizeLabel=it.preferred_size_label,
                preferredColor=it.preferred_color,
                quantity=it.quantity,
            )
            for it in items
        ],
        matchingCustomers=matching_customers,
        candidateAssets=candidate_assets,
    )


def list_staff_rental_inquiries(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> StaffRentalInquiryListResponse:
    ctx.require(PermissionCode.RENTAL_INQUIRY_READ)

    count_rows = db.execute(
        select(PublicRentalInquiry.status, func.count(PublicRentalInquiry.id))
        .where(PublicRentalInquiry.tenant_id == ctx.tenant_id)
        .group_by(PublicRentalInquiry.status)
    ).all()
    counts_by_status = {str(r[0]): int(r[1]) for r in count_rows}

    base = select(PublicRentalInquiry).where(PublicRentalInquiry.tenant_id == ctx.tenant_id)
    if status_filter and status_filter.strip():
        base = base.where(PublicRentalInquiry.status == status_filter.strip().lower())
    if search and search.strip():
        q = search.strip()
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        digits = normalize_phone_digits(q)
        search_conds: list[Any] = [
            PublicRentalInquiry.inquiry_code.ilike(f"%{esc}%", escape="\\"),
            PublicRentalInquiry.customer_name.ilike(f"%{esc}%", escape="\\"),
            PublicRentalInquiry.customer_phone.ilike(f"%{esc}%", escape="\\"),
        ]
        if digits:
            search_conds.append(PublicRentalInquiry.customer_phone_normalized.contains(digits))
        base = base.where(or_(*search_conds))

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = list(
        db.scalars(
            base.order_by(PublicRentalInquiry.created_at.desc(), PublicRentalInquiry.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return StaffRentalInquiryListResponse(
        items=[
            _to_staff_inquiry_response(
                db, tenant_id=ctx.tenant_id, inquiry=r, include_detail_lookups=False
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
        countsByStatus=counts_by_status,
    )


def get_staff_rental_inquiry_detail(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
) -> StaffRentalInquiryResponse:
    ctx.require(PermissionCode.RENTAL_INQUIRY_READ)
    inquiry = db.scalar(
        select(PublicRentalInquiry).where(
            PublicRentalInquiry.tenant_id == ctx.tenant_id,
            PublicRentalInquiry.id == inquiry_id,
        )
    )
    if inquiry is None:
        raise ResourceNotFoundError("Rental inquiry was not found for this tenant.")
    return _to_staff_inquiry_response(
        db, tenant_id=ctx.tenant_id, inquiry=inquiry, include_detail_lookups=True
    )


def update_staff_rental_inquiry(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
    payload: UpdateRentalInquiryRequest,
) -> StaffRentalInquiryResponse:
    ctx.require(PermissionCode.RENTAL_INQUIRY_MANAGE)
    inquiry = db.scalar(
        select(PublicRentalInquiry)
        .where(
            PublicRentalInquiry.tenant_id == ctx.tenant_id,
            PublicRentalInquiry.id == inquiry_id,
        )
        .with_for_update()
    )
    if inquiry is None:
        raise ResourceNotFoundError("Rental inquiry was not found for this tenant.")
    if inquiry.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    if payload.status is not None and payload.status != inquiry.status:
        allowed = _ALLOWED_TRANSITIONS.get(inquiry.status, frozenset())
        if payload.status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition rental inquiry from '{inquiry.status}' to '{payload.status}'."
            )
        if payload.status == BookingInquiryStatus.REJECTED.value:
            reason = validate_safe_text(
                payload.rejection_reason, field_name="rejectionReason", max_length=300
            )
            if not reason:
                raise InvalidPublicSiteDataError(
                    "Vui lòng nhập lý do khi từ chối yêu cầu thuê trang phục."
                )
            inquiry.rejection_reason = reason
        inquiry.status = payload.status

    if "assigned_staff_user_id" in payload.model_fields_set:
        if payload.assigned_staff_user_id is not None:
            is_member = db.scalar(
                select(TenantMembership.id).where(
                    TenantMembership.tenant_id == ctx.tenant_id,
                    TenantMembership.user_id == payload.assigned_staff_user_id,
                    TenantMembership.is_active.is_(True),
                )
            )
            if is_member is None:
                raise InvalidPublicSiteDataError("Assigned staff is not an active tenant member.")
        inquiry.assigned_staff_user_id = payload.assigned_staff_user_id

    if "consultation_notes" in payload.model_fields_set:
        inquiry.consultation_notes = validate_safe_text(
            payload.consultation_notes, field_name="consultationNotes", max_length=2000
        )

    inquiry.version += 1
    inquiry.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(inquiry)
    return _to_staff_inquiry_response(
        db, tenant_id=ctx.tenant_id, inquiry=inquiry, include_detail_lookups=True
    )


def convert_rental_inquiry_to_draft_order(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
    payload: ConvertRentalInquiryToDraftOrderRequest,
    idempotency_key: str | None = None,
) -> ConvertRentalInquiryToDraftOrderResponse:
    """Atomically & idempotently convert an eligible rental inquiry into a DressRent DRAFT order.

    NEVER confirms the rental order, NEVER creates physical AssetReservations,
    and NEVER creates financial ledger postings or deposit collections.
    """
    ctx.require(PermissionCode.RENTAL_INQUIRY_MANAGE)
    ctx.require(PermissionCode.RENTAL_ORDER_WRITE)

    cleaned_idem = (
        idempotency_key.strip()[:128]
        if idempotency_key and idempotency_key.strip()
        else None
    )
    conv_fp = _sha256_canonical(
        {
            "inquiryId": str(inquiry_id),
            "existingCustomerId": str(payload.existing_customer_id)
            if payload.existing_customer_id
            else None,
            "startsAt": payload.starts_at.astimezone(UTC).isoformat(),
            "endsAt": payload.ends_at.astimezone(UTC).isoformat(),
            "assetIds": sorted(str(a) for a in payload.asset_ids),
            "notes": (payload.notes or "").strip(),
        }
    )

    inquiry = db.scalar(
        select(PublicRentalInquiry)
        .where(
            PublicRentalInquiry.tenant_id == ctx.tenant_id,
            PublicRentalInquiry.id == inquiry_id,
        )
        .with_for_update()
    )
    if inquiry is None:
        raise ResourceNotFoundError("Rental inquiry was not found for this tenant.")

    # Idempotent replay if already converted with the SAME conversion idempotency key
    if inquiry.status == BookingInquiryStatus.CONVERTED.value:
        if (
            cleaned_idem is not None
            and inquiry.conversion_idempotency_key == cleaned_idem
            and inquiry.linked_rental_order_id is not None
            and inquiry.linked_customer_id is not None
        ):
            if inquiry.conversion_fingerprint != conv_fp:
                raise IdempotencyConflictError()
            existing_order = db.scalar(
                select(RentalOrder).where(
                    RentalOrder.tenant_id == ctx.tenant_id,
                    RentalOrder.id == inquiry.linked_rental_order_id,
                )
            )
            if existing_order is not None:
                from app.modules.rental.models import RentalOrderItem

                item_cnt = int(
                    db.scalar(
                        select(func.count(RentalOrderItem.id)).where(
                            RentalOrderItem.tenant_id == ctx.tenant_id,
                            RentalOrderItem.order_id == existing_order.id,
                        )
                    )
                    or 0
                )
                return ConvertRentalInquiryToDraftOrderResponse(
                    inquiry=_to_staff_inquiry_response(
                        db, tenant_id=ctx.tenant_id, inquiry=inquiry, include_detail_lookups=True
                    ),
                    rentalOrderId=existing_order.id,
                    orderCode=existing_order.order_code,
                    orderStatus=existing_order.status,
                    customerId=inquiry.linked_customer_id,
                    createdNewCustomer=False,
                    draftItemCount=item_cnt,
                )
        raise InvalidStateTransitionError("This rental inquiry has already been converted.")

    if inquiry.status not in (
        BookingInquiryStatus.NEW.value,
        BookingInquiryStatus.CONTACTING.value,
    ):
        raise InvalidStateTransitionError(
            f"Cannot convert rental inquiry in status '{inquiry.status}'."
        )
    if inquiry.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    # Resolve or create customer inside the same DB transaction
    created_new_customer = False
    customer_id: UUID
    if payload.existing_customer_id is not None:
        existing_cust = db.scalar(
            select(Customer).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == payload.existing_customer_id,
            )
        )
        if existing_cust is None:
            raise ResourceNotFoundError("Selected customer was not found in this tenant.")
        customer_id = existing_cust.id
    else:
        existing_by_phone = db.scalar(
            select(Customer).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.phone_normalized == inquiry.customer_phone_normalized,
            )
        )
        if existing_by_phone is not None:
            customer_id = existing_by_phone.id
        else:
            ctx.require(PermissionCode.RENTAL_CUSTOMER_WRITE)
            new_cust = create_customer(
                db,
                ctx,
                CreateCustomerRequest(
                    fullName=inquiry.customer_name,
                    phone=inquiry.customer_phone,
                    email=inquiry.customer_email,
                    notes=f"Tạo từ yêu cầu thuê trang phục {inquiry.inquiry_code}",
                ),
                auto_commit=False,
            )
            customer_id = new_cust.id
            created_new_customer = True

    order_code = f"RO-{inquiry.inquiry_code}"
    clean_notes = validate_safe_text(payload.notes, field_name="notes", max_length=2000)
    combined_notes = clean_notes or f"Chuyển từ yêu cầu thuê {inquiry.inquiry_code}"

    # Atomically create DressRent DRAFT order + selected DRAFT asset items (NO reservations)
    order, draft_items = create_draft_order_with_items_in_transaction(
        db,
        ctx,
        customer_id=customer_id,
        order_code=order_code,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        asset_ids=payload.asset_ids,
        notes=combined_notes,
    )

    inquiry.status = BookingInquiryStatus.CONVERTED.value
    inquiry.linked_customer_id = customer_id
    inquiry.linked_rental_order_id = order.id
    inquiry.conversion_idempotency_key = cleaned_idem
    inquiry.conversion_fingerprint = conv_fp
    inquiry.version += 1
    inquiry.updated_at = datetime.now(UTC)

    db.commit()
    db.refresh(inquiry)

    return ConvertRentalInquiryToDraftOrderResponse(
        inquiry=_to_staff_inquiry_response(
            db, tenant_id=ctx.tenant_id, inquiry=inquiry, include_detail_lookups=True
        ),
        rentalOrderId=order.id,
        orderCode=order.order_code,
        orderStatus=order.status,
        customerId=customer_id,
        createdNewCustomer=created_new_customer,
        draftItemCount=len(draft_items),
    )
