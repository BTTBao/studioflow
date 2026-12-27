from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token
from app.modules.identity.models import User
from app.modules.identity.service import create_user


def _allowed_origin_headers(csrf: str | None = None) -> dict[str, str]:
    headers = {
        "Origin": "http://localhost:5173",
        "X-Auth-Transport": "cookie",
    }
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return headers


def test_p4a_cookie_flags_csrf_origin_and_family_revocation(
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        create_user(
            db,
            email="cookie-user@studioflow.vn",
            full_name="Cookie Hardening User",
            plain_password="HardenedPassword#2026",
        )

    with httpx.Client(base_url=live_server_url, timeout=15.0) as client:
        # 1. Login in cookie transport mode omits refreshToken from JSON and sets HttpOnly cookie
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": "cookie-user@studioflow.vn", "password": "HardenedPassword#2026"},
            headers=_allowed_origin_headers(),
        )
        assert login_resp.status_code == 200, login_resp.text
        login_body = login_resp.json()
        assert login_body["refreshToken"] is None
        assert login_body["csrfToken"] is not None

        set_cookies = login_resp.headers.get_list("set-cookie")
        refresh_cookie_hdr = next(c for c in set_cookies if c.startswith("sf_refresh_token="))
        csrf_cookie_hdr = next(c for c in set_cookies if c.startswith("sf_csrf_token="))

        assert "HttpOnly" in refresh_cookie_hdr
        assert "samesite=lax" in refresh_cookie_hdr.lower()
        assert "Path=/api/v1/auth" in refresh_cookie_hdr
        assert "HttpOnly" not in csrf_cookie_hdr
        assert "Path=/" in csrf_cookie_hdr

        csrf_v1 = client.cookies.get("sf_csrf_token")
        refresh_v1 = client.cookies.get("sf_refresh_token", path="/api/v1/auth")
        assert csrf_v1 is not None
        assert refresh_v1 is not None

        # 2. CSRF attack: cookie present but missing X-CSRF-Token header -> 403
        no_csrf = client.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(),
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

        # 3. CSRF attack: mismatched X-CSRF-Token -> 403
        bad_csrf = client.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(csrf="forged-csrf-token"),
        )
        assert bad_csrf.status_code == 403
        assert bad_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

        # 4. Cross-origin unauthorized refresh -> 403
        evil_origin = client.post(
            "/api/v1/auth/refresh",
            headers={
                "Origin": "https://attacker.evil.example",
                "X-CSRF-Token": csrf_v1,
            },
        )
        assert evil_origin.status_code == 403
        assert evil_origin.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

        # 5. Valid cookie refresh rotates both refresh token and CSRF token
        refreshed = client.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(csrf=csrf_v1),
        )
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["refreshToken"] is None
        csrf_v2 = client.cookies.get("sf_csrf_token")
        refresh_v2 = client.cookies.get("sf_refresh_token", path="/api/v1/auth")
        assert csrf_v2 is not None and csrf_v2 != csrf_v1
        assert refresh_v2 is not None and refresh_v2 != refresh_v1

        # 6. Replaying old refresh cookie v1 triggers token-family reuse revocation
        with httpx.Client(base_url=live_server_url, timeout=15.0) as attacker:
            attacker.cookies.set("sf_refresh_token", refresh_v1, path="/api/v1/auth")
            attacker.cookies.set("sf_csrf_token", csrf_v1, path="/")
            replay = attacker.post(
                "/api/v1/auth/refresh",
                headers=_allowed_origin_headers(csrf=csrf_v1),
            )
            assert replay.status_code == 401
            assert replay.json()["error"]["code"] == "TOKEN_REVOKED"

        # Now legitimate v2 cookie must also be rejected because the whole family was revoked
        after_reuse = client.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(csrf=csrf_v2),
        )
        assert after_reuse.status_code == 401
        assert after_reuse.json()["error"]["code"] == "TOKEN_REVOKED"


def test_p4a_session_management_logout_disabled_user_and_expired_token_recovery(
    live_server_url: str,
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    with db_session_factory() as db:
        user = create_user(
            db,
            email="sessions@studioflow.vn",
            full_name="Session Manager",
            plain_password="HardenedPassword#2026",
        )
        user_id = user.id

    with (
        httpx.Client(base_url=live_server_url, timeout=15.0) as client_a,
        httpx.Client(base_url=live_server_url, timeout=15.0) as client_b,
        httpx.Client(base_url=live_server_url, timeout=15.0) as client_c,
    ):
        # Create 3 independent sessions
        res_a = client_a.post(
            "/api/v1/auth/login",
            json={"email": "sessions@studioflow.vn", "password": "HardenedPassword#2026"},
            headers={**_allowed_origin_headers(), "User-Agent": "Browser-A"},
        )
        res_b = client_b.post(
            "/api/v1/auth/login",
            json={"email": "sessions@studioflow.vn", "password": "HardenedPassword#2026"},
            headers={**_allowed_origin_headers(), "User-Agent": "Browser-B"},
        )
        res_c = client_c.post(
            "/api/v1/auth/login",
            json={"email": "sessions@studioflow.vn", "password": "HardenedPassword#2026"},
            headers={**_allowed_origin_headers(), "User-Agent": "Browser-C"},
        )
        assert res_a.status_code == 200 and res_b.status_code == 200 and res_c.status_code == 200

        token_a = res_a.json()["accessToken"]
        token_b = res_b.json()["accessToken"]
        token_c = res_c.json()["accessToken"]

        # List active sessions from Browser A
        sessions_resp = client_a.get(
            "/api/v1/auth/sessions",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert sessions_resp.status_code == 200
        sessions = sessions_resp.json()
        assert len(sessions) == 3
        assert sum(1 for s in sessions if s["isCurrent"]) == 1

        # Revoke single session (Browser B)
        session_b = next(s for s in sessions if s["userAgent"] == "Browser-B")
        del_resp = client_a.delete(
            f"/api/v1/auth/sessions/{session_b['id']}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert del_resp.status_code == 204

        # Browser B's access token is immediately rejected with TOKEN_REVOKED
        me_b = client_b.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_b}"})
        assert me_b.status_code == 401
        assert me_b.json()["error"]["code"] == "TOKEN_REVOKED"

        # Revoke all other sessions from Browser A -> revokes Browser C, keeps Browser A
        revoke_others = client_a.post(
            "/api/v1/auth/sessions/revoke-others",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert revoke_others.status_code == 200
        assert revoke_others.json()["revokedCount"] == 1

        me_c = client_c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_c}"})
        assert me_c.status_code == 401
        me_a_ok = client_a.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token_a}"}
        )
        assert me_a_ok.status_code == 200

        # Expired access token fails with 401, then cookie refresh recovers cleanly
        expired_jwt, _ = create_access_token(
            user_id=user_id,
            settings=test_settings,
            now=datetime.now(UTC) - timedelta(hours=1),
            expires_delta=timedelta(minutes=5),
        )
        expired_me = client_a.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_jwt}"}
        )
        assert expired_me.status_code == 401

        csrf_a = client_a.cookies.get("sf_csrf_token")
        assert csrf_a is not None
        recovered = client_a.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(csrf=csrf_a),
        )
        assert recovered.status_code == 200
        fresh_token = recovered.json()["accessToken"]
        assert (
            client_a.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh_token}"}
            ).status_code
            == 200
        )

        # Disabled user cannot refresh via cookie
        with db_session_factory() as db:
            db_user = db.get(User, user_id)
            assert db_user is not None
            db_user.is_active = False
            db.commit()

        csrf_a2 = client_a.cookies.get("sf_csrf_token")
        assert csrf_a2 is not None
        disabled_refresh = client_a.post(
            "/api/v1/auth/refresh",
            headers=_allowed_origin_headers(csrf=csrf_a2),
        )
        assert disabled_refresh.status_code == 403
        assert disabled_refresh.json()["error"]["code"] == "ACCOUNT_DISABLED"

        # Re-enable user, login fresh, verify cookie logout clears cookies & revokes session
        with db_session_factory() as db:
            db_user = db.get(User, user_id)
            assert db_user is not None
            db_user.is_active = True
            db.commit()

        relogin = client_a.post(
            "/api/v1/auth/login",
            json={"email": "sessions@studioflow.vn", "password": "HardenedPassword#2026"},
            headers=_allowed_origin_headers(),
        )
        assert relogin.status_code == 200
        csrf_final = client_a.cookies.get("sf_csrf_token")
        assert csrf_final is not None
        logout_resp = client_a.post(
            "/api/v1/auth/logout",
            headers=_allowed_origin_headers(csrf=csrf_final),
        )
        assert logout_resp.status_code == 204
        assert (
            client_a.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {relogin.json()['accessToken']}"},
            ).status_code
            == 401
        )
