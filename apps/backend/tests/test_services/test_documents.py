"""Checking somebody's writing: the figures must stay hidden and the comparison must be ours."""
from __future__ import annotations

import asyncio
import io
import threading
import time
import tracemalloc
import zipfile
import zlib

import pytest

from app.services.documents import checker, reader
from app.services.evidence import extract_claims

TOTAL = 'SELECT SUM("revenue") FROM data'
CONTEXT = "TABLE data"


def reading(sql, *, compare="none", earlier="", meaning="Total revenue"):
    return {"meaning": meaning, "compare": compare, "sql": sql, "earlier_sql": earlier}


def reply(*figures):
    return {"figures": [{"id": f"F{i}", "reason": "", "readings": r} if isinstance(r, list)
                        else {"id": f"F{i}", "reason": r, "readings": []} for i, r in enumerate(figures, 1)]}


async def checked(shop, fake_ai, text, *replies):
    fake_ai.replies += replies
    out = await checker.check(shop, CONTEXT, text)
    return out["figures"], out


def test_figures_are_blanked_with_their_unit():
    text = "Revenue fell 12.5% to $1.2M, 3x last year, over 4,310 orders in March 2026."
    blanked, places = checker.blank_out(text, extract_claims(text))
    assert blanked == "Revenue fell [F1 percent] to [F2 money], [F3 times] last year, over [F4] orders in March 2026."
    assert [blanked[p : p + 3] for p in places] == ["[F1", "[F2", "[F3", "[F4"]


async def test_the_model_is_never_told_the_figure(shop, fake_ai):
    await checked(shop, fake_ai, "Revenue was 987,654 in total.\nIt grew 43.21% this week.", reply("no", "no"))
    sent = " ".join(r.system_prompt + r.user_prompt + (r.cacheable_prefix or "") for r in fake_ai.requests)
    assert "987" not in sent and "43.21" not in sent


async def test_figures_past_the_limit_are_hidden_too(shop, fake_ai, monkeypatch):
    monkeypatch.setattr(checker, "MAX_FIGURES", 1)
    figures, out = await checked(shop, fake_ai, "Revenue was 987,654. Orders were 55,555.", reply("no"))
    assert len(figures) == 1 and out["left_out"] == 1
    assert "55,555" not in fake_ai.requests[0].user_prompt


async def test_match_mismatch_and_unknown(shop, fake_ai):
    total = float(await checker._value(shop, TOTAL))
    text = f"Revenue was {total:,.0f}. Some say it was {total * 1.1:,.0f}. We hope for 999,999 next year."
    figures, out = await checked(
        shop, fake_ai, text, reply([reading(TOTAL)], [reading(TOTAL)], "This is a forecast.")
    )
    assert [f["status"] for f in figures] == ["match", "mismatch", "unknown"]
    assert figures[1]["gap_pct"] == pytest.approx(10, abs=0.1)
    assert figures[2]["reason"] == "This is a forecast."
    assert out["counts"] == {"match": 1, "mismatch": 1, "depends": 0, "unknown": 1}
    assert text[figures[1]["start"] : figures[1]["end"]] == figures[1]["text"]


async def test_a_match_on_the_second_reading_only_is_not_called_a_match(shop, fake_ai):
    orders = await checker._value(shop, "SELECT COUNT(*) FROM data")
    figures, _ = await checked(
        shop, fake_ai, f"We had {orders:,.0f} in sales.",
        reply([reading(TOTAL), reading("SELECT COUNT(*) FROM data", meaning="Number of orders")]),
    )
    assert figures[0]["status"] == "depends"


@pytest.mark.parametrize("text, value, ok", [
    ("Revenue fell 12% in May.", -12.2, True),
    ("Revenue rose 12% in May.", -12.2, False),
    ("There was a 12% drop in May.", -12.0, True),
    ("A change of -12% in May.", 12.0, False),
    ("Costs fell but revenue grew 12% in May.", 12.0, True),
    ("Revenue moved 12% in May.", -12.0, True),
    # "More than" in front of a figure says how exact it is, not which way it went.
    ("Revenue fell more than 12% in May.", -12.2, True),
    ("Revenue rose by no less than 12% in May.", 12.2, True),
    ("Revenue moved more than 12% in May.", -12.2, True),
    ("We sold 12% more than in April.", -12.0, False),
    ("Revenue - 12% up on April.", 12.0, True),  # a dash, not a minus
])
def test_direction_counts(text, value, ok):
    assert checker.agrees(text, extract_claims(text)[0], value, True) is ok


@pytest.mark.parametrize("text, value, ok", [
    ("Profit was -$500 in May.", 500.0, False),
    ("Profit was -$500 in May.", -500.0, True),
    ("Profit was $-500 in May.", 500.0, False),
    ("Profit was +$500 in May.", -500.0, False),
    ("Profit was $500 in May.", 500.0, True),
    ("We made a loss of $500 in May.", -500.0, True),
    ("Profit - $500 in May.", 500.0, True),
    ("Between 400-500 orders came in.", 500.0, True),
])
def test_a_minus_sign_on_an_amount_counts(text, value, ok):
    assert checker.agrees(text, extract_claims(text)[-1], value, False) is ok


async def test_percentage_points_are_a_difference_between_two_percentages(shop, fake_ai):
    """From 20% to 23% is 3 points, and 15 percent."""
    text = "Margin rose 3 percentage points in May."
    # A model that takes it for a percent change anyway still names the two right levels.
    for compare in ("difference", "percent_change"):
        figures, _ = await checked(shop, fake_ai, text, reply([reading("SELECT 23.0", compare=compare, earlier="SELECT 20.0")]))
        assert figures[0]["status"] == "match", compare
    assert "[F1 points]" in fake_ai.requests[0].user_prompt
    assert "[F1 percent]" in checker.blank_out("Margin rose 3% in May.", extract_claims("Margin rose 3% in May."))[0]


@pytest.mark.parametrize("text, compare, status, wrong_way", [
    ("Revenue was down 12.0% on the week before.", "percent_change", "match", None),
    ("Revenue was up 12.0% on the week before.", "percent_change", "mismatch", True),
    ("Revenue fell by 24 on the week before.", "difference", "match", None),
    ("Revenue rose by 24 on the week before.", "difference", "mismatch", True),
])
async def test_the_change_is_worked_out_here_and_not_by_the_model(shop, fake_ai, text, compare, status, wrong_way):
    figures, _ = await checked(
        shop, fake_ai, text, reply([reading("SELECT 176", compare=compare, earlier="WITH w AS (SELECT 200 AS v) SELECT v FROM w")]),
    )
    assert figures[0]["status"] == status and figures[0].get("wrong_way") == wrong_way
    assert figures[0]["readings"][0]["value"] < 0
    assert await checker._value(shop, figures[0]["readings"][0]["sql"]) < 0  # the query shown gives the figure shown


@pytest.mark.parametrize("text, compare, said", [
    ("Revenue fell 12% in May.", "percent_change", -1),
    ("Revenue rose 12% in May.", "percent_change", 1),
    ("Revenue moved 12% in May.", "percent_change", 0),
    ("Revenue fell to 120 in May.", "none", 0),  # the figure is a level, not a change
])
async def test_a_mismatch_keeps_which_way_the_writer_says_it_went(shop, fake_ai, text, compare, said):
    """It rose 5%. "Fell 12%" is wrong in size and in direction, and only the size shows in the gap."""
    figures, _ = await checked(shop, fake_ai, text, reply([reading("SELECT 105", compare=compare, earlier="SELECT 100")]))
    assert figures[0]["status"] == "mismatch" and figures[0]["said"] == said and figures[0]["wrong_way"] is False
    if compare != "none":
        assert figures[0]["readings"][0]["value"] == pytest.approx(5)


async def test_a_change_with_nothing_to_compare_with_is_asked_again(shop, fake_ai):
    figures, _ = await checked(
        shop, fake_ai, "Revenue was down 12.0%.", reply([reading("SELECT 176", compare="percent_change")]),
        reply([reading("SELECT 176", compare="percent_change", earlier="SELECT 200")]),
    )
    assert figures[0]["status"] == "match" and "nothing to compare" in fake_ai.requests[1].user_prompt


async def test_a_broken_query_gets_one_repair(shop, fake_ai):
    total = await checker._value(shop, TOTAL)
    figures, _ = await checked(
        shop, fake_ai, f"Revenue was {total:,.0f}.",
        reply([reading('SELECT SUM("sales") FROM data')]), reply([reading(TOTAL)]),
    )
    assert figures[0]["status"] == "match"
    assert "did not work" in fake_ai.requests[1].user_prompt.lower()


async def test_second_tries_go_together_at_the_end(shop, fake_ai):
    """Sixteen figures are two calls. Both leave one broken query, and one more call mends the two."""
    total = await checker._value(shop, TOTAL)
    text = "\n".join(f"Revenue was {total:,.0f}." for _ in range(16))
    bad = 'SELECT SUM("sales") FROM data'

    def answer(ids, broken):
        return {"figures": [{"id": f"F{i}", "reason": "", "readings": [reading(bad if i in broken else TOTAL)]} for i in ids]}

    seen = []

    async def progress(figures, total):
        seen.append([f["status"] for f in figures])

    fake_ai.replies = [answer(range(1, 9), {3}), answer(range(9, 17), {12}), answer([3, 12], set())]
    out = await checker.check(shop, CONTEXT, text, progress)
    assert out["counts"]["match"] == 16 and len(fake_ai.requests) == 3
    assert "Write queries for: F3, F12" in fake_ai.requests[2].user_prompt
    assert seen[1][2] == "waiting"  # still a blank on the page, not "unknown"


async def test_it_stops_asking_a_model_that_is_down(shop, fake_ai):
    total = await checker._value(shop, TOTAL)
    text = "\n".join(f"Revenue was {total:,.0f}." for _ in range(40))
    fake_ai.replies = [reply(*[[reading(TOTAL)]] * 8)]  # one answer, then nothing
    out = await checker.check(shop, CONTEXT, text)
    assert out["counts"] == {"match": 8, "mismatch": 0, "depends": 0, "unknown": 32}
    assert len(fake_ai.requests) == 3  # the answer and two failures, not one call for each batch
    assert "did not answer" in out["figures"][-1]["reason"]


async def test_rows_that_cannot_be_read_are_not_blamed_on_the_query(shop, fake_ai, monkeypatch):
    from app.services import query_service

    async def gone(*args, **kwargs):
        raise query_service.DataUnavailable("The rows of this dataset could not be loaded. Try again in a minute.")

    monkeypatch.setattr(query_service, "run_untrusted_sql", gone)
    fake_ai.replies = [reply([reading(TOTAL)])]
    with pytest.raises(query_service.DataUnavailable):
        await checker.check(shop, CONTEXT, "Revenue was 5,000.")
    assert len(fake_ai.requests) == 1


async def test_queries_must_give_one_number_and_stay_in_the_sandbox(shop, fake_ai):
    for sql in ("SELECT region, SUM(revenue) FROM data GROUP BY 1", "SELECT * FROM read_text('/etc/passwd')",
                "DROP TABLE data"):
        figures, _ = await checked(shop, fake_ai, "Revenue was 5,000.", reply([reading(sql)]), reply([reading(sql)]))
        assert figures[0]["status"] == "unknown"


async def test_no_model_means_no_verdict(shop):
    with pytest.raises(checker.CheckerUnavailable):
        await checker.check(shop, CONTEXT, "Revenue was 5,000.")


# ── Reading files ─────────────────────────────────────────────────────


def office(parts: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, body)
    return out.getvalue()


def test_reads_word_and_slides_in_order():
    w = '<w:document xmlns:w="w"><w:p><w:r><w:t>Revenue was </w:t></w:r><w:r><w:t>5,000</w:t></w:r></w:p></w:document>'
    assert reader.read("a.docx", office({"word/document.xml": w})) == "Revenue was 5,000"
    slide = '<p:sld xmlns:p="p" xmlns:a="a"><a:p><a:r><a:t>Slide {}</a:t></a:r></a:p></p:sld>'
    deck = office({f"ppt/slides/slide{n}.xml": slide.format(n) for n in (10, 2, 1)})
    assert reader.read("a.PPTX", deck).split("\n\n") == ["Slide 1", "Slide 2", "Slide 10"]


def stream(body: str, about: str = "") -> bytes:
    packed = zlib.compress(body.encode())
    return f"<< {about} /Filter /FlateDecode /Length {len(packed)} >>\nstream\n".encode() + packed + b"\nendstream"


def pdf(text: str, *, pages: int = 1, form: str = "") -> bytes:
    """A PDF whose pages all draw the same `text`, which may draw `form` with `/X Do`."""
    kids = " ".join(f"{5 + n} 0 R" for n in range(pages))
    fonts = "/Font << /F1 3 0 R >>"
    page = (
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        f"/Resources << {fonts} /XObject << /X {5 + pages} 0 R >> >> >>"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", stream(text), *[page.encode()] * pages,
        stream(form, f"/Type /XObject /Subtype /Form /BBox [0 0 9 9] /Resources << {fonts} >>"),
    ]
    body, offsets = b"%PDF-1.4\n", []
    for n, o in enumerate(objects, 1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%b\nendobj\n" % (n, o)
    end = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    end += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF"
    return body + end.encode()


def test_reads_a_pdf():
    text = reader.read("a.pdf", pdf("BT /F1 12 Tf 72 720 Td (Revenue was 5,000 in March.) Tj ET", pages=2))
    assert text == "Revenue was 5,000 in March.\n\nRevenue was 5,000 in March."


def test_a_text_box_inside_a_paragraph_is_read_once_and_in_its_place():
    w = '<w:d xmlns:w="w"><w:p><w:t>Before</w:t><w:tab/><w:t>box</w:t><w:box><w:p><w:t>Inside</w:t></w:p></w:box></w:p><w:p/></w:d>'
    assert reader.read("a.docx", office({"word/document.xml": w})) == "Before box\n\nInside"
    # Office may also write its parts in UTF-16.
    assert reader.read("a.docx", office({"word/document.xml": w.encode("utf-16")})) == "Before box\n\nInside"


@pytest.mark.parametrize("xml", [
    "<x>" + "<a/>" * 1_000_000 + "</x>",  # was 160 MB from a file of 4 kB
    "<p>" * 500_000,
    "<x>" + "".join(f"<a{i}/>" for i in range(200_000)) + "</x>",
    "<x " + " ".join(f'a{i}=""' for i in range(200_000)) + "/>",
], ids=["empty elements", "deep", "names", "attributes"])
def test_a_small_office_file_never_takes_much_memory(xml):
    body = office({"word/document.xml": xml})
    del xml
    tracemalloc.start()
    try:
        with pytest.raises(reader.CannotRead):
            reader.read("a.docx", body)
        assert tracemalloc.get_traced_memory()[1] < 8_000_000
    finally:
        tracemalloc.stop()


def test_the_parts_of_a_file_are_measured_together(monkeypatch):
    monkeypatch.setattr(reader, "_MAX_UNPACKED", 100_000)
    deck = {f"ppt/slides/slide{n}.xml": "<x><p><t>Sales</t></p>" + " " * 40_000 + "</x>" for n in (1, 2, 3)}
    assert reader.read("a.pptx", office({n: deck[n] for n in list(deck)[:2]})) == "Sales\n\nSales"
    with pytest.raises(reader.CannotRead, match="too large to read"):
        reader.read("a.pptx", office(deck))


def test_a_zip_that_lists_too_many_parts_is_refused_unopened(monkeypatch):
    monkeypatch.setattr(reader, "_MOST_PARTS", 5)
    with pytest.raises(reader.CannotRead, match="normal Office file"):
        reader.read("a.docx", office({f"{n}": "" for n in range(6)}))


def test_a_stream_that_pages_share_counts_for_each_of_them(monkeypatch):
    """A file of 2 kB with one long stream and 60 pages asked for an hour."""
    from pypdf import PageObject

    body = pdf("BT /F1 12 Tf " + "(a) Tj " * 30_000 + "ET", pages=60)
    assert len(body) < 20_000
    monkeypatch.setattr(PageObject, "extract_text", lambda self: pytest.fail("it began before it had looked"))
    with pytest.raises(reader.CannotRead, match="too large to read"):
        reader.read("a.pdf", body)


def test_a_pdf_that_would_take_hours_ends_by_itself(monkeypatch):
    """What one page draws again and again is not in its own stream, so only the clock stops it."""
    monkeypatch.setattr(reader, "READ_SECONDS", 0.5)
    body = pdf("/X Do " * 5_000, form="BT /F1 12 Tf " + "(a) Tj " * 5_000 + "ET")
    started = time.monotonic()
    with pytest.raises(reader.CannotRead, match="took too long"):
        reader.read("a.pdf", body)
    assert time.monotonic() - started < 5


def test_an_office_file_has_a_deadline_too(monkeypatch):
    monkeypatch.setattr(reader, "READ_SECONDS", -1)
    with pytest.raises(reader.CannotRead, match="took too long"):
        reader.read("a.docx", office({"word/document.xml": "<p><t>5,000</t></p>"}))


async def test_files_are_read_one_at_a_time(monkeypatch):
    running, most, go_on = 0, 0, threading.Event()

    def read(name, body):
        nonlocal running, most
        running += 1
        most = max(most, running)
        go_on.wait(5)
        running -= 1
        return name

    monkeypatch.setattr(reader, "read", read)
    first, second = (asyncio.create_task(reader.read_in_turn(n, b"")) for n in "ab")
    await asyncio.sleep(0.05)
    monkeypatch.setattr(reader, "_WAIT_SECONDS", 0.05)
    with pytest.raises(reader.CannotRead, match="Other files are being read"):
        await reader.read_in_turn("c", b"")
    go_on.set()
    assert await asyncio.gather(first, second) == ["a", "b"] and most == 1


def test_a_very_long_text_is_refused_before_it_is_tidied():
    with pytest.raises(reader.CannotRead, match="more than 1,000,000 characters"):
        reader.read("a.txt", b"5,000 " * 200_000)
    lines = "x" * 70 + "\n" + "a\n" * 200_000  # every line goes on from the one before
    started = time.monotonic()
    assert len(reader.tidy(lines)) == 400_070
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("name, body", [
    ("a.exe", b"x"), ("a.docx", b"not a zip"), ("a.pdf", b"not a pdf"), ("a.txt", b"   "),
    ("a.docx", office({"word/document.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'})),
    ("a.docx", office({"word/document.xml": "<x>" + " " * (reader._MAX_UNPACKED + 10) + "</x>"})),
], ids=["type", "not a zip", "not a pdf", "empty", "entities", "unpacks huge"])
def test_bad_files_are_refused_with_a_reason(name, body):
    with pytest.raises(reader.CannotRead):
        reader.read(name, body)


def test_wrapped_lines_are_joined_and_headings_are_not():
    text = "Trading update\nRevenue in the West was well below what we saw in the weeks before that\nand fell 12%."
    assert reader.tidy(text).split("\n") == [
        "Trading update",
        "Revenue in the West was well below what we saw in the weeks before that and fell 12%.",
    ]
