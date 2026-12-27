import re
from collections.abc import Sequence
from urllib.parse import urlparse

DEFAULT_STUDIO_NAME = "StudioFlow DressRent"
DEFAULT_PRIMARY_COLOR = "#1f3a5f"
DEFAULT_ACCENT_COLOR = "#b45309"
DEFAULT_SURFACE_COLOR = "#f8fafc"

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_STUDIO_NAME_FORBIDDEN_RE = re.compile(r"[<>{};`\r\n\t\x00-\x1f]")
_SAFE_LOCAL_ASSET_PATH_RE = re.compile(
    r"^/(?:assets|branding)/[A-Za-z0-9._/-]+\.(?:png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
_SAFE_REMOTE_PATH_RE = re.compile(
    r"^/[A-Za-z0-9._/-]+\.(?:png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)

LIGHT_TEXT = "#ffffff"
DARK_TEXT = "#0f172a"
MIN_PRIMARY_SURFACE_CONTRAST = 3.0
MIN_ACCENT_SURFACE_CONTRAST = 2.5
MIN_TEXT_CONTRAST = 4.5


def validate_hex_color(value: str, *, field_name: str = "color") -> str:
    cleaned = value.strip()
    if not _HEX_COLOR_RE.fullmatch(cleaned):
        raise ValueError(f"{field_name} must be a strict 6-digit hex color (#RRGGBB).")
    return cleaned.lower()


def validate_studio_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("studioName must not be empty.")
    if len(cleaned) > 120:
        raise ValueError("studioName must be at most 120 characters.")
    if _SAFE_STUDIO_NAME_FORBIDDEN_RE.search(cleaned):
        raise ValueError("studioName contains disallowed HTML/CSS/control characters.")
    return cleaned


def validate_logo_url(
    value: str | None,
    *,
    trusted_origins: Sequence[str],
) -> str | None:
    """Allow only safe application asset paths or explicitly trusted HTTPS storage origins.

    Rejects javascript:, data:, http://, arbitrary HTTPS origins, SVG scripts, CSS injection,
    and path traversal sequences.
    """
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 512:
        raise ValueError("logoUrl must be at most 512 characters.")
    disallowed_chars = (" ", "\t", "\r", "\n", "'", '"', "(", ")", "<", ">", ";", "\\")
    if any(ch in cleaned for ch in disallowed_chars):
        raise ValueError("logoUrl contains disallowed characters.")
    if ".." in cleaned or "//" in cleaned.removeprefix("https://"):
        raise ValueError("logoUrl contains an invalid path traversal or double slash.")

    # Safe relative application asset path (e.g., /assets/logo.png or /branding/studio.webp)
    if cleaned.startswith("/"):
        if cleaned.startswith("//"):
            raise ValueError("Protocol-relative logo URLs are not permitted.")
        if not _SAFE_LOCAL_ASSET_PATH_RE.fullmatch(cleaned):
            raise ValueError(
                "Relative logoUrl must be under /assets/ or /branding/ "
                "and end with .png, .jpg, .jpeg, or .webp."
            )
        return cleaned

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError(
            "logoUrl must be a safe /assets/ path or an HTTPS URL from a trusted storage origin."
        )
    if not parsed.netloc or parsed.username is not None or parsed.password is not None:
        raise ValueError("logoUrl has an invalid host or embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("logoUrl must not contain query parameters or URL fragments.")

    origin = f"https://{parsed.netloc.lower()}"
    normalized_trusted = {o.rstrip("/").lower() for o in trusted_origins}
    if origin not in normalized_trusted:
        raise ValueError(
            "logoUrl origin is not in the trusted storage allowlist."
        )
    if not _SAFE_REMOTE_PATH_RE.fullmatch(parsed.path):
        raise ValueError(
            "logoUrl path must point to a .png, .jpg, .jpeg, or .webp image."
        )
    return f"{origin}{parsed.path}"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a #RRGGBB color."""

    def _channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    lum_a = relative_luminance(hex_a)
    lum_b = relative_luminance(hex_b)
    lighter = max(lum_a, lum_b)
    darker = min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def pick_accessible_foreground(bg_hex: str) -> str:
    """Return #ffffff or #0f172a depending on which gives stronger WCAG contrast."""
    white_ratio = contrast_ratio(bg_hex, LIGHT_TEXT)
    dark_ratio = contrast_ratio(bg_hex, DARK_TEXT)
    return LIGHT_TEXT if white_ratio >= dark_ratio else DARK_TEXT


def validate_palette_contrast(
    *,
    primary_color: str,
    accent_color: str,
    surface_color: str,
) -> tuple[str, str, str]:
    """Validate WCAG-safe palette contrast and return accessible foreground fallbacks."""
    primary_surface = contrast_ratio(primary_color, surface_color)
    if primary_surface < MIN_PRIMARY_SURFACE_CONTRAST:
        raise ValueError(
            f"primaryColor ({primary_color}) and surfaceColor ({surface_color}) contrast ratio "
            f"({primary_surface:.2f}:1) is below minimum {MIN_PRIMARY_SURFACE_CONTRAST:.1f}:1."
        )

    accent_surface = contrast_ratio(accent_color, surface_color)
    if accent_surface < MIN_ACCENT_SURFACE_CONTRAST:
        raise ValueError(
            f"accentColor ({accent_color}) and surfaceColor ({surface_color}) contrast ratio "
            f"({accent_surface:.2f}:1) is below minimum {MIN_ACCENT_SURFACE_CONTRAST:.1f}:1."
        )

    primary_fg = pick_accessible_foreground(primary_color)
    accent_fg = pick_accessible_foreground(accent_color)
    surface_fg = pick_accessible_foreground(surface_color)

    if contrast_ratio(surface_color, surface_fg) < MIN_TEXT_CONTRAST:
        raise ValueError("surfaceColor does not provide accessible text contrast.")

    return primary_fg, accent_fg, surface_fg
