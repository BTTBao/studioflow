from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthorizationError
from app.modules.photo_delivery.models import PhotoAsset
from app.modules.photo_delivery.storage import PhotoStorageAdapter, validate_storage_key
from app.modules.rbac.constants import RoleCode
from app.modules.tenancy.context import TenantContext

logger = logging.getLogger("studioflow.storage_reconciliation")


class StorageReconciliationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    dry_run: bool = Field(default=True, alias="dryRun")
    confirm_delete_orphans: bool = Field(default=False, alias="confirmDeleteOrphans")
    grace_period_seconds: int | None = Field(
        default=None,
        alias="gracePeriodSeconds",
        ge=0,
        le=31_536_000,
    )


class StorageReconciliationReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tenant_id: UUID = Field(serialization_alias="tenantId")
    storage_backend: str = Field(serialization_alias="storageBackend")
    prefix_scanned: str = Field(serialization_alias="prefixScanned")
    dry_run: bool = Field(serialization_alias="dryRun")
    grace_period_seconds: int = Field(serialization_alias="gracePeriodSeconds")
    executed_by_user_id: UUID = Field(serialization_alias="executedByUserId")
    executed_at: datetime = Field(serialization_alias="executedAt")
    db_referenced_object_count: int = Field(serialization_alias="dbReferencedObjectCount")
    storage_object_count: int = Field(serialization_alias="storageObjectCount")
    orphan_storage_objects: list[str] = Field(
        default_factory=list,
        serialization_alias="orphanStorageObjects",
    )
    grace_period_skipped_objects: list[str] = Field(
        default_factory=list,
        serialization_alias="gracePeriodSkippedObjects",
    )
    missing_db_objects: list[str] = Field(
        default_factory=list,
        serialization_alias="missingDbObjects",
    )
    interrupted_tmp_objects: list[str] = Field(
        default_factory=list,
        serialization_alias="interruptedTmpObjects",
    )
    stale_multipart_upload_keys: list[str] = Field(
        default_factory=list,
        serialization_alias="staleMultipartUploadKeys",
    )
    deleted_orphan_objects: list[str] = Field(
        default_factory=list,
        serialization_alias="deletedOrphanObjects",
    )
    aborted_multipart_uploads: int = Field(
        default=0,
        serialization_alias="abortedMultipartUploads",
    )


def reconcile_tenant_photo_storage(
    db: Session,
    ctx: TenantContext,
    *,
    storage: PhotoStorageAdapter,
    dry_run: bool = True,
    confirm_delete_orphans: bool = False,
    grace_period_seconds: int = 86400,
    now_override: datetime | None = None,
) -> StorageReconciliationReport:
    """Reconcile PostgreSQL photo_assets against private object storage for a single tenant.

    Safety guarantees:
    - Owner-only operation.
    - Strictly scoped to ``tenants/{ctx.tenant_id}/``; never inspects or touches other tenants.
    - Default mode is report-only (``dry_run=True``).
    - Deletion requires BOTH ``dry_run=False`` AND ``confirm_delete_orphans=True``.
    - Objects younger than ``grace_period_seconds`` are NEVER deleted to avoid racing active
      uploads.
    - Active DB-referenced objects (including customer originals) are NEVER deleted.
    """
    if ctx.role_code != RoleCode.OWNER:
        raise AuthorizationError("Only studio owners may execute object storage reconciliation.")

    now = now_override or datetime.now(UTC)
    cutoff = now - timedelta(seconds=grace_period_seconds)
    tenant_prefix = f"tenants/{ctx.tenant_id}/"

    # Load all active object keys referenced by this tenant's DB records
    rows = db.execute(
        select(
            PhotoAsset.original_storage_key,
            PhotoAsset.preview_storage_key,
            PhotoAsset.thumbnail_storage_key,
        ).where(PhotoAsset.tenant_id == ctx.tenant_id)
    ).all()
    db_keys: set[str] = set()
    for orig, prev, thumb in rows:
        db_keys.add(orig)
        db_keys.add(prev)
        db_keys.add(thumb)

    stored_objects = storage.list_objects(tenant_prefix)
    stored_key_set: set[str] = set()
    orphan_objects: list[str] = []
    grace_skipped: list[str] = []
    interrupted_tmp: list[str] = []

    for obj in stored_objects:
        # Extra defense-in-depth: never accept keys outside this tenant's prefix
        if not obj.key.startswith(tenant_prefix):
            continue
        if obj.key.endswith(".tmp"):
            if obj.last_modified <= cutoff:
                interrupted_tmp.append(obj.key)
            else:
                grace_skipped.append(obj.key)
            continue

        stored_key_set.add(obj.key)
        if obj.key not in db_keys:
            if obj.last_modified <= cutoff:
                orphan_objects.append(obj.key)
            else:
                grace_skipped.append(obj.key)

    missing_db_objects = sorted(k for k in db_keys if k not in stored_key_set)

    stale_uploads = [
        u
        for u in storage.list_multipart_uploads(tenant_prefix)
        if u.key.startswith(tenant_prefix) and u.initiated_at <= cutoff
    ]

    deleted_orphans: list[str] = []
    aborted_uploads = 0
    allow_deletion = (not dry_run) and confirm_delete_orphans

    if allow_deletion:
        for orphan_key in orphan_objects:
            # Double-check invariant before any deletion: NEVER delete a DB-referenced object
            if orphan_key in db_keys or not orphan_key.startswith(tenant_prefix):
                continue
            validate_storage_key(orphan_key)
            storage.delete(orphan_key)
            deleted_orphans.append(orphan_key)

        for tmp_key in interrupted_tmp:
            if not tmp_key.startswith(tenant_prefix):
                continue
            # Local .tmp files use raw relative path under base_dir; delete via adapter if valid
            if tmp_key.endswith(".tmp"):
                try:
                    storage.delete(tmp_key)
                    deleted_orphans.append(tmp_key)
                except Exception:
                    logger.warning("Skipped non-standard tmp artifact during reconciliation.")

        for mp in stale_uploads:
            if not mp.key.startswith(tenant_prefix):
                continue
            storage.abort_multipart_upload(mp.key, mp.upload_id)
            aborted_uploads += 1

    report = StorageReconciliationReport(
        tenant_id=ctx.tenant_id,
        storage_backend=storage.backend_name,
        prefix_scanned=tenant_prefix,
        dry_run=dry_run,
        grace_period_seconds=grace_period_seconds,
        executed_by_user_id=ctx.user_id,
        executed_at=now,
        db_referenced_object_count=len(db_keys),
        storage_object_count=len(stored_objects),
        orphan_storage_objects=sorted(orphan_objects),
        grace_period_skipped_objects=sorted(grace_skipped),
        missing_db_objects=missing_db_objects,
        interrupted_tmp_objects=sorted(interrupted_tmp),
        stale_multipart_upload_keys=sorted(u.key for u in stale_uploads),
        deleted_orphan_objects=sorted(deleted_orphans),
        aborted_multipart_uploads=aborted_uploads,
    )
    logger.info(
        "storage_reconciliation_completed tenant_id=%s dry_run=%s orphans=%d missing=%d deleted=%d",
        ctx.tenant_id,
        dry_run,
        len(orphan_objects),
        len(missing_db_objects),
        len(deleted_orphans),
    )
    return report
