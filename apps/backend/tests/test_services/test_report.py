"""The PDF of an investigation: what is on the page, and what happens when it cannot be made.

WeasyPrint needs system libraries that a laptop usually lacks, so most of these read the page
it would print. One prints for real where it can. Set REPORT_HTML to a folder to keep the pages and look at them.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import User, Workspace
from app.models.investigation import Investigation
from app.models.report import Report
from app.services import pdf_service, storage_service
from app.services.investigation.service import run_investigation
from app.workers import report_worker
from tests.data.shop import START, WEEKS, shop_frame

LAST_DAY = START + timedelta(days=WEEKS * 7 + 1)
NOT_HERE = "PDFs cannot be made on this server yet."


@pytest.fixture(autouse=True)
def database(monkeypatch, test_engine):
    monkeypatch.setattr(report_worker, "AsyncSessionLocal", async_sessionmaker(bind=test_engine, expire_on_commit=False))


@pytest.fixture
def pages(monkeypatch, request):
    """Every page that was sent to the printer."""
    seen: list[str] = []

    class FakeHTML:
        def __init__(self, string: str, **_):
            seen.append(string)

        def write_pdf(self) -> bytes:
            return b"%PDF-1.7"

    monkeypatch.setitem(sys.modules, "weasyprint", SimpleNamespace(HTML=FakeHTML))
    yield seen
    if folder := os.environ.get("REPORT_HTML"):
        for i, page in enumerate(seen):
            Path(folder, f"{request.node.name}-{i}.html").write_text(page, encoding="utf-8")


@pytest.fixture
async def finding(db, shop):
    row = Investigation(
        workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="Why did revenue fall?",
        params={"question": "Why did revenue fall?"},
    )
    db.add(row)
    await db.commit()
    await run_investigation(db, row)
    row.status, row.completed_at = "done", datetime.now(UTC)
    await db.commit()
    return row


async def make(client, finding, **body):
    """Ask for a PDF and give back how it ended. The work runs before the answer returns here."""
    asked = await client.post("/api/reports", json={"investigation_id": str(finding.id), **body})
    assert asked.status_code == 202, asked.text
    return (await client.get(f"/api/reports/{asked.json()['id']}")).json()


def looks_whole(page: str) -> None:
    """Nothing the template failed to fill in. A sentence may begin with the word None, as in "None did." """
    text = page.split("</style>")[1]
    assert not re.findall(r"Undefined|\bnan\b|\{\{|\{%|(?<![.>] |.>)None|None(?! [a-z])", text)


async def test_an_investigation_is_printed_whole(client, finding, pages):
    done = await make(client, finding)
    assert done["status"] == "done" and done["investigation_id"] == str(finding.id)
    page, = pages
    looks_whole(page)
    result = finding.result
    assert result["story"]["headline"] in page and f">{pdf_service.VERDICTS[result["verdict"]][0]}<" in page
    assert f"Data to {LAST_DAY.day} {LAST_DAY:%B %Y}." in page and "The question was: Why did revenue fall?" in page
    clean = sum(c["status"] == "pass" for c in result["checks"])
    assert f"{clean} of {len(result['checks'])} came back clean" in page
    assert "Would another analyst agree?" in page and f"{result['alternatives']['total']} point the same way" in page
    shown = [e for e in result["evidence"] if e["used"]]
    for e in shown:
        assert f'id="{e["id"]}"' in page  # and every link to a receipt has somewhere to go
    assert page.count("<pre>") == len(shown)
    assert 'class="bar changed"' in page and '<tr class="changed">' in page


async def test_a_real_pdf_comes_out_where_it_can_be_printed(client, db, finding):
    """On GitHub and on the server. A laptop without Pango skips this one."""
    try:
        pdf_service._printer()
    except pdf_service.CannotMakeReport:
        pytest.skip("WeasyPrint's system libraries are not here")
    done = await make(client, finding)
    assert done["status"] == "done", done
    key = await db.scalar(select(Report.pdf_path).where(Report.id == uuid.UUID(done["id"])))
    text = " ".join(" ".join(page.extract_text() for page in PdfReader(storage_service.local_path(key)).pages).split())
    assert "Would another analyst agree?" in text and "West" in text


async def test_an_investigation_is_printed_once(client, finding, pages):
    first = await make(client, finding)
    assert (await make(client, finding))["id"] == first["id"]
    assert (await make(client, finding, name="For Monday"))["name"] == "For Monday"
    assert len(pages) == 2
    listed = (await client.get("/api/reports")).json()
    assert [r["investigation_id"] for r in listed] == [str(finding.id)] * 2


async def test_older_data_is_not_given_the_date_of_a_newer_load(client, load, shop, finding, pages):
    await load(shop_frame(extra_days=6), into=shop)
    await make(client, finding)
    loaded = finding.created_at
    assert "Data to" not in pages[0] and "worked out on" in pages[0]
    assert f"Loaded {loaded.day} {loaded:%B %Y}." in pages[0]  # which data it was, is still known


async def test_a_new_outcome_makes_a_new_pdf(client, db, finding, pages):
    async def ends(text) -> str:
        finding.outcome, finding.outcome_at = text, datetime.now(UTC) if text else None
        await db.commit()
        return (await make(client, finding))["id"]

    without = await ends(None)
    first = await ends("Out of stock.")
    assert first != without and first == (await make(client, finding))["id"]
    assert "Out of stock." in pages[-1] and "Out of stock." not in pages[0]
    assert await ends("A late delivery.") not in (without, first)
    assert await ends(None) == without and len(pages) == 3


async def test_the_download_has_a_name(client, finding, pages):
    done = await make(client, finding, name='West / "Trail" 12.6%')
    url = (await client.get(f"/api/reports/{done['id']}/download")).json()["url"]
    assert "name=West+Trail+12.6.pdf" in url


async def test_long_names_do_not_break_the_page(client, finding, pages):
    await make(client, finding, name="<b>Rock & Roll</b> " + "a" * 200)
    page, = pages
    assert "<b>Rock" not in page and "Rock &amp; Roll" in page and 'class="longer"' in page
    assert "Rock" not in page.split("<style>")[1].split("</style>")[0]


async def test_what_is_private_by_now_is_not_printed(client, db, shop, finding, pages):
    shop.sensitive_columns = {"region": {"kind": "other", "source": "person", "hidden": True}}
    await db.commit()
    res = await client.post("/api/reports", json={"investigation_id": str(finding.id)})
    assert res.status_code == 409 and "marked private" in res.json()["detail"] and pages == []

    # Also when the table has no such column any more.
    shop.schema_info = {"columns": [c for c in shop.schema_info["columns"] if c["name"] != "region"]}
    await db.commit()
    res = await client.post("/api/reports", json={"investigation_id": str(finding.id)})
    assert res.status_code == 409 and pages == []


async def test_the_pdf_of_a_dataset_from_before_can_still_be_had(client, db, shop):
    options = {"include_kpis": True, "include_summary": True, "include_insights": True, "include_preview": True}
    key = await storage_service.upload_bytes(b"%PDF-1.7", "report.pdf", shop.workspace_id, prefix="reports")
    db.add(Report(
        user_id=shop.user_id, workspace_id=shop.workspace_id, dataset_id=shop.id, name="Weekly", options=options,
        status="done", pdf_path=key,
    ))
    await db.commit()
    old, = (await client.get("/api/reports")).json()
    assert old["name"] == "Weekly" and old["investigation_id"] is None and old["dataset_id"] == str(shop.id)
    assert "name=Weekly.pdf" in (await client.get(f"/api/reports/{old['id']}/download")).json()["url"]
    assert (await client.delete(f"/api/reports/{old['id']}")).status_code == 200
    assert not storage_service.local_path(key).exists() and (await client.get("/api/reports")).json() == []


# ── When it cannot be made ────────────────────────────────────────────


class NoPango:
    """The package is installed and the system libraries are not."""

    def __getattr__(self, name):
        if name == "HTML":
            raise OSError("cannot load library 'libgobject-2.0-0': error 0x7e")
        raise AttributeError(name)


@pytest.mark.parametrize("module", [None, NoPango()], ids=["no package", "no system libraries"])
async def test_a_missing_library_is_one_plain_sentence(client, finding, monkeypatch, caplog, module):
    monkeypatch.setitem(sys.modules, "weasyprint", module)
    done = await make(client, finding)
    assert done["status"] == "failed" and done["error"] == NOT_HERE
    assert "libgobject" in caplog.text or module is None  # the detail is for whoever runs the server
    res = await client.get(f"/api/reports/{done['id']}/download")
    assert res.status_code == 409 and res.json()["detail"].endswith(".")


async def test_other_failures_do_not_show_their_insides(client, finding, pages, monkeypatch, caplog):
    def broken(self):
        raise ValueError("C:/secret/place")

    monkeypatch.setattr(sys.modules["weasyprint"].HTML, "write_pdf", broken)
    done = await make(client, finding)
    assert done["error"] == "The PDF could not be made. Try again." and "secret" in caplog.text


@pytest.fixture
def waiting(db, finding):
    """One that says it is being made."""
    async def add(minutes: float) -> str:
        row = Report(
            user_id=finding.user_id, workspace_id=finding.workspace_id, dataset_id=finding.dataset_id, name="Old",
            options={"investigation_id": str(finding.id)},
            status="generating", created_at=datetime.now(UTC) - timedelta(minutes=minutes),
        )
        db.add(row)
        await db.commit()
        return str(row.id)
    return add


async def test_a_stuck_one_stops_looking_busy(client, waiting):
    stuck, slow, fresh = await waiting(11), await waiting(11), await waiting(1)
    report_worker.LANE.jobs.add(uuid.UUID(slow))  # still in line, however long it takes
    try:
        states = {r["id"]: r for r in (await client.get("/api/reports")).json()}
        one = (await client.get(f"/api/reports/{stuck}")).json()
    finally:
        report_worker.LANE.jobs.clear()
    assert states[stuck]["status"] == one["status"] == "failed" and "Make it again" in one["error"]
    assert states[slow]["status"] == states[fresh]["status"] == "generating"


async def test_a_pile_of_them_is_refused(client, finding, waiting, pages):
    await waiting(11)  # stuck, so it does not count
    for _ in range(4):
        await waiting(1)
    assert (await make(client, finding))["status"] == "done"
    await waiting(1)
    res = await client.post("/api/reports", json={"investigation_id": str(finding.id), "name": "One more"})
    assert res.status_code == 409 and "5 PDFs" in res.json()["detail"]


async def test_one_is_printed_at_a_time(pages, waiting, monkeypatch):
    busy, most = 0, 0

    def slow(self):
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        time.sleep(0.05)
        busy -= 1
        return b"%PDF-1.7"

    monkeypatch.setattr(sys.modules["weasyprint"].HTML, "write_pdf", slow)
    ids = [await waiting(0) for _ in range(3)]
    await asyncio.gather(*(report_worker.generate_pdf_report_impl(i) for i in ids))
    assert most == 1 and len(pages) == 3


async def test_deleting_it_half_way_leaves_no_file(client, waiting, pages, monkeypatch):
    report = await waiting(0)
    stored, real = [], storage_service.upload_bytes

    async def upload(**kwargs):
        stored.append(await real(**kwargs))
        assert (await client.delete(f"/api/reports/{report}")).status_code == 200
        return stored[0]

    monkeypatch.setattr(storage_service, "upload_bytes", upload)
    await report_worker.generate_pdf_report_impl(report)
    assert stored and not storage_service.local_path(stored[0]).exists()


# ── Asking for one ────────────────────────────────────────────────────


async def test_there_has_to_be_something_finished_to_print(client, db, shop, pages):
    for body in ({"name": "Nothing"}, {"dataset_id": str(shop.id)}):
        res = await client.post("/api/reports", json=body)
        assert res.status_code == 422 and res.json()["detail"].startswith("Only an investigation can be made into a PDF.")
    assert (await client.post("/api/reports", json={"investigation_id": str(uuid.uuid4())})).status_code == 404

    row = Investigation(
        workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="a", status="running", params={},
    )
    db.add(row)
    await db.commit()
    res = await client.post("/api/reports", json={"investigation_id": str(row.id)})
    assert res.status_code == 409 and "has not finished" in res.json()["detail"]
    assert pages == []


async def test_another_workspace_cannot_print_it(client, db, finding, pages):
    other = User(name="Other", email="other@example.com", provider="email")
    db.add(other)
    await db.flush()
    workspace = Workspace(owner_id=other.id, name="Theirs")
    db.add(workspace)
    await db.flush()
    finding.workspace_id = workspace.id
    await db.commit()
    assert (await client.post("/api/reports", json={"investigation_id": str(finding.id)})).status_code == 404


def test_a_long_series_shows_the_weeks_the_finding_is_about():
    weeks = [[f"2026-{n:02}", n] for n in range(1, 32)]
    receipt = pdf_service._receipt({"id": "E2", "title": "By week", "sql": "", "columns": ["period", "value"], "rows": weeks})
    assert receipt["rows"][-1] == ["2026-31", "31"] and receipt["note"] == "Last 10 of 31 rows."
    receipt = pdf_service._receipt({"id": "E3", "title": "By region", "sql": "", "columns": ["region", "value"], "rows": weeks})
    assert receipt["rows"][0] == ["2026-01", "1"] and receipt["note"] == "First 10 of 31 rows."


def test_a_part_that_disappeared_is_not_called_new():
    scope = {"format": "number", "currency": "", "metric_label": "Average price"}
    segment = {"contribution": -1.0, "change_pct": None}
    parts = [
        {**segment, "segment": "Left", "baseline": 5.0, "current": None},
        {**segment, "segment": "Arrived", "baseline": None, "current": 4.0},
        {**segment, "segment": "Never sold", "baseline": 0.0, "current": 0.0},
    ]
    split = {"dimension": "p", "label": "Product", "segments": parts, "evidence": "E1"}
    rows = pdf_service._split({"scope": scope, "path": []}, split)["rows"]
    assert [r["percent"] for r in rows] == ["gone", "new", "0.0%"]
