"""Check the figures in someone's writing against a dataset, without telling the model what they are.

Every figure is blanked out first: "Revenue fell [F1 percent] in March". The model says what
belongs in each blank and writes a query for it. The query runs, and this code compares the
result with what was written. A model that never sees the number cannot lean towards it.

A sentence can often be read two ways, so the model may give a second reading. If only the
second one gives the figure as written, that is reported as "depends", not as a match.
"""
from __future__ import annotations

import logging
import math
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.services import query_service
from app.services.ai.base import LLMRequest
from app.services.ai.router import complete_with_failover
from app.services.evidence import Claim, extract_claims
from app.services.query_service import DataUnavailable, QueryError

logger = logging.getLogger(__name__)

MAX_FIGURES = 60
_PER_CALL = 8  # the accuracy page was measured with this many: measure again before raising it
_CHUNK_CHARS = 3000
_GIVE_UP_AFTER = 2  # calls in a row without an answer
_TIME_LIMIT = 4 * 60  # seconds, after which the rest is left open and what there is gets shown

_DOWN = re.compile(
    r"\b(down|fell|falls?|fallen|falling|drop\w*|declin\w+|decreas\w+|lost|lower|shrank|shrunk|reduc\w+|less|fewer|slipp?\w*)\b", re.I
)
# "Fell more than 12%": how exact the figure is, not which way it went.
_BOUND = re.compile(r"\b(?:more|less|fewer|higher|lower)\s+than\s*$", re.I)
# Attached to the figure. "Revenue - 12%" is a dash and "5-10%" a range.
_SIGN = re.compile(r"(?<![\w%.,)])[$€£¥₹]?([-−+])$")
_POINTS = re.compile(r"(?:pp|points?)$", re.I)
_UP = re.compile(r"\b(up|rose|rises?|risen|rising|grew|grow\w*|increas\w+|gain\w*|higher|climb\w*|jump\w*|more|extra)\b", re.I)

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "figures": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "reason": {"type": "string"},
                    "readings": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "meaning": {"type": "string"},
                                "compare": {"type": "string", "enum": ["none", "percent_change", "difference"]},
                                "sql": {"type": "string"},
                                "earlier_sql": {"type": "string"},
                            },
                            "required": ["meaning", "compare", "sql", "earlier_sql"],
                        },
                    },
                },
                "required": ["id", "reason", "readings"],
            },
        }
    },
    "required": ["figures"],
}

SYSTEM = """Someone wrote a text about the table below. Its figures have been blanked out, for
example [F1 percent]. For each blank asked for, write a DuckDB query that works out what belongs there.
You will not be told what was written. Do not guess a value: only write the query.

Each query
- reads the table named data, is one SELECT or WITH statement, and returns exactly one row with
  one number. Put column names in double quotes. Use only the columns listed.
- returns percent blanks as 12.5 for 12.5%, never 0.125. "times" blanks return a multiple such as 3.0.
  "points" blanks are percentage points, the difference between two percentages: return those two.
  Money and plain blanks return the full number, never thousands or millions.
- does not round.
- uses a term's definition when it appears under MEASURES or BUSINESS RULES.
- takes the period from the text around the blank, or from the start of the document. If the text says
  only "last month" or nothing at all, use the latest period in the data that has finished.

Each reading
- meaning: what the query works out, in one plain sentence with the period named. No column names.
- compare: "none" when the blank is an amount or a share. Then sql returns it and earlier_sql is "".
  When the blank is how much something changed, do not work out the change yourself. sql returns the
  level in the later period and earlier_sql the same level in the earlier one, and the change is taken
  for you: "percent_change" for a change in percent, "difference" for a change in units, money or points.
- Give the most natural reading first. Add a second only when a careful reader could honestly take the
  sentence another way. Never more than two.

Leave readings empty when the table cannot settle it: forecasts, targets, other companies, reasons, or
columns that are not there. Then say what is missing in reason, in one short sentence. Otherwise reason is ""."""


class CheckerUnavailable(Exception):
    """No model answered, so nothing could be checked."""


def _unit(c: Claim) -> str:
    if _POINTS.search(c.text):
        return " points"
    if c.percent:
        return " percent"
    if c.multiple:
        return " times"
    return " money" if c.currency else ""


def blank_out(text: str, claims: list[Claim]) -> tuple[str, list[int]]:
    """Replace each figure by its label. Also returns where each label starts in the new text."""
    out, at, places = [], 0, []
    length = 0
    for i, c in enumerate(claims, 1):
        before = text[at : c.start]
        out.append(before)
        length += len(before)
        places.append(length)
        label = f"[F{i}{_unit(c)}]"
        out.append(label)
        length += len(label)
        at = c.end
    out.append(text[at:])
    return "".join(out), places


def _sentence(text: str, start: int, end: int) -> str:
    """The sentence or line around a figure."""
    left = max((m.end() for m in re.finditer(r"[.!?]\s+|\n", text[:start])), default=0)
    right = re.search(r"[.!?](\s|$)|\n", text[end:])
    return text[left : end + right.start() + 1 if right else len(text)].strip()


def _sign(text: str, claim: Claim) -> int:
    """-1 for a minus written in front of the figure, 1 for a plus, 0 for neither."""
    m = _SIGN.search(text[: claim.start])
    return 0 if not m else 1 if m[1] == "+" else -1


def direction(text: str, claim: Claim) -> int:
    """-1 if the writer says it went down, 1 for up, 0 if they do not say."""
    if sign := _sign(text, claim):
        return sign
    before = re.split(r"[.!?;\n]|, (?:and|while|but)\b", text[max(0, claim.start - 60) : claim.start])[-1]
    before = _BOUND.sub("", before)
    after = re.split(r"[.!?;,\n]", text[claim.end : claim.end + 25])[0]
    words = [(m.end(), -1) for m in _DOWN.finditer(before)] + [(m.end(), 1) for m in _UP.finditer(before)]
    if words:
        return max(words)[1]
    words = [(m.start(), -1) for m in _DOWN.finditer(after)] + [(m.start(), 1) for m in _UP.finditer(after)]
    return min(words)[1] if words else 0


def agrees(text: str, claim: Claim, value: float, is_change: bool) -> bool:
    """Is this the figure that was written, as precisely as it was written?"""
    said = direction(text, claim) if is_change else _sign(text, claim)
    if said and value and math.copysign(1, value) != said:
        return False
    return abs(abs(value) - claim.value) <= claim.tolerance


async def _value(dataset: Any, sql: str) -> float:
    res = await query_service.run_untrusted_sql(dataset, sql, max_rows=2)
    if len(res.rows) != 1 or len(res.columns) != 1:
        raise QueryError("The query must return exactly one row with one number.")
    value = res.rows[0][0]
    if value is None:
        raise QueryError("The query returned no value. Check the filter values and the dates.")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise QueryError("The query must return a number.")
    return float(value)


# The model says which two levels to compare. Which way round, and the arithmetic, is decided here:
# asked for a change it sometimes works out "the decrease", which is above zero when a number fell.
_CHANGE = {
    "percent_change": "SELECT 100.0 * (later - earlier) / ABS(earlier) AS change_pct\nFROM (SELECT\n  ({later}) AS later,\n  ({earlier}) AS earlier)",
    "difference": "SELECT later - earlier AS change\nFROM (SELECT\n  ({later}) AS later,\n  ({earlier}) AS earlier)",
}


def _batches(places: list[int], wanted: list[int]) -> list[list[int]]:
    """Figures that are close together are looked at together, because they share a context."""
    out: list[list[int]] = []
    for i in wanted:
        if out and len(out[-1]) < _PER_CALL and places[i] - places[out[-1][0]] < _CHUNK_CHARS:
            out[-1].append(i)
        else:
            out.append([i])
    return out


async def _ask(context: str, blanked: str, places: list[int], batch: list[int], problems: dict[int, str]) -> dict[int, dict[str, Any]]:
    start = max(0, places[batch[0]] - 600)
    end = min(len(blanked), places[batch[-1]] + 400)
    prompt = ""
    if start > 0:
        prompt += f"START OF THE DOCUMENT\n{blanked[:400]}\n\n"
    prompt += f"TEXT\n{blanked[start:end]}\n\nWrite queries for: {', '.join(f'F{i + 1}' for i in batch)}"
    if problems:
        prompt += "\n\nTHESE DID NOT WORK. Correct them.\n" + "\n".join(f"F{i + 1}: {p}" for i, p in problems.items())
    resp = await complete_with_failover(
        LLMRequest(
            system_prompt=SYSTEM, user_prompt=prompt, cacheable_prefix=context,
            response_schema=SCHEMA, max_tokens=4000, effort="low",
        ),
        kind="document_check",
    )
    found: dict[int, dict[str, Any]] = {}
    for item in (resp.parsed or {}).get("figures", []):
        m = re.search(r"\d+", str(item.get("id", "")))
        index = int(m.group()) - 1 if m else -1
        if index in batch:
            found[index] = item
    return found


async def _settle(dataset: Any, text: str, claim: Claim, item: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Run the readings and compare. Returns (verdict, what to fix if no query ran)."""
    readings: list[dict[str, Any]] = []
    problem = None
    for r in (item.get("readings") or [])[:2]:
        sql = str(r.get("sql") or "").strip().rstrip(";").strip()
        if not sql:
            continue
        compare = r.get("compare")
        change = compare in _CHANGE
        if change:
            earlier = str(r.get("earlier_sql") or "").strip().rstrip(";").strip()
            if not earlier:
                problem = problem or f"SQL: {sql}\nError: earlier_sql is empty, so there is nothing to compare with."
                break
            if _POINTS.search(claim.text):
                compare = "difference"  # from 20% to 23% is 3 points, whatever the model called it
            sql = _CHANGE[compare].format(later=sql, earlier=earlier)
        try:
            value = await _value(dataset, sql)
        except DataUnavailable:
            raise  # nothing is wrong with the query, so asking for another one would not help
        except QueryError as exc:
            problem = problem or f"SQL: {sql}\nError: {str(exc).splitlines()[0][:300]}"
            if not readings:
                break  # judging by the second reading alone would hide that the first never ran
            continue
        readings.append({
            "meaning": str(r.get("meaning") or "")[:300], "sql": sql, "value": value, "is_change": change,
            "agrees": agrees(text, claim, value, change),
        })
    if not readings:
        reason = str(item.get("reason") or "").strip()[:300]
        return {"status": "unknown", "readings": [], "reason": reason or "This data does not settle it."}, problem
    if readings[0]["agrees"]:
        return {"status": "match", "readings": readings[:1]}, None
    if len(readings) > 1 and readings[1]["agrees"]:
        return {"status": "depends", "readings": readings}, None
    value = abs(readings[0]["value"])
    gap = (claim.value - value) / value * 100 if value else None
    return {
        "status": "mismatch", "readings": readings, "gap_pct": gap,
        # The size is right and the writer has it going the wrong way.
        "wrong_way": abs(value - claim.value) <= claim.tolerance,
        # Which way the writer says it went. Putting only the size right would leave "fell 5%" against a rise of 5%.
        "said": direction(text, claim) if readings[0]["is_change"] else 0,
    }, None


async def check(
    dataset: Any, context: str, text: str, progress: Callable[[list[dict[str, Any]], int], Awaitable[None]] | None = None
) -> dict[str, Any]:
    """Work through a text. `context` is the dataset briefing every AI call starts from."""
    every = extract_claims(text)
    claims = every[:MAX_FIGURES]
    # Figures past the limit are blanked too, so nothing written in the text reaches the model.
    blanked, places = blank_out(text, every)
    figures: list[dict[str, Any]] = [
        {
            "id": f"F{i + 1}", "text": c.text, "start": c.start, "end": c.end, "value": c.value,
            "unit": "percent" if c.percent else "times" if c.multiple else "money" if c.currency else "number",
            "currency": c.currency, "sentence": _sentence(text, c.start, c.end),
            "status": "waiting", "readings": [],
        }
        for i, c in enumerate(claims)
    ]
    answered = silent = 0
    failure: Exception | None = None
    started = time.monotonic()
    if progress:
        await progress(figures, len(claims))  # the page shows them as blanks from the start
    todo, problems = list(range(len(claims))), {}
    for last_try in (False, True):
        # Second tries wait and go together, a call or two for all of them. One after each batch
        # doubled the calls, and the free AI quota is 15 a minute for everybody.
        fix, problems = problems, {}
        for batch in _batches(places, todo):
            if silent >= _GIVE_UP_AFTER or time.monotonic() - started > _TIME_LIMIT:
                break
            try:
                found = await _ask(context, blanked, places, batch, {i: fix[i] for i in batch if i in fix})
            except Exception as exc:
                logger.warning("Document check call failed: %s", exc)
                failure = exc
                silent += 1
                continue
            answered += 1
            silent = 0
            for i in batch:
                item = found.get(i)
                verdict, problem = (
                    await _settle(dataset, text, claims[i], item) if item is not None
                    else ({}, "You left this one out.")
                )
                if not problem:
                    figures[i].update(verdict)
                elif last_try:
                    figures[i].update(status="unknown", readings=[], reason="No working query was found for this one.")
                else:
                    problems[i] = problem  # stays a blank on the page until the second try
            if progress:
                await progress(figures, len(claims))
        todo = sorted(problems)
    if claims and not answered:
        raise CheckerUnavailable from failure
    for f in figures:
        if f["status"] == "waiting":
            f.update(status="unknown", reason="The AI did not answer for this one. Check it again later.")
    return {"figures": figures, "left_out": len(every) - len(claims), "counts": count(figures)}


def count(figures: list[dict[str, Any]]) -> dict[str, int]:
    out = dict.fromkeys(("match", "mismatch", "depends", "unknown"), 0)
    for f in figures:
        if f["status"] in out:
            out[f["status"]] += 1
    return out
