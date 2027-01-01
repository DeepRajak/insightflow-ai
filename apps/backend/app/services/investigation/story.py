"""Turn an investigation's findings into something a person can read.

The finding itself is always written by rules from the numbers. A language model
may add what its own further queries turned up and suggest what to check next,
but only if every figure traces back to the evidence and nothing claims a cause.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from typing import Any

from app.services.ai.base import LLMRequest
from app.services.ai.belongs import SENTENCES, check_sentences
from app.services.ai.router import complete_with_failover
from app.services.evidence import _MONTHS, Table, check_text, tidy_figures, unsupported
from app.services.investigation.engine import checks_that_can_lower
from app.services.profile import format_value, humanise, period_label
from app.utils.text import plural

logger = logging.getLogger(__name__)

_CAUSAL = re.compile(
    r"\b(caus(?:e|ed|es|ing)|because of|due to|driven by|thanks to|resulted from|led to|owing to|drove|drives|driving)\b",
    re.IGNORECASE,
)

# Sentences that compare a day with a day inside a weekly finding, see `_compares_less`.
_DATE = (
    rf"(?:\d{{4}}-\d\d-\d\d|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b(?:,?\s+\d{{4}})?"
    rf"|\b(?:{_MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s+\d{{4}})?)"
)
_WEEKDAY = r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b"
_WEEK_OF = rf"\bweeks?\s+(?:of|from|beginning|starting|ending)\s+(?:on\s+)?{_DATE}"
_DAYS = rf"{_DATE}|{_WEEKDAY}|\bday\s+(?:before|earlier|after)\b|\b(?:previous|next|same)\s+day\b"
_WEEKS = rf"{_WEEK_OF}|\bweek\s+(?:before|earlier|after)\b|\b(?:previous|next|first|last)\s+week\b"
_SHORTER = {"week": re.compile(_DAYS, re.IGNORECASE), "month": re.compile(f"{_WEEKS}|{_DAYS}", re.IGNORECASE)}
_FROM_TO = re.compile(rf"\b(?:from|between)\s+({_DATE})\s+(?:to|until|through|and)\s+({_DATE})", re.IGNORECASE)
_BEGINS_OR_ENDS = re.compile(
    rf"\b(?:since|from|until|before|after|(?:began|started|stopped|ended)\s+on)\s+(?:{_DATE}|{_WEEKDAY})", re.IGNORECASE
)
_COMPARES = re.compile(r"\b(?:against|compared|versus|vs|than|fell|rose|dropped|jumped|went|down|up)\b", re.IGNORECASE)

_ADDITIONS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "evidence"],
            },
        },
        "next_steps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["findings", "next_steps"],
}

_ADDITIONS_SYSTEM = """An investigation into a business figure is already written up. You add two things.

findings: what the further_queries show that the write-up does not already say. One entry per
query worth mentioning, at most 2, each one plain sentence that names the segment and gives
the figures. List the evidence id it uses. Leave out any query that shows nothing new.
Example: "In the North, Pro Kit went to 41 customers in the week of 2 Mar 2026, against 118 in
the week before."

next_steps: 2 or 3 things a person should do or ask outside this data, naming the segment and
date. Example: "Ask the North warehouse whether Pro Kit was in stock from 3 March." Never
suggest another split or query of the same data.

- Compare the whole period with the whole period before it. One day against another day, or any
  other part of a period, is noise: leave such a query out.
- Use only figures from the material, with thousands separators and without a needless ".0". Each
  one is checked and your text is rejected if a figure is not there. Do not work out new
  percentages. Write dates like 15 Dec 2026.
- The data shows where a change sits, not what caused it. Never write caused, due to, because
  of, drove, driven by or led to.
- No markdown and no exclamation marks."""

_FOLLOWUP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "queries": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"question": {"type": "string"}, "sql": {"type": "string"}},
                "required": ["question", "sql"],
            },
        }
    },
    "required": ["queries"],
}

_FOLLOWUP_SYSTEM = """An investigation has found where a change sits. Choose up to 3 further
queries on the same table that would tell the owner something new about it: whether it
affected all customers or a few, whether price or quantity moved, whether another segment
gained what this one lost. Do not repeat a split already done.

Each query is one DuckDB SELECT on the table data, column names in double quotes, at most
12 rows, with short readable aliases. Compare the two whole periods in the same result. Never
compare single days, or other parts of a period, with each other: that is mostly noise.
Write question as a plain question, at most 12 words, without the words drove or caused.
Return an empty list if nothing useful is left to ask."""


# A part can be a little over the whole and still be nearly all of it. Beyond this it is more than all.
MORE_THAN_ALL = 100.5
NEARLY_ALL = 97
_NUMBERS = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten")


def _money(result: dict[str, Any], value: float | None, *, signed: bool = False) -> str:
    scope = result["scope"]
    return format_value(value, scope["format"], scope["currency"], signed=signed)


def _share(share: float | None) -> str:
    if share is None:
        return "part of the change"
    if share >= NEARLY_ALL:
        return "practically all of the change"
    return f"{share:.0f}% of the change"


def _own_story(result: dict[str, Any]) -> bool:
    """The finding is about one place, and the total says nothing of it: it is ordinary, or went the other way."""
    path, place = result["path"], result.get("place")
    if not path or not place:
        return False
    total_is_news = any(c["id"] == "variation" and c["status"] == "pass" for c in result["checks"])
    return not total_is_news or (path[0]["share"] or 0) <= 0


def were(label: str) -> str:
    """"Revenue was", "Rides were", "Average rides was"."""
    last = label.split()[-1].lower()
    one = label.lower().startswith(("average", "number", "share", "count")) or last.endswith(("ss", "us", "is"))
    return "were" if last.endswith("s") and not one else "was"


def _how_many(names: list[str], column: str) -> str:
    one = humanise(column).lower()
    return plural(len(names), one, one if one.endswith("s") else re.sub(r"(?<![aeiou])y$", "ie", one) + "s")


def what_stopped(searched: dict[str, Any] | None, period: str) -> str:
    """Every segment with nothing at all where there always was something."""
    return " ".join(
        f"{_how_many(names, column)} fell to zero in {period}: {', '.join(names[:3])}"
        + (f" and {len(names) - 3} more." if len(names) > 3 else ".")
        for column, gone in ((searched or {}).get("stopped") or {}).items() if (names := gone["segments"])
    )


def _mix_moved(result: dict[str, Any]) -> dict[str, Any] | None:
    """For an average: the segment whose share of the records changed, when that did more than any average in it."""
    if result["scope"].get("kind") != "ratio" or not result["path"]:
        return None
    split = next((d for d in result["drivers"] if d["dimension"] == result["path"][0]["dimension"]), None)
    top = next((s for s in split["segments"] if s["segment"] == result["path"][0]["segment"]), None) if split else None
    if not split or not top or "mix_effect" not in top:
        return None
    mix, own = (sum(s[k] for s in split["segments"]) for k in ("mix_effect", "rate_effect"))
    return top if abs(mix) > 1.5 * abs(own) else None


def _per_day(result: dict[str, Any]) -> str:
    """Said in the title when a shorter month makes or hides the change."""
    per_day = result["headline"].get("per_day_pct")
    if per_day is None:
        return ""
    return f", but {'rose' if per_day > 0 else 'fell'} {abs(per_day):.1f}% per day" if per_day * result["headline"]["change"] < 0 \
        else f", and only {abs(per_day):.1f}% per day"


def _biggest_part(result: dict[str, Any], part: dict[str, Any]) -> str:
    name, money = part["segment"], _money(result, part["contribution"], signed=True)
    if part["share"] is None or part["share"] <= MORE_THAN_ALL:
        return f"{name} accounts for {_share(part['share'])} ({money})."
    up = part["contribution"] > 0
    if result["scope"].get("kind") == "ratio":  # an area's part in an average is not how far it moved itself
        return f"{name} moved it by {money}, more than the whole change, because other areas pulled the other way."
    return (
        f"{name} {'rose' if up else 'fell'} by more than the total did ({money}), "
        f"because other areas {'fell' if up else 'rose'}."
    )


def plain_story(result: dict[str, Any]) -> dict[str, Any]:
    """The version built only from numbers. Always available, always traceable."""
    scope, head = result["scope"], result["headline"]
    metric, now, then = scope["metric_label"], scope["current"]["phrase"], scope["baseline"]["phrase"]
    if result["verdict"] == "flat":
        return {
            "headline": f"{metric} did not change in {now}",
            "paragraphs": [{
                "text": f"{metric} {were(metric)} {_money(result, head['current'])} in {now}, the same as in {then}.",
                "evidence": [head["evidence"]],
            }],
            "next_steps": [], "written_by": "rules",
        }

    verb = "rose" if head["direction"] == "up" else "fell"
    pct = f"{abs(head['change_pct']):.1f}%" if head["change_pct"] is not None else None
    path = result["path"]
    where = " / ".join(str(p["segment"]) for p in path)
    title = f"{metric} {verb}{f' {pct}' if pct else ''} in {now}"
    if where:
        share = path[-1]["share"]
        more = "moved it by more than the whole change" if scope.get("kind") == "ratio" else f"{verb} by more than the total"
        title += (
            f". {where} {more}." if share > MORE_THAN_ALL
            else f", nearly all of it in {where}" if share >= NEARLY_ALL
            else f", mostly in {where}" if share >= 50
            else f", with the largest part in {where}"
        )
    own, mix = _own_story(result), _mix_moved(result)
    searched = result.get("searched") or {}
    # Nine stations that closed are bigger news than the one their passengers went to.
    largest = max(
        ((c, g) for c, g in (searched.get("stopped") or {}).items()
         if len(g["segments"]) > 1 and g["previous"] > abs((result.get("place") or head)["current"] - (result.get("place") or head)["baseline"])),
        key=lambda g: g[1]["previous"], default=None,
    )
    if mix:
        title = f"{metric} {verb}{f' {pct}' if pct else ''} in {now}, mostly from a change of mix in {path[0]['label'].lower()}"
    if own:
        place = result["place"]
        moved = "rose" if place["current"] > place["baseline"] else "fell"
        by = f" {abs(place['change_pct']):.0f}%" if place["change_pct"] is not None else ""
        title = f"{metric} in {where} {moved}{by} in {now}. The total hides it."
    if largest:
        column, gone = largest
        title = f"{metric} fell to zero in {_how_many(gone['segments'], column)} in {now}"
    elif not own and _per_day(result):
        title = f"{metric} {verb}{f' {pct}' if pct else ''} in {now}{_per_day(result)}"
    if result["verdict"] == "noise":
        title = f"{metric} {verb}{f' {pct}' if pct else ''} in {now}, which may be ordinary variation"

    paragraphs = [{
        "text": (
            f"{metric} {were(metric)} {_money(result, head['current'])} in {now}, against "
            f"{_money(result, head['baseline'])} in {then}. That is a change of "
            f"{_money(result, head['change'], signed=True)}"
            + (f", or {head['change_pct']:+.1f}%." if pct else ".")
        ),
        "evidence": [head["evidence"]],
    }]
    if stopped := what_stopped(searched, now):
        paragraphs.append({"text": stopped, "evidence": [searched["evidence"]]})
    if own:
        place = result["place"]
        paragraphs.append({
            "text": (
                f"{where} went from {_money(result, place['baseline'])} to {_money(result, place['current'])}. "
                f"Its own earlier {scope['grain']}s point to about {_money(result, place['expected'])}."
            ),
            "evidence": [(result["drill"] if len(path) > 1 else result["drivers"])[0]["evidence"], place["evidence"]],
        })
    elif mix:
        split = next(d for d in result["drivers"] if d["dimension"] == path[0]["dimension"])
        paragraphs.append({
            "text": (
                f"{mix['segment']} went from {100 * mix['weight']:.0f}% of the records to {100 * mix['weight_now']:.0f}%. "
                f"Its own average went from {_money(result, mix['baseline'])} to {_money(result, mix['current'])}. "
                "So this is more about which records there were than about any of them changing."
            ) if mix["baseline"] is not None and mix["current"] is not None else (
                f"{mix['segment']} went from {100 * mix['weight']:.0f}% of the records to {100 * mix['weight_now']:.0f}%."
            ),
            "evidence": [split["evidence"]],
        })
    elif path:
        first = path[0]
        text = _biggest_part(result, first)
        ids = [d["evidence"] for d in result["drivers"] if d["dimension"] == first["dimension"]]
        if len(path) > 1:
            second = path[1]
            text += (
                f" Within {first['segment']}, {second['segment']} accounts for "
                f"{_money(result, second['contribution'], signed=True)}."
            )
            ids += [d["evidence"] for d in result["drill"] if d["dimension"] == second["dimension"]]
        paragraphs.append({"text": text, "evidence": ids})
    elif not scope.get("adds_up", True):
        paragraphs.append({
            "text": (
                f"{metric} counts each item once, and one item can appear in several segments, "
                "so this change cannot be shared out between them."
            ),
            "evidence": [head["evidence"]],
        })
    elif result["drivers"]:
        names = " or ".join(d["label"].lower() for d in result["drivers"][:3])
        paragraphs.append({
            "text": (
                f"No single {names} is outside its own usual range"
                + (f", except {one['segment']}, and there one record of {_money(result, one['value'])} on {one['day']} makes the difference"
                   if (one := searched["one_record"]) else "")
                + f". {searched['compared']} places were compared."
                if searched else f"The change is spread out. No single {names} stands out as carrying most of it."
            ),
            "evidence": [searched["evidence"], *([one["evidence"]] if one else [])] if searched
            else [d["evidence"] for d in result["drivers"][:3]],
        })
    parts = result["components"]
    if (also := searched.get("also")) and (also["current"] or not searched["stopped"]):  # one that stopped is listed already
        paragraphs.append({
            "text": (
                f"{also['segment']} moved the other way, from {_money(result, also['baseline'])} to "
                f"{_money(result, also['current'])}. That is outside its own usual range too."
            ),
            "evidence": [searched["evidence"]],
        })
    if parts and head["change"] and not own and not _per_day(result):  # a shorter month has fewer records anyway
        volume = parts["volume_effect"] / head["change"]
        if volume >= 0.7 or volume <= 0.3:
            fewer = "fewer" if parts["current_records"] < parts["baseline_records"] else "more"
            before, after = f"{parts['baseline_records']:,.0f}", f"{parts['current_records']:,.0f}"
            text = (
                f"The number of records {f'stayed at {after}' if before == after else f'moved from {before} to {after}'}, while the average per record went from "
                f"{_money(result, parts['baseline_average'])} to {_money(result, parts['current_average'])}. "
            )
            text += f"So this is mainly about {fewer} records." if volume >= 0.7 else \
                "So this is mainly about the size of each record, not how many there were."
            paragraphs.append({"text": text, "evidence": [parts["evidence"]]})
    warned = [
        c for c in result["checks"] if c["status"] == "warn" or (c["id"] == "variation" and c["status"] == "unknown")
    ]
    if warned:
        paragraphs.append({
            "text": "Read this with care. " + " ".join(f"{c['title']} {c['detail']}" for c in warned),
            "evidence": [c["evidence"] for c in warned if c["evidence"]],
        })
    elif result["checks"]:
        counted = [c for c in result["checks"] if checks_that_can_lower([c])]
        unknown = [c for c in result["checks"] if c["status"] == "unknown"]
        could = len(counted)
        said = [
            "No check that could lower its grade was possible on this data." if not could
            else "One check could have lowered its grade. It did not." if could == 1
            else f"{_NUMBERS[could] if could < len(_NUMBERS) else could} checks could have lowered its grade. None did.",
            *[f"{c['title']} {c['detail']}" for c in unknown],
        ]
        paragraphs.append({
            "text": " ".join(said),
            "evidence": [c["evidence"] for c in [*counted, *unknown] if c["evidence"]],
        })

    steps = [f"Ask whether {largest[1]['segments'][0]} and the others closed, or only stopped being recorded."] if largest else []
    if where:
        steps.append(
            f"Ask why {mix['segment']} made up {'more' if mix['weight_now'] > mix['weight'] else 'less'} of the records in {now}."
            if mix else f"Ask what changed for {where} in {now}, or whether it was recorded differently."
        )
    if any(c["id"] in ("coverage", "blanks", "arrived", "renamed") for c in warned):
        steps.append("Confirm the data for this period arrived in full before acting on it.")
    if any(c["id"] == "variation" for c in warned):
        steps.append(f"Wait for one more {scope['grain']} before treating this as a real change.")
    return {"headline": title, "paragraphs": paragraphs, "next_steps": steps, "written_by": "rules"}


def _as_date(text: str) -> date | None:
    """A date the way models write it. Without a year any will do: only distances are measured."""
    if re.match(r"\d{4}-", text):
        return date.fromisoformat(text)
    day, month, year = re.search(r"\d{1,2}", text), re.search(_MONTHS, text, re.IGNORECASE), re.search(r"\d{4}", text)
    return datetime.strptime(f"{day[0]} {month[0][:3]} {year[0] if year else 2024}", "%d %b %Y").date()  # type: ignore[index]


def _compares_less(grain: str, text: str) -> bool:
    """Whether a sentence compares days, or other stretches shorter than the finding's own. That is noise."""
    if grain not in _SHORTER:
        return False

    def whole(m: re.Match[str]) -> str:
        try:
            days = (_as_date(m[2]) - _as_date(m[1])).days + 1  # type: ignore[operator]
        except ValueError:
            return m[0]
        return "" if days >= (7 if grain == "week" else 28) else m[0]

    text = _FROM_TO.sub(whole, text)
    if grain == "week":
        text = re.sub(_WEEK_OF, "", text, flags=re.IGNORECASE)
    short = _SHORTER[grain].findall(_BEGINS_OR_ENDS.sub("", text))
    return len(short) > 1 or bool(short and _COMPARES.search(text))


_PLAIN = (
    r"(?<![\w-])(?P<day>\d{4}-\d\d-\d\d)(?:[T ]00:00(?::00)?)?(?![\w-])"
    r"|(?<![\w.,/])(?<!\w-)(?P<number>\d[\d,]*\.\d+)"
    r"(?!\d|[\w/-]|[.,]\d|\s?%|\s?(?:percent|pp|x|times|k|m|bn|million|billion|thousand)\b)"
)


def _in_site_style(text: str, result: dict[str, Any]) -> str:
    """2026-12-15 becomes 15 Dec 2026 and 129.0 becomes 129. Names from the data are left as they are."""
    names = {
        v for e in result["evidence"] for row in e["rows"] for v in row
        if isinstance(v, str) and v in text and re.search(r"\d", v) and re.search(r"[^\W\d]", v)
        and not re.match(r"\d{4}-\d\d-\d\dT", v)
    }

    def show(m: re.Match[str]) -> str:
        if m["day"]:
            try:
                return period_label(date.fromisoformat(m["day"]), "day")
            except ValueError:
                return m[0]
        if m["number"]:
            value = float(m["number"].replace(",", ""))
            return m[0] if 0 < value < 0.01 else format_value(value)
        return m[0]

    pattern = "|".join([*map(re.escape, sorted(names, key=len, reverse=True)), _PLAIN])
    return tidy_figures(re.sub(pattern, show, text))


def _material(result: dict[str, Any], question: str | None) -> str:
    """The findings, compact, with every figure already formatted and rounded."""
    head = result["headline"]

    def segments(split: dict[str, Any], share_key: str) -> list[str]:
        return [
            f"{s['segment']}: {_money(result, s['baseline'])} to {_money(result, s['current'])}, "
            f"contributes {_money(result, s['contribution'], signed=True)}"
            + (f" ({s[share_key]:.0f}% of the change)" if s.get(share_key) is not None else "")
            for s in split["segments"][:5]
        ]

    data = {
        "question": question,
        "verdict": result["verdict"],
        "measure": result["scope"]["metric_label"],
        "period": result["scope"]["current"]["label"],
        "compared_with": result["scope"]["baseline"]["label"],
        "change": {
            "from": _money(result, head["baseline"]), "to": _money(result, head["current"]),
            "difference": _money(result, head["change"], signed=True),
            "percent": f"{head['change_pct']:+.1f}%" if head["change_pct"] is not None else None,
            "evidence": head["evidence"],
        },
        "splits": [
            {"by": d["label"], "evidence": d["evidence"], "segments": segments(d, "share")}
            for d in result["drivers"][:3]
        ],
        "inside_the_biggest_segment": [
            {
                "within": " / ".join(w["segment"] for w in d["within"]), "by": d["label"],
                "evidence": d["evidence"], "segments": segments(d, "share_of_total"),
            }
            for d in result["drill"]
        ],
        "volume_and_value": result["components"],
        "checks": [
            {"question": c["title"], "result": c["status"], "detail": c["detail"], "evidence": c["evidence"]}
            for c in result["checks"]
        ],
        "further_queries": [
            {"question": e["title"], "evidence": e["id"], "columns": e["columns"], "rows": e["rows"][:12]}
            for e in result["evidence"] if e.get("followup")
        ],
    }
    return json.dumps(data, default=str)


_FIGURE = re.compile(r"[-+]?\d[\d,]*\.?\d*(%?)")


def _figures_in_checks(checks: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    """Plain numbers and percentages the checks quote. They were computed there and are safe to repeat."""
    plain, percents = [], []
    for m in _FIGURE.finditer(" ".join(c["detail"] for c in checks)):
        number = float(re.sub(r"[^\d.]", "", m.group()).rstrip(".") or 0)
        (percents if m.group(1) else plain).append(number)
    return plain, percents


def _two_columns(plain: list[Any], percents: list[Any], name: str) -> list[Table]:
    return [
        Table([column], [[v] for v in some if v is not None], name, derive=False)
        for column, some in (("value", plain), ("share_pct", percents))
    ]


def _allowed_tables(result: dict[str, Any]) -> list[Table]:
    """Figures the write-up may use: exactly what the queries returned and what was derived here."""
    tables = [
        Table(e["columns"], e["rows"], e["id"], derive=False) for e in result["evidence"] if e.get("used") is not False
    ]
    head = result["headline"]
    percents = [head["change_pct"]]
    values = [head["current"], head["baseline"], head["change"]]
    for split in (*result["drivers"], *result["drill"]):
        for s in split["segments"]:
            percents += [s.get("share"), s.get("share_of_total"), s.get("change_pct")]
            percents += [100 * s[k] for k in ("weight", "weight_now") if k in s]
            values += [s["contribution"], s["change"]]
    if result["components"]:
        values += [v for k, v in result["components"].items() if k != "evidence"]
    quoted, quoted_percents = _figures_in_checks(result["checks"])
    return tables + _two_columns(values + quoted, percents + quoted_percents, "findings")


def review(story: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """Return what is wrong with written text. An empty list means publish it."""
    tables = _allowed_tables(result)
    said = " ".join([story.get("headline", ""), *[p["text"] for p in story["paragraphs"]]])
    text = " ".join([said, *story.get("next_steps", [])])
    problems = [f"{f} is not in the evidence" for f in unsupported(check_text(text, tables))]
    problems += [f'"{m.group()}" claims a cause' for m in _CAUSAL.finditer(said)]
    return problems


def _parts(result: dict[str, Any]) -> list[Table]:
    """What was worked out here about each part of the business, beside the name of that part."""
    tables = [
        Table(
            ["part", "before", "now", "change", "contribution", "change_pct", "share_pct", "share_of_total_pct",
             "records_before_pct", "records_now_pct"],
            [[str(s["segment"]), s["baseline"], s["current"], s["change"], s["contribution"], s.get("change_pct"),
              s.get("share"), s.get("share_of_total"), *[100 * s[k] if k in s else None for k in ("weight", "weight_now")]]
             for s in split["segments"]],
            f"by {split['label'].lower()}", derive=False,
        )
        for split in (*result["drivers"], *result["drill"])
    ]
    plain, _ = _figures_in_checks([c for c in result["checks"] if c["id"] == "segment"])
    if plain and result["path"]:
        columns = ["part", *[f"figure {i}" for i in range(len(plain))]]
        tables.append(Table(columns, [[str(result["path"][-1]["segment"]), *plain]], "its own range", derive=False))
    return tables


def _the_whole(result: dict[str, Any]) -> list[Table]:
    """Figures about the measure as a whole."""
    head, parts = result["headline"], result["components"] or {}
    plain, percents = _figures_in_checks([c for c in result["checks"] if c["id"] != "segment"])
    values = [head["current"], head["baseline"], head["change"], *[v for k, v in parts.items() if k != "evidence"]]
    return _two_columns(values + plain, [head["change_pct"], *percents], "the total")


_SAYS_TOTAL = re.compile(r"\b(?:total|overall|altogether|all|whole)\b", re.IGNORECASE)
_BEFORE = {
    "previous": re.compile(
        r"(?:\b(?:in|during|on|for)\s+)?\b(?:(?:the|a)\s+(?:day|week|month)\s+(?:before|earlier)"
        r"|the\s+(?:previous|prior)\s+(?:day|week|month))\b", re.IGNORECASE),
    "year_ago": re.compile(r"(?:\b(?:in|during|on|for)\s+)?\b(?:the\s+year\s+before|a\s+year\s+(?:earlier|before))\b", re.IGNORECASE),
}


def misplaced(finding: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """What is wrong with the figures of one added sentence. Each must belong to the name beside it.

    It is held against the queries it cites, then against what was worked out here about the part
    it names, then against the total. "The week before" says which row as plainly as a date does,
    and "after 15 Dec" names none, so a sentence is right when it is right read either way.
    """
    scope = result["scope"]
    cited = [e for e in result["evidence"] if e["id"] in finding["evidence"]]
    cited = cited or [e for e in result["evidence"] if e.get("followup")]
    tables = [Table(e["columns"], e["rows"], e["id"]) for e in cited]
    parts, whole = _parts(result), _the_whole(result)
    names = {v for t in [*tables, *parts] for row in t.rows for v in row if isinstance(v, str) and len(v) > 1}

    def wrong(sentence: str) -> list[str]:
        named = [m.start() for n in names for m in re.finditer(rf"(?<!\w){re.escape(n)}(?!\w)", sentence)]
        about = [t for t in parts if any(re.search(rf"(?<!\w){re.escape(r[0])}(?!\w)", sentence) for r in t.rows)]
        right = {c.start for t in [*tables, *about] for c in check_sentences(sentence, [t]) if c.supported}
        right |= {
            c.start for c in check_text(sentence, whole)
            if c.supported and (_SAYS_TOTAL.search(sentence) or not any(at < c.start for at in named))
        }
        return [c.text for c in check_text(sentence, [*tables, *parts, *whole]) if c.start not in right]

    out = []
    known = _allowed_tables(result)
    for sentence in SENTENCES.split(finding["text"]):
        filled_in = _BEFORE[scope["compare_to"]].sub(f"in {scope['baseline']['phrase']}", sentence)
        readings = [sentence, filled_in, *[_BEGINS_OR_ENDS.sub("", s) for s in (sentence, filled_in)]]
        bad = min((wrong(s) for s in dict.fromkeys(readings)), key=len)
        nowhere = unsupported(check_text(sentence, known))
        out += [f"{f} is not in the evidence" if f in nowhere else f"{f} does not belong to the name beside it" for f in bad]
    return out


async def propose_followups(result: dict[str, Any], context: str, question: str | None) -> list[dict[str, str]]:
    scope = result["scope"]
    resp = await complete_with_failover(
        LLMRequest(
            system_prompt=_FOLLOWUP_SYSTEM,
            cacheable_prefix=context,
            user_prompt=(
                f"Date column: \"{scope['time_column']}\". Period: {scope['current']}. "
                f"Compared with: {scope['baseline']}.\nFINDINGS\n{_material(result, question)}"
            ),
            response_schema=_FOLLOWUP_SCHEMA,
            max_tokens=1500,
            effort="low",
        ),
        kind="investigation_followups",
    )
    queries = (resp.parsed or {}).get("queries", [])[:3]
    # The titles are shown to people, so they follow the same rule as the text.
    return [{**q, "question": _in_site_style(_CAUSAL.sub("moved with", q["question"]), result)} for q in queries]


async def write_story(result: dict[str, Any], question: str | None) -> dict[str, Any]:
    """The rule-written finding, plus the model's additions when they pass review.

    Marks the further queries that no sentence rests on as not used.
    """
    story = plain_story(result)
    further = [e for e in result["evidence"] if e.get("followup")]
    if further:
        story = await _with_additions(story, result, question)
    cited = {i for p in story["paragraphs"] for i in p["evidence"]}
    for e in further:
        e["used"] = e["id"] in cited
    return story


async def _with_additions(story: dict[str, Any], result: dict[str, Any], question: str | None) -> dict[str, Any]:
    material = f"WRITE-UP SO FAR\n{json.dumps(story)}\n\nMATERIAL\n{_material(result, question)}"
    known = {e["id"] for e in result["evidence"]}
    problems: list[str] = []
    for _ in range(2):
        prompt = material
        if problems:
            prompt += "\n\nYOUR LAST DRAFT WAS REJECTED: " + "; ".join(problems[:6])
        try:
            resp = await complete_with_failover(
                LLMRequest(
                    system_prompt=_ADDITIONS_SYSTEM, user_prompt=prompt,
                    response_schema=_ADDITIONS_SCHEMA, max_tokens=1200, effort="low",
                ),
                kind="investigation_story",
            )
        except Exception as exc:
            logger.warning("No additions to the write-up: %s", exc)
            return story
        draft = resp.parsed or {}
        findings = [
            f for f in draft.get("findings", [])
            if f["text"].strip() and not _compares_less(result["scope"]["grain"], f["text"])
        ][:2]
        steps = [s for s in draft.get("next_steps", []) if s.strip()][:3]
        problems = [p for f in findings for p in misplaced(f, result)]
        problems += [f'"{m.group()}" claims a cause' for f in findings for m in _CAUSAL.finditer(f["text"])]
        problems += review({"paragraphs": [], "next_steps": steps}, result)
        if not problems:
            added = [
                {"text": _in_site_style(f["text"].strip(), result), "source": "ai",
                 "evidence": [i for i in f["evidence"] if i in known]}
                for f in findings
            ]
            # The checks come last in the write-up, so additions go just before them.
            *body, checks = story["paragraphs"]
            return {
                **story, "paragraphs": [*body, *added, checks],
                "next_steps": [_in_site_style(s.strip(), result) for s in steps] or story["next_steps"],
                "written_by": resp.provider,
            }
        logger.info("Additions to the write-up rejected: %s", problems)
    return {**story, "rejected_draft": problems}
