from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from uuid import UUID

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ImagePayloadTooLargeError, InvalidImageUploadError
from app.modules.photo_delivery.storage import validate_storage_key

_ALLOWED_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})
PUBLIC_PORTFOLIO_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB
PUBLIC_PORTFOLIO_MAX_PIXELS = 25_000_000  # 25 MP decompression bomb cap
PUBLIC_PORTFOLIO_MAX_INPUT_EDGE = 8000
PUBLIC_PORTFOLIO_DISPLAY_MAX_EDGE = 2000
PUBLIC_PORTFOLIO_THUMB_MAX_EDGE = 640


@dataclass(frozen=True, slots=True)
class ProcessedPublicPortfolioImage:
    mime_type: str
    width: int
    height: int
    byte_size: int
    sha256_checksum: str
    display_bytes: bytes
    thumb_bytes: bytes


def build_public_portfolio_storage_key(
    *,
    tenant_id: UUID,
    variant: str,
    asset_id: UUID,
) -> str:
    """Dedicated storage namespace strictly isolated from private customer photo albums."""
    if variant not in ("display", "thumb"):
        raise InvalidImageUploadError("Unsupported public portfolio asset variant.")
    key = f"public-portfolio/{tenant_id}/{variant}/{asset_id}.jpg"
    return validate_storage_key(key)


def _reencode_clean_jpeg(
    img: Image.Image, *, max_edge: int, quality: int
) -> tuple[bytes, int, int]:
    """Re-encode pixel data onto a fresh RGB canvas, stripping 100% of EXIF/GPS/XMP metadata."""
    work = img.copy()
    if work.mode in ("RGBA", "LA", "P"):
        rgba = work.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.split()[-1])
        work = canvas
    elif work.mode != "RGB":
        work = work.convert("RGB")

    work.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

    # Copy pixels onto a clean RGB image with zero metadata chunks (no EXIF, GPS, IPTC, XMP)
    clean = Image.new("RGB", work.size)
    clean.paste(work)

    buf = io.BytesIO()
    clean.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue(), clean.size[0], clean.size[1]


def process_public_portfolio_image(
    raw_bytes: bytes,
    *,
    max_upload_bytes: int = PUBLIC_PORTFOLIO_MAX_UPLOAD_BYTES,
    max_pixels: int = PUBLIC_PORTFOLIO_MAX_PIXELS,
) -> ProcessedPublicPortfolioImage:
    """Validate uploaded portfolio image bytes and output EXIF/GPS-stripped JPEG derivatives."""
    if not raw_bytes:
        raise InvalidImageUploadError("Uploaded image payload is empty.")
    if len(raw_bytes) > max_upload_bytes:
        raise ImagePayloadTooLargeError(
            f"Uploaded portfolio image exceeds maximum limit ({max_upload_bytes} bytes)."
        )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                detected_fmt = (probe.format or "").upper()
                if detected_fmt not in _ALLOWED_FORMATS:
                    raise InvalidImageUploadError(
                        "Unsupported image format; only valid JPEG, PNG, or WebP are permitted."
                    )
                w, h = probe.size
                if (
                    w <= 0
                    or h <= 0
                    or w > PUBLIC_PORTFOLIO_MAX_INPUT_EDGE
                    or h > PUBLIC_PORTFOLIO_MAX_INPUT_EDGE
                    or w * h > max_pixels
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

        try:
            with Image.open(io.BytesIO(raw_bytes)) as decoded:
                decoded.load()
                oriented = ImageOps.exif_transpose(decoded)
                if oriented.size[0] * oriented.size[1] > max_pixels:
                    raise InvalidImageUploadError("Decoded image exceeds pixel safety bounds.")
                display_bytes, disp_w, disp_h = _reencode_clean_jpeg(
                    oriented,
                    max_edge=PUBLIC_PORTFOLIO_DISPLAY_MAX_EDGE,
                    quality=88,
                )
                thumb_bytes, _, _ = _reencode_clean_jpeg(
                    oriented,
                    max_edge=PUBLIC_PORTFOLIO_THUMB_MAX_EDGE,
                    quality=82,
                )
        except Image.DecompressionBombError as exc:
            raise InvalidImageUploadError(
                "Image rejected by decompression bomb protection."
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise InvalidImageUploadError("Uploaded image could not be decoded safely.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit

    return ProcessedPublicPortfolioImage(
        mime_type="image/jpeg",
        width=disp_w,
        height=disp_h,
        byte_size=len(display_bytes),
        sha256_checksum=hashlib.sha256(display_bytes).hexdigest(),
        display_bytes=display_bytes,
        thumb_bytes=thumb_bytes,
    )
