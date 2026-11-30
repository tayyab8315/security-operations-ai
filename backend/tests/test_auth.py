"""JWT login against the seeded admin + token-guarded endpoint."""
from __future__ import annotations


def test_login_success_and_me(client, admin_credentials):
    resp = client.post(
        "/api/auth/login",
        json={"email": admin_credentials["email"], "password": admin_credentials["password"]},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    assert resp.json()["role"] == "admin"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == admin_credentials["email"]
    assert me.json()["role"] == "admin"


def test_login_wrong_password_rejected(client, admin_credentials):
    resp = client.post(
        "/api/auth/login",
        json={"email": admin_credentials["email"], "password": "definitely-wrong"},
    )
    assert resp.status_code == 401


def test_login_unknown_user_rejected(client):
    resp = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.invalid", "password": "whatever"},
    )
    assert resp.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401
    bad = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401
