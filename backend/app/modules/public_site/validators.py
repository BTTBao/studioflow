from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

from app.core.errors import InvalidPublicSiteDataError

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
_HTML_TAG_RE = re.compile(r"<\s*/?\s*[a-zA-Z!][^>]*>")
_DANGEROUS_PATTERN_RE = re.compile(
    r"(?i)(javascript\s*:|vbscript\s*:|data\s*:text/html|<\s*script|<\s*iframe|<\s*style|on[a-z]+\s*=)"
)
_EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[^@\s<>\"']+$")
_PHONE_RE = re.compile(r"^[0-9+\-().\s]{6,32}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

RESERVED_SLUGS: frozenset[str] = frozenset(
    {
        "api",
        "admin",
        "app",
        "auth",
        "login",
        "logout",
        "portal",
        "invite",
        "accept-invite",
        "public",
        "static",
        "assets",
        "health",
        "livez",
        "readyz",
        "metrics",
        "studioflow",
        "studio",
        "studios",
        "www",
        "support",
        "help",
        "docs",
        "pricing",
        "privacy",
        "terms",
        "s",
    }
)

ALLOWED_SOCIAL_KEYS: frozenset[str] = frozenset(
    {
        "facebook",
        "instagram",
        "tiktok",
        "zalo",
        "website",
        "maps",
        "customerPortalUrl",
    }
)


def validate_studio_slug(raw_slug: str) -> str:
    """Validate and normalize a globally unique studio URL slug."""
    slug = raw_slug.strip().lower()
    if "--" in slug or not _SLUG_RE.match(slug):
        raise InvalidPublicSiteDataError(
            "Website slug must be 3-63 characters using lowercase letters, digits, "
            "and single hyphens (e.g. 'atelier-anh-duong')."
        )
    if slug in RESERVED_SLUGS:
        raise InvalidPublicSiteDataError(
            f"The slug '{slug}' is reserved and cannot be used for a studio website."
        )
    return slug


def generate_default_slug(studio_name: str, tenant_suffix: str) -> str:
    """Generate a deterministic, valid default slug from a studio name + short tenant suffix."""
    folded = (
        unicodedata.normalize("NFKD", studio_name)
        .replace("đ", "d")
        .replace("Đ", "d")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    cleaned = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    suffix = re.sub(r"[^a-z0-9]", "", tenant_suffix.lower())[:6] or "studio"
    base = cleaned[:48].strip("-") or "studio"
    candidate = f"{base}-{suffix}"
    if candidate in RESERVED_SLUGS or not _SLUG_RE.match(candidate):
        candidate = f"studio-{suffix}"
    return candidate


def validate_safe_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int,
    required: bool = False,
    allow_newlines: bool = False,
) -> str | None:
    """Reject raw HTML, script/CSS injection payloads, and control characters."""
    if value is None:
        if required:
            raise InvalidPublicSiteDataError(f"{field_name} is required.")
        return None

    text = _CONTROL_CHARS_RE.sub("", value)
    if not allow_newlines:
        text = " ".join(text.split())
    else:
        normalized_nl = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = [line.rstrip() for line in normalized_nl.split("\n")]
        text = "\n".join(lines).strip()

    if not text:
        if required:
            raise InvalidPublicSiteDataError(f"{field_name} cannot be empty.")
        return None

    if len(text) > max_length:
        raise InvalidPublicSiteDataError(
            f"{field_name} exceeds maximum length of {max_length} characters."
        )

    if _HTML_TAG_RE.search(text) or _DANGEROUS_PATTERN_RE.search(text):
        raise InvalidPublicSiteDataError(
            f"{field_name} must be plain text; HTML, scripts, or inline event handlers "
            "are not allowed."
        )

    return text


def validate_contact_phone(value: str | None) -> str | None:
    cleaned = validate_safe_text(value, field_name="contactPhone", max_length=40)
    if cleaned is None:
        return None
    if not _PHONE_RE.match(cleaned):
        raise InvalidPublicSiteDataError(
            "contactPhone must be a valid phone number (6-32 digits/formatting characters)."
        )
    return cleaned


def validate_contact_email(value: str | None) -> str | None:
    cleaned = validate_safe_text(value, field_name="contactEmail", max_length=254)
    if cleaned is None:
        return None
    if not _EMAIL_RE.match(cleaned):
        raise InvalidPublicSiteDataError("contactEmail must be a valid email address.")
    return cleaned.lower()


def validate_public_url(url: str, *, key: str) -> str:
    """Strictly validate external HTTPS URLs (and safe relative portal links where allowed)."""
    cleaned = url.strip()
    if not cleaned:
        raise InvalidPublicSiteDataError(f"URL for '{key}' cannot be empty.")
    if len(cleaned) > 500:
        raise InvalidPublicSiteDataError(f"URL for '{key}' exceeds 500 characters.")
    if any(ch in cleaned for ch in (" ", "\t", "\r", "\n", "<", ">", '"', "'", "\x00")):
        raise InvalidPublicSiteDataError(f"URL for '{key}' contains disallowed characters.")
    if _DANGEROUS_PATTERN_RE.search(cleaned):
        raise InvalidPublicSiteDataError(f"URL for '{key}' uses a forbidden scheme or payload.")

    # Customer portal link may be a same-origin /portal/albums/<uuid> path or https:// URL
    if key == "customerPortalUrl" and cleaned.startswith("/portal/"):
        if ".." in cleaned or "\\" in cleaned:
            raise InvalidPublicSiteDataError("customerPortalUrl path is invalid.")
        return cleaned

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise InvalidPublicSiteDataError(
            f"URL for '{key}' must use https:// (unsafe or unencrypted schemes are rejected)."
        )
    if not parsed.netloc or parsed.username or parsed.password:
        raise InvalidPublicSiteDataError(
            f"URL for '{key}' must include a valid host without embedded credentials."
        )
    return cleaned


def validate_social_links(raw_links: dict[str, str | None] | None) -> dict[str, str]:
    """Validate an allowlisted dictionary of public contact/social links."""
    if not raw_links:
        return {}
    sanitized: dict[str, str] = {}
    for key, raw_val in raw_links.items():
        if key not in ALLOWED_SOCIAL_KEYS:
            raise InvalidPublicSiteDataError(
                f"Unsupported social link key '{key}'. Allowed keys: "
                f"{', '.join(sorted(ALLOWED_SOCIAL_KEYS))}."
            )
        if raw_val is None or not raw_val.strip():
            continue
        sanitized[key] = validate_public_url(raw_val, key=key)
    return sanitized


_SERVICE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$")


def validate_service_slug(raw_slug: str) -> str:
    slug = raw_slug.strip().lower()
    if "--" in slug or not _SERVICE_SLUG_RE.match(slug):
        raise InvalidPublicSiteDataError(
            "Service slug must be 2-80 characters using lowercase letters, digits, "
            "and single hyphens."
        )
    return slug


def generate_service_slug(name_or_code: str, fallback_suffix: str) -> str:
    folded = (
        unicodedata.normalize("NFKD", name_or_code)
        .replace("đ", "d")
        .replace("Đ", "d")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    cleaned = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)[:68].strip("-")
    if len(cleaned) >= 2 and _SERVICE_SLUG_RE.match(cleaned):
        return cleaned
    suffix = re.sub(r"[^a-z0-9]", "", fallback_suffix.lower())[:8] or "pkg"
    return f"service-{suffix}"

