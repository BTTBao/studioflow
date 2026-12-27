from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    AccountDisabledError,
    AuthenticationError,
    InvalidCredentialsError,
    ResourceNotFoundError,
    TokenRevokedError,
)
from app.core.security import (
    create_access_token,
    generate_opaque_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_dummy_password,
    verify_password,
)
from app.modules.identity.models import RefreshSession, User


@dataclass(frozen=True, slots=True)
class AuthTokenBundle:
    access_token: str
    refresh_token: str
    expires_in: int
    session_id: UUID
    session_family_id: UUID


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _sanitize_meta(value: str | None, max_len: int) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned[:max_len] if cleaned else None


def create_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    plain_password: str,
    is_active: bool = True,
) -> User:
    """Create a user record with an Argon2id password hash."""
    user = User(
        id=uuid4(),
        email=normalize_email(email),
        full_name=full_name.strip(),
        password_hash=hash_password(plain_password),
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _revoke_token_family(db: Session, *, family_id: UUID, revoked_at: datetime) -> None:
    db.execute(
        update(RefreshSession)
        .where(
            RefreshSession.family_id == family_id,
            RefreshSession.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )


def is_session_family_active(
    db: Session,
    *,
    user_id: UUID,
    family_id: UUID,
    now: datetime | None = None,
) -> bool:
    """Return True iff the user still has an unrevoked, unexpired session in this family."""
    current_time = now or datetime.now(UTC)
    row = db.execute(
        select(RefreshSession.id)
        .where(
            RefreshSession.user_id == user_id,
            RefreshSession.family_id == family_id,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expires_at > current_time,
        )
        .limit(1)
    ).scalar_one_or_none()
    return row is not None


def authenticate_user(
    db: Session,
    settings: Settings,
    *,
    email: str,
    password: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
    now: datetime | None = None,
) -> AuthTokenBundle:
    """Authenticate a user with email/password and issue a JWT + opaque refresh token."""
    current_time = now or datetime.now(UTC)
    normalized_email = normalize_email(email)

    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if user is None:
        verify_dummy_password(password)
        raise InvalidCredentialsError()

    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError()

    if not user.is_active:
        raise AccountDisabledError()

    raw_refresh_token = generate_opaque_refresh_token()
    family_id = uuid4()
    refresh_session = RefreshSession(
        id=uuid4(),
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_refresh_token(raw_refresh_token),
        expires_at=current_time + timedelta(seconds=settings.refresh_token_ttl_seconds),
        user_agent=_sanitize_meta(user_agent, 255),
        ip_address=_sanitize_meta(ip_address, 64),
        last_used_at=current_time,
    )
    db.add(refresh_session)
    db.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        settings=settings,
        now=current_time,
        session_family_id=family_id,
    )
    return AuthTokenBundle(
        access_token=access_token,
        refresh_token=raw_refresh_token,
        expires_in=expires_in,
        session_id=refresh_session.id,
        session_family_id=family_id,
    )


def rotate_refresh_token(
    db: Session,
    settings: Settings,
    *,
    raw_refresh_token: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
    now: datetime | None = None,
) -> AuthTokenBundle:
    """Rotate an opaque refresh token and revoke the entire family on reuse."""
    current_time = now or datetime.now(UTC)
    token_digest = hash_refresh_token(raw_refresh_token)

    existing_session = db.execute(
        select(RefreshSession)
        .where(RefreshSession.token_hash == token_digest)
        .with_for_update()
    ).scalar_one_or_none()

    if existing_session is None:
        raise AuthenticationError("Invalid refresh token.")

    # Reuse detection: presenting an already-rotated or revoked token revokes the entire family.
    if existing_session.revoked_at is not None or existing_session.replaced_by_id is not None:
        _revoke_token_family(db, family_id=existing_session.family_id, revoked_at=current_time)
        db.commit()
        raise TokenRevokedError("Refresh token has been revoked or reused.")

    if existing_session.expires_at <= current_time:
        existing_session.revoked_at = current_time
        db.commit()
        raise AuthenticationError("Refresh token has expired.")

    user = db.get(User, existing_session.user_id)
    if user is None or not user.is_active:
        _revoke_token_family(db, family_id=existing_session.family_id, revoked_at=current_time)
        db.commit()
        raise AccountDisabledError()

    new_raw_token = generate_opaque_refresh_token()
    new_session = RefreshSession(
        id=uuid4(),
        user_id=user.id,
        family_id=existing_session.family_id,
        token_hash=hash_refresh_token(new_raw_token),
        expires_at=current_time + timedelta(seconds=settings.refresh_token_ttl_seconds),
        user_agent=_sanitize_meta(user_agent, 255) or existing_session.user_agent,
        ip_address=_sanitize_meta(ip_address, 64) or existing_session.ip_address,
        last_used_at=current_time,
    )
    db.add(new_session)
    db.flush()

    existing_session.revoked_at = current_time
    existing_session.replaced_by_id = new_session.id
    db.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        settings=settings,
        now=current_time,
        session_family_id=existing_session.family_id,
    )
    return AuthTokenBundle(
        access_token=access_token,
        refresh_token=new_raw_token,
        expires_in=expires_in,
        session_id=new_session.id,
        session_family_id=existing_session.family_id,
    )


def revoke_refresh_session(
    db: Session,
    *,
    raw_refresh_token: str,
    now: datetime | None = None,
) -> None:
    """Revoke the refresh session (and its family) during logout."""
    current_time = now or datetime.now(UTC)
    token_digest = hash_refresh_token(raw_refresh_token)

    existing_session = db.execute(
        select(RefreshSession)
        .where(RefreshSession.token_hash == token_digest)
        .with_for_update()
    ).scalar_one_or_none()

    if existing_session is None:
        return

    _revoke_token_family(db, family_id=existing_session.family_id, revoked_at=current_time)
    db.commit()


def list_active_sessions(
    db: Session,
    *,
    user_id: UUID,
    now: datetime | None = None,
) -> list[RefreshSession]:
    """Return active (unrevoked, unexpired) refresh sessions belonging to the user."""
    current_time = now or datetime.now(UTC)
    return list(
        db.execute(
            select(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.revoked_at.is_(None),
                RefreshSession.expires_at > current_time,
            )
            .order_by(RefreshSession.created_at.desc())
        )
        .scalars()
        .all()
    )


def revoke_user_session_by_id(
    db: Session,
    *,
    user_id: UUID,
    session_id: UUID,
    now: datetime | None = None,
) -> None:
    """Revoke a specific session (and its token family) owned by the authenticated user."""
    current_time = now or datetime.now(UTC)
    session_row = db.execute(
        select(RefreshSession)
        .where(
            RefreshSession.id == session_id,
            RefreshSession.user_id == user_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if session_row is None:
        raise ResourceNotFoundError("Active session was not found for the current user.")

    _revoke_token_family(db, family_id=session_row.family_id, revoked_at=current_time)
    db.commit()


def revoke_other_user_sessions(
    db: Session,
    *,
    user_id: UUID,
    keep_family_id: UUID,
    now: datetime | None = None,
) -> int:
    """Revoke all active refresh sessions for the user except the current session family."""
    current_time = now or datetime.now(UTC)
    revoked_ids = (
        db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.family_id != keep_family_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=current_time)
            .returning(RefreshSession.id)
        )
        .scalars()
        .all()
    )
    db.commit()
    return len(revoked_ids)


def revoke_all_user_sessions(
    db: Session,
    *,
    user_id: UUID,
    now: datetime | None = None,
) -> int:
    """Revoke all active refresh sessions for a user."""
    current_time = now or datetime.now(UTC)
    revoked_ids = (
        db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=current_time)
            .returning(RefreshSession.id)
        )
        .scalars()
        .all()
    )
    db.commit()
    return len(revoked_ids)
