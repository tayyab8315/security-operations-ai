"""Phase 6 admin portal endpoints: auth, RBAC denial, CRUD round-trip,
role-permissions matrix updates, audit-log viewing. No LLM involved."""
from __future__ import annotations

import uuid

import pytest


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(client, email: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def admin_token(client, admin_credentials) -> str:
    return _login(client, admin_credentials["email"], admin_credentials["password"])


@pytest.fixture(scope="module")
def throwaway(client, admin_token):
    """A non-admin user created through the admin API, removed (deactivated
    state is irrelevant — there is no delete endpoint) after the module."""
    email = f"phase6-test-{uuid.uuid4().hex[:8]}@example.local"
    password = "<redacted>"
    resp = client.post(
        "/api/admin/users",
        headers=_auth(admin_token),
        json={"email": email, "password": password, "role": "guard",
              "business_user_id": 3},
    )
    assert resp.status_code == 201, resp.text
    user = resp.json()
    yield {"id": user["id"], "email": email, "password": password}
    # Deactivate so the throwaway identity cannot be used afterwards.
    client.patch(
        f"/api/admin/users/{user['id']}",
        headers=_auth(admin_token),
        json={"is_active": False},
    )


def test_admin_endpoints_require_auth(client):
    for path in ("/api/admin/users", "/api/admin/role-permissions",
                 "/api/admin/audit-log"):
        resp = client.get(path)
        assert resp.status_code == 401, (path, resp.status_code)


def test_non_admin_forbidden(client, throwaway):
    token = _login(client, throwaway["email"], throwaway["password"])
    for method, path in (("GET", "/api/admin/users"),
                         ("GET", "/api/admin/role-permissions"),
                         ("GET", "/api/admin/audit-log")):
        resp = client.request(method, path, headers=_auth(token))
        assert resp.status_code == 403, (path, resp.status_code)
    resp = client.post(
        "/api/admin/users", headers=_auth(token),
        json={"email": "nope@example.local", "password": "password123",
              "role": "guard"},
    )
    assert resp.status_code == 403


def test_admin_user_list_and_roundtrip(client, admin_token, throwaway):
    resp = client.get("/api/admin/users", headers=_auth(admin_token))
    assert resp.status_code == 200
    users = resp.json()["users"]
    match = [u for u in users if u["id"] == throwaway["id"]]
    assert match and match[0]["role"] == "guard"
    assert match[0]["business_user_id"] == 3
    assert "password" not in match[0] and "password_hash" not in match[0]

    # Patch: change role.
    resp = client.patch(
        f"/api/admin/users/{throwaway['id']}",
        headers=_auth(admin_token), json={"role": "dispatcher"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "dispatcher"

    # Patch back.
    resp = client.patch(
        f"/api/admin/users/{throwaway['id']}",
        headers=_auth(admin_token), json={"role": "guard"},
    )
    assert resp.status_code == 200


def test_create_duplicate_email_rejected(client, admin_token, throwaway):
    resp = client.post(
        "/api/admin/users", headers=_auth(admin_token),
        json={"email": throwaway["email"], "password": "password123",
              "role": "guard"},
    )
    assert resp.status_code == 400


def test_update_missing_user_404(client, admin_token):
    resp = client.patch(
        "/api/admin/users/99999999", headers=_auth(admin_token),
        json={"role": "guard"},
    )
    assert resp.status_code == 404


def test_role_permissions_roundtrip(client, admin_token):
    resp = client.get("/api/admin/role-permissions", headers=_auth(admin_token))
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["roles"]) == {"admin", "dispatcher", "guard", "client"}
    original = body["permissions"]["dispatcher"]

    probe = "phase6:probe:read"
    try:
        resp = client.put(
            "/api/admin/role-permissions", headers=_auth(admin_token),
            json={"role": "dispatcher", "permissions": original + [probe]},
        )
        assert resp.status_code == 200, resp.text
        resp = client.get("/api/admin/role-permissions",
                          headers=_auth(admin_token))
        assert probe in resp.json()["permissions"]["dispatcher"]
    finally:
        client.put(
            "/api/admin/role-permissions", headers=_auth(admin_token),
            json={"role": "dispatcher", "permissions": original},
        )
    resp = client.get("/api/admin/role-permissions", headers=_auth(admin_token))
    assert resp.json()["permissions"]["dispatcher"] == original


def test_audit_log_filter_and_pagination(client, admin_token, throwaway):
    resp = client.get(
        "/api/admin/audit-log", headers=_auth(admin_token),
        params={"action": "admin.user_create", "limit": 5},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert len(body["entries"]) <= 5
    assert all(e["action"] == "admin.user_create" for e in body["entries"])
    assert any(
        e["target"] == f"users_app:{throwaway['id']}" for e in body["entries"]
    ) or body["total"] > 5  # entry exists; may be beyond first page

    # The update from the roundtrip test is audited too.
    resp = client.get(
        "/api/admin/audit-log", headers=_auth(admin_token),
        params={"action": "admin.user_update", "limit": 50},
    )
    assert resp.status_code == 200
    assert any(
        e["target"] == f"users_app:{throwaway['id']}"
        for e in resp.json()["entries"]
    )
