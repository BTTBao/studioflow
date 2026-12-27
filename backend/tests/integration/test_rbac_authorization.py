import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.modules.identity.service import create_user
from app.modules.rbac.constants import ROLE_PERMISSION_MATRIX, RoleCode
from app.modules.rbac.service import get_permissions_for_role_code


def test_seeded_database_roles_match_canonical_permission_matrix(
    db_session_factory: sessionmaker[Session],
) -> None:
    with db_session_factory() as db:
        for role_code, expected_perms in ROLE_PERMISSION_MATRIX.items():
            db_perms = get_permissions_for_role_code(db, role_code)
            assert db_perms == {str(p) for p in expected_perms}

        # Unknown role returns empty set (default deny)
        assert get_permissions_for_role_code(db, "nonexistent_role") == frozenset()


def test_rbac_matrix_endpoint_requires_authentication_and_returns_roles(
    http_client: httpx.Client,
    db_session_factory: sessionmaker[Session],
) -> None:
    unauth_resp = http_client.get("/api/v1/rbac/matrix")
    assert unauth_resp.status_code == 401

    with db_session_factory() as db:
        create_user(
            db,
            email="rbac-viewer@studioflow.vn",
            full_name="RBAC Viewer",
            plain_password="StrongPassword#2026",
        )

    login_resp = http_client.post(
        "/api/v1/auth/login",
        json={"email": "rbac-viewer@studioflow.vn", "password": "StrongPassword#2026"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["accessToken"]

    resp = http_client.get(
        "/api/v1/rbac/matrix",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    roles_by_code = {item["code"]: set(item["permissions"]) for item in resp.json()["roles"]}
    assert set(roles_by_code.keys()) == {
        RoleCode.OWNER.value,
        RoleCode.MANAGER.value,
        RoleCode.STAFF.value,
        RoleCode.CASHIER.value,
    }
    for role_code, expected_perms in ROLE_PERMISSION_MATRIX.items():
        assert roles_by_code[role_code.value] == {str(p) for p in expected_perms}
