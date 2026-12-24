"""Write an answer from its result by rule, when the result is simple enough to do that well.

One figure, a ranking or a trend needs no second call to a model: the sentence is built from
the rows, so it is quicker and cannot say anything they do not. The model still names the
figure ("revenue in September 2026"), which it does before it has seen a result. Every other
shape returns None and is worded by the model.

A caption can be read under a chart, away from the question, so none of these sentences
mentions rows, limits or the query.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.services.ai import periods
from app.services.ai.belongs import SENTENCES, check_sentences
from app.services.evidence import Claim, Table, check_text, extract_claims, unsupported

_PERCENT = re.compile(r"(_|^)(pct|percent|percentage)$")
_VERDICT = re.compile(
    r"\b(ros|ris|fell|fall|drop|declin|decreas|increas|grew|gain|slump|surg|jump|better|worse|because|due to)\w*", re.IGNORECASE
)
_SUPERLATIVE = re.compile(r"\b(highest|lowest|most|least|fewest|best|worst|top|biggest|largest|smallest)\b", re.IGNORECASE)
_NEEDS_THE = re.compile(
    r"^(number|average|median|mean|share|percentage|proportion|count|change|difference|gap|ratio|maximum|minimum|value|"
    r"rate|sum|typical|first|last|latest|earliest|day|week|month|quarter|year|highest|lowest|most|least|fewest|best|worst|"
    r"top|biggest|largest|smallest)\b", re.IGNORECASE,
)
_HEAD_ENDS = re.compile(r"\b(of|in|for|from|with|by|at|on|between|per|to|during|over|since|until|that|who|where|when)\b")
# Totals and counts can be shared out over what they are split by. Averages and distinct counts cannot.
_ADDS_UP = re.compile(r"\b(sum|count)\s*\(", re.IGNORECASE)
_DOES_NOT = re.compile(r"\b(distinct|avg|mean|median|max|min|quantile\w*|having|qualify|over)\b|/", re.IGNORECASE)
_PICKED_OUT = re.compile(r"\bin\s*\(\s*'|\bor\b", re.IGNORECASE)  # some of the groups, so their sum is not the total
_SPLIT_BY = re.compile(r"\s+(?:by|per|for each|in each|across)\s+(?:the\s+)?([\w ]+)$", re.IGNORECASE)
_PERIODS = {"day", "date", "week", "month", "quarter", "year", "time"}
_SAYS_NOTHING = {"n", "x", "y", "value", "result", "total", "count", "cnt", "amount", "number of", "figure", "answer"}
_RELATIVE = (
    r"(?:last|past|previous|prior|preceding|this|current|latest|most recent)\s+"
    r"(?:(?:full|complete|whole|calendar|\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)\s+){0,2}"
    r"(?:day|week|month|quarter|year)s?"
    r"|yesterday|today|(?:year|quarter|month)[ -]to[ -]date|[yqm]td"
)
_LAST_MONTH = re.compile(
    r"\s*\b(?:(?:in|for|during|over|within|of|from|to|since|until|between|and|versus|vs|compared (?:to|with))\s+)?(?:the\s+)?"
    rf"(?:{_RELATIVE})\b(?!['’])", re.IGNORECASE,
)
_MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
_NAMES_A_PERIOD = re.compile(rf"\b(?:(?:19|20)\d\d|{_MONTH})\b", re.IGNORECASE)
_ONE_PERIOD = re.compile(rf"\s+(?:in|for|during)\s+((?:(?:{_MONTH}|q[1-4])\s+)?(?:19|20)\d\d)$", re.IGNORECASE)
_SHORT = {"avg": "average", "num": "number of", "qty": "quantity", "cnt": "count", "pct": "", "percent": "", "percentage": ""}
_COUNTED = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
_MANY_DAYS = 14
_ONLY_DESCRIBES = re.compile(
    r"\b(?:(?:track|display|present|illustrate|depict|cover|span|outline|summari[sz]e|provide)s?|breaks? down|"
    r"(?:is|are) (?:shown|listed|displayed|broken down))\b", re.IGNORECASE,
)
_ABOUT_THE_QUERY = re.compile(r"\b(rows?|quer(?:y|ies)|sql|result set)\b", re.IGNORECASE)


@dataclass
class Written:
    text: str
    claims: list[Claim]


class _NotSimple(Exception):
    pass


# ── Pieces of a sentence ──────────────────────────────────────────────

# Names from the data are wrapped while a sentence is built, so digits in them are not read as figures.
_OPEN, _CLOSE = "\ue000", "\ue001"
_NAME = re.compile(f"{_OPEN}([^{_CLOSE}]*){_CLOSE}")


def _name(value: Any) -> str:
    text = " ".join(str(value).split()) if isinstance(value, str) else ""
    if not text or len(text) > 60 or re.match(r"\d{4}-\d{2}-\d{2}", text):
        raise _NotSimple  # blank, true/false, a paragraph or a time of day
    return f"{_OPEN}{text}{_CLOSE}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _words(column: str) -> str:
    """A result column's name as a person would say it: avg_order_value is average order value."""
    return " ".join(w for w in (_SHORT.get(w, w) for w in column.lower().split("_")) if w) or "figure"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def figure(value: float, column: str = "", symbol: str = "") -> str:
    size = abs(value)
    if re.search(r"(_|^)year$", column) and 1900 <= size <= 2100:
        return f"{value:.0f}"
    if _PERCENT.search(column):
        body = (f"{size:,.1f}".removesuffix(".0") if size >= 0.05 or not size else f"{size:.2g}") + "%"
    elif size >= 1000 or float(size).is_integer():
        body = f"{symbol}{size:,.0f}"
    elif size >= 0.1:
        body = f"{symbol}{size:,.2f}" if symbol else f"{size:,.2f}".rstrip("0").rstrip(".")
    else:
        body = f"{symbol}{size:.3g}"
    return f"-{body}" if value < 0 else body


@dataclass
class _Subject:
    """What the main figure is: "revenue in September 2026"."""

    what: str
    given: bool  # by the model, or worked out from the column's name
    when: str = ""  # read from the query's own filter, when `what` does not say

    @property
    def phrase(self) -> str:
        return f"{self.what} {self.when}".strip()

    @property
    def is_clear(self) -> bool:
        return self.given or self.what not in _SAYS_NOTHING

    @property
    def start(self) -> str:
        return _capital(f"the {self.phrase}" if _NEEDS_THE.match(self.phrase) else self.phrase)

    @property
    def was(self) -> str:
        head = _HEAD_ENDS.split(self.phrase)[0].split()
        return "were" if head and re.search(r"[^su]s$", head[-1]) else "was"


def _subject(measure: str | None, question: str, column: str, label: str | None, when: str) -> _Subject:
    """The model's own words, unless they judge the result or quote a figure the question does not.

    "Last month" means nothing to someone who reads this next year, so the query's own dates replace it.
    """
    phrase = " ".join((measure or "").split()).strip(" .").removeprefix("the ").removeprefix("The ")
    phrase, relative = _LAST_MONTH.subn("", phrase)
    named = _ONE_PERIOD.search(phrase)
    if named and when and when.lower() != f"in {named[1]}".lower():
        phrase = phrase[: named.start()]  # the query is about other days than the model says
    if not relative and _NAMES_A_PERIOD.search(phrase):
        when = ""
    split = _SPLIT_BY.search(phrase)
    if split and label and {w.rstrip("s") for w in split[1].lower().split()} & (_PERIODS | set(_words(label).split())):
        phrase = phrase[: split.start()]  # "revenue by region": each sentence names the region itself
    asked = {(c.value, c.percent) for c in extract_claims(question)}
    fine = (
        2 < len(phrase) <= 120 and phrase[0].isalpha() and not _VERDICT.search(phrase)
        and not re.search(rf"\b(?:{_RELATIVE})\b", phrase, re.IGNORECASE)
        and all((c.value, c.percent) in asked for c in extract_claims(phrase))
    )
    if not fine:
        return _Subject(_words(column), False, when)
    return _Subject(phrase if phrase[:2].isupper() else phrase[:1].lower() + phrase[1:], True, when)


@dataclass
class _Ending:
    """How the outermost query sorts its list and cuts it."""

    by_value: str | None = None  # "highest" or "lowest", when the main figure decides which comes first
    limit: int | None = None
    newest: bool = False  # the first thing it sorts by comes last to first
    plain: bool = True  # False: the list is chosen in a way a sentence would have to explain


def _ending(sql: str, columns: list[str], value: str | None) -> _Ending:
    outer = sql.strip().rstrip(";")
    while "(" in outer and (inner := re.sub(r"\([^()]*\)", " ", outer)) != outer:
        outer = inner
    if re.search(r"\b(having|qualify|offset)\b", outer, re.IGNORECASE):
        return _Ending(plain=False)
    limit = re.search(r"\blimit\s+(\d+)\s*$", outer, re.IGNORECASE)
    order = re.search(
        r"\border\s+by\s+((?:(?!\border\s+by\b).)+?)(?:\s+limit\s+\d+)?$", sql.strip().rstrip(";"), re.IGNORECASE | re.DOTALL
    )
    found = _Ending(limit=int(limit[1]) if limit else None)
    if value and order and order[1].count("(") == order[1].count(")"):
        first = re.split(r",(?![^()]*\))", order[1])[0]
        found.newest = bool(re.search(r"\bdesc\b", first, re.IGNORECASE))
        by = re.sub(r"\s+(asc|desc)?\s*(nulls\s+(first|last))?\s*$", "", first + " ", flags=re.IGNORECASE)
        by, whole = (re.sub(r"[\s\"]", "", t).lower() for t in (by, sql))
        if by in (value.lower(), str(columns.index(value) + 1)) or f"{by}as{value.lower()}" in whole:
            found.by_value = "highest" if found.newest else "lowest"
    return found


# ── Dates ─────────────────────────────────────────────────────────────


def _grain(sql: str, days: list[date]) -> str:
    grain = periods.grain_of(sql, days)
    if not grain:
        raise _NotSimple
    return grain


def _day_grain(value: str, sql: str, day: date) -> str:
    return "month" if len(value) == 7 else _grain(sql, [day])


# ── The three shapes ──────────────────────────────────────────────────


def _one(
    subject: _Subject, sql: str, ending: _Ending, row: dict[str, Any], label: str | None, value: str | None, symbol: str,
    covers: tuple[date, date] | None,
) -> str:
    day = periods.as_date(row[label]) if label else None
    who = part = ""
    if day and label:
        grain = _day_grain(row[label], sql, day)
        who = periods.name(day, grain)
        lowest = ending.by_value == "lowest" or re.search(r"\b(lowest|least|fewest|worst|smallest)\b", subject.phrase)
        if grain != "day" and not covers and lowest:
            raise _NotSimple  # it may be the lowest because it had barely begun
        if covers and periods.is_part(day, grain, *covers):
            part = f", although it is not a whole {grain}"
    elif label:
        who = _name(row[label])
    if value is None:  # "Which product sells best?" answered with a name alone
        start = subject.start if subject.start.startswith("The ") else f"The {subject.phrase}"
        return f"{start} {subject.was} {who}{part}."
    number = row[value]
    if number is None:
        return f"There is no figure for {subject.phrase if subject.given else 'that'}: nothing in the data matches it."
    shown = figure(number, value, symbol)
    if label is None:
        if not subject.is_clear:
            return f"The answer is {shown}."
        if re.search(r"\b(change|growth)\b", subject.phrase):
            if not number:
                return f"{subject.start} was zero."
            return f"{subject.start} was a {'rise' if number > 0 else 'fall'} of {figure(abs(number), value, symbol)}."
        return f"{subject.start} {subject.was} {shown}."
    if ending.limit == 1 and ending.by_value:
        if _SUPERLATIVE.search(subject.phrase):
            subject = _Subject(_words(value), False, subject.when)
        return f"{_capital(who)} {'had' if day else 'has'} the {ending.by_value} {subject.phrase}, {shown}{part}."
    if day or ending.limit == 1 or not ending.plain or not isinstance(row[label], str):
        raise _NotSimple  # the first of a list that something else put in order
    if row[label].lower() in subject.phrase.lower():
        return f"{subject.start} {subject.was} {shown}."
    return f"For {who}, {subject.phrase} {subject.was} {shown}."


def _ranking(
    subject: _Subject, sql: str, ending: _Ending, pairs: list[tuple[Any, float]], cut: bool, label: str, value: str, symbol: str
) -> str:
    if not ending.plain or cut and not ending.by_value:
        raise _NotSimple  # the highest of these may not be the highest there is
    if _SUPERLATIVE.search(subject.phrase):  # "products with the most units sold" describes the list, not the figure
        subject = _Subject(_words(value), False, subject.when)
    if len({p[0] for p in pairs}) < len(pairs) or not subject.is_clear:
        raise _NotSimple
    numbers = [p[1] for p in pairs]
    if min(numbers) < 0 and re.search(r"\b(change|growth|difference)\b", f"{subject.phrase} {_words(value)}"):
        raise _NotSimple
    rising = ending.by_value == "lowest" if cut else numbers == sorted(numbers) and numbers[0] < numbers[-1]
    which, other = ("lowest", "highest") if rising else ("highest", "lowest")
    order = sorted(pairs, key=lambda p: p[1], reverse=not rising)
    shown = [(_name(k) if i < 3 or i == len(order) - 1 else "", figure(v, value, symbol)) for i, (k, v) in enumerate(order)]
    (a, va), (b, vb) = shown[:2]
    what, count = subject.phrase, len(order)
    if order[0][1] == order[-1][1]:
        return f"{'Both' if count == 2 else f'All {_COUNTED.get(count, count)}'} have the same {what}, {va} each."
    if va == vb:
        if count > 2 and shown[2][1] == va:
            raise _NotSimple
        return f"{a} and {b} share the {which} {what}, {va} each."
    if count == 2:
        if cut:
            return f"{a} has the {which} {what}, {va}, followed by {b} with {vb}."
        gap = abs(order[0][1] - order[1][1])
        apart = f"{figure(gap)} points" if _PERCENT.search(value) else figure(gap, value, symbol)
        return f"{a} has the {'lower' if rising else 'higher'} {what}, {va} against {vb} for {b}, a difference of {apart}."
    c, vc = shown[2]
    text = f"{a} has the {which} {what}, {va}, followed by {b} ({vb}) and {c} ({vc})."
    if cut:
        return text
    if not rising and count <= 50 and min(numbers) >= 0 and _ADDS_UP.search(sql) and not (
        _DOES_NOT.search(sql) or _PICKED_OUT.search(sql)
        or re.search(rf"\bwhere\b.*\b{re.escape(label)}\b.*\bgroup\b", sql, re.IGNORECASE | re.DOTALL)
    ):
        text += f" {a} accounts for {figure(order[0][1] / sum(numbers) * 100, 'pct')} of the total."
    if count > 3 and order[-1][1] != order[-2][1]:
        z, vz = shown[-1]
        text += f" {z} has the {other}, {vz}."
    return text


def _trend(
    subject: _Subject, points: list[tuple[date, float]], grain: str, covers: tuple[date, date] | None, value: str, symbol: str,
    adds_up: bool,
) -> tuple[str, list[tuple[date, float]]]:
    """The sentence, and the points it is about."""
    if not covers and grain != "day":
        raise _NotSimple  # comparing it could be comparing half a month with a whole one
    partial = [p for p in points if covers and periods.is_part(p[0], grain, *covers)]
    full = [p for p in points if p not in partial]
    if len(full) < 2 or not subject.is_clear:
        raise _NotSimple
    on = "on" if grain == "day" else "in"
    (first, a), (last, b) = full[0], full[-1]
    high, low = max(full, key=lambda p: p[1]), min(full, key=lambda p: p[1])
    numbers = [p[1] for p in full]
    unbroken = all(periods.following(x[0], grain) == y[0] for x, y in zip(full, full[1:], strict=False))
    lone_high, lone_low = numbers.count(high[1]) == 1, numbers.count(low[1]) == 1
    if grain == "day" and len(full) > _MANY_DAYS and adds_up and unbroken:
        text = (
            f"{subject.start} averaged {figure(sum(numbers) / len(numbers), value, symbol)}"
            f"{'' if subject.phrase.startswith('daily') else ' a day'} "
            f"between {periods.name(first, grain)} and {periods.name(last, grain)}."
        )
        ends: tuple[Any, ...] = ()
    else:
        move = f"from {figure(a, value, symbol)} {on} {periods.name(first, grain)} to {figure(b, value, symbol)} {on} {periods.name(last, grain)}"
        ends = (first, last)
        if _PERCENT.search(value):
            points_moved = figure(abs(b - a)).removesuffix(".0")
            text = f"{subject.start} went {move}, {'up' if b > a else 'down'} {points_moved} points." if b != a else f"{subject.start} went {move}."
        elif a > 0 and abs(b / a - 1) < 0.01:
            text = f"{subject.start} barely moved, {move}."
        elif a > 0 and b >= 0:
            text = f"{subject.start} went {move}, {'up' if b > a else 'down'} {figure(abs(b / a - 1) * 100, 'pct')}."
        else:
            text = f"{subject.start} went {move}."
    if len(full) > 3:
        peaks = [
            f"{word} {periods.name(p[0], grain)}, at {figure(p[1], value, symbol)}"
            # A month without a single order is not in the result, and would be lower still.
            for word, p, lone in (("high point was", high, lone_high), ("low point was", low, lone_low and unbroken))
            if lone and p[0] not in ends
        ]
        if len(peaks) == 2:
            text += f" The {peaks[0]}, and the {peaks[1]}."
        elif peaks:
            text += f" The {peaks[0]}."
    if partial:
        text += f" {periods.not_whole([p[0] for p in partial], grain, left_out=True)}"
    return text, full


# ── Putting it together ───────────────────────────────────────────────


def compose(
    *,
    question: str,
    measure: str | None,
    sql: str,
    columns: list[str],
    rows: list[list[Any]],
    truncated: bool = False,
    covers: tuple[date, date] | None = None,
    symbol: str = "",
    when: str = "",
) -> Written | None:
    """The answer in one to three sentences, or None when the shape needs a model.

    `covers` is the first and last day behind the result, None when unknown. `when` says the same in words, if the
    query chose those days. `symbol` is the currency of the main figure.
    """
    numeric = [c for i, c in enumerate(columns) if any(_is_number(r[i]) for r in rows)]
    if len(rows) == 1 and not numeric and len(columns) == 1 and rows[0][0] is None:
        numeric = columns  # SUM over nothing
    labels = [c for c in columns if c not in numeric]
    if not rows or len(set(columns)) < len(columns) or len(numeric) > 1 or len(labels) > 1:
        return None
    label, value = (labels or [None])[0], (numeric or [None])[0]
    if value is None and len(rows) > 1:
        return None
    subject = _subject(measure, question, value or label or "", label if value else None, when)
    tables = [Table(columns, rows)]
    ending = _ending(sql, columns, value)
    try:
        if len(rows) == 1:
            text = _one(subject, sql, ending, dict(zip(columns, rows[0], strict=True)), label, value, symbol, covers)
        elif label is None or value is None:
            return None
        else:
            x, y = columns.index(label), columns.index(value)
            pairs = [(r[x], r[y]) for r in rows]
            if any(v is None for _, v in pairs):
                return None
            days = [periods.as_date(k) for k, _ in pairs]
            if all(days):
                cut = ending.limit is not None and len(rows) >= ending.limit and not ending.newest
                if truncated or cut or ending.by_value or not ending.plain:
                    return None  # the end of it is missing, or it is a list of the best days
                subject.when = ""  # the sentence names its periods
                points = sorted(zip(days, (v for _, v in pairs), strict=True))
                if len({d for d, _ in points}) < len(points) or re.search(r"\bover\s*\(", sql, re.IGNORECASE):
                    return None  # several series, or a running total
                adds_up = bool(_ADDS_UP.search(sql)) and not _DOES_NOT.search(sql)
                text, used = _trend(subject, points, _grain(sql, [d for d, _ in points]), covers, value, symbol, adds_up)
                tables.append(Table([label, value], [[str(d), v] for d, v in used], name="full periods"))
            else:
                cut = truncated or ending.limit is not None and len(rows) >= ending.limit
                text = _ranking(subject, sql, ending, pairs, cut, label, value, symbol)
    except _NotSimple:
        return None
    return _checked(text, subject, tables)


def _checked(text: str, subject: _Subject, tables: list[Table]) -> Written | None:
    """Look up every figure, as for text a model wrote. Those in the subject come from the question."""
    masked = _NAME.sub(lambda m: "x" * len(m[1]), text)
    for phrase in {subject.phrase, _capital(subject.phrase)}:
        masked = masked.replace(phrase, "x" * len(phrase))
    claims = check_text(masked, tables)
    return None if unsupported(claims) else Written(_NAME.sub(r"\1", text), claims)


def plain(
    config: dict[str, Any], columns: list[str], rows: list[list[Any]], *, sql: str = "", truncated: bool = False,
    covers: tuple[date, date] | None = None,
) -> str:
    """A correct if dry sentence, for when a model should have written it and could not."""
    if not rows:
        return "Nothing in the data matches this question."

    def show(value: Any, column: str) -> str:
        if _is_number(value):
            return figure(value, column)
        return "blank" if value is None else str(value)

    if len(rows) == 1:
        pairs = list(zip(columns, rows[0], strict=True))
        return " ".join(f"{_capital(_words(c))}: {show(v, c)}." for c, v in pairs[:5])
    top = _highest(config, columns, rows, sql, truncated, covers)
    return f"{top} The table has the rest." if top else "The answer is in the table."


def _highest(
    config: dict[str, Any], columns: list[str], rows: list[list[Any]], sql: str, truncated: bool,
    covers: tuple[date, date] | None,
) -> str | None:
    x, y = config.get("x_column"), config.get("y_column")
    if x not in columns or y not in columns or x == y:
        return None
    ending, at = _ending(sql, columns, y), columns.index(y)
    cut = truncated or ending.limit is not None and len(rows) >= ending.limit
    if not ending.plain or cut and ending.by_value != "highest":
        return None  # the highest of these may not be the highest there is
    part = periods.parts(sql, rows, covers)
    if part and part.whole > 1:
        rows = part.rows_without(rows)
    known = [r for r in rows if _is_number(r[at])]
    top = max(known, key=lambda r: r[at], default=None)
    labels = [i for i, c in enumerate(columns) if any(isinstance(r[i], str) for r in rows)]
    if not top or not labels or not all(isinstance(top[i], str) for i in labels):
        return None
    if sum(r[at] == top[at] or all(r[i] == top[i] for i in labels) for r in known) > 1:
        return None  # a tie, or these names alone do not say which one it is
    names, a_day = [], False
    for i in labels:
        day = periods.as_date(top[i])
        grain = periods.grain_of(sql, sorted({d for r in rows if (d := periods.as_date(r[i]))})) if day else None
        if day and not grain:
            return None
        names.append((periods.name(day, grain), "on" if grain == "day" else "in") if day and grain else (top[i], "for"))
        a_day = a_day or day is not None
    what, shown = _words(y), figure(top[at], y)
    if len(names) == 1:
        return f"{_capital(names[0][0]) if a_day else names[0][0]} {'had' if a_day else 'has'} the highest {what}, {shown}."
    return f"The highest {what} is {shown}, {' '.join(f'{word} {who}' for who, word in sorted(names, key=lambda n: n[1]))}."


def tidy_caption(text: str, question: str) -> str:
    """Leave out sentences about rows or the query, unless that is what was asked about, and an opening that says nothing."""
    sentences = SENTENCES.split(" ".join(text.split()))
    if not _ABOUT_THE_QUERY.search(question):
        sentences = [s for s in sentences if not _ABOUT_THE_QUERY.search(s)]
    if len(sentences) > 1 and _ONLY_DESCRIBES.search(sentences[0]) and not (
        extract_claims(sentences[0]) or _VERDICT.search(sentences[0]) or _SUPERLATIVE.search(sentences[0])
    ):
        del sentences[0]
    return " ".join(sentences)


def keep_supported(text: str, tables: list[Table]) -> str | None:
    """Without the sentences whose figures the result does not bear out. None when the first one goes, as the rest leans on it."""
    first, *others = SENTENCES.split(text)
    if unsupported(check_sentences(first, tables)):
        return None
    return " ".join([first, *(s for s in others if not unsupported(check_sentences(s, tables)))])
