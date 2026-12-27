from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ImagePayloadTooLargeError, InvalidImageUploadError

_ALLOWED_FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

_PREVIEW_MAX_EDGE = 1600
_THUMB_MAX_EDGE = 400
_MAX_DIMENSION = 10_000
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ProcessedPhotoResult:
    display_filename: str
    detected_mime_type: str
    extension: str
    width: int
    height: int
    byte_size: int
    sha256_checksum: str
    original_bytes: bytes
    preview_bytes: bytes
    thumbnail_bytes: bytes


def sanitize_display_filename(raw_filename: str | None, *, extension: str) -> str:
    """Produce a safe display filename without trusting browser-supplied paths or extensions."""
    candidate = (raw_filename or "photo").strip()
    # Strip any Windows or POSIX path prefixes (path traversal defense)
    candidate = candidate.replace("\\", "/").split("/")[-1]
    stem = candidate.rsplit(".", 1)[0] if "." in candidate else candidate
    stem = _SAFE_NAME_RE.sub("_", stem).strip("._-")
    if not stem:
        stem = "photo"
    stem = stem[:120]
    return f"{stem}.{extension}"


def _encode_stripped_jpeg(img: Image.Image, *, max_edge: int, quality: int) -> bytes:
    """Generate an EXIF-stripped RGB JPEG derivative with bounded dimensions."""
    work = img.copy()
    if work.mode in ("RGBA", "LA", "P"):
        rgba = work.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        work = background
    elif work.mode != "RGB":
        work = work.convert("RGB")

    work.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    # Create a clean pixel copy with zero EXIF, ICC, GPS, or ancillary metadata chunks
    clean = Image.new("RGB", work.size)
    clean.paste(work)

    out = io.BytesIO()
    clean.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def validate_and_process_photo(
    raw_bytes: bytes,
    *,
    original_filename: str | None,
    max_upload_bytes: int,
    max_image_pixels: int,
) -> ProcessedPhotoResult:
    """Validate image bytes, block decompression bombs, and generate EXIF-stripped derivatives.

    Browser-supplied Content-Type and file extensions are NEVER trusted.
    """
    if not raw_bytes:
        raise InvalidImageUploadError("Uploaded photo payload is empty.")
    if len(raw_bytes) > max_upload_bytes:
        raise ImagePayloadTooLargeError(
            f"Uploaded image ({len(raw_bytes)} bytes) exceeds limit ({max_upload_bytes} bytes)."
        )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_image_pixels
    try:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                detected_format = (probe.format or "").upper()
                if detected_format not in _ALLOWED_FORMATS:
                    raise InvalidImageUploadError(
                        "Unsupported image format; only valid JPEG, PNG, and WebP are permitted."
                    )
                width, height = probe.size
                if (
                    width <= 0
                    or height <= 0
                    or width > _MAX_DIMENSION
                    or height > _MAX_DIMENSION
                    or width * height > max_image_pixels
                ):
                    raise InvalidImageUploadError(
                        "Image dimensions exceed permitted safety bounds."
                    )
                probe.verify()
        except Image.DecompressionBombError as exc:
            raise InvalidImageUploadError(
                "Image rejected by decompression bomb protection."
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise InvalidImageUploadError(
                "Uploaded file failed strict image decoding validation."
            ) from exc

        # Re-open to decode pixels, apply EXIF orientation safely, and build stripped derivatives
        try:
            with Image.open(io.BytesIO(raw_bytes)) as decoded:
                decoded.load()
                oriented = ImageOps.exif_transpose(decoded)
                width, height = oriented.size
                if width * height > max_image_pixels:
                    raise InvalidImageUploadError(
                        "Decoded image pixel count exceeds permitted safety bounds."
                    )
                preview_bytes = _encode_stripped_jpeg(
                    oriented,
                    max_edge=_PREVIEW_MAX_EDGE,
                    quality=85,
                )
                thumbnail_bytes = _encode_stripped_jpeg(
                    oriented,
                    max_edge=_THUMB_MAX_EDGE,
                    quality=80,
                )
        except Image.DecompressionBombError as exc:
            raise InvalidImageUploadError(
                "Image rejected by decompression bomb protection."
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise InvalidImageUploadError(
                "Uploaded image could not be decoded safely."
            ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit

    mime_type, ext = _ALLOWED_FORMATS[detected_format]
    safe_name = sanitize_display_filename(original_filename, extension=ext)
    checksum = hashlib.sha256(raw_bytes).hexdigest()

    return ProcessedPhotoResult(
        display_filename=safe_name,
        detected_mime_type=mime_type,
        extension=ext,
        width=width,
        height=height,
        byte_size=len(raw_bytes),
        sha256_checksum=checksum,
        original_bytes=raw_bytes,
        preview_bytes=preview_bytes,
        thumbnail_bytes=thumbnail_bytes,
    )
