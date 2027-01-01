"""Rate limits, request size, headers, and what the server checks when it starts."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

import pytest
from fastapi import HTTPException
from limits import parse
from limits.storage import MemoryStorage
from starlette.requests import Request

from app import main
from app.config import Settings, settings
from app.middleware import rate_limit
from app.services import storage_service
from app.utils.jwt import create_access_token, create_refresh_token

MB = 1024 * 1024
ORIGIN = {"Origin": settings.FRONTEND_URL}


@pytest.fixture
def behind_proxy(monkeypatch):
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "X-Visitor")


def _request(headers: dict[str, str] | None = None, address: str = "10.0.0.9") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "client": (address, 1), "path": "/", "method": "GET"})


async def _login(client, email="ada@example.com", password="wrong", **headers) -> int:
    res = await client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)
    return res.status_code


# ── Who is counted ────────────────────────────────────────────────────


def test_a_person_is_known_by_a_token_we_signed_and_nothing_else():
    person = uuid.uuid4()

    def key(token):
        return rate_limit.visitor(_request({"Authorization": f"Bearer {token}"}))

    assert key(create_access_token(person)) == key(create_access_token(person, 7)) == f"user:{person}"
    for other in ("made-up", "ifk_made-up", create_refresh_token(person), ""):
        assert key(other) == "10.0.0.9"


@pytest.mark.parametrize(("sent", "counted"), [
    ("8.8.4.4", "8.8.4.4"), ("1.1.1.1, 8.8.4.4", "8.8.4.4"),  # the last one is what the proxy saw
    ("2606:4700:1:2:3:4:5:6", "2606:4700:1:2::/64"), ("not an address", "10.0.0.9"), ("", "10.0.0.9"),
])
def test_the_address_comes_from_the_configured_header(behind_proxy, sent, counted):
    assert rate_limit.client_address(_request({"X-Visitor": sent, "X-Forwarded-For": "6.6.6.6"})) == counted


def test_no_header_is_trusted_unless_it_is_configured():
    assert rate_limit.client_address(_request({"X-Forwarded-For": "6.6.6.6", "X-Visitor": "7.7.7.7"})) == "10.0.0.9"


def test_counting_needs_no_redis():
    assert isinstance(rate_limit.limiter._storage, MemoryStorage)


# ── Signing in ────────────────────────────────────────────────────────


async def test_made_up_tokens_do_not_buy_more_attempts(anon_client):
    answers = [await _login(anon_client, f"a{i}@example.com", Authorization=f"Bearer {i}") for i in range(11)]
    assert answers == [401] * 10 + [429]


async def test_a_refusal_says_how_long_to_wait(anon_client):
    for _ in range(10):
        await _login(anon_client)
    res = await anon_client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}, headers=ORIGIN)
    assert res.status_code == 429
    seconds = int(res.headers["retry-after"])
    assert 1 <= seconds <= 60
    assert res.json() == {"detail": f"That was a lot in a short time. Wait {seconds} seconds and try again."} or seconds == 1
    assert res.headers["access-control-allow-origin"] == settings.FRONTEND_URL
    assert "Retry-After" in res.headers["access-control-expose-headers"]


@pytest.mark.parametrize(("method", "path", "allowed", "body"), [
    ("POST", "/api/auth/register", 10, {"name": "A", "email": "taken@example.com", "password": "short"}),
    ("POST", "/api/auth/google", 10, {"code": "x"}),
    ("POST", "/api/auth/password/forgot", 5, None),
    ("POST", "/api/auth/password/reset", 10, {"token": "x", "new_password": "long enough 1"}),
    ("POST", "/api/auth/refresh", 60, {"refresh_token": "x"}),
])
async def test_every_way_in_is_limited_by_address(anon_client, method, path, allowed, body):
    seen = []
    for i in range(allowed + 1):
        send = body or {"email": f"p{i}@example.com"}
        if path.endswith("register"):
            send = {**send, "password": "long enough 1", "email": "taken@example.com"}
        res = await anon_client.request(method, path, json=send, headers={"Authorization": f"Bearer {i}"})
        seen.append(res.status_code)
    assert 429 not in seen[:-1] and seen[-1] == 429


async def test_one_account_guessed_from_many_addresses(anon_client, behind_proxy, test_user):
    answers = [await _login(anon_client, test_user.email.upper(), **{"X-Visitor": f"8.8.{i}.8"}) for i in range(11)]
    assert answers == [401] * 10 + [429]
    assert await _login(anon_client, "other@example.com", **{"X-Visitor": "8.8.99.8"}) == 401  # only that account


async def test_guessing_does_not_keep_the_owner_out(anon_client, behind_proxy, test_user):
    home = {"X-Visitor": "9.9.9.9"}
    assert await _login(anon_client, test_user.email, "testpassword123", **home) == 200
    for i in range(12):
        await _login(anon_client, test_user.email, **{"X-Visitor": f"8.8.{i}.8"})
    assert await _login(anon_client, test_user.email, "testpassword123", **{"X-Visitor": "8.8.50.8"}) == 429
    assert await _login(anon_client, test_user.email, "testpassword123", **home) == 200


async def test_a_shared_proxy_address_is_not_taken_for_the_owner(anon_client, test_user):
    assert await _login(anon_client, test_user.email, "testpassword123") == 200
    assert not rate_limit._known


async def test_without_the_header_nobody_is_known_by_address(anon_client, test_user, monkeypatch):
    """Everyone then seems to come from the proxy. Knowing "the owner's address" would let anyone guess on."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(rate_limit, "client_address", lambda request: "8.8.8.8")
    request = _request()
    rate_limit.remember_address(request, test_user.email)
    for _ in range(10):
        rate_limit.count_sign_in(request, test_user.email)
    with pytest.raises(HTTPException) as refused:
        rate_limit.count_sign_in(request, test_user.email)
    assert refused.value.status_code == 429
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "X-Visitor")
    rate_limit.remember_address(request, test_user.email)
    rate_limit.count_sign_in(request, test_user.email)


async def test_reset_emails_are_limited_per_account(anon_client, behind_proxy, test_user):
    for email in (test_user.email, "nobody@example.com"):
        answers = []
        for i in range(4):
            res = await anon_client.post(
                "/api/auth/password/forgot", json={"email": email}, headers={"X-Visitor": f"8.8.{i}.8"}
            )
            answers.append(res.status_code)
        assert answers == [200, 200, 200, 429]  # the same with and without an account


# ── Everything else ───────────────────────────────────────────────────


async def test_the_overall_limit_applies_to_every_route(anon_client, client, monkeypatch):
    monkeypatch.setattr(rate_limit, "EVERYTHING", parse("3/minute"))
    paths = ["/api/auth/options", "/api/sources", "/d/none", "/api/auth/options"]
    answers = [(await anon_client.get(p, headers=ORIGIN)) for p in paths]
    assert [a.status_code for a in answers[:3]].count(429) == 0 and answers[3].status_code == 429
    assert answers[3].headers["access-control-allow-origin"] == settings.FRONTEND_URL
    assert "Retry-After" in answers[3].headers and "try again" in answers[3].json()["detail"]
    assert (await anon_client.get("/health/live")).status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 200  # someone signed in is counted apart


async def test_trying_many_public_links_counts_as_one_limit(anon_client):
    answers = [(await anon_client.get(f"/s/{i}")).status_code for i in range(61)]
    assert set(answers[:60]) == {404} and answers[60] == 429


# ── Size of a request ─────────────────────────────────────────────────


async def _raw(path: str, headers: dict[str, str], chunks: list[bytes]):
    """Call the app directly, to see how much of a body it reads."""
    read, sent = [], []

    async def receive():
        read.append(1)
        more = len(read) < len(chunks)
        return {"type": "http.request", "body": chunks[len(read) - 1], "more_body": more}

    async def send(message):
        sent.append(message)

    await main.app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "client": ("10.0.0.9", 1),
        "server": ("test", 80), "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }, receive, send)
    body = b"".join(m.get("body", b"") for m in sent)
    return sent[0]["status"], json.loads(body)["detail"], len(read)


async def test_a_body_declared_too_large_is_not_read():
    headers = {"Content-Type": "application/json", "Content-Length": str(3 * MB)}
    status, detail, read = await _raw("/api/auth/login", headers, [b"x"])
    assert (status, read) == (413, 0) and "2 MB" in detail


async def test_a_body_that_does_not_say_its_size_is_cut_off():
    status, detail, read = await _raw("/api/auth/login", {"Content-Type": "application/json"}, [b"x" * MB] * 50)
    assert status == 413 and read == 3 and "2 MB" in detail


async def test_files_may_be_as_large_as_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 4)
    form = {"Content-Type": "multipart/form-data; boundary=b"}
    start = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.csv"\r\n\r\n'
    status, detail, read = await _raw("/api/sources/upload", form, [start] + [b"x" * MB] * 50)
    assert status == 413 and read == 6 and "4 MB" in detail
    whole = {**form, "Content-Length": str(4 * MB + 1000)}
    status, *_ = await _raw("/api/sources/upload", whole, [start, b"x" * (4 * MB), b"\r\n--b--\r\n"])
    assert status == 401  # read in full, and then nobody was signed in


# ── Headers ───────────────────────────────────────────────────────────


async def test_security_headers(anon_client, monkeypatch):
    for path, status in (("/api/auth/options", 200), ("/api/auth/me", 401), ("/nowhere", 404)):
        res = await anon_client.get(path)
        assert res.status_code == status
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"
        assert res.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert res.headers["referrer-policy"] == "no-referrer"
        assert "strict-transport-security" not in res.headers
    assert (await anon_client.get("/api/auth/options")).headers["cache-control"] == "no-store"
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert "strict-transport-security" in (await anon_client.get("/health/live")).headers


# ── Starting up ───────────────────────────────────────────────────────


async def test_live_touches_nothing(anon_client, monkeypatch):
    def used(*_):
        raise AssertionError("the database or Redis was asked")

    monkeypatch.setattr(main.engine.sync_engine.pool, "connect", used)
    monkeypatch.setattr(main, "redis_client", used)
    res = await anon_client.get("/health/live")
    assert res.status_code == 200 and res.json() == {"status": "ok"}


async def test_start_up_closes_interrupted_work(monkeypatch, caplog):
    calls = []

    async def close(db):
        calls.append(db)

    monkeypatch.setattr(main, "close_interrupted", close)
    async with main.lifespan(main.app):
        assert len(calls) == 1

    async def asleep(db):
        raise OSError("the database is waking up")

    monkeypatch.setattr(main, "close_interrupted", asleep)
    async with main.lifespan(main.app):
        assert "Could not close interrupted work" in caplog.text


@pytest.mark.parametrize("name", ["JWT_SECRET_KEY", "ENCRYPTION_KEY", "CRON_HMAC_SECRET"])
async def test_production_does_not_start_with_a_known_secret(monkeypatch, name):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    main._check_settings()  # the values the tests use are not the defaults
    default = Settings.model_fields[name].default
    for value in (default, "", "changeme-generate-with-openssl-rand-hex-32"):
        monkeypatch.setattr(settings, name, value)
        with pytest.raises(RuntimeError, match=name) as refused:
            async with main.lifespan(main.app):
                pass
        assert not value or value not in str(refused.value)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    main._check_settings()


def test_the_cron_secret_matters_only_with_the_cron_route(monkeypatch):
    monkeypatch.setattr(settings, "CRON_HMAC_SECRET", "")
    monkeypatch.setattr(settings, "SCHEDULER_MODE", "celery_beat")
    assert settings.unsafe_secrets() == []


def test_production_is_told_when_visitors_cannot_be_told_apart(monkeypatch, caplog):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with caplog.at_level(logging.WARNING):
        main._check_settings()
    assert "CLIENT_IP_HEADER" in caplog.text


# ── Local files ───────────────────────────────────────────────────────


async def test_a_local_link_can_carry_a_download_name(anon_client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    key = await storage_service.upload_bytes(b"%PDF", "r.pdf", uuid.uuid4(), prefix="reports")

    async def get(link):
        return await anon_client.get(link.removeprefix(settings.API_PUBLIC_URL.rstrip("/")))

    plain = await get(await storage_service.presigned_url(key))
    assert plain.status_code == 200 and "content-disposition" not in plain.headers
    link = await storage_service.presigned_url(key, filename="March report.pdf")
    named = await get(link)
    assert named.status_code == 200 and named.headers["content-disposition"].startswith("attachment")
    assert (await get(link.replace("March", "April"))).status_code == 403


async def test_the_health_page_asks_the_database_once_in_a_while(anon_client, monkeypatch):
    asked = []

    async def check():
        asked.append(1)
        return {"status": "ok"}

    monkeypatch.setattr(main, "_check_health", check)
    monkeypatch.setattr(main, "_health", None)
    answers = await asyncio.gather(*(anon_client.get("/health") for _ in range(5)))
    assert [a.json() for a in answers] == [{"status": "ok"}] * 5 and len(asked) == 1
    monkeypatch.setattr(main, "_health", (0.0, {"status": "old"}))
    assert (await anon_client.get("/health")).json() == {"status": "ok"} and len(asked) == 2


async def test_only_the_address_that_wakes_the_server_is_not_counted(anon_client, monkeypatch):
    monkeypatch.setattr(rate_limit, "EVERYTHING", parse("2/minute"))
    monkeypatch.setattr(main, "_health", (float("inf"), {"status": "ok"}))
    assert [(await anon_client.get("/health/live")).status_code for _ in range(4)] == [200] * 4
    assert [(await anon_client.get("/health")).status_code for _ in range(3)] == [200, 200, 429]
