"""A web address as a source: CSV as well as JSON, and redirects that leak nothing. No test uses the network."""
from __future__ import annotations

import json
import socket
from types import SimpleNamespace

import httpx
import polars as pl
import pytest

from app.config import settings
from app.services import etl_service
from app.services.connectors import rest_api
from app.services.connectors.errors import SourceError
from app.services.etl_service import TooLarge
from app.utils.encryption import encrypt
from app.utils.net import BlockedHost

SHEET = "https://docs.google.com/spreadsheets/d/e/2PACX-abc/pub?gid=0&single=true&output=csv"
CSV = "order_date,region,revenue,zip\n2026-12-01,West,\"1,200.50\",02139\n2026-12-02,Süd,80,10115\n"
ADDRESSES = {"inside.example.com": "10.0.0.7", "metadata.example.com": "169.254.169.254"}


@pytest.fixture
def web(monkeypatch):
    """Answers by address, and every request that was sent. Names are looked up and checked as on the server."""
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_HOSTS", False)

    def lookup(host, port, *args, **kwargs):
        if "%" in host:
            raise socket.gaierror("not a name")
        literal = host.replace(".", "").isdigit()
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host if literal else ADDRESSES.get(host, "142.250.1.1"), port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    made = SimpleNamespace(pages={}, requests=[])

    def reply(request):
        made.requests.append(request)
        res = made.pages[str(request.url)]
        return httpx.Response(res.status_code, headers=res.headers, stream=httpx.ByteStream(res.content))

    monkeypatch.setattr(rest_api, "public_client", lambda timeout: httpx.AsyncClient(
        transport=httpx.MockTransport(reply), timeout=timeout, follow_redirects=False))
    return made


def answer(body, kind=None, status=200):
    return httpx.Response(status, content=body if isinstance(body, bytes) else body.encode(),
                          headers={"content-type": kind} if kind else {})


def onward(to, status=307):
    return httpx.Response(status, headers={"location": to})


# ── CSV ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["text/csv", "text/csv; charset=utf-8", "text/plain", "application/octet-stream", "text/html", None])
async def test_csv_is_read_like_an_uploaded_file(web, tmp_path, kind):
    web.pages[SHEET] = answer(CSV, kind)
    df = await rest_api.load_payload({"url": SHEET})
    path = tmp_path / "same.csv"
    path.write_text(CSV, encoding="utf-8")
    assert df.equals(etl_service._load_polars(str(path), ".csv"))
    assert df["zip"].to_list() == ["02139", "10115"]  # text until the whole column was looked at
    assert await rest_api.test_endpoint({"url": SHEET}) == (True, "Connection OK. It returned 2 rows and 4 columns.")


async def test_other_ways_to_write_csv(web):
    for body, kind in (
        (CSV.replace(",", ";").encode("cp1252"), "text/csv"), (("\ufeff" + CSV).encode(), "text/plain"),
        (CSV.encode("utf-16"), "text/csv"), ("a\n1\n2\n", "text/csv"), ("[id],name\n1,x\n2,y\n", "text/csv"),
        (CSV.replace(",", "\t"), "text/tab-separated-values"),
    ):
        web.pages[SHEET] = answer(body, kind)
        assert (await rest_api.load_payload({"url": SHEET})).height == 2, body


async def test_json_is_still_json_whatever_it_is_called(web):
    rows = [{"id": 1, "total": 2.5}, {"id": 2, "total": 3}]
    for kind in ("application/json", "text/plain", "text/html; charset=utf-8", "application/vnd.api+json", None):
        web.pages[SHEET] = answer("\n " + json.dumps(rows), kind)
        assert (await rest_api.load_payload({"url": SHEET}))["total"].to_list() == [2.5, 3.0]


async def test_csv_has_the_limits_of_a_file(web, monkeypatch):
    web.pages[SHEET] = answer(",".join(f"c{i}" for i in range(1_001)) + "\n1\n", "text/csv")
    with pytest.raises(TooLarge, match="1,000 columns"):
        await rest_api.load_payload({"url": SHEET})
    monkeypatch.setattr(settings, "MAX_CELLS", 10)
    web.pages[SHEET] = answer("a,b\n" + "1,2\n" * 50, "text/csv")
    with pytest.raises(TooLarge, match="cells"):
        await rest_api.load_payload({"url": SHEET})


async def test_a_dataset_on_a_schedule_reads_the_sheet(web):
    web.pages[SHEET] = answer(CSV, "text/csv")
    dataset = SimpleNamespace(
        id="d", source_type="api", file_path=None, connection={"_encrypted": encrypt(json.dumps({"url": SHEET, "method": "GET"}))},
    )
    df, newest_by = await etl_service.load_universal(dataset)
    assert df.columns == ["order_date", "region", "revenue", "zip"] and newest_by is None


@pytest.mark.parametrize(("body", "kind", "says"), [
    ("<!DOCTYPE html><html><body>Sign in</body></html>", "text/html; charset=utf-8", "Publish to web"),
    ("\n<HTML><title>Sheet, one</title>", None, "Publish to web"),
    ("<!-- a, b -->\n<p>x</p>", "text/html", "Publish to web"),
    ("<html><body>1,2</body></html>", "text/csv", "Publish to web"),
    ("<?xml version='1.0'?>\n<rows a='1,2'/>", "application/xml", "neither JSON nor CSV"),
    ("OK", "text/plain", "neither JSON nor CSV"),
    (b"PK\x03\x04\x00\x00,\n,\x00", "application/octet-stream", "neither JSON nor CSV"),
    ('{"a": [1,', "application/json", "not complete JSON"),
    ("not yet", "application/json", "not complete JSON"),
    ("  \n", "text/csv", "empty"),
    ("a,b\n", "text/csv", "no rows"),
])
async def test_anything_else_is_explained(web, body, kind, says):
    web.pages[SHEET] = answer(body, kind)
    ok, message = await rest_api.test_endpoint({"url": SHEET})
    assert not ok and says in message and message.endswith(".") and "2PACX" not in message


@pytest.mark.parametrize("status", [401, 403, 404, 410])
async def test_a_sheet_that_is_not_published_says_how_to_publish_it(web, status):
    web.pages[SHEET] = answer("<html>", "text/html", status)
    _, message = await rest_api.test_endpoint({"url": SHEET})
    assert all(word in message for word in ("File", "Share", "Publish to web", "CSV"))


# ── Redirects ─────────────────────────────────────────────────────────

SECRETS = {"auth_token": "tok-sekret", "headers": {"X-Key": "k-sekret", "Cookie": "c-sekret"}}
START = "https://api.example.com/orders"


def secrets_in(request):
    return [v for v in request.headers.values() if "sekret" in v]


async def test_a_published_sheet_forwards_to_another_host(web):
    end = "https://doc-0s-sheets.googleusercontent.com/pub/abc?output=csv"
    web.pages |= {SHEET: onward(end), end: answer(CSV, "text/csv")}
    assert (await rest_api.load_payload({"url": SHEET})).height == 2
    assert [r.method for r in web.requests] == ["GET", "GET"]


@pytest.mark.parametrize("elsewhere", [
    "https://other.example.com/x", "//other.example.com/x", "https://example.com/x", "https://sub.api.example.com/x",
    "https://api.example.com:8443/x", "https://api.example.com@other.example.com/x", "https://api.example.com.evil.com/x",
])
async def test_a_token_never_goes_to_another_host(web, elsewhere):
    web.pages = {START: onward(elsewhere)}
    end = str(httpx.URL(START).join(elsewhere))
    # And it stays away, also when that host sends us back to the first one.
    web.pages |= {end: onward("https://api.example.com/back"), "https://api.example.com/back": answer(CSV, "text/csv")}
    assert (await rest_api.load_payload({"url": START, **SECRETS})).height == 2
    first, *rest = web.requests
    assert len(secrets_in(first)) == 3 and len(rest) == 2 and [secrets_in(r) for r in rest] == [[], []]
    assert all(r.headers["accept-encoding"] == "gzip" for r in web.requests)


@pytest.mark.parametrize(("start", "to"), [
    (START, "/v2/orders"), (START, "https://API.example.com:443/v2/orders"), ("http://api.example.com/orders", START + "/v2"),
])
async def test_the_same_host_still_gets_the_token(web, start, to):
    web.pages = {start: onward(to, 301), str(httpx.URL(start).join(to)): answer(CSV, "text/csv")}
    await rest_api.load_payload({"url": start, **SECRETS})
    assert [len(secrets_in(r)) for r in web.requests] == [3, 3]


@pytest.mark.parametrize("private", [
    "https://10.0.0.7/x", "https://127.0.0.1/x", "https://169.254.169.254/latest/meta-data/",
    "https://inside.example.com/x", "https://metadata.example.com/x",
])
@pytest.mark.parametrize("hops", [1, 2])
async def test_a_redirect_to_a_private_address_is_refused(web, private, hops):
    middle = "https://other.example.com/x"
    web.pages = {START: onward(private if hops == 1 else middle), middle: onward(private)}
    with pytest.raises(BlockedHost, match="private address"):
        await rest_api.load_payload({"url": START, **SECRETS})
    assert len(web.requests) == hops  # and nothing was sent there


async def test_https_does_not_go_down_to_http(web):
    web.pages = {START: onward("http://api.example.com/orders")}
    ok, message = await rest_api.test_endpoint({"url": START, **SECRETS})
    assert not ok and "stays on https" in message and len(web.requests) == 1


async def test_other_schemes_are_refused(web):
    web.pages = {"http://api.example.com/": onward("file:///etc/passwd")}
    with pytest.raises(BlockedHost, match="Only http and https"):
        await rest_api.load_payload({"url": "http://api.example.com/"})


async def test_three_redirects_and_no_more(web):
    steps = [f"https://api.example.com/{n}" for n in range(6)]
    web.pages = {a: onward(b) for a, b in zip(steps, steps[1:], strict=False)} | {steps[3]: answer(CSV, "text/csv")}
    assert (await rest_api.load_payload({"url": steps[0]})).height == 2
    web.requests.clear()
    web.pages[steps[3]] = onward(steps[4])
    ok, message = await rest_api.test_endpoint({"url": steps[0]})
    assert not ok and "forwards too many times" in message and "Publish to web" in message and len(web.requests) == 4


async def test_only_a_get_is_forwarded(web):
    web.pages = {START: onward("https://api.example.com/v2", 308)}
    ok, message = await rest_api.test_endpoint({"url": START, "method": "POST"})
    assert not ok and "forwards to another one" in message and len(web.requests) == 1


@pytest.mark.parametrize("location", [None, "https://[broken", "https://exa mple/\x01"])
async def test_a_redirect_to_nowhere_is_one_sentence(web, location):
    web.pages = {START: httpx.Response(302, headers={"location": location} if location else {})}
    ok, message = await rest_api.test_endpoint({"url": START, **SECRETS})
    assert not ok and message.endswith(".") and "sekret" not in message
    with pytest.raises((SourceError, BlockedHost)):
        await rest_api.load_payload({"url": START})


async def test_the_table_is_ready_for_cleaning(web):
    web.pages[SHEET] = answer(CSV, "text/csv")
    assert set((await rest_api.load_payload({"url": SHEET})).dtypes) == {pl.String}
