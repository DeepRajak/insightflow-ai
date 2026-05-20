"""Auth API tests — covers PRD Phase 1 review checklist (8 cases).

Every test uses a unique email so re-runs and parallel runs don't collide on
the uniqueness constraint. Hitting an in-memory SQLite via dependency override
(see conftest.py::anon_client).
"""
from __future__ import annotations

import uuid

import pytest


def _email(label: str) -> str:
    return f"{label}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.mark.asyncio
async def test_register_creates_user_and_returns_tokens(anon_client):
    res = await anon_client.post(
        "/api/auth/register",
        json={"name": "Ada", "email": _email("ada"), "password": "validpassword123"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert "access_token" in body
    assert "refresh_token" in body
    assert body["token_type"].lower() == "bearer"


@pytest.mark.asyncio
async def test_register_rejects_duplicate_email(anon_client):
    email = _email("dup")
    payload = {"name": "X", "email": email, "password": "validpassword123"}
    first = await anon_client.post("/api/auth/register", json=payload)
    assert first.status_code == 201
    second = await anon_client.post("/api/auth/register", json=payload)
    assert second.status_code in (400, 409)


@pytest.mark.asyncio
async def test_login_returns_tokens(anon_client):
    email = _email("login")
    await anon_client.post(
        "/api/auth/register",
        json={"name": "Login Test", "email": email, "password": "validpassword123"},
    )
    res = await anon_client.post(
        "/api/auth/login",
        json={"email": email, "password": "validpassword123"},
    )
    assert res.status_code == 200
    assert "access_token" in res.json()


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(anon_client):
    email = _email("wrongpw")
    await anon_client.post(
        "/api/auth/register",
        json={"name": "X", "email": email, "password": "validpassword123"},
    )
    res = await anon_client.post(
        "/api/auth/login",
        json={"email": email, "password": "WRONG"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_me_without_token_returns_401(anon_client):
    res = await anon_client.get("/api/auth/me")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_me_with_valid_token_returns_user(authed_client, test_user):
    client, _ = authed_client
    res = await client.get("/api/auth/me")
    assert res.status_code == 200
    body = res.json()
    assert body["email"] == test_user.email
    assert "password" not in body  # never expose


@pytest.mark.asyncio
async def test_refresh_returns_new_access_token(anon_client):
    reg = await anon_client.post(
        "/api/auth/register",
        json={"name": "Refresh", "email": _email("refresh"), "password": "validpassword123"},
    )
    assert reg.status_code == 201, reg.text
    refresh = reg.json()["refresh_token"]
    res = await anon_client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert res.status_code == 200
    assert "access_token" in res.json()


@pytest.mark.asyncio
async def test_logout_blocks_refresh_token(anon_client):
    reg = await anon_client.post(
        "/api/auth/register",
        json={"name": "Logout", "email": _email("logout"), "password": "validpassword123"},
    )
    assert reg.status_code == 201, reg.text
    body = reg.json()
    access = body["access_token"]
    refresh = body["refresh_token"]

    logout = await anon_client.post(
        "/api/auth/logout",
        json={"refresh_token": refresh},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert logout.status_code in (200, 204)

    # Refresh with the blocked token should now fail
    blocked = await anon_client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert blocked.status_code == 401
