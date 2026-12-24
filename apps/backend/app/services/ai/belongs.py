"""Whether a figure belongs to the name beside it.

"West made 204,690 and South made 323,584" holds two figures that are both in the result, each
beside the wrong name. So a figure next to a region, a product or a month must come from that
row, or from a calculation that uses that row.

Where a sentence can be read in more than one way, any reading that fits the result will do.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from app.services.ai.periods import as_date
from app.services.evidence import (
    Claim,
    Fact,
    Table,
    check_text,
    extract_claims,
    facts_in,
    matches,
    without_names,
)

SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'$€£])")
# "204,690 in revenue for South", "3,100 (July 2026)"
_LINK = re.compile(
    r"^(?:\s+(?!(?:and|but|while|whereas|with|against|versus|than|to|as)\b)[a-z]+){0,3}?"
    r"\s+(?:for|in|from|at|by|of|on|during)\s+(?:the\s+)?(?:(?:week|month|quarter)\s+of\s+)?$"
)
# Words that say a figure is about everything, whatever name is near it.
_ALL = re.compile(r"\b(?:total\w*|overall|altogether|combined|together|averag\w*|mean|sum|all|across|top|both|each|out of)\b", re.IGNORECASE)
_OF_ALL = re.compile(r"\bof (?:the |a )?[$€£¥₹]?$", re.IGNORECASE)
# Words that point at a row without naming it.
_UNNAMED = re.compile(
    r"\b(?:highest|lowest|largest|smallest|biggest|best|worst|top|bottom|most|least|second|next|first|last|others?|rest|"
    r"before|earlier|previous|prior|month|week|quarter|year|day)\b", re.IGNORECASE,
)


@dataclass
class _Name:
    column: int
    rows: frozenset[int]
    start: int
    end: int
    taken: bool = False  # it follows a figure and belongs to it, so it says nothing about the next one


@dataclass
class _Near:
    """The names of one column that a figure can be about."""

    names: list[_Name]
    linked: bool = True  # False: only named later in the sentence
    used: dict[int, int] = field(default_factory=dict)  # by column of figures: how far along `names` the last one was


def check_sentences(text: str, tables: list[Table]) -> list[Claim]:
    """`check_text` for an answer about one result, and each figure must fit the name beside it."""
    known = _names_in(tables[0]) if len(tables) == 1 else {}
    if not known:
        return check_text(text, tables)
    out, at = [], 0
    for sentence in SENTENCES.split(text):
        at = text.index(sentence, at)
        for claim in _check(sentence, tables[0], known):
            claim.start, claim.end = claim.start + at, claim.end + at
            out.append(claim)
        at += len(sentence)
    return out


def _names_in(table: Table) -> dict[str, tuple[int, frozenset[int]]]:
    """Every way to write a name in the result, with its column and rows."""
    found: dict[str, tuple[int, set[int]]] = {}
    twice = set()
    for i in range(len(table.columns)):
        cells = {n: r[i] for n, r in enumerate(table.rows) if r[i] is not None}
        if not cells or not all(isinstance(c, str) for c in cells.values()):
            continue
        days = {n: as_date(c) for n, c in cells.items()}
        starts = all(d and d.day == 1 for d in days.values())
        for n, cell in cells.items():
            day = days[n]
            forms = {cell.strip()}
            if day:
                forms = {cell, f"{day.day} {day:%B %Y}", f"{day:%B} {day.day}, {day.year}", f"{day.day} {day:%b %Y}",
                         f"{day.day} {day:%B}", f"{day:%B} {day.day}", f"{day.day} {day:%b}"}
                if starts:
                    forms |= {f"{day:%B %Y}", f"{day:%b %Y}", f"{day:%B}", f"Q{(day.month + 2) // 3} {day.year}", f"Q{(day.month + 2) // 3}"}
                if starts and all(d and d.month == 1 for d in days.values()):
                    forms.add(str(day.year))
            for form in forms:
                if len(form) < 2:
                    continue
                if form in found and found[form][0] != i:
                    twice.add(form)
                found.setdefault(form, (i, set()))[1].add(n)
    return {form: (i, frozenset(rows)) for form, (i, rows) in found.items() if form not in twice}


def _named(sentence: str, known: dict[str, tuple[int, frozenset[int]]]) -> list[_Name]:
    out: list[_Name] = []
    for form in sorted((f for f in known if f in sentence), key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(form)}(?!\w)", sentence):
            if not any(n.start < m.end() and m.start() < n.end for n in out):
                out.append(_Name(*known[form], m.start(), m.end()))
    return sorted(out, key=lambda n: n.start)


def _check(sentence: str, table: Table, known: dict[str, tuple[int, frozenset[int]]]) -> list[Claim]:
    claims = extract_claims(without_names(sentence, [table]))
    names = _named(sentence, known)
    facts = list(facts_in(table)) if claims else []
    near: dict[int, _Near] = {}
    everything = frozenset(range(len(table.rows)))
    named_rows = _rows([names], everything)
    for k, claim in enumerate(claims):
        since = claims[k - 1].end if k else 0
        until = claims[k + 1].start if k + 1 < len(claims) else len(sentence)
        for column in {n.column for n in names}:
            mine = [n for n in names if n.column == column]
            before = [n for n in mine if since <= n.start < claim.start and not n.taken]
            after = [n for n in mine if claim.end <= n.start < until]
            if after and _follows(sentence, claim, after[0]):
                after[0].taken = True
                near[column] = _Near([*before, after[0]])
            elif before:
                near[column] = _Near(before)
            elif column not in near and after:
                near[column] = _Near(after, linked=False)
        if not near:
            claim.source = next((f.where for f in facts if matches(claim, f)), None)
            continue
        rows = _rows([n.names for n in near.values()], everything)
        whole = _ALL.search(sentence) or _OF_ALL.search(sentence[: claim.start]) or not any(n.linked for n in near.values())
        only_named = len(named_rows) > 1 and not _UNNAMED.search(sentence)
        for fact in [*facts, *_worked_out(table, rows, named_rows)]:
            if not matches(claim, fact):
                continue
            if only_named and fact.rows and len(fact.rows) == 2 and not fact.rows <= named_rows:
                continue  # "East made 3 times as much as South" is about those two and no others
            if fact.rows is None and whole or fact.rows is not None and fact.rows & rows and _in_order(fact, near):
                claim.source = fact.where
                break
    return claims


def _follows(sentence: str, claim: Claim, name: _Name) -> bool:
    between = sentence[claim.end: name.start]
    return bool(_LINK.match(between)) or between.strip() == "(" and sentence[name.end: name.end + 1] == ")"


def _rows(groups: Iterable[list[_Name]], everything: frozenset[int]) -> frozenset[int]:
    """The rows that carry one of the names of every column."""
    by_column: dict[int, set[int]] = {}
    for names in groups:
        for n in names:
            by_column.setdefault(n.column, set()).update(n.rows)
    out = everything
    for rows in by_column.values():
        out &= rows
    return out


def _in_order(fact: Fact, near: dict[int, _Near]) -> bool:
    """"West and South made 1 and 2": the second figure is about the second name."""
    if fact.column is None or fact.rows is None:
        return True  # worked out from more than one cell
    for group in near.values():
        if len(group.names) < 2:
            continue
        last = group.used.get(fact.column, -1)
        place = next((i for i, n in enumerate(group.names) if i > last and n.rows & fact.rows), None)
        if place is None:
            return False
        group.used[fact.column] = place
    return True


def _worked_out(table: Table, rows: frozenset[int], named: frozenset[int]) -> Iterator[Fact]:
    """Sums, differences, changes and shares of the rows a sentence names."""
    labels = [i for i in range(len(table.columns)) if any(isinstance(r[i], str) for r in table.rows)]
    if len(rows) > 12:
        return

    def number(n: int, i: int) -> float | None:
        v = table.rows[n][i]
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def alike(n: int, but: int | None = None) -> list[int]:
        """The rows of the same series, or of the same period."""
        return [m for m, r in enumerate(table.rows) if all(r[i] == table.rows[n][i] for i in labels if i != but)]

    for i, title in enumerate(table.columns):
        values = {n: v for n in range(len(table.rows)) if (v := number(n, i)) is not None}
        mine = [n for n in sorted(rows) if n in values]
        if len(mine) > 1:
            yield Fact(sum(values[n] for n in mine), False, f"{table.name}: sum of {title} for the rows named", rows)
        for n in mine:
            others = {m for m in named if m in values and m != n}
            for label in labels:
                same = [m for m in alike(n, label) if m in values]
                total = sum(values[m] for m in same)
                if len(same) > 1 and total and all(values[m] >= 0 for m in same):
                    yield Fact(values[n] / total * 100, True, f"{table.name}: share of {title}, row {n + 1}", frozenset({n}))
                others |= {m for m in same if m < n and as_date(table.rows[m][label])} and {max(m for m in same if m < n)}
            for m in others:
                a, b, pair = values[n], values[m], frozenset({n, m})
                where = f"{table.name}: {title}, row {n + 1} against row {m + 1}"
                yield Fact(a - b, False, where, pair)
                if m in named:
                    yield Fact(a + b, False, where, pair)
                for x, y in ((a, b), (b, a)):
                    if y:
                        yield Fact((x / y - 1) * 100, True, where, pair)
                        yield Fact(x / y, None, where, pair)
