from datetime import datetime
from enum import StrEnum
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PhotoAlbumStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class PhotoDeliveryEventType(StrEnum):
    ALBUM_PUBLISHED = "album_published"
    ALBUM_ARCHIVED = "album_archived"
    ACCESS_GRANTED = "access_granted"
    ACCESS_REVOKED = "access_revoked"
    PORTAL_SESSION_EXCHANGED = "portal_session_exchanged"
    ALBUM_VIEWED = "album_viewed"
    ASSET_PREVIEWED = "asset_previewed"
    ASSET_DOWNLOADED = "asset_downloaded"
    ZIP_DOWNLOADED = "zip_downloaded"
    ZIP_DENIED = "zip_denied"
    ACCESS_DENIED = "access_denied"


class PhotoSelectionType(StrEnum):
    FAVORITE = "favorite"


class PhotoEventActorType(StrEnum):
    STAFF = "staff"
    CUSTOMER = "customer"


class PhotoAlbum(Base):
    """Tenant-scoped customer photo delivery album.

    Publishing an album is explicitly distinct from granting customer access links.
    """

    __tablename__ = "photo_albums"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_photo_albums_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_photo_albums_tenant_customer",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_photo_albums_status",
        ),
        Index("ix_photo_albums_tenant_customer", "tenant_id", "customer_id"),
        Index("ix_photo_albums_tenant_status", "tenant_id", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=PhotoAlbumStatus.DRAFT.value,
        server_default=text("'draft'"),
    )
    allow_full_res_download: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    cover_asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    published_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class PhotoAsset(Base):
    """Photo metadata referencing private tenant-scoped object storage keys (never raw bytes)."""

    __tablename__ = "photo_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_photo_assets_tenant_id_id"),
        UniqueConstraint(
            "tenant_id",
            "original_storage_key",
            name="uq_photo_assets_tenant_storage_key",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_assets_tenant_album",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "detected_mime_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_photo_assets_mime_type",
        ),
        CheckConstraint("width > 0", name="ck_photo_assets_pos_width"),
        CheckConstraint("height > 0", name="ck_photo_assets_pos_height"),
        CheckConstraint("byte_size > 0", name="ck_photo_assets_pos_bytes"),
        Index(
            "ix_photo_assets_tenant_album",
            "tenant_id",
            "album_id",
            "sort_order",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    album_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    display_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    detected_mime_type: Mapped[str] = mapped_column(String(40), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    original_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    preview_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    thumbnail_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    is_customer_visible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    allow_download: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    uploaded_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class PhotoAlbumAccessToken(Base):
    """Hashed, expiring, revocable album-scoped customer delivery access grant."""

    __tablename__ = "photo_album_access_tokens"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_photo_access_tokens_tenant_id_id"),
        UniqueConstraint("token_hash", name="uq_photo_access_tokens_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_access_tokens_tenant_album",
            ondelete="CASCADE",
        ),
        Index(
            "ix_photo_access_tokens_tenant_album",
            "tenant_id",
            "album_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    album_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    allow_download: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class PhotoDeliveryEvent(Base):
    """Audit trail of album publish, link generation/revocation, portal views, and downloads."""

    __tablename__ = "photo_delivery_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_events_tenant_album",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["photo_assets.tenant_id", "photo_assets.id"],
            name="fk_photo_events_tenant_asset",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "access_token_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_photo_events_tenant_token",
            ondelete="SET NULL",
        ),
        Index(
            "ix_photo_delivery_events_tenant_album",
            "tenant_id",
            "album_id",
            "occurred_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    album_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    access_token_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    client_ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class PhotoAssetSelection(Base):
    """Per-grant customer photo selection (isolated per access_token_id; never merged)."""

    __tablename__ = "photo_asset_selections"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "album_id",
            "access_token_id",
            "asset_id",
            "selection_type",
            name="uq_photo_selections_grant_asset_type",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "album_id"],
            ["photo_albums.tenant_id", "photo_albums.id"],
            name="fk_photo_selections_tenant_album",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["photo_assets.tenant_id", "photo_assets.id"],
            name="fk_photo_selections_tenant_asset",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "access_token_id"],
            ["photo_album_access_tokens.tenant_id", "photo_album_access_tokens.id"],
            name="fk_photo_selections_tenant_grant",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "selection_type IN ('favorite')",
            name="ck_photo_selections_type",
        ),
        Index(
            "ix_photo_selections_tenant_grant",
            "tenant_id",
            "album_id",
            "access_token_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    album_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    access_token_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    selection_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=PhotoSelectionType.FAVORITE.value,
        server_default=text("'favorite'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
