import io
from pathlib import Path

import pytest
from PIL import Image

from app.core.errors import (
    ImagePayloadTooLargeError,
    InvalidImageUploadError,
    RateLimitExceededError,
)
from app.modules.photo_delivery.image_processor import (
    sanitize_display_filename,
    validate_and_process_photo,
)
from app.modules.photo_delivery.rate_limiter import SlidingWindowRateLimiter
from app.modules.photo_delivery.storage import LocalPrivatePhotoStorage, validate_storage_key


def _make_jpeg_with_exif(width: int = 800, height: int = 600) -> bytes:
    img = Image.new("RGB", (width, height), color=(180, 90, 120))
    exif = Image.Exif()
    exif[271] = "SecretStudioCamera"  # Make
    exif[272] = "Model-X99"  # Model
    exif[305] = "PrivateGPSFirmware"  # Software
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=90)
    return buf.getvalue()


def test_storage_key_blocks_path_traversal_and_unsafe_paths(tmp_path: Path) -> None:
    storage = LocalPrivatePhotoStorage(tmp_path / "private_photos")
    for bad_key in (
        "../escape.jpg",
        "tenants/../../etc/passwd",
        "/absolute/path.jpg",
        "tenants\\win\\path.jpg",
        "tenants/abc\x00.jpg",
        "tenants//double.jpg",
    ):
        with pytest.raises(InvalidImageUploadError):
            validate_storage_key(bad_key)
        with pytest.raises(InvalidImageUploadError):
            storage.put_bytes(bad_key, b"data", content_type="image/jpeg")

    valid_key = "tenants/11111111-1111-4111-8111-111111111111/albums/a1/original/p1.jpg"
    storage.put_bytes(valid_key, b"ok-bytes", content_type="image/jpeg")
    assert storage.get_bytes(valid_key) == b"ok-bytes"


def test_image_processor_strips_exif_and_rejects_spoofed_or_oversized_files() -> None:
    raw_with_exif = _make_jpeg_with_exif(2000, 1200)
    # Confirm input actually carries EXIF before processing
    with Image.open(io.BytesIO(raw_with_exif)) as before:
        assert len(before.getexif()) >= 3

    result = validate_and_process_photo(
        raw_with_exif,
        original_filename="../../evil/bridal shot <script>.png",
        max_upload_bytes=5 * 1024 * 1024,
        max_image_pixels=25_000_000,
    )
    assert result.detected_mime_type == "image/jpeg"
    assert result.extension == "jpg"
    assert ".." not in result.display_filename
    assert "/" not in result.display_filename
    assert result.display_filename.endswith(".jpg")

    # Preview and thumbnail MUST be bounded and stripped of ALL EXIF metadata
    with Image.open(io.BytesIO(result.preview_bytes)) as prev:
        assert max(prev.size) <= 1600
        assert len(prev.getexif()) == 0
    with Image.open(io.BytesIO(result.thumbnail_bytes)) as thumb:
        assert max(thumb.size) <= 400
        assert len(thumb.getexif()) == 0

    # Spoofed SVG/HTML claiming .jpg MUST be rejected
    with pytest.raises(InvalidImageUploadError):
        validate_and_process_photo(
            b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            original_filename="fake.jpg",
            max_upload_bytes=5 * 1024 * 1024,
            max_image_pixels=25_000_000,
        )

    # Oversized byte payload MUST raise 413 ImagePayloadTooLargeError
    with pytest.raises(ImagePayloadTooLargeError):
        validate_and_process_photo(
            raw_with_exif,
            original_filename="big.jpg",
            max_upload_bytes=1024,
            max_image_pixels=25_000_000,
        )

    # Decompression bomb / oversized pixel bound MUST be rejected
    with pytest.raises(InvalidImageUploadError):
        validate_and_process_photo(
            raw_with_exif,
            original_filename="bomb.jpg",
            max_upload_bytes=5 * 1024 * 1024,
            max_image_pixels=100_000,  # 2000 * 1200 = 2.4M > 100k
        )


def test_sanitize_display_filename_handles_traversal_and_special_chars() -> None:
    assert (
        sanitize_display_filename("..\\..\\secret\\gown 01.png", extension="jpg")
        == "gown_01.jpg"
    )
    assert sanitize_display_filename("///", extension="webp") == "photo.webp"


def test_sliding_window_rate_limiter_blocks_excess_requests() -> None:
    limiter = SlidingWindowRateLimiter(window_seconds=60.0)
    limiter.check_and_consume("ip-hash-1", limit=2)
    limiter.check_and_consume("ip-hash-1", limit=2)
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_consume("ip-hash-1", limit=2)
    # Different client key has independent bucket
    limiter.check_and_consume("ip-hash-2", limit=2)
