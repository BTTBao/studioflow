import pytest

from app.modules.tenancy.branding_utils import (
    contrast_ratio,
    pick_accessible_foreground,
    validate_hex_color,
    validate_logo_url,
    validate_palette_contrast,
    validate_studio_name,
)

TRUSTED_ORIGINS = ["https://cdn.studioflow.vn", "https://storage.studioflow.vn"]


def test_hex_color_validation_strict() -> None:
    assert validate_hex_color("#1F3A5F") == "#1f3a5f"
    assert validate_hex_color(" #0a1b2c ") == "#0a1b2c"

    for bad in (
        "#fff",
        "1f3a5f",
        "rgb(0,0,0)",
        "#1f3a5f; background: url(javascript:alert(1))",
        "expression(alert(1))",
        "#gggggg",
    ):
        with pytest.raises(ValueError):
            validate_hex_color(bad)


def test_studio_name_rejects_html_css_injection() -> None:
    assert validate_studio_name("  Lumina Bridal Studio  ") == "Lumina Bridal Studio"
    for bad in ("", "   ", "<script>alert(1)</script>", "Studio; body{display:none}"):
        with pytest.raises(ValueError):
            validate_studio_name(bad)


def test_logo_url_allowlist_and_injection_prevention() -> None:
    assert validate_logo_url(None, trusted_origins=TRUSTED_ORIGINS) is None
    assert validate_logo_url("   ", trusted_origins=TRUSTED_ORIGINS) is None
    assert (
        validate_logo_url("/assets/logos/studio-a.png", trusted_origins=TRUSTED_ORIGINS)
        == "/assets/logos/studio-a.png"
    )
    assert (
        validate_logo_url(
            "https://cdn.studioflow.vn/tenants/a/logo.webp",
            trusted_origins=TRUSTED_ORIGINS,
        )
        == "https://cdn.studioflow.vn/tenants/a/logo.webp"
    )

    for bad in (
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://cdn.studioflow.vn/logo.png",
        "https://evil.example.com/logo.png",
        "//evil.example.com/logo.png",
        "/assets/../../etc/passwd.png",
        "/assets/logo.svg",
        "https://cdn.studioflow.vn/logo.png?x=1",
        "https://user:pass@cdn.studioflow.vn/logo.png",
        "https://cdn.studioflow.vn/logo.png);background:red",
    ):
        with pytest.raises(ValueError):
            validate_logo_url(bad, trusted_origins=TRUSTED_ORIGINS)


def test_wcag_contrast_validation_and_accessible_fallbacks() -> None:
    assert contrast_ratio("#ffffff", "#000000") == pytest.approx(21.0, rel=1e-3)
    assert pick_accessible_foreground("#1f3a5f") == "#ffffff"
    assert pick_accessible_foreground("#f8fafc") == "#0f172a"

    p_fg, a_fg, s_fg = validate_palette_contrast(
        primary_color="#1f3a5f",
        accent_color="#b45309",
        surface_color="#f8fafc",
    )
    assert (p_fg, a_fg, s_fg) == ("#ffffff", "#ffffff", "#0f172a")

    # White-on-white illegible primary/surface must be rejected
    with pytest.raises(ValueError):
        validate_palette_contrast(
            primary_color="#ffffff",
            accent_color="#b45309",
            surface_color="#f8fafc",
        )
