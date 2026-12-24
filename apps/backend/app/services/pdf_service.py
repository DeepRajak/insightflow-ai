"""The PDF of an investigation: Jinja2 makes the page, WeasyPrint prints it.

WeasyPrint needs system libraries (Pango) that are in the Docker image and usually not on a
laptop, so it is imported when it is needed and not when the server starts.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.investigation import Investigation
from app.models.report import Report
from app.models.user import User
from app.services import dashboard_service, privacy, share_service, storage_service
from app.services.profile import format_value
from app.utils.heavy import heavy_work

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
RECEIPT_ROWS, RECEIPT_COLUMNS = 10, 7
_LONGEST_CELL = 80

# The same words as components/investigation/verdict.tsx and write-up.tsx.
VERDICTS = {
    "solid": ("Checks passed", "None of the checks below raised a doubt, which does not prove the finding right."),
    "caution": ("Take care", "The change is real in the data, but at least one check raised a doubt."),
    "noise": ("Could be noise", "A move of this size is within what this measure normally does."),
    "flat": ("No change", "The two periods came out the same."),
}
MARKS = {"pass": "Clean", "warn": "Raises a doubt", "note": "Worth knowing", "unknown": "Could not tell"}

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
)


class CannotMakeReport(Exception):
    """The message is safe to show."""


# ── Words and figures ─────────────────────────────────────────────────


def _day(moment: date) -> str:
    return f"{moment.day} {moment:%B %Y}"


def _data_date(as_of: str | None) -> str:
    """A plain date is the last day in the data. A time is when data without dates was loaded."""
    if not as_of:
        return ""
    return f"{'Loaded' if 'T' in as_of else 'Data to'} {_day(datetime.fromisoformat(as_of))}"


def _percent(change: float) -> str:
    return f"{change:+.1f}%" if change else "0.0%"


def _part_percent(part: dict[str, Any]) -> str:
    """A part can have no percentage because it was not there before, or because it is not there now."""
    if part["change_pct"] is not None:
        return _percent(part["change_pct"])
    if part["current"] is None:
        return "gone"
    return "new" if part["current"] else _percent(0)


def _cell(value: Any, *, commas: bool = True) -> str:
    if value is None:
        return "blank"
    if isinstance(value, float) or _is_number(value) and commas:
        text = f"{value:,.2f}" if commas else f"{value:.4f}"
        return re.sub(r"\.?0+$", "", text) if "." in text else text
    text = str(value).removesuffix("T00:00:00")
    return text if len(text) <= _LONGEST_CELL else f"{text[:_LONGEST_CELL].rstrip()}…"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# ── An investigation ──────────────────────────────────────────────────


async def check_investigation(db: AsyncSession, row: Investigation) -> Dataset:
    """Raises CannotMakeReport when it should not leave the app."""
    dataset = await db.get(Dataset, row.dataset_id)
    if row.status != "done" or not row.result or not dataset:
        raise CannotMakeReport("This investigation has not finished, so there is nothing to print yet.")
    if share_service.shows(row.result, privacy.marked_columns(dataset)):
        raise CannotMakeReport(
            "This uses a column that has since been marked private. Run it again, then make a PDF of the new one."
        )
    return dataset


def _columns_up_to(result: dict[str, Any]) -> list[dict[str, Any]]:
    """The last ten periods, ending on the one in the story. Drawn from zero, so none can be below it."""
    scope = result["scope"]
    points = [p for p in result["series"] if p["period"] <= scope["current"]["start"]][-10:]
    values = [p["value"] or 0 for p in points]
    if len(values) < 4 or min(values) < 0 or not any(values):
        return []

    def label(period: str) -> str:
        day = date.fromisoformat(period[:10])
        return {"month": f"{day:%b %Y}", "quarter": f"{day:%b %Y}", "year": f"{day:%Y}"}.get(
            scope["grain"], f"{day.day} {day:%b}"
        )

    return [{
        "label": label(p["period"]),
        "value": "none" if p["value"] is None else format_value(p["value"], scope["format"], scope["currency"]),
        "height": round((p["value"] or 0) / max(values) * 100, 1),
        "changed": p["period"][:10] == scope["current"]["start"],
    } for p in points]


def _split(result: dict[str, Any], split: dict[str, Any]) -> dict[str, Any]:
    """Which parts carry the change, as components/investigation/contribution-chart.tsx shows them."""
    scope = result["scope"]
    followed = {p["dimension"]: str(p["segment"]) for p in result["path"]}.get(split["dimension"])

    def fmt(value: float | None, *, signed: bool = False) -> str:
        return format_value(value, scope["format"], scope["currency"], signed=signed)

    parts = split["segments"]
    other = split.get("other") or 0
    largest = max([abs(p["contribution"]) for p in parts] + [abs(other)]) or 1
    rows = [{
        "name": _cell(p["segment"], commas=False), "change": fmt(p["contribution"], signed=True),
        "before": fmt(p["baseline"]), "after": fmt(p["current"]), "percent": _part_percent(p),
        "width": round(abs(p["contribution"]) / largest * 100, 1), "changed": str(p["segment"]) == followed,
    } for p in parts]
    if abs(other) > largest * 0.001 and split.get("segment_count", 0) > len(parts):
        rows.append({
            "name": f"{split['segment_count'] - len(parts)} others", "change": fmt(other, signed=True),
            "before": "", "after": "", "percent": "", "width": round(abs(other) / largest * 100, 1), "changed": False,
        })
    within = " / ".join(str(w["segment"]) for w in split.get("within") or [])
    return {
        "title": f"Change in {scope['metric_label'].lower()} by {split['label'].lower()}{f', within {within}' if within else ''}",
        "label": split["label"], "evidence": split["evidence"], "rows": rows,
    }


def _receipt(e: dict[str, Any]) -> dict[str, Any]:
    # Weeks run from old to new, and the finding is about the newest.
    newest = e["columns"][:1] == ["period"]
    columns = e["columns"][:RECEIPT_COLUMNS]
    rows = e["rows"][-RECEIPT_ROWS:] if newest else e["rows"][:RECEIPT_ROWS]
    cut = []
    if len(e["rows"]) > len(rows):
        cut.append(f"{'Last' if newest else 'First'} {len(rows)} of {len(e['rows'])} rows.")
    if len(e["columns"]) > len(columns):
        cut.append(f"First {len(columns)} of {len(e['columns'])} columns.")
    return {
        "id": e["id"], "title": e["title"], "sql": e.get("sql"), "by_ai": bool(e.get("followup")),
        "note": " ".join(cut),
        "columns": [{"name": c, "number": any(_is_number(r[i]) for r in rows)} for i, c in enumerate(columns)],
        "rows": [[_cell(v) for v in r[:RECEIPT_COLUMNS]] for r in rows],
    }


def _cited(result: dict[str, Any], found: dict[str, Any] | None) -> set[str | None]:
    """Every receipt this page refers to."""
    return {
        result["headline"]["evidence"], *(e for p in result["story"]["paragraphs"] for e in p["evidence"]),
        *(x["evidence"] for x in [*result["drivers"][:1], *result["drill"], *result["checks"], *(found or {}).get("ways", [])]),
    }


async def _outcome_note(db: AsyncSession, row: Investigation) -> str:
    if not row.outcome or not row.outcome_at:
        return ""
    by = await db.get(User, row.outcome_by) if row.outcome_by else None
    return f"Written by {by.name} on {_day(row.outcome_at)}." if by else f"Written on {_day(row.outcome_at)}."


async def _investigation_page(db: AsyncSession, report: Report, investigation_id: str) -> tuple[str, dict[str, Any]]:
    row = await db.scalar(select(Investigation).where(
        Investigation.id == uuid.UUID(investigation_id), Investigation.workspace_id == report.workspace_id
    ))
    if not row:
        raise CannotMakeReport("The investigation no longer exists.")
    dataset = await check_investigation(db, row)
    r, asked = row.result or {}, (row.params or {}).get("question")
    scope, head = r["scope"], r["headline"]
    until = (await dashboard_service.data_dates(db, [dataset.id], dataset.workspace_id)).get(dataset.id)

    def fmt(value: float | None, *, signed: bool = False) -> str:
        return format_value(value, scope["format"], scope["currency"], signed=signed)

    ended = _utc(row.completed_at)
    # How far the data goes is only known for the newest load. For an older one, when it was loaded is.
    loaded = share_service.data_loaded_at(r, row.steps, dataset.last_refreshed)
    if not loaded or loaded != _utc(dataset.last_refreshed):
        until = loaded.isoformat() if loaded else None
    label, meaning = VERDICTS[r["verdict"]]
    found = r.get("alternatives")
    # The same split as components/investigation/write-up.tsx. A receipt with a link to it is always printed.
    cited = _cited(r, found)
    also = [e for e in r["evidence"] if e.get("used") is False and e["id"] not in cited]
    return "investigation.html", {
        "dataset_name": dataset.name,
        "asked": asked if asked and asked != r["story"]["headline"] else None,
        "when": _day(ended) if ended else "",
        "data_date": _data_date(until),
        "scope": scope, "story": r["story"],
        "outcome": row.outcome,
        "outcome_note": await _outcome_note(db, row),
        "verdict": {"key": r["verdict"], "label": label, "meaning": meaning},
        "figures": [
            {"label": scope["baseline"]["label"], "value": fmt(head["baseline"])},
            {"label": scope["current"]["label"], "value": fmt(head["current"])},
            {"label": "Change", "value": fmt(head["change"], signed=True)},
            {"label": "Percent", "value": "no earlier figure" if head["change_pct"] is None else _percent(head["change_pct"])},
        ],
        "columns": _columns_up_to(r),
        "splits": [_split(r, s) for s in [*r["drivers"][:1], *r["drill"]]],
        "checks": [{**c, "mark": MARKS.get(c["status"], MARKS["unknown"])} for c in r["checks"]],
        "clean": sum(c["status"] == "pass" for c in r["checks"]),
        "other": found and {
            **found,
            "rows": [{
                **{k: found["choices"][k][w[k]] for k in ("baseline", "records", "basis")},
                "change": _percent(w["change_pct"]), "agrees": w["agrees"], "evidence": w["evidence"],
            } for w in found["ways"]],
        },
        "receipts": [_receipt(e) for e in r["evidence"] if e not in also],
        "also": [{"id": e["id"], "title": e["title"]} for e in also],
    }


def _utc(moment: datetime | None) -> datetime | None:
    return moment.replace(tzinfo=UTC) if moment and not moment.tzinfo else moment


# ── Printing ──────────────────────────────────────────────────────────


def _printer() -> Any:
    try:
        from weasyprint import HTML  # type: ignore
    except (ImportError, OSError) as exc:  # OSError: the package is there, and Pango is not
        raise CannotMakeReport("PDFs cannot be made on this server yet.") from exc
    return HTML


async def _print(html_class: Any, page: str) -> bytes:
    async with heavy_work():
        return await asyncio.to_thread(lambda: html_class(string=page, base_url=f"{TEMPLATES_DIR}/").write_pdf())


async def generate_report(db: AsyncSession, report: Report) -> str:
    """Make the PDF, store it, and return its storage key."""
    html_class = await asyncio.to_thread(_printer)
    template, ctx = await _investigation_page(db, report, report.options["investigation_id"])
    await db.commit()  # hands the connection back while it prints
    page = _env.get_template(template).render(name=report.name, **ctx)
    # Shielded: a thread cannot be stopped, so its turn must last until it really ends.
    body = await asyncio.shield(_print(html_class, page))
    return await storage_service.upload_bytes(
        body=body, filename="report.pdf", workspace_id=report.workspace_id,
        prefix="reports", content_type="application/pdf",
    )


def file_name(name: str) -> str:
    """What the download is called."""
    return f"{re.sub(r'[^\w.-]+', ' ', name).strip(' .')[:120] or 'Investigation'}.pdf"
