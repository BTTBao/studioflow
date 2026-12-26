from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token, hash_refresh_token
from app.modules.identity.models import RefreshSession, User
from app.modules.identity.service import create_user


def test_login_me_and_refresh_token_stored_as_hash_only(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        user = create_user(
            db,
            email="Owner@StudioFlow.vn",
            full_name="Studio Owner",
            plain_password="StrongPassword#2026",
        )

    login_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert body["tokenType"] == "bearer"
    assert body["expiresIn"] == 300
    access_token = body["accessToken"]
    refresh_token = body["refreshToken"]

    # Database must NEVER store plaintext refresh tokens.
    with db_session_factory() as db:
        sessions = db.execute(select(RefreshSession)).scalars().all()
        assert len(sessions) == 1
        assert sessions[0].token_hash == hash_refresh_token(refresh_token)
        assert sessions[0].token_hash != refresh_token
        assert sessions[0].revoked_at is None

    me_resp = http_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["id"] == str(user.id)
    assert me_body["email"] == "owner@studioflow.vn"
    assert me_body["isActive"] is True


def test_invalid_password_rejected(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        create_user(
            db,
            email="staff@studioflow.vn",
            full_name="Staff User",
            plain_password="CorrectPassword#2026",
        )

    resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "staff@studioflow.vn", "password": "WrongPassword!"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"

    unknown_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@studioflow.vn", "password": "WrongPassword!"},
    )
    assert unknown_resp.status_code == 401
    assert unknown_resp.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_expired_and_invalid_access_token_rejected(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    with db_session_factory() as db:
        user = create_user(
            db,
            email="expiry@studioflow.vn",
            full_name="Expiry Test",
            plain_password="StrongPassword#2026",
        )

    expired_token, _ = create_access_token(
        user_id=user.id,
        settings=test_settings,
        now=datetime.now(UTC) - timedelta(hours=1),
        expires_delta=timedelta(minutes=5),
    )

    expired_resp = http_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_resp.status_code == 401
    assert expired_resp.json()["error"]["code"] == "AUTHENTICATION_FAILED"

    malformed_resp = http_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
    )
    assert malformed_resp.status_code == 401

    missing_resp = http_client.get("/api/v1/auth/me")
    assert missing_resp.status_code == 401


def test_refresh_token_rotation_and_reuse_revokes_entire_family(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        create_user(
            db,
            email="rotate@studioflow.vn",
            full_name="Rotate User",
            plain_password="StrongPassword#2026",
        )

    login_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    refresh_v1 = login_resp.json()["refreshToken"]

    # Rotate v1 -> v2
    rotate_resp = http_client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": refresh_v1},
    )
    assert rotate_resp.status_code == 200
    refresh_v2 = rotate_resp.json()["refreshToken"]
    assert refresh_v2 != refresh_v1

    # Reusing already-rotated v1 must fail with TOKEN_REVOKED AND revoke v2 (the whole family).
    reuse_resp = http_client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": refresh_v1},
    )
    assert reuse_resp.status_code == 401
    assert reuse_resp.json()["error"]["code"] == "TOKEN_REVOKED"

    # Now v2 must also be rejected because the family was compromised and revoked.
    compromised_v2_resp = http_client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": refresh_v2},
    )
    assert compromised_v2_resp.status_code == 401
    assert compromised_v2_resp.json()["error"]["code"] == "TOKEN_REVOKED"


def test_logout_revokes_refresh_session(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        create_user(
            db,
            email="logout@studioflow.vn",
            full_name="Logout User",
            plain_password="StrongPassword#2026",
        )

    login_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "logout@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    refresh_token = login_resp.json()["refreshToken"]

    logout_resp = http_client.post(
        "/api/v1/auth/logout",
        json={"refreshToken": refresh_token},
    )
    assert logout_resp.status_code == 204

    refresh_after_logout = http_client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": refresh_token},
    )
    assert refresh_after_logout.status_code == 401
    assert refresh_after_logout.json()["error"]["code"] == "TOKEN_REVOKED"


def test_disabled_user_blocked_on_login_access_and_refresh(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        user = create_user(
            db,
            email="disabled@studioflow.vn",
            full_name="Disabled User",
            plain_password="StrongPassword#2026",
            is_active=True,
        )
        user_id = user.id

    login_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "disabled@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    access_token = login_resp.json()["accessToken"]
    refresh_token = login_resp.json()["refreshToken"]

    # Disable the user
    with db_session_factory() as db:
        db_user = db.get(User, user_id)
        assert db_user is not None
        db_user.is_active = False
        db.commit()

    # Access token rejected
    me_resp = http_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 403
    assert me_resp.json()["error"]["code"] == "ACCOUNT_DISABLED"

    # Refresh token rejected
    refresh_resp = http_client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": refresh_token},
    )
    assert refresh_resp.status_code == 403
    assert refresh_resp.json()["error"]["code"] == "ACCOUNT_DISABLED"

    # Fresh login rejected
    relogin_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "disabled@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert relogin_resp.status_code == 403
    assert relogin_resp.json()["error"]["code"] == "ACCOUNT_DISABLED"
