from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_opaque_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "JWT_SECRET_KEY": SecretStr("unit-test-secret-key-minimum-32-bytes-long!!"),
        "JWT_ISSUER": "studioflow.unit",
        "JWT_AUDIENCE": "studioflow.unit.clients",
        "ACCESS_TOKEN_TTL_SECONDS": 300,
    }
    defaults.update(overrides)
    return Settings.model_validate(defaults)


def test_argon2_password_hash_and_verify() -> None:
    hashed = hash_password("CorrectHorseBatteryStaple!2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("CorrectHorseBatteryStaple!2026", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("anything", "not-a-valid-argon2-hash") is False


def test_opaque_refresh_token_hashing() -> None:
    raw = generate_opaque_refresh_token()
    assert len(raw) >= 48
    digest = hash_refresh_token(raw)
    assert len(digest) == 64
    assert digest != raw
    assert digest == hash_refresh_token(raw)


def test_access_token_roundtrip_and_non_sensitive_claims() -> None:
    settings = _make_settings()
    user_id = uuid4()
    token, expires_in = create_access_token(user_id=user_id, settings=settings)
    assert expires_in == 300

    claims = decode_access_token(token=token, settings=settings)
    assert claims.user_id == user_id
    assert claims.issuer == "studioflow.unit"
    assert claims.audience == "studioflow.unit.clients"

    raw_payload = jwt.decode(token, options={"verify_signature": False})
    assert set(raw_payload.keys()) == {"sub", "iss", "aud", "iat", "nbf", "exp", "jti", "typ"}
    assert "password" not in raw_payload
    assert "email" not in raw_payload


def test_access_token_rejects_expired_wrong_issuer_audience_and_signature() -> None:
    settings = _make_settings()
    user_id = uuid4()

    expired_token, _ = create_access_token(
        user_id=user_id,
        settings=settings,
        now=datetime.now(UTC) - timedelta(minutes=10),
        expires_delta=timedelta(minutes=1),
    )
    with pytest.raises(AuthenticationError, match="expired"):
        decode_access_token(token=expired_token, settings=settings)

    valid_token, _ = create_access_token(user_id=user_id, settings=settings)

    wrong_iss_settings = _make_settings(JWT_ISSUER="other.issuer")
    with pytest.raises(AuthenticationError):
        decode_access_token(token=valid_token, settings=wrong_iss_settings)

    wrong_aud_settings = _make_settings(JWT_AUDIENCE="other.audience")
    with pytest.raises(AuthenticationError):
        decode_access_token(token=valid_token, settings=wrong_aud_settings)

    wrong_secret_settings = _make_settings(
        JWT_SECRET_KEY=SecretStr("another-completely-different-secret-key-32bytes!")
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token=valid_token, settings=wrong_secret_settings)


def test_missing_or_short_jwt_secret_fails_closed() -> None:
    unset_settings = Settings(JWT_SECRET_KEY=None)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        unset_settings.require_jwt_secret()

    short_settings = Settings(JWT_SECRET_KEY=SecretStr("too-short"))
    with pytest.raises(RuntimeError, match="32 bytes"):
        short_settings.require_jwt_secret()
