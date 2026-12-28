from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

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
from app.modules.catalog.models import Customer
from app.modules.catalog.schemas import CreateCustomerRequest
from app.modules.catalog.service import (
    create_customer,
    normalize_phone_digits,
)
from app.modules.identity.models import User
from app.modules.notifications.models import NotificationEventType
from app.modules.notifications.service import enqueue_notification_event
from app.modules.public_site.inquiry_schemas import (
    ConvertInquiryToDraftBookingRequest,
    ConvertInquiryToDraftBookingResponse,
    CreatePublicBookingInquiryRequest,
    MatchingCustomerCandidateView,
    PublicBookingInquiryReceiptResponse,
    StaffBookingInquiryListResponse,
    StaffBookingInquiryResponse,
    UpdateBookingInquiryRequest,
)
from app.modules.public_site.models import (
    BookingInquiryStatus,
    PublicBookingInquiry,
    PublicServiceListing,
    PublicSiteStatus,
    PublicStudioProfile,
)
from app.modules.public_site.validators import (
    validate_contact_email,
    validate_contact_phone,
    validate_safe_text,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.studio_services.booking_schemas import (
    CreateServiceBookingRequest,
    ServiceSessionScheduleInput,
)
from app.modules.studio_services.booking_service import create_service_booking_draft
from app.modules.studio_services.models import (
    ServicePackageStatus,
    ServicePackageVersionStatus,
    StudioServiceBooking,
    StudioServicePackage,
    StudioServicePackageVersion,
)
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.models import TenantMembership

_INQUIRY_DISCLAIMER_VI = (
    "Yêu cầu đặt lịch của bạn đã được ghi nhận. Đây chưa phải là lịch chụp đã xác nhận; "
    "studio sẽ liên hệ trực tiếp để kiểm tra lịch trống và tư vấn chi tiết."
)
_DUPLICATE_WINDOW_MINUTES = 10
_MAX_PREFERRED_DAYS_AHEAD = 365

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


def _sha256_canonical(data: dict[str, Any]) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _generate_inquiry_code(now: datetime) -> str:
    suffix = secrets.token_hex(3).upper()
    return f"INQ-{now.strftime('%Y%m%d')}-{suffix}"


def _receipt_from_inquiry(
    inquiry: PublicBookingInquiry,
    *,
    studio_display_name: str,
) -> PublicBookingInquiryReceiptResponse:
    """Return strictly PII-free confirmation receipt to anonymous visitors."""
    return PublicBookingInquiryReceiptResponse(
        inquiryCode=inquiry.inquiry_code,
        status=inquiry.status,
        studioDisplayName=studio_display_name,
        serviceName=inquiry.service_name_snapshot,
        preferredDate=inquiry.preferred_date,
        preferredTimeSlot=inquiry.preferred_time_slot,
        createdAt=inquiry.created_at,
        disclaimer=_INQUIRY_DISCLAIMER_VI,
    )


def submit_public_booking_inquiry(
    db: Session,
    *,
    raw_slug: str,
    payload: CreatePublicBookingInquiryRequest,
    idempotency_key: str | None = None,
) -> tuple[PublicBookingInquiryReceiptResponse, bool]:
    """Accept an anonymous online booking inquiry against a published studio website.

    Returns `(receipt, was_created)`.
    NEVER creates customers, bookings, resource reservations, quotes, or financial obligations.
    """
    # 1. Honeypot abuse trap (must stay empty for human visitors)
    if payload.website and payload.website.strip():
        raise InvalidPublicSiteDataError("Invalid form submission.")

    if not payload.privacy_consent_accepted:
        raise InvalidPublicSiteDataError(
            "Bạn cần đồng ý với thông báo bảo mật thông tin trước khi gửi yêu cầu."
        )

    # 2. Resolve tenant EXCLUSIVELY from published_slug (zero enumeration on draft/unknown)
    cleaned_slug = raw_slug.strip().lower()
    if not cleaned_slug or len(cleaned_slug) > 64:
        raise PublicStudioNotFoundError()

    profile = db.execute(
        select(PublicStudioProfile).where(
            PublicStudioProfile.published_slug == cleaned_slug,
            PublicStudioProfile.status == PublicSiteStatus.PUBLISHED.value,
        )
    ).scalar_one_or_none()
    if profile is None or profile.published_snapshot is None:
        raise PublicStudioNotFoundError()

    studio_display_name = str(profile.published_snapshot.get("displayName", "")).strip() or (
        profile.draft_display_name
    )

    # 3. Validate & sanitize customer inputs strictly (reject HTML/XSS/control chars)
    clean_name = validate_safe_text(
        payload.customer_name,
        field_name="customerName",
        max_length=120,
        required=True,
    )
    assert clean_name is not None
    clean_phone = validate_contact_phone(payload.customer_phone)
    if clean_phone is None:
        raise InvalidPublicSiteDataError("customerPhone is required.")
    phone_norm = normalize_phone_digits(clean_phone)
    if len(phone_norm) < 7 or len(phone_norm) > 20:
        raise InvalidPublicSiteDataError("customerPhone must contain 7-20 numeric digits.")
    clean_email = validate_contact_email(payload.customer_email)
    clean_time_slot = validate_safe_text(
        payload.preferred_time_slot,
        field_name="preferredTimeSlot",
        max_length=40,
    )
    clean_message = validate_safe_text(
        payload.customer_message,
        field_name="customerMessage",
        max_length=1500,
        allow_newlines=True,
    )

    # Validate preferred date within [today - 0, today + 365 days] in VN timezone (+07:00)
    now_utc = datetime.now(UTC)
    today_vn = (now_utc + timedelta(hours=7)).date()
    if payload.preferred_date < today_vn:
        raise InvalidPublicSiteDataError(
            "Ngày chụp dự kiến phải từ hôm nay trở đi."
        )
    if payload.preferred_date > today_vn + timedelta(days=_MAX_PREFERRED_DAYS_AHEAD):
        raise InvalidPublicSiteDataError(
            "Ngày chụp dự kiến không được vượt quá 365 ngày kể từ hôm nay."
        )

    # 4. Validate requested public service belongs to THIS published tenant and is published
    listing_id: UUID | None = None
    package_id: UUID | None = None
    package_version_id: UUID | None = None
    service_name: str | None = None

    if payload.service_slug is not None and payload.service_slug.strip():
        svc_slug = payload.service_slug.strip().lower()
        row = db.execute(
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
                PublicServiceListing.tenant_id == profile.tenant_id,
                PublicServiceListing.public_slug == svc_slug,
                PublicServiceListing.is_published.is_(True),
                StudioServicePackage.status == ServicePackageStatus.ACTIVE.value,
                StudioServicePackageVersion.status == ServicePackageVersionStatus.PUBLISHED.value,
            )
        ).one_or_none()
        if row is None:
            raise InvalidPublicSiteDataError(
                "Dịch vụ được chọn hiện không khả dụng trên trang studio này."
            )
        listing, pkg, ver = row
        listing_id = listing.id
        package_id = pkg.id
        package_version_id = ver.id
        service_name = listing.public_title or ver.name_snapshot

    # 5. Idempotency check
    clean_idem = (
        idempotency_key.strip()[:128]
        if idempotency_key and idempotency_key.strip()
        else None
    )
    fingerprint = _sha256_canonical(
        {
            "tenantId": str(profile.tenant_id),
            "serviceSlug": (payload.service_slug or "").strip().lower(),
            "customerName": clean_name,
            "phoneNorm": phone_norm,
            "email": clean_email or "",
            "preferredDate": payload.preferred_date.isoformat(),
            "preferredTimeSlot": clean_time_slot or "",
            "message": clean_message or "",
        }
    )

    if clean_idem is not None:
        existing_idem = db.scalar(
            select(PublicBookingInquiry).where(
                PublicBookingInquiry.tenant_id == profile.tenant_id,
                PublicBookingInquiry.idempotency_key == clean_idem,
            )
        )
        if existing_idem is not None:
            if existing_idem.request_fingerprint != fingerprint:
                raise IdempotencyConflictError()
            return (
                _receipt_from_inquiry(existing_idem, studio_display_name=studio_display_name),
                False,
            )

    # 6. Duplicate submission window protection (10 minutes for identical studio+phone+service+date)
    dedupe_hash = _sha256_canonical(
        {
            "tenantId": str(profile.tenant_id),
            "phoneNorm": phone_norm,
            "packageId": str(package_id) if package_id else "general",
            "preferredDate": payload.preferred_date.isoformat(),
        }
    )
    window_start = now_utc - timedelta(minutes=_DUPLICATE_WINDOW_MINUTES)
    recent_dup = db.scalar(
        select(PublicBookingInquiry.id).where(
            PublicBookingInquiry.tenant_id == profile.tenant_id,
            PublicBookingInquiry.dedupe_hash == dedupe_hash,
            PublicBookingInquiry.status.in_(
                [BookingInquiryStatus.NEW.value, BookingInquiryStatus.CONTACTING.value]
            ),
            PublicBookingInquiry.created_at >= window_start,
        )
    )
    if recent_dup is not None:
        raise DuplicateInquiryError()

    inquiry = PublicBookingInquiry(
        id=uuid4(),
        tenant_id=profile.tenant_id,
        inquiry_code=_generate_inquiry_code(now_utc),
        public_service_listing_id=listing_id,
        package_id=package_id,
        package_version_id=package_version_id,
        service_name_snapshot=service_name,
        customer_name=clean_name,
        customer_phone=clean_phone,
        customer_phone_normalized=phone_norm,
        customer_email=clean_email,
        preferred_date=payload.preferred_date,
        preferred_time_slot=clean_time_slot,
        customer_message=clean_message,
        request_source="public_website",
        status=BookingInquiryStatus.NEW.value,
        idempotency_key=clean_idem,
        request_fingerprint=fingerprint if clean_idem else None,
        dedupe_hash=dedupe_hash,
        privacy_consent_accepted=True,
        version=1,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(inquiry)

    try:
        db.flush()
        # Emit PII-free transactional in-app notification outbox event (no external messaging!)
        enqueue_notification_event(
            db,
            tenant_id=profile.tenant_id,
            event_type=NotificationEventType.PUBLIC_BOOKING_INQUIRY_RECEIVED,
            dedupe_key=f"public_inquiry_received:{inquiry.id}",
            source_entity_type="public_booking_inquiry",
            source_entity_id=inquiry.id,
            payload={
                "inquiryCode": inquiry.inquiry_code,
                "serviceName": service_name or "Tư vấn chung",
                "preferredDate": inquiry.preferred_date.isoformat(),
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if extract_pg_sqlstate(exc.orig) == "23505" and clean_idem is not None:
            replayed = db.scalar(
                select(PublicBookingInquiry).where(
                    PublicBookingInquiry.tenant_id == profile.tenant_id,
                    PublicBookingInquiry.idempotency_key == clean_idem,
                )
            )
            if replayed is not None:
                if replayed.request_fingerprint != fingerprint:
                    raise IdempotencyConflictError() from None
                return (
                    _receipt_from_inquiry(replayed, studio_display_name=studio_display_name),
                    False,
                )
        raise InvalidPublicSiteDataError("Failed to record booking inquiry.") from None

    db.refresh(inquiry)
    return _receipt_from_inquiry(inquiry, studio_display_name=studio_display_name), True


# ---------------------------------------------------------------------------
# Staff Inbox Management & Atomic Conversion (/api/v1/studio/inquiries)
# ---------------------------------------------------------------------------


def _find_matching_customers(
    db: Session,
    *,
    tenant_id: UUID,
    phone_norm: str,
    email: str | None,
) -> list[MatchingCustomerCandidateView]:
    clauses = []
    if len(phone_norm) >= 7:
        variants = {phone_norm}
        if phone_norm.startswith("84") and len(phone_norm) >= 9:
            variants.add(f"0{phone_norm[2:]}")
        elif phone_norm.startswith("0") and len(phone_norm) >= 9:
            variants.add(f"84{phone_norm[1:]}")
        clauses.append(Customer.phone_normalized.in_(list(variants)))
    if email:
        clauses.append(func.lower(Customer.email) == email.lower())
    if not clauses:
        return []
    rows = list(
        db.scalars(
            select(Customer)
            .where(Customer.tenant_id == tenant_id, or_(*clauses))
            .order_by(Customer.created_at.desc())
            .limit(5)
        ).all()
    )
    return [
        MatchingCustomerCandidateView(
            id=c.id,
            fullName=c.full_name,
            phone=c.phone,
            email=c.email,
        )
        for c in rows
    ]


def _hydrate_staff_inquiries(
    db: Session,
    *,
    tenant_id: UUID,
    rows: list[PublicBookingInquiry],
    include_customer_matches: bool = False,
) -> list[StaffBookingInquiryResponse]:
    if not rows:
        return []

    staff_ids = {r.assigned_staff_user_id for r in rows if r.assigned_staff_user_id is not None}
    booking_ids = {
        r.linked_service_booking_id for r in rows if r.linked_service_booking_id is not None
    }

    staff_names: dict[UUID, str] = {}
    if staff_ids:
        for uid, fname in db.execute(
            select(User.id, User.full_name).where(User.id.in_(staff_ids))
        ).all():
            staff_names[uid] = fname

    booking_codes: dict[UUID, str] = {}
    if booking_ids:
        for bid, bcode in db.execute(
            select(StudioServiceBooking.id, StudioServiceBooking.booking_code).where(
                StudioServiceBooking.tenant_id == tenant_id,
                StudioServiceBooking.id.in_(booking_ids),
            )
        ).all():
            booking_codes[bid] = bcode

    out: list[StaffBookingInquiryResponse] = []
    for r in rows:
        matches = (
            _find_matching_customers(
                db,
                tenant_id=tenant_id,
                phone_norm=r.customer_phone_normalized,
                email=r.customer_email,
            )
            if include_customer_matches
            else []
        )
        out.append(
            StaffBookingInquiryResponse(
                id=r.id,
                inquiryCode=r.inquiry_code,
                status=r.status,
                requestSource=r.request_source,
                publicServiceListingId=r.public_service_listing_id,
                packageId=r.package_id,
                packageVersionId=r.package_version_id,
                serviceNameSnapshot=r.service_name_snapshot,
                customerName=r.customer_name,
                customerPhone=r.customer_phone,
                customerEmail=r.customer_email,
                preferredDate=r.preferred_date,
                preferredTimeSlot=r.preferred_time_slot,
                customerMessage=r.customer_message,
                assignedStaffUserId=r.assigned_staff_user_id,
                assignedStaffName=(
                    staff_names.get(r.assigned_staff_user_id)
                    if r.assigned_staff_user_id
                    else None
                ),
                consultationNotes=r.consultation_notes,
                rejectionReason=r.rejection_reason,
                linkedCustomerId=r.linked_customer_id,
                linkedServiceBookingId=r.linked_service_booking_id,
                linkedBookingCode=(
                    booking_codes.get(r.linked_service_booking_id)
                    if r.linked_service_booking_id
                    else None
                ),
                version=r.version,
                createdAt=r.created_at,
                updatedAt=r.updated_at,
                matchingCustomers=matches,
            )
        )
    return out


def list_staff_booking_inquiries(
    db: Session,
    ctx: TenantContext,
    *,
    status_filter: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> StaffBookingInquiryListResponse:
    ctx.require(PermissionCode.PUBLIC_INQUIRY_READ)

    filters: list[Any] = [PublicBookingInquiry.tenant_id == ctx.tenant_id]
    if status_filter and status_filter != "all":
        filters.append(PublicBookingInquiry.status == status_filter)

    raw_q = (search or "").strip()
    if raw_q:
        escaped = raw_q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like_pat = f"%{escaped}%"
        digits = normalize_phone_digits(raw_q)
        or_clauses: list[Any] = [
            PublicBookingInquiry.inquiry_code.ilike(like_pat, escape="\\"),
            PublicBookingInquiry.customer_name.ilike(like_pat, escape="\\"),
            PublicBookingInquiry.customer_email.ilike(like_pat, escape="\\"),
            PublicBookingInquiry.service_name_snapshot.ilike(like_pat, escape="\\"),
        ]
        if len(digits) >= 3:
            or_clauses.append(
                PublicBookingInquiry.customer_phone_normalized.like(f"%{digits}%", escape="\\")
            )
        filters.append(or_(*or_clauses))

    total = int(
        db.scalar(select(func.count(PublicBookingInquiry.id)).where(*filters)) or 0
    )
    rows = list(
        db.scalars(
            select(PublicBookingInquiry)
            .where(*filters)
            .order_by(PublicBookingInquiry.created_at.desc(), PublicBookingInquiry.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )

    counts_rows = db.execute(
        select(PublicBookingInquiry.status, func.count(PublicBookingInquiry.id))
        .where(PublicBookingInquiry.tenant_id == ctx.tenant_id)
        .group_by(PublicBookingInquiry.status)
    ).all()
    counts_by_status = {str(st): int(cnt) for st, cnt in counts_rows}

    return StaffBookingInquiryListResponse(
        items=_hydrate_staff_inquiries(
            db, tenant_id=ctx.tenant_id, rows=rows, include_customer_matches=False
        ),
        total=total,
        limit=limit,
        offset=offset,
        countsByStatus=counts_by_status,
    )


def get_staff_booking_inquiry_detail(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
) -> StaffBookingInquiryResponse:
    ctx.require(PermissionCode.PUBLIC_INQUIRY_READ)
    row = db.scalar(
        select(PublicBookingInquiry).where(
            PublicBookingInquiry.tenant_id == ctx.tenant_id,
            PublicBookingInquiry.id == inquiry_id,
        )
    )
    if row is None:
        raise ResourceNotFoundError("Booking inquiry not found for this tenant.")
    return _hydrate_staff_inquiries(
        db, tenant_id=ctx.tenant_id, rows=[row], include_customer_matches=True
    )[0]


def update_staff_booking_inquiry(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
    payload: UpdateBookingInquiryRequest,
) -> StaffBookingInquiryResponse:
    ctx.require(PermissionCode.PUBLIC_INQUIRY_MANAGE)

    row = db.execute(
        select(PublicBookingInquiry)
        .where(
            PublicBookingInquiry.tenant_id == ctx.tenant_id,
            PublicBookingInquiry.id == inquiry_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("Booking inquiry not found for this tenant.")
    if row.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    fields = payload.model_fields_set
    if "status" in fields and payload.status is not None:
        allowed_next = _ALLOWED_TRANSITIONS.get(row.status, frozenset())
        if payload.status not in allowed_next:
            raise InvalidStateTransitionError(
                f"Cannot transition booking inquiry from '{row.status}' to '{payload.status}'."
            )
        row.status = payload.status

    if "assigned_staff_user_id" in fields:
        if payload.assigned_staff_user_id is not None:
            member_exists = db.scalar(
                select(TenantMembership.id).where(
                    TenantMembership.tenant_id == ctx.tenant_id,
                    TenantMembership.user_id == payload.assigned_staff_user_id,
                    TenantMembership.is_active.is_(True),
                )
            )
            if member_exists is None:
                raise ResourceNotFoundError(
                    "Assigned staff user is not an active member of this studio."
                )
        row.assigned_staff_user_id = payload.assigned_staff_user_id

    if "consultation_notes" in fields:
        row.consultation_notes = validate_safe_text(
            payload.consultation_notes,
            field_name="consultationNotes",
            max_length=4000,
            allow_newlines=True,
        )

    if "rejection_reason" in fields:
        row.rejection_reason = validate_safe_text(
            payload.rejection_reason,
            field_name="rejectionReason",
            max_length=300,
        )

    row.version += 1
    row.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return _hydrate_staff_inquiries(
        db, tenant_id=ctx.tenant_id, rows=[row], include_customer_matches=True
    )[0]


def convert_inquiry_to_draft_booking(
    db: Session,
    ctx: TenantContext,
    *,
    inquiry_id: UUID,
    payload: ConvertInquiryToDraftBookingRequest,
    idempotency_key: str | None = None,
) -> ConvertInquiryToDraftBookingResponse:
    """Atomically & idempotently convert an eligible inquiry into a DRAFT service booking.

    - Acquires row lock (`SELECT ... FOR UPDATE`) on `public_booking_inquiries` so concurrent
      conversion requests create AT MOST ONE draft booking.
    - Reuses an existing tenant customer when explicitly selected, or creates one via `catalog`.
    - Creates ONLY a DRAFT `StudioServiceBooking` via `create_service_booking_draft`.
    - NEVER confirms the booking, NEVER reserves resources, and NEVER posts financial entries.
    """
    ctx.require(PermissionCode.PUBLIC_INQUIRY_CONVERT)
    ctx.require(PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE)

    if payload.ends_at <= payload.starts_at:
        raise InvalidPublicSiteDataError("endsAt must be strictly greater than startsAt.")

    clean_idem = (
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
            "packageVersionId": str(payload.package_version_id)
            if payload.package_version_id
            else None,
            "bookingCode": payload.booking_code,
            "startsAt": payload.starts_at.astimezone(UTC).isoformat(),
            "endsAt": payload.ends_at.astimezone(UTC).isoformat(),
        }
    )

    row = db.execute(
        select(PublicBookingInquiry)
        .where(
            PublicBookingInquiry.tenant_id == ctx.tenant_id,
            PublicBookingInquiry.id == inquiry_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("Booking inquiry not found for this tenant.")

    # Idempotent replay if already converted with the exact same Idempotency-Key + fingerprint
    if (
        row.status == BookingInquiryStatus.CONVERTED.value
        and row.linked_service_booking_id is not None
        and row.linked_customer_id is not None
    ):
        if clean_idem is not None and row.conversion_idempotency_key == clean_idem:
            if row.conversion_fingerprint != conv_fp:
                raise IdempotencyConflictError()
            existing_bk = db.scalar(
                select(StudioServiceBooking).where(
                    StudioServiceBooking.tenant_id == ctx.tenant_id,
                    StudioServiceBooking.id == row.linked_service_booking_id,
                )
            )
            assert existing_bk is not None
            hydrated = _hydrate_staff_inquiries(
                db, tenant_id=ctx.tenant_id, rows=[row], include_customer_matches=False
            )[0]
            return ConvertInquiryToDraftBookingResponse(
                inquiry=hydrated,
                serviceBookingId=existing_bk.id,
                bookingCode=existing_bk.booking_code,
                bookingStatus=existing_bk.status,
                customerId=row.linked_customer_id,
                createdNewCustomer=False,
            )
        raise InvalidStateTransitionError("Booking inquiry has already been converted.")

    if row.status not in (
        BookingInquiryStatus.NEW.value,
        BookingInquiryStatus.CONTACTING.value,
    ):
        raise InvalidStateTransitionError(
            f"Cannot convert inquiry in terminal status '{row.status}'."
        )

    if row.version != payload.expected_version:
        raise OptimisticConcurrencyError()

    target_package_version_id = payload.package_version_id or row.package_version_id
    if target_package_version_id is None:
        raise InvalidPublicSiteDataError(
            "Vui lòng chọn một phiên bản gói dịch vụ đã xuất bản để tạo lịch chụp nháp."
        )

    # Resolve or create customer inside the same transaction
    created_new_customer = False
    if payload.existing_customer_id is not None:
        existing_cust = db.scalar(
            select(Customer).where(
                Customer.tenant_id == ctx.tenant_id,
                Customer.id == payload.existing_customer_id,
            )
        )
        if existing_cust is None:
            raise ResourceNotFoundError("Selected customer was not found in this studio.")
        customer_id = existing_cust.id
    else:
        ctx.require(PermissionCode.RENTAL_CUSTOMER_WRITE)
        cust_payload = CreateCustomerRequest(
            fullName=row.customer_name,
            phone=row.customer_phone,
            email=row.customer_email,
            notes=f"Tạo từ yêu cầu đặt lịch {row.inquiry_code}",
        )
        new_cust = create_customer(db, ctx, cust_payload, auto_commit=False)
        customer_id = new_cust.id
        created_new_customer = True

    booking_code = (
        payload.booking_code.strip()
        if payload.booking_code and payload.booking_code.strip()
        else f"BK-{row.inquiry_code}"
    )
    clean_notes = validate_safe_text(
        payload.notes or row.consultation_notes or row.customer_message,
        field_name="notes",
        max_length=2000,
        allow_newlines=True,
    )

    booking_req = CreateServiceBookingRequest(
        bookingCode=booking_code,
        customerId=customer_id,
        packageVersionId=target_package_version_id,
        notes=clean_notes,
        sessions=[
            ServiceSessionScheduleInput(
                startsAt=payload.starts_at,
                endsAt=payload.ends_at,
                studioTimezone=payload.studio_timezone,
                notes=f"Chuyển từ yêu cầu trực tuyến {row.inquiry_code}",
                assignments=[],
            )
        ],
    )
    created_booking = create_service_booking_draft(
        db,
        ctx,
        payload=booking_req,
        idempotency_key=f"inquiry-convert:{row.id}:{clean_idem}" if clean_idem else None,
        auto_commit=False,
    )

    row.status = BookingInquiryStatus.CONVERTED.value
    row.linked_customer_id = customer_id
    row.linked_service_booking_id = created_booking.id
    row.conversion_idempotency_key = clean_idem
    row.conversion_fingerprint = conv_fp if clean_idem else None
    row.version += 1
    row.updated_at = datetime.now(UTC)

    db.commit()
    db.refresh(row)

    hydrated = _hydrate_staff_inquiries(
        db, tenant_id=ctx.tenant_id, rows=[row], include_customer_matches=False
    )[0]
    return ConvertInquiryToDraftBookingResponse(
        inquiry=hydrated,
        serviceBookingId=created_booking.id,
        bookingCode=created_booking.booking_code,
        bookingStatus=created_booking.status,
        customerId=customer_id,
        createdNewCustomer=created_new_customer,
    )
