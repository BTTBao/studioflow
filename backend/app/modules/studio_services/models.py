from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ServicePackageStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class ServicePackageCategory(StrEnum):
    WEDDING_STUDIO = "wedding_studio"
    BRIDAL_PORTRAIT = "bridal_portrait"
    PRE_WEDDING = "pre_wedding"
    FAMILY = "family"
    EDITORIAL = "editorial"
    LOOKBOOK = "lookbook"
    COMMERCIAL = "commercial"
    OTHER = "other"


class ServicePackageVersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


class ServicePackageItemType(StrEnum):
    RESOURCE_REQUIREMENT = "resource_requirement"
    DELIVERABLE = "deliverable"
    MAKEUP_SERVICE = "makeup_service"
    COSTUME_COMPONENT = "costume_component"
    ADDON = "addon"


class StudioServicePackage(Base):
    """Tenant-scoped template catalog entry for studio photography & styling services."""

    __tablename__ = "studio_service_packages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_service_packages_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_studio_service_packages_tenant_code"),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_studio_service_packages_status",
        ),
        CheckConstraint(
            "category IN ('wedding_studio', 'bridal_portrait', 'pre_wedding', 'family', "
            "'editorial', 'lookbook', 'commercial', 'other')",
            name="ck_studio_service_packages_category",
        ),
        CheckConstraint("version >= 1", name="ck_studio_service_packages_version_pos"),
        Index("ix_studio_service_packages_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ServicePackageStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    active_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    updated_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudioServicePackageVersion(Base):
    """Immutable-when-published version snapshot of a studio service package."""

    __tablename__ = "studio_service_package_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_pkg_versions_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "package_id",
            "version_number",
            name="uq_studio_pkg_versions_tenant_pkg_num",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_studio_pkg_versions_tenant_package",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'superseded', 'archived')",
            name="ck_studio_pkg_versions_status",
        ),
        CheckConstraint("version_number >= 1", name="ck_studio_pkg_versions_num_pos"),
        CheckConstraint(
            "planned_duration_minutes > 0 AND planned_duration_minutes <= 2880",
            name="ck_studio_pkg_versions_duration",
        ),
        CheckConstraint(
            "required_sessions_count >= 1 AND required_sessions_count <= 20",
            name="ck_studio_pkg_versions_sessions",
        ),
        CheckConstraint(
            "included_edited_photos_count >= 0 AND included_delivered_photos_count >= 0",
            name="ck_studio_pkg_versions_photos_nonneg",
        ),
        CheckConstraint(
            "costume_allowance_count >= 0", name="ck_studio_pkg_versions_costume_nonneg"
        ),
        CheckConstraint("reference_price_vnd >= 0", name="ck_studio_pkg_versions_price_nonneg"),
        CheckConstraint("currency = 'VND'", name="ck_studio_pkg_versions_currency"),
        Index(
            "ix_studio_pkg_versions_tenant_pkg_status",
            "tenant_id",
            "package_id",
            "status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ServicePackageVersionStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    name_snapshot: Mapped[str] = mapped_column(String(180), nullable=False)
    category_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    planned_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    required_sessions_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    included_edited_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    included_delivered_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    includes_makeup: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    includes_costume_rental: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    costume_allowance_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    reference_price_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="VND", server_default=text("'VND'")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudioServicePackageItem(Base):
    """Structured resource requirements, deliverables, makeup, or costume template items."""

    __tablename__ = "studio_service_package_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            [
                "studio_service_package_versions.tenant_id",
                "studio_service_package_versions.id",
            ],
            name="fk_studio_pkg_items_tenant_version",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "rental_variant_id"],
            ["product_variants.tenant_id", "product_variants.id"],
            name="fk_studio_pkg_items_tenant_variant",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "item_type IN ('resource_requirement', 'deliverable', 'makeup_service', "
            "'costume_component', 'addon')",
            name="ck_studio_pkg_items_type",
        ),
        CheckConstraint(
            "resource_type IS NULL OR resource_type IN "
            "('studio_room', 'photographer', 'makeup_artist', 'equipment', 'other')",
            name="ck_studio_pkg_items_resource_type",
        ),
        CheckConstraint("quantity >= 1", name="ck_studio_pkg_items_qty_pos"),
        Index("ix_studio_pkg_items_tenant_version", "tenant_id", "package_version_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    package_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rental_variant_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ServiceBookingStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    IN_PRODUCTION = "in_production"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class OperationalCompletionStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"


class StudioServiceBooking(Base):
    """Transaction owner connecting a published service package snapshot to P9 studio sessions."""

    __tablename__ = "studio_service_bookings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_studio_svc_bookings_tenant_id"),
        UniqueConstraint("tenant_id", "booking_code", name="uq_studio_svc_bookings_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_studio_svc_bookings_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_id"],
            ["studio_service_packages.tenant_id", "studio_service_packages.id"],
            name="fk_studio_svc_bookings_tenant_pkg",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "package_version_id"],
            [
                "studio_service_package_versions.tenant_id",
                "studio_service_package_versions.id",
            ],
            name="fk_studio_svc_bookings_tenant_pkg_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "linked_rental_order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_studio_svc_bookings_tenant_rental_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'in_production', 'completed', 'cancelled')",
            name="ck_studio_svc_bookings_status",
        ),
        CheckConstraint(
            "operational_completion_status IN ('pending', 'completed')",
            name="ck_studio_svc_bookings_op_status",
        ),
        CheckConstraint(
            "financial_settlement_status IN ('unbilled_reference_only', 'pending_settlement')",
            name="ck_studio_svc_bookings_fin_status",
        ),
        CheckConstraint("version >= 1", name="ck_studio_svc_bookings_version_pos"),
        Index("ix_studio_svc_bookings_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    booking_code: Mapped[str] = mapped_column(String(80), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    package_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    package_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    linked_rental_order_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=ServiceBookingStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    operational_completion_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=OperationalCompletionStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    financial_settlement_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unbilled_reference_only",
        server_default=text("'unbilled_reference_only'"),
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_preparation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    updated_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudioServiceBookingSession(Base):
    """Explicit 1-to-many link between a service booking and P9 canonical studio_bookings."""

    __tablename__ = "studio_service_booking_sessions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "studio_booking_id",
            name="uq_studio_svc_sessions_tenant_booking",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_studio_svc_sessions_tenant_svc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "studio_booking_id"],
            ["studio_bookings.tenant_id", "studio_bookings.id"],
            name="fk_studio_svc_sessions_tenant_studio_booking",
            ondelete="RESTRICT",
        ),
        CheckConstraint("session_sequence >= 1", name="ck_studio_svc_sessions_seq_pos"),
        Index("ix_studio_svc_sessions_tenant_svc", "tenant_id", "service_booking_id"),
        Index(
            "ix_studio_svc_sessions_tenant_current_booking",
            "tenant_id",
            "studio_booking_id",
            "service_booking_id",
            postgresql_where=text("is_current = true"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    service_booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    studio_booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    session_sequence: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    rescheduled_from_session_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("studio_service_booking_sessions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StudioServiceIdempotencyRecord(Base):
    __tablename__ = "studio_service_idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_studio_svc_idem_tenant_op_key",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PhotoProductionStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    READY_FOR_REVIEW = "ready_for_review"
    READY_FOR_DELIVERY = "ready_for_delivery"
    DELIVERED = "delivered"


class PhotoProductionTaskType(StrEnum):
    CULLING = "culling"
    RETOUCHING = "retouching"
    COLOR_GRADING = "color_grading"
    QA_REVIEW = "qa_review"
    DELIVERY_PREP = "delivery_prep"
    REVISION = "revision"


class PhotoProductionTaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class PhotoProductionJob(Base):
    """Photo editing and delivery orchestration job linked to a service booking and photo album."""

    __tablename__ = "photo_production_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_photo_prod_jobs_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "service_booking_id",
            name="uq_photo_prod_jobs_tenant_svc_booking",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "service_booking_id"],
            ["studio_service_bookings.tenant_id", "studio_service_bookings.id"],
            name="fk_photo_prod_jobs_tenant_svc_booking",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_photo_prod_jobs_tenant_customer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "photo_album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_prod_jobs_tenant_album",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('not_started', 'in_progress', 'ready_for_review', "
            "'ready_for_delivery', 'delivered')",
            name="ck_photo_prod_jobs_status",
        ),
        CheckConstraint(
            "required_edited_photos_count >= 0 AND required_delivered_photos_count >= 0 "
            "AND edited_photos_completed_count >= 0",
            name="ck_photo_prod_jobs_counts_nonneg",
        ),
        CheckConstraint("version >= 1", name="ck_photo_prod_jobs_version_pos"),
        Index("ix_photo_prod_jobs_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    service_booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assigned_staff_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    photo_album_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(28),
        nullable=False,
        default=PhotoProductionStatus.NOT_STARTED.value,
        server_default=text("'not_started'"),
    )
    required_edited_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    required_delivered_photos_count: Mapped[int] = mapped_column(Integer, nullable=False)
    edited_photos_completed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivered_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PhotoProductionTask(Base):
    __tablename__ = "photo_production_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["photo_production_jobs.tenant_id", "photo_production_jobs.id"],
            name="fk_photo_prod_tasks_tenant_job",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "task_type IN ('culling', 'retouching', 'color_grading', 'qa_review', "
            "'delivery_prep', 'revision')",
            name="ck_photo_prod_tasks_type",
        ),
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'done')",
            name="ck_photo_prod_tasks_status",
        ),
        Index("ix_photo_prod_tasks_tenant_job", "tenant_id", "job_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=PhotoProductionTaskStatus.TODO.value,
        server_default=text("'todo'"),
    )
    assigned_staff_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PhotoProductionEvent(Base):
    """Append-only audit trail for photo production workflow transitions and delivery."""

    __tablename__ = "photo_production_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["photo_production_jobs.tenant_id", "photo_production_jobs.id"],
            name="fk_photo_prod_events_tenant_job",
            ondelete="CASCADE",
        ),
        Index("ix_photo_prod_events_tenant_job", "tenant_id", "job_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(28), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(28), nullable=True)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
