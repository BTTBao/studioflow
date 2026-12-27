from __future__ import annotations

import contextlib
import re
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app.core.coordination import ZipLeaseLimiterProtocol
from app.core.errors import ZipExportConcurrencyError, ZipExportLimitExceededError
from app.modules.photo_delivery.storage import PhotoStorageAdapter

_SAFE_ZIP_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ZipExportItem:
    display_filename: str
    storage_key: str
    expected_byte_size: int


@dataclass(frozen=True, slots=True)
class ZipExportLimits:
    max_files: int
    max_source_bytes: int
    max_archive_bytes: int
    max_duration_seconds: float


class ZipExportLimiter:
    """Bounded concurrency semaphore protecting ZIP generation against CPU/disk exhaustion."""

    def __init__(self, max_concurrent_jobs: int) -> None:
        self._semaphore = threading.BoundedSemaphore(max(1, max_concurrent_jobs))

    @contextlib.contextmanager
    def acquire_slot(self, *, ttl_seconds: int | None = None) -> Iterator[None]:
        _ = ttl_seconds
        acquired = self._semaphore.acquire(blocking=False)
        if not acquired:
            raise ZipExportConcurrencyError()
        try:
            yield
        finally:
            self._semaphore.release()

    def active_lease_count(self) -> int:
        return 0


def sanitize_zip_member_name(raw_name: str, seen_names: set[str]) -> str:
    """Produce collision-free, flat, traversal-free archive member filenames."""
    base = raw_name.replace("\\", "/").split("/")[-1].strip()
    if "." in base:
        stem_raw, ext_raw = base.rsplit(".", 1)
        ext = _SAFE_ZIP_NAME_RE.sub("", ext_raw).lower()[:8] or "bin"
    else:
        stem_raw, ext = base, "bin"

    stem = _SAFE_ZIP_NAME_RE.sub("_", stem_raw).strip("._-") or "photo"
    stem = stem[:100]

    candidate = f"{stem}.{ext}"
    counter = 2
    while candidate.lower() in seen_names:
        candidate = f"{stem}_{counter}.{ext}"
        counter += 1
    seen_names.add(candidate.lower())
    return candidate


def sanitize_zip_download_filename(album_title: str) -> str:
    stem = _SAFE_ZIP_NAME_RE.sub("_", album_title.strip()).strip("._-") or "studio_album"
    return f"{stem[:80]}.zip"


def build_bounded_zip_tempfile(
    *,
    items: list[ZipExportItem],
    storage: PhotoStorageAdapter,
    limits: ZipExportLimits,
    limiter: ZipLeaseLimiterProtocol,
) -> tuple[Path, int]:
    """Stream authorized album photos into a bounded temporary ZIP archive on disk.

    - Uses ZIP_STORED (images are already compressed) for bounded CPU & predictable archive size.
    - Streams chunks via storage.open_stream() so large albums are never buffered in RAM.
    - Enforces max_files, max_source_bytes, max_archive_bytes, max_duration, and concurrency.
    - Cleans up the temporary file on any error.
    """
    if not items:
        raise ZipExportLimitExceededError("No eligible downloadable photos were selected.")
    if len(items) > limits.max_files:
        raise ZipExportLimitExceededError(
            f"Requested {len(items)} files exceeds the maximum of {limits.max_files} files "
            "per ZIP export. Select fewer photos and try again."
        )
    declared_source_bytes = sum(item.expected_byte_size for item in items)
    if declared_source_bytes > limits.max_source_bytes:
        raise ZipExportLimitExceededError(
            f"Selected photos ({declared_source_bytes:,} bytes) exceed the "
            f"{limits.max_source_bytes:,} byte export limit. Select fewer photos and try again."
        )

    with limiter.acquire_slot():
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix="sf_album_export_",
            suffix=".zip",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)

        started_at = time.monotonic()
        total_streamed_bytes = 0
        seen_names: set[str] = set()

        try:
            with zipfile.ZipFile(
                tmp_path,
                mode="w",
                compression=zipfile.ZIP_STORED,
                allowZip64=True,
            ) as zf:
                for item in items:
                    if time.monotonic() - started_at > limits.max_duration_seconds:
                        raise ZipExportLimitExceededError(
                            "ZIP export exceeded maximum processing duration. "
                            "Select fewer photos and try again."
                        )

                    member_name = sanitize_zip_member_name(item.display_filename, seen_names)
                    with zf.open(member_name, mode="w") as dest:
                        for chunk in storage.open_stream(item.storage_key):
                            total_streamed_bytes += len(chunk)
                            if total_streamed_bytes > limits.max_source_bytes:
                                raise ZipExportLimitExceededError(
                                    "Aggregate photo bytes exceeded export limit. "
                                    "Select fewer photos and try again."
                                )
                            if time.monotonic() - started_at > limits.max_duration_seconds:
                                raise ZipExportLimitExceededError(
                                    "ZIP export exceeded maximum processing duration. "
                                    "Select fewer photos and try again."
                                )
                            dest.write(chunk)

                    current_archive_size = tmp_path.stat().st_size
                    if current_archive_size > limits.max_archive_bytes:
                        raise ZipExportLimitExceededError(
                            f"Generated ZIP exceeds maximum archive limit "
                            f"({limits.max_archive_bytes:,} bytes). Select fewer photos."
                        )

            final_size = tmp_path.stat().st_size
            if final_size > limits.max_archive_bytes:
                raise ZipExportLimitExceededError(
                    f"Generated ZIP exceeds maximum archive limit "
                    f"({limits.max_archive_bytes:,} bytes). Select fewer photos."
                )
            return tmp_path, final_size
        except Exception:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise


def iter_and_cleanup_file(path: Path, *, chunk_size: int = 65536) -> Iterator[bytes]:
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(chunk_size)
                if not chunk:
                    break
                yield chunk
    finally:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
