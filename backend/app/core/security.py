import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.config import Settings
from app.core.errors import AuthenticationError

_PASSWORD_HASHER = PasswordHasher()
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("studioflow-dummy-timing-guard")


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: UUID
    token_id: str
    issuer: str
    audience: str
    issued_at: datetime
    expires_at: datetime
    session_family_id: UUID | None = None


def hash_password(plain_password: str) -> str:
    """Hash a user password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2 hash without raising on mismatch."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run an Argon2 verification against a dummy hash to equalize timing on unknown users."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def generate_opaque_refresh_token() -> str:
    """Generate a high-entropy URL-safe opaque refresh token (384 bits)."""
    return secrets.token_urlsafe(48)


def generate_csrf_token() -> str:
    """Generate a high-entropy double-submit CSRF token (256 bits)."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(raw_token: str) -> str:
    """Return a SHA-256 hex digest of an opaque refresh token for database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: UUID,
    settings: Settings,
    now: datetime | None = None,
    expires_delta: timedelta | None = None,
    session_family_id: UUID | None = None,
) -> tuple[str, int]:
    """Mint a signed JWT access token with non-sensitive claims only."""
    issued_at = now or datetime.now(UTC)
    ttl = expires_delta or timedelta(seconds=settings.access_token_ttl_seconds)
    expires_at = issued_at + ttl

    payload: dict[str, str | int] = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(issued_at.timestamp()),
        "nbf": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid4()),
        "typ": "access",
    }
    if session_family_id is not None:
        payload["sid"] = str(session_family_id)
    token = jwt.encode(
        payload,
        settings.require_jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )
    return token, max(0, int(ttl.total_seconds()))


def decode_access_token(
    *,
    token: str,
    settings: Settings,
) -> AccessTokenClaims:
    """Validate signature, algorithm, issuer, audience, expiry, and token type."""
    try:
        decoded = jwt.decode(
            token,
            settings.require_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["sub", "iss", "aud", "iat", "nbf", "exp", "jti", "typ"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except ExpiredSignatureError:
        raise AuthenticationError("Access token has expired.") from None
    except InvalidTokenError:
        raise AuthenticationError("Invalid access token.") from None

    if decoded.get("typ") != "access":
        raise AuthenticationError("Invalid token type.")

    try:
        user_id = UUID(str(decoded["sub"]))
        token_id = str(decoded["jti"])
        issuer = str(decoded["iss"])
        audience = str(decoded["aud"])
        issued_at = datetime.fromtimestamp(int(decoded["iat"]), tz=UTC)
        expires_at = datetime.fromtimestamp(int(decoded["exp"]), tz=UTC)
        raw_sid = decoded.get("sid")
        session_family_id = UUID(str(raw_sid)) if raw_sid is not None else None
    except (KeyError, TypeError, ValueError):
        raise AuthenticationError("Invalid access token claims.") from None

    return AccessTokenClaims(
        user_id=user_id,
        token_id=token_id,
        issuer=issuer,
        audience=audience,
        issued_at=issued_at,
        expires_at=expires_at,
        session_family_id=session_family_id,
    )
