"""Reading data in: one bad file, address or database must not end the server or leak a secret."""
from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import socket
import ssl
import struct
import threading
import time as clock
import uuid
import zipfile
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace

import duckdb
import httpcore
import httpx
import openpyxl
import polars as pl
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.config import settings
from app.services import eda_service, etl_service, file_limits, storage_service
from app.services.connectors import guard, mysql, postgres, rest_api
from app.services.connectors.errors import SourceError
from app.services.connectors.frames import fetch, rows_to_frame
from app.services.etl_service import TooLarge
from app.utils import net

# ── Files ─────────────────────────────────────────────────────────────


@pytest.fixture
def no_reading(monkeypatch):
    """Fails the test when a file is unpacked before it was measured."""
    def refuse(*args, **kwargs):
        raise AssertionError("the file was read")

    monkeypatch.setattr(pl, "read_parquet", refuse)
    monkeypatch.setattr(pl, "read_excel", refuse)


def test_a_tiny_parquet_that_unpacks_huge_is_refused_unread(tmp_path, no_reading):
    path = tmp_path / "bomb.parquet"
    pl.DataFrame({c: pl.repeat("x" * 40, 2_000_000, eager=True) for c in "abc"}).write_parquet(path)
    assert path.stat().st_size < 60_000
    with pytest.raises(TooLarge, match=r"6,000,000 cells .* limit is 5,000,000\. Export the last two years"):
        etl_service._load_polars(str(path), ".parquet")


@pytest.mark.parametrize("as_category", [True, False])
def test_one_long_text_repeated_is_refused_before_it_is_copied(tmp_path, as_category):
    path = tmp_path / "repeat.parquet"
    notes = pa.DictionaryArray.from_arrays(pa.array([0] * 5000, pa.int32()), pa.array(["x" * 100_000]))
    pq.write_table(pa.table({"note": notes}), path, store_schema=as_category)
    # The file itself claims 100 kB. Trimming every value would take 500 MB.
    assert path.stat().st_size < 6_000
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(str(path), ".parquet")


def test_lists_in_parquet_count_by_what_they_hold(tmp_path, no_reading):
    path = tmp_path / "lists.parquet"
    pl.DataFrame({"tags": [[1] * 600] * 10_000}).write_parquet(path)
    with pytest.raises(TooLarge, match="6,000,000 cells"):
        etl_service._load_polars(str(path), ".parquet")


def patched_footer(path, change):
    """The same file, with a footer that says something else about it."""
    data = path.read_bytes()
    length = int.from_bytes(data[-8:-4], "little")
    body, footer = data[:-8 - length], data[-8 - length:-8]
    footer = change(footer)
    path.write_bytes(body + footer + struct.pack("<I", len(footer)) + b"PAR1")


def varint(n: int, width: int = 0) -> bytes:
    n, out = n << 1, []
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    while len(out) < width:
        out[-1] |= 128
        out.append(0)
    return bytes(out)


def small_limit(monkeypatch):
    monkeypatch.setattr(file_limits, "max_unpacked_bytes", lambda: 1_000_000)


@pytest.mark.parametrize("whole", [True, False])  # one large page, or many small ones
def test_a_footer_that_lies_about_the_size_does_not_help(tmp_path, no_reading, monkeypatch, whole):
    path = tmp_path / "a.parquet"
    pq.write_table(
        pa.table({"t": [f"{i:06}" * 20 for i in range(20_000)]}), path, compression="zstd", use_dictionary=False,
        write_statistics=False, data_page_size=10_000_000 if whole else 10_000,
    )
    size = pq.read_metadata(path).row_group(0).column(0).total_uncompressed_size
    assert size > 2_000_000
    small_limit(monkeypatch)
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(str(path), ".parquet")
    patched_footer(path, lambda footer: footer.replace(varint(size), varint(1000, len(varint(size)))))
    assert pq.read_metadata(path).row_group(0).column(0).total_uncompressed_size == 1000
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(str(path), ".parquet")


def test_a_footer_that_lies_about_the_rows_does_not_help(tmp_path, no_reading, monkeypatch):
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({"n": [1] * 5000}), path, write_statistics=False, store_schema=False)
    patched_footer(path, lambda footer: footer.replace(varint(5000), varint(10, 2)))
    assert pq.read_metadata(path).num_rows == 10
    monkeypatch.setattr(settings, "MAX_CELLS", 1000)
    with pytest.raises(TooLarge, match="5,000 cells"):
        etl_service._load_polars(str(path), ".parquet")


def test_wide_values_that_repeat_are_counted_each_time(tmp_path, no_reading, monkeypatch):
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({"b": pa.array([b"x" * 10_000] * 1000, pa.binary(10_000))}), path)
    assert path.stat().st_size < 20_000
    small_limit(monkeypatch)
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(str(path), ".parquet")


def test_text_stored_as_differences_is_refused(tmp_path, no_reading):
    """Each value there says how much of the last one to repeat, so a few bytes can stand for gigabytes."""
    path = tmp_path / "a.parquet"
    pq.write_table(
        pa.table({"t": ["x" * 1000] * 100}), path, use_dictionary=False, column_encoding={"t": "DELTA_BYTE_ARRAY"})
    with pytest.raises(SourceError, match="delta encoding.*or export it as CSV"):
        etl_service._load_polars(str(path), ".parquet")


def test_columns_that_share_their_bytes_are_refused(tmp_path, no_reading, monkeypatch):
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({"t": list(range(100))}), path)
    monkeypatch.setattr(file_limits.os.path, "getsize", lambda path: 100)  # as if the columns held more than the file
    with pytest.raises(SourceError, match="damaged"):
        file_limits.check_parquet(str(path))


@pytest.mark.parametrize("options", [
    {}, {"compression": "none"}, {"compression": "zstd", "data_page_version": "2.0"}, {"compression": "gzip", "row_group_size": 7},
    {"use_dictionary": False, "column_encoding": {"n": "DELTA_BINARY_PACKED"}}, {"write_statistics": False, "version": "1.0"},
])
def test_ordinary_parquet_files_load(tmp_path, options):
    path = tmp_path / "a.parquet"
    table = pa.table({
        "n": list(range(50)), "t": [None if i % 7 == 0 else f"shop {i % 5}" for i in range(50)], "x": [i / 2 for i in range(50)],
        "tags": [["a"] * (i % 3) for i in range(50)], "day": [date(2026, 1, 1)] * 50, "money": [Decimal("1.50")] * 50,
    })
    pq.write_table(table, path, **options)
    df = etl_service._load_polars(str(path), ".parquet")
    assert df.shape == (50, 6) and df["t"][1] == "shop 1" and df["tags"].to_list()[2] == ["a", "a"]


def test_files_over_the_limit_are_refused(tmp_path, monkeypatch):
    path = tmp_path / "big.csv"
    path.write_bytes(b"a\n" + b"1\n" * 600_000)
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    with pytest.raises(TooLarge, match=r"1\.1 MB and the limit is 1 MB\. Export the last two years, or fewer columns"):
        etl_service._load_polars(str(path), ".csv")


def test_csv_reading_stops_at_the_cell_limit(tmp_path, monkeypatch):
    path = tmp_path / "long.csv"
    path.write_text('a,"b, with a comma"\n' + "1,2\n" * 60)
    monkeypatch.setattr(settings, "MAX_CELLS", 100)
    with pytest.raises(TooLarge, match="limit is 100"):
        etl_service._load_polars(str(path), ".csv")
    monkeypatch.setattr(settings, "MAX_CELLS", 120)
    assert etl_service._load_polars(str(path), ".csv").shape == (60, 2)


def test_a_csv_with_a_million_columns_is_refused(tmp_path):
    path = tmp_path / "wide.csv"
    path.write_text("," * 1_000_000 + "\n1\n")
    with pytest.raises(TooLarge, match="more than 1,000 columns"):
        etl_service._load_polars(str(path), ".csv")


def csv_file(tmp_path, body: bytes) -> str:
    path = tmp_path / "a.csv"
    path.write_bytes(body)
    return str(path)


WIDE = ",".join(f"c{i}" for i in range(1200)).encode()


@pytest.mark.parametrize("start", [b"a\r", b'"a\n",', b'"a\r\n",', b"\n", b"\r\n\r\n", b'"x,y",'])
def test_columns_are_counted_as_the_reader_counts_them(tmp_path, start):
    with pytest.raises(TooLarge, match="more than 1,000 columns"):
        etl_service._load_polars(csv_file(tmp_path, start + WIDE + b"\n1\n"), ".csv")


def test_the_rows_allowed_follow_from_the_columns_the_reader_finds(tmp_path, monkeypatch):
    asked = []
    really_read = pl.read_csv

    def read(*args, **kwargs):
        asked.append(kwargs["n_rows"])
        return really_read(*args, **kwargs)

    monkeypatch.setattr(pl, "read_csv", read)
    monkeypatch.setattr(settings, "MAX_CELLS", 100)
    with pytest.raises(TooLarge, match="limit is 100"):
        etl_service._load_polars(csv_file(tmp_path, b"a\r,b,c,d\n" + b"1,2,3,4\n" * 60), ".csv")
    assert asked[-1] == 26


def test_a_header_that_never_ends_is_refused(tmp_path):
    with pytest.raises(TooLarge, match="first line"):
        etl_service._load_polars(csv_file(tmp_path, b'"' + b"x" * 200_000 + b'",b\n1,2\n'), ".csv")


@pytest.mark.parametrize(("body", "columns", "row"), [
    (b"\nday;sales\n2026-01-01;5\n", ["day", "sales"], ("2026-01-01", "5")),
    (b"\r\nday,sales\r\n2026-01-01,5\r\n", ["day", "sales"], ("2026-01-01", "5")),
    (b"day,sales\r2026-01-01,5\r", ["day", "sales"], ("2026-01-01", "5")),  # "CSV (Macintosh)" in Excel
    (b'"a;b;c;d",x\n1,2\n', ["a;b;c;d", "x"], ("1", "2")),
    (b'"day\nof sale",sales\n1,2\n', ["day\nof sale", "sales"], ("1", "2")),
])
def test_ordinary_exports_load(tmp_path, body, columns, row):
    df = etl_service._load_polars(csv_file(tmp_path, body), ".csv")
    assert df.columns == columns and df.rows() == [row]


@pytest.mark.parametrize("body", [b"\n\n", b"a,b\n"])
def test_a_csv_without_rows_is_empty_and_not_an_error(tmp_path, body):
    assert etl_service._load_polars(csv_file(tmp_path, body), ".csv").is_empty()


NAMES = "city,price\nCafé,€1200\nMünchen,“5”\n"


@pytest.mark.parametrize("body", [
    NAMES.encode("cp1252"), NAMES.encode(), NAMES.encode("utf-8-sig"), NAMES.encode("utf-16"),
    b"\xfe\xff" + NAMES.encode("utf-16-be"),
])
def test_names_survive_however_the_csv_was_saved(tmp_path, body):
    df = etl_service._load_polars(csv_file(tmp_path, body), ".csv")
    assert df.columns == ["city", "price"] and df.rows() == [("Café", "€1200"), ("München", "“5”")]


def test_one_bad_byte_does_not_spoil_the_rest(tmp_path):
    """Deep in the file, so it is only found after a megabyte that was fine."""
    body = b"city\n" + "Málaga\n".encode() * 200_000 + b"Caf\xe9\n"
    df = etl_service._load_polars(csv_file(tmp_path, body), ".csv")
    assert df["city"][0] == "Málaga" and df["city"][-1] == "Café" and "\ufffd" not in "".join(df["city"].unique())


CONTENT = "http://schemas.openxmlformats.org/package/2006"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def workbook(path, sheet: str, strings: str = "", **other):
    """A real .xlsx, built by hand so that a sheet can say things Excel would not. `other` replaces parts."""
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{CONTENT}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{CONTENT}/relationships">'
        f'<Relationship Id="r1" Type="{OFFICE}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><sheets>'
        '<sheet name="Sales" sheetId="1" r:id="r7"/><sheet name="Other" sheetId="2" r:id="r8"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{CONTENT}/relationships">'
        f'<Relationship Id="r8" Type="{OFFICE}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="r7" Type="{OFFICE}/worksheet" Target="worksheets/sheet2.xml"/>'
        f'<Relationship Id="r9" Type="{OFFICE}/sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}">{strings}</sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"><c r="XFD1048576"><v>1</v></c>'
        "</row></sheetData></worksheet>",  # not the first sheet, so never read
        "xl/worksheets/sheet2.xml": f'<worksheet xmlns="{MAIN}"><sheetData>{sheet}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in (parts | other.get("parts", {})).items():
            if body is not None:
                z.writestr(name, body if isinstance(body, bytes) else '<?xml version="1.0"?>' + body)
    return str(path)


TITLES = '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
TITLE_TEXT = "<si><t>region</t></si><si><t>revenue</t></si>"


def test_an_ordinary_sheet_is_read(tmp_path):
    rows = "".join(f'<row r="{r}"><c r="A{r}" t="s"><v>2</v></c><c r="B{r}"><v>{r}.5</v></c></row>' for r in range(2, 1502))
    # Text far down a number column, and a formatted but empty cell far away.
    rows += '<row r="1502"><c r="B1502" t="s"><v>3</v></c><c r="XFD1502" s="0"/></row>'
    path = workbook(tmp_path / "a.xlsx", TITLES + rows, TITLE_TEXT + "<si><t>West</t></si><si><t>12 units</t></si>")
    df = etl_service._load_polars(path, ".xlsx")
    assert df.shape == (1501, 2) and df.row(0) == ("West", "2.5") and df["revenue"][-1] == "12 units"


@pytest.mark.parametrize("sheet", [
    '<row r="1"><c r="A1"><v>1</v></c></row><row r="1048576"><c r="CV1048576"><v>1</v></c></row>',
    "<row r='1'><c s='1' r='A1'><v>1</v></c></row><row r='1048576'><c s='1' r='CV1048576'><v>1</v></c></row>",
    '<row r="1"><c><v>1</v></c><c><v>1</v></c></row><row r="1048576"><c><v>1</v></c><c><v>1</v></c></row>',
    '<row r="1"><c r="A1"><v>1</v></c><c r="XFD1"><v>1</v></c></row>',
])
def test_two_cells_in_far_corners_are_refused_unread(tmp_path, no_reading, sheet):
    with pytest.raises(TooLarge, match="Delete stray cells"):
        etl_service._load_polars(workbook(tmp_path / "a.xlsx", sheet), ".xlsx")


FAR = '<row r="1"><c r="A1"><v>1</v></c></row><row r="1048576"><c {}><v>1</v></c></row>'


@pytest.mark.parametrize("cell", [
    'r="cv1048576"', 'r = "CV1048576"', 'x=">" r="CV1048576"', '\n\tr="CV1048576"', 't="n" r="Cv1048576"',
])
def test_a_far_cell_is_found_however_it_is_written(tmp_path, no_reading, cell):
    with pytest.raises(TooLarge, match="Delete stray cells"):
        etl_service._load_polars(workbook(tmp_path / "a.xlsx", FAR.format(cell)), ".xlsx")


def links(*items) -> str:
    return f'<Relationships xmlns="{CONTENT}/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="{OFFICE}/{kind}" Target="{target}"/>' for i, kind, target in items
    ) + "</Relationships>"


def sheet_xml(rows: str) -> str:
    return f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData></worksheet>'


@pytest.mark.parametrize(("target", "part"), [
    ("worksheets/sheet9.dat", "xl/worksheets/sheet9.dat"), ("other/data.xml", "xl/other/data.xml"),
    ("./worksheets/../sheet9.xml", "xl/sheet9.xml"), ("/xl/Worksheets/S.XML", "xl/worksheets/s.xml"),
])
def test_the_first_sheet_is_measured_whatever_its_part_is_called(tmp_path, no_reading, target, part):
    parts = {"xl/_rels/workbook.xml.rels": links(("r7", "worksheet", target)), part: sheet_xml(FAR.format('r="CV1048576"'))}
    with pytest.raises(TooLarge, match="Delete stray cells"):
        etl_service._load_polars(workbook(tmp_path / "a.xlsx", TITLES, TITLE_TEXT, parts=parts), ".xlsx")


def test_a_link_that_appears_twice_is_refused(tmp_path, no_reading):
    twice = links(("r7", "worksheet", "worksheets/sheet2.xml"), ("r7", "worksheet", "worksheets/sheet1.xml"))
    path = workbook(tmp_path / "a.xlsx", TITLES, TITLE_TEXT, parts={"xl/_rels/workbook.xml.rels": twice})
    with pytest.raises(SourceError, match="damaged.*save it again"):
        etl_service._load_polars(path, ".xlsx")


def test_a_document_type_is_refused(tmp_path, no_reading):
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]>' + sheet_xml("<row><c><v>&b;</v></c></row>")
    path = workbook(tmp_path / "a.xlsx", "", parts={"xl/worksheets/sheet2.xml": bomb})
    with pytest.raises(SourceError, match="damaged"):
        etl_service._load_polars(path, ".xlsx")


@pytest.mark.parametrize("mark", [b"\xff\xfe", b""])
def test_text_that_hides_a_sheet_in_another_encoding_is_refused(tmp_path, no_reading, mark):
    """Read as UTF-16 this is one harmless word. Read byte by byte it is a sheet."""
    hidden = sheet_xml(FAR.format('r="CV1048576" ')).encode()
    hidden += b" " * (len(hidden) % 2)
    body = mark + "<a>".encode("utf-16-le") + hidden + "</a>".encode("utf-16-le")
    path = workbook(tmp_path / "a.xlsx", "", parts={"xl/worksheets/sheet2.xml": body})
    with pytest.raises(SourceError, match="damaged"):
        etl_service._load_polars(path, ".xlsx")


BACKWARDS = '<row r="5"><c r="A5"><v>1</v></c></row><row r="1"><c r="A1"><v>1</v></c></row>'


def test_rows_that_run_backwards_are_refused(tmp_path, no_reading):
    """The reader works out the height as last minus first, gets four billion, and takes the server with it."""
    with pytest.raises(SourceError, match="out of order"):
        etl_service._load_polars(workbook(tmp_path / "a.xlsx", BACKWARDS), ".xlsx")
    records = record(0x0809, bytes(16)) + number(4, 0) + number(0, 0)
    with pytest.raises(SourceError, match="out of order"):
        etl_service._load_polars(old_workbook(tmp_path / "a.xls", records), ".xls")


def test_only_what_was_measured_is_read(tmp_path, monkeypatch):
    """Two programs can see different parts in one archive, so the reader is given a copy of what was measured."""
    path = workbook(tmp_path / "a.xlsx", TITLES + '<row r="2"><c r="B2"><v>7</v></c></row>', TITLE_TEXT)
    given = []
    really_read = pl.read_excel

    def read(source, **kwargs):
        with zipfile.ZipFile(source) as z:
            given.append(sorted(z.namelist()))
        return really_read(source, **kwargs)

    monkeypatch.setattr(pl, "read_excel", read)
    assert etl_service._load_polars(path, ".xlsx").rows() == [(None, 7)]
    assert given == [["xl/_rels/workbook.xml.rels", "xl/sharedStrings.xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"]]


def test_a_workbook_that_opens_on_a_chart_gives_its_first_table(tmp_path):
    parts = {
        "xl/_rels/workbook.xml.rels": links(("r7", "chartsheet", "chartsheets/sheet1.xml"), ("r8", "worksheet", "worksheets/sheet2.xml")),
        "xl/chartsheets/sheet1.xml": f'<chartsheet xmlns="{MAIN}"/>',
    }
    path = workbook(tmp_path / "a.xlsx", TITLES + '<row r="2"><c r="B2"><v>7</v></c></row>', TITLE_TEXT, parts=parts)
    assert etl_service._load_polars(path, ".xlsx").columns == ["region", "revenue"]


@pytest.mark.parametrize("since_1904", ["0", "1"])
def test_dates_keep_their_meaning(tmp_path, since_1904):
    parts = {
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><workbookPr date1904="{since_1904}"/><sheets>'
        '<sheet name="Sales" sheetId="1" r:id="r7"/></sheets></workbook>',
        "xl/styles.xml": f'<styleSheet xmlns="{MAIN}"><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
    }
    rows = TITLES + '<row r="2"><c r="A2" s="1"><v>45000</v></c><c r="B2"><v>7</v></c></row>'
    df = etl_service._load_polars(workbook(tmp_path / "a.xlsx", rows, TITLE_TEXT, parts=parts), ".xlsx")
    assert df["region"].to_list() == [date(2027, 3, 16) if since_1904 == "1" else date(2023, 3, 15)]


def test_a_workbook_from_another_program_is_read(tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["day", "shop", "sales", "paid"])
    book.active.append([datetime(2026, 3, 1), "Café & Söhne", 12.5, True])
    book.active.append([datetime(2026, 3, 2), None, 7, False])
    book.active["Z9"].number_format = "0.00"  # a format far away, and nothing in it
    book.create_sheet("Notes").append(["not read"])
    book.save(tmp_path / "a.xlsx")
    df = etl_service._load_polars(str(tmp_path / "a.xlsx"), ".xlsx")
    assert df.rows() == [(date(2026, 3, 1), "Café & Söhne", 12.5, True), (date(2026, 3, 2), None, 7.0, False)]


def test_a_zip_that_is_no_workbook_says_so(tmp_path, no_reading):
    path = workbook(tmp_path / "a.xlsx", "", parts={"xl/workbook.xml": None})
    with pytest.raises(SourceError, match="not an Excel workbook. Save it again from Excel, or export it as CSV"):
        etl_service._load_polars(path, ".xlsx")


def test_a_sheet_without_cells_is_empty_and_not_an_error(tmp_path):
    assert etl_service._load_polars(workbook(tmp_path / "a.xlsx", ""), ".xlsx").is_empty()


def test_a_sheet_that_unpacks_huge_is_refused_whatever_its_index_claims(tmp_path, no_reading, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    path = tmp_path / "a.xlsx"
    workbook(path, " " * 20_000_000)
    body = bytearray(path.read_bytes())
    at = body.rfind(b"PK\x01\x02", 0, body.rfind(b"xl/worksheets/sheet2.xml"))
    assert struct.unpack_from("<I", body, at + 24)[0] > 20_000_000
    struct.pack_into("<I", body, at + 24, 100)  # the unpacked size in the index
    path.write_bytes(body)
    assert len(body) < 100_000
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(str(path), ".xlsx")


def test_one_long_shared_text_used_everywhere_is_refused(tmp_path, no_reading):
    rows = "".join(f'<row r="{r}"><c r="A{r}" t="s"><v>0</v></c></row>' for r in range(1, 3001))
    path = workbook(tmp_path / "a.xlsx", rows, "<si><t>" + "x" * 30_000 + "</t></si>")
    with pytest.raises(TooLarge, match="once it is unpacked"):
        etl_service._load_polars(path, ".xlsx")


def old_workbook(path, records: bytes):
    """The smallest .xls container: one allocation table, one directory, one stream of records."""
    stream = records.ljust(4096, b"\0")
    stream += b"\0" * (-len(stream) % 512)
    sectors = len(stream) // 512
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + struct.pack("<HHHHH", 62, 3, 0xFFFE, 9, 6) + bytes(10)
    header += struct.pack("<IIIIIIII", 1, 1, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0)
    header += struct.pack("<109I", 0, *[0xFFFFFFFF] * 108)
    table = [0xFFFFFFFD, 0xFFFFFFFE, *range(3, sectors + 2), 0xFFFFFFFE]
    table += [0xFFFFFFFF] * (128 - len(table))

    def entry(name, kind, start, size, child=0xFFFFFFFF):
        raw = (name + "\0").encode("utf-16-le")
        return raw.ljust(64, b"\0") + struct.pack("<HBBIII", len(raw), kind, 1, 0xFFFFFFFF, 0xFFFFFFFF, child) + bytes(
            36) + struct.pack("<III", start, size, 0)

    folder = entry("Root Entry", 5, 0xFFFFFFFE, 0, 1) + entry("Workbook", 2, 2, len(stream)) + bytes(256)
    path.write_bytes(header + struct.pack("<128I", *table) + folder + stream)
    return str(path)


def record(kind: int, body: bytes) -> bytes:
    return struct.pack("<HH", kind, len(body)) + body


def number(row: int, column: int) -> bytes:
    return record(0x0203, struct.pack("<HHHd", row, column, 0, 1.5))


@pytest.mark.parametrize("cells", [
    number(0, 0) + number(65535, 255),
    record(0x0200, struct.pack("<IIHHH", 0, 65536, 0, 256, 0)),
    b"".join(record(0x0809, bytes(16)) + number(9999, 49) for _ in range(30)),  # thirty sheets that fit one by one
])
def test_old_workbooks_are_measured_too(tmp_path, no_reading, cells):
    with pytest.raises(TooLarge, match="Delete stray cells"):
        etl_service._load_polars(old_workbook(tmp_path / "a.xls", record(0x0809, bytes(16)) + cells), ".xls")


def test_an_old_workbook_that_fits_passes(tmp_path):
    file_limits.check_xls(old_workbook(tmp_path / "a.xls", record(0x0809, bytes(16)) + number(99, 9)))


class PanicException(BaseException):  # the name the Rust libraries give it
    pass


@pytest.mark.parametrize("fault", [PanicException("index out of bounds"), pl.exceptions.ComputeError("could not parse")])
async def test_a_fault_inside_the_reader_becomes_a_sentence(monkeypatch, fault):
    async def nothing(key, path):
        return None

    def fail(path, suffix):
        raise fault

    monkeypatch.setattr(storage_service, "download_to", nothing)
    monkeypatch.setattr(etl_service, "_load_polars", fail)
    with pytest.raises(etl_service.SAFE_TO_SHOW, match="^This file could not be read as CSV. Open it, save it again"):
        await etl_service.load_dataset_dataframe("a/b.csv")


def test_what_is_stored_holds_no_null_characters():
    """Postgres refuses them in text and in JSON. SQLite does not, so nothing else here would notice."""
    schema = etl_service.infer_schema(pl.DataFrame({"a": ["x\0y"], "b": [["\0"]], "c": [{"k\0": "\0z"}]}))
    assert schema["sample_rows"] == [{"a": "xy", "b": [""], "c": {"k": "z"}}]
    assert "\\u0000" not in json.dumps(etl_service.infer_schema(pl.DataFrame({"na\0me": [1]})))


def test_tables_keep_their_types_and_order_when_copied_in_parts(monkeypatch):
    monkeypatch.setattr(etl_service, "_COPY_ROWS", 7)
    df = pl.DataFrame({
        "n": range(50), "x": [None if i < 20 else i / 2 for i in range(50)], "t": [f"row {i}" for i in range(50)],
        "d": [date(2026, 1, 1)] * 50, "b": [i % 2 == 0 for i in range(50)],
    })
    conn = duckdb.connect()
    etl_service.register_in_duckdb(conn, df)
    assert conn.execute("SELECT * FROM data").fetchall() == df.rows()
    etl_service.register_in_duckdb(conn, df.clear())
    assert conn.execute("SELECT COUNT(*) FROM data").fetchone() == (0,)
    kinds = [r[1] for r in conn.execute("DESCRIBE data").fetchall()]
    assert kinds == ["BIGINT", "DOUBLE", "VARCHAR", "DATE", "BOOLEAN"]


def test_a_table_too_wide_for_the_query_engine_is_explained():
    conn = duckdb.connect(config={"threads": 1})
    conn.execute("SET memory_limit='96MB'")
    df = pl.DataFrame({"x": range(5000)}).select(pl.col("x").hash(i).cast(pl.Float64).alias(f"c{i}") for i in range(600))
    with pytest.raises(TooLarge, match="600 columns and 5,000 rows. Export fewer columns"):
        etl_service.register_in_duckdb(conn, df)


# ── The analysis ──────────────────────────────────────────────────────


def test_the_analysis_matches_what_pandas_gave():
    """Expected values were taken from the pandas version this replaced."""
    df = pl.DataFrame({
        "price": [1.0, 2.0, None, 4.0, float("nan")], "units": [3, 1, 4, 1, None], "same": [5] * 5,
        "region": ["W", "E", "W", None, "S"], "day": [date(2026, 1, 1), date(2026, 1, 31), None, None, None],
        "at": [datetime(2026, 1, 1, 3, 4, 5, 6), None, datetime(2026, 1, 9), None, None],
        "paid": [True, False, True, None, True], "clock": [time(9), time(9), None, None, None],
    })
    got = eda_service.compute_eda(df)
    json.dumps(got, allow_nan=False)
    price, units, same, region, day, at, paid, clock = got["columns"]
    assert price == {
        "name": "price", "null_count": 2, "null_pct": 40.0, "unique_count": 3, "type": "numeric",
        "mean": pytest.approx(7 / 3), "std": pytest.approx(1.527525), "min": 1.0, "max": 4.0,
        "p25": 1.5, "p50": 2.0, "p75": 3.0,
    }
    assert (units["p25"], units["p75"], units["max"], same["std"]) == (1.0, 3.25, 4.0, 0.0)
    assert region["top_values"] == [{"value": "W", "count": 2}, {"value": "E", "count": 1}, {"value": "S", "count": 1}]
    assert (day["date_min"], day["date_max"], day["date_range_days"]) == ("2026-01-01 00:00:00", "2026-01-31 00:00:00", 30)
    assert (at["date_min"], at["date_range_days"], at["type"]) == ("2026-01-01 03:04:05.000006", 7, "datetime")
    assert paid["top_values"] == [{"value": "true", "count": 3}, {"value": "false", "count": 1}]
    assert clock["top_values"] == [{"value": "09:00:00", "count": 2}]
    assert got["correlations"] == {
        "price": {"price": 1.0, "units": -0.756, "same": None}, "units": {"price": -0.756, "units": 1.0, "same": None},
        "same": {"price": None, "units": None, "same": None},
    }
    assert [c["title"] for c in got["suggested_charts"]] == ["price over time", "price by region", "price vs units"]


def test_a_very_wide_table_stores_a_bounded_analysis():
    df = pl.DataFrame({f"c{i}": [i, 2 * i, 5] for i in range(120)})
    got = eda_service.compute_eda(df)
    assert len(got["columns"]) == 120 and len(got["correlations"]) == eda_service.MAX_CORRELATED


# ── REST sources ──────────────────────────────────────────────────────


@pytest.fixture
def answers(monkeypatch):
    """Answer REST sources from a function instead of the network."""
    async def fine(url):
        return None

    def use(handler):
        def reply(request):
            res = handler(request)  # as a stream, the way the network gives it
            return httpx.Response(res.status_code, headers=res.headers, stream=res.stream)

        monkeypatch.setattr(rest_api, "ensure_public_url", fine)
        monkeypatch.setattr(rest_api, "public_client", lambda timeout: httpx.AsyncClient(
            transport=httpx.MockTransport(reply), timeout=timeout))
    return use


API = {"url": "https://api.example.com/orders?key=sekret", "auth_token": "tok-sekret", "headers": {"X-Key": "k-sekret"}}


async def test_a_rest_source_becomes_a_table(answers):
    seen = []

    def reply(request):
        seen.append(dict(request.headers))
        rows = [{"id": 1, "total": 2.5, "tags": ["a"], "mixed": 1}, {"id": 2, "total": 3, "mixed": "x", "extra": None}]
        return httpx.Response(200, json={"data": {"items": rows}})

    answers(reply)
    df = await rest_api.load_payload(API | {"records_path": "data.items"})
    assert df.to_dicts() == [
        {"id": 1, "total": 2.5, "tags": '["a"]', "mixed": "1", "extra": None},
        {"id": 2, "total": 3.0, "tags": None, "mixed": "x", "extra": None},
    ]
    assert seen[0]["authorization"] == "Bearer tok-sekret" and seen[0]["x-key"] == "k-sekret"
    assert await rest_api.test_endpoint(API | {"records_path": "data.items"}) == (
        True, "Connection OK. It returned 2 rows and 5 columns.")


@pytest.mark.parametrize("packed", [False, True])
async def test_downloads_stop_at_the_limit(answers, monkeypatch, packed):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    sent = 0
    piece = gzip.compress(bytes(50_000_000)) if packed else bytes(100_000)

    async def endless():
        nonlocal sent
        for _ in range(500):
            sent += 1
            yield piece

    answers(lambda request: httpx.Response(200, headers={"content-encoding": "gzip"} if packed else {}, content=endless()))
    with pytest.raises(TooLarge, match="larger than 1 MB"):
        await rest_api.load_payload(API)
    assert sent <= 12
    ok, message = await rest_api.test_endpoint(API)  # the test button downloads the same way
    assert not ok and "larger than 1 MB" in message


async def test_records_that_share_no_fields_are_refused(answers):
    answers(lambda request: httpx.Response(200, json=[{f"k{i}": 1} for i in range(5000)]))
    with pytest.raises(TooLarge, match="1,001 columns"):
        await rest_api.load_payload(API)


async def test_very_many_tiny_records_are_refused(answers):
    answers(lambda request: httpx.Response(200, content=b"[" + b"{}," * 500_000 + b"{}]"))
    with pytest.raises(TooLarge, match="500,000 records"):
        await rest_api.load_payload(API)


async def test_half_a_character_is_replaced_and_not_an_error(answers):
    """JSON may hold one half of an emoji, as when a system cuts a text at a fixed length."""
    answers(lambda request: httpx.Response(200, content=b'[{"note": "sold \\ud83d", "n": 1}, {"note": "\\u00e9", "n": 2}]'))
    df = await rest_api.load_payload(API)
    assert df["note"].to_list() == ["sold ?", "é"] and df["n"].to_list() == [1, 2]
    answers(lambda request: httpx.Response(200, content=b'[{"\\ud83d": 1}]'))  # nor as the name of a field
    ok, message = await rest_api.test_endpoint(API)
    assert not ok and message == "The answer could not be made into a table. Check the path to the records."


async def test_testing_an_address_never_raises(answers, monkeypatch):
    def fail(body, path):
        raise pl.exceptions.ShapeError("sekret")

    answers(lambda request: httpx.Response(200, json=[{"a": 1}]))
    monkeypatch.setattr(rest_api, "_to_frame", fail)
    ok, message = await rest_api.test_endpoint(API)
    assert not ok and message.endswith(".") and "sekret" not in message


def broken(request):
    raise httpx.ConnectError(f"could not connect to {request.url}")


@pytest.mark.parametrize(("handler", "says"), [
    (lambda r: httpx.Response(401), "refused access"), (lambda r: httpx.Response(404), "nothing at that address"),
    (lambda r: httpx.Response(500), "HTTP 500"), (lambda r: httpx.Response(200, text="<html>"), "a web page and not data"),
    (lambda r: httpx.Response(302, headers={"location": "http://10.0.0.1/"}), "stays on https"),
    (lambda r: httpx.Response(200, json={"a": 1}), "no list of records"), (broken, "could not be reached"),
])
async def test_rest_errors_are_sentences_without_secrets(answers, handler, says):
    answers(handler)
    with pytest.raises(SourceError, match=says) as caught:
        await rest_api.load_payload(API)
    assert "sekret" not in str(caught.value) and str(caught.value).endswith(".")
    assert await rest_api.test_endpoint(API) == (False, str(caught.value))


# ── The address that is checked is the one that is used ───────────────


@pytest.fixture
def lookups(monkeypatch):
    """Each lookup of a name takes the next answer, as when DNS changes in between."""
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_HOSTS", False)
    queue: list[list[str]] = []

    def lookup(host, port, *args, **kwargs):
        if not queue:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in queue.pop(0)]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return queue


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fd00::1",
    "::ffff:10.0.0.1", "64:ff9b::a9fe:a9fe", "2002:a9fe:a9fe::1", "fec0::1", "feff::1", "::10.0.0.1", "::127.0.0.1",
    "::93.184.216.34", "::ffff:0:10.0.0.1",
])
async def test_private_addresses_are_refused(lookups, address):
    lookups.append(["93.184.216.34", address])  # one public answer does not excuse the other
    with pytest.raises(net.BlockedHost, match="private address"):
        await net.public_addresses("example.com")


async def test_public_addresses_of_every_kind_are_allowed(lookups):
    public = ["93.184.216.34", "2606:2800:220:1::1", "::ffff:93.184.216.34", "64:ff9b::5db8:d822"]
    lookups.append(public)
    assert await net.public_addresses("example.com") == public


async def test_a_name_that_changes_after_the_check_is_caught(lookups):
    lookups += [["93.184.216.34"], ["127.0.0.1"]]
    await net.ensure_public_url("https://rebind.example/x")
    with pytest.raises(net.BlockedHost):
        async with net.public_client() as client:
            await client.get("https://rebind.example/x")


async def test_the_client_connects_to_the_checked_address_and_checks_the_certificate_name(lookups, monkeypatch):
    connected, names = [], []

    class Stream(httpcore.AsyncMockStream):
        async def start_tls(self, ssl_context, server_hostname=None, **kwargs):
            names.append((server_hostname, ssl_context.check_hostname, ssl_context.verify_mode))
            return self

    async def connect(self, host, port, *args, **kwargs):
        connected.append((host, port))
        if host == "93.184.216.1":
            raise httpcore.ConnectError("down")
        return Stream([b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"])

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect)
    lookups.append(["93.184.216.1", "93.184.216.2"])
    async with net.public_client() as client:
        res = await client.get("https://api.example.com/x")
    assert res.text == "ok"
    assert connected == [("93.184.216.1", 443), ("93.184.216.2", 443)]
    assert names == [("api.example.com", True, ssl.CERT_REQUIRED)]


# ── Databases ─────────────────────────────────────────────────────────

DB = {"host": "db.example.com", "port": None, "database": "shop", "username": "ann", "password": "pw-sekret", "table": "orders"}


@pytest.fixture
def server(monkeypatch):
    """Something that listens where a database should be. `use` gives what it does with each caller."""
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_HOSTS", True)
    door = socket.create_server(("127.0.0.1", 0))
    callers = []

    def use(behave) -> dict:
        def listen():
            while True:
                try:
                    caller, _ = door.accept()
                except OSError:
                    return
                callers.append(caller)
                with contextlib.suppress(OSError):
                    behave(caller)

        threading.Thread(target=listen, daemon=True).start()
        return DB | {"host": "127.0.0.1", "port": door.getsockname()[1]}

    yield use
    for each in (door, *callers):
        each.close()


def talk(cfg, seconds, most=None, ask=b"rows"):
    """What a driver does: connect to the line, ask, and read until the end."""
    with guard.line_to(cfg, [], 1, seconds, most) as line, socket.create_connection(("127.0.0.1", line.port)) as near:
        near.sendall(ask)
        got = b""
        while piece := near.recv(1 << 16):
            got += piece
        if not got.endswith(b"abcd"):
            raise ConnectionError("the connection was closed in the middle of an answer")
        return got


def test_a_line_carries_everything_both_ways(server):
    def answer(caller):
        asked = caller.recv(100)
        caller.sendall(asked * 100_000)
        caller.shutdown(socket.SHUT_WR)

    assert talk(server(answer), 10, ask=b"abcd") == b"abcd" * 100_000


def test_a_server_that_goes_quiet_is_hung_up_on(server):
    started = clock.monotonic()
    with pytest.raises(SourceError, match="took too long to answer"):
        talk(server(lambda caller: None), 0.3)
    assert clock.monotonic() - started < 5


def test_a_server_that_never_stops_sending_is_hung_up_on(server):
    sent = 0

    def flood(caller):
        nonlocal sent
        while sent < 50_000_000:
            caller.sendall(bytes(100_000))
            sent += 100_000

    with pytest.raises(TooLarge, match="more than 1 MB at once"):
        talk(server(flood), 10, most=1_000_000)
    assert sent < 20_000_000


def test_a_silence_ends_it_long_before_the_time_is_up(server, monkeypatch):
    monkeypatch.setattr(guard, "_QUIET_SECONDS", 0.3)
    started = clock.monotonic()
    with pytest.raises(SourceError, match="took too long to answer"):
        talk(server(lambda caller: caller.sendall(b"a little")), 60)
    assert clock.monotonic() - started < 5


def test_a_server_may_take_as_long_as_a_statement_may(monkeypatch):
    """A database says nothing while it sorts. Hanging up before that would end loads that work."""
    assert guard.STATEMENT_SECONDS < guard._QUIET_SECONDS < guard.LOAD_SECONDS


@pytest.mark.parametrize("batches, fits", [(30, True), (1, False)])
def test_a_long_table_passes_and_one_long_row_does_not(server, batches, fits):
    """MySQL sends a whole table as one answer. What counts is how much of it the driver holds at once."""
    size, go_on = 3_000_000 // batches, threading.Semaphore(1)

    def table(caller):
        caller.recv(100)
        for _ in range(batches):
            go_on.acquire(timeout=5)
            caller.sendall(bytes(size))

    def fetchmany(n):
        left = size
        while left:
            piece = near.recv(left)
            if not piece:
                raise ConnectionError("the connection was closed in the middle of an answer")
            left -= len(piece)
        return [("a row",)]

    def load():
        nonlocal near
        with guard.line_to(server(table), [], 1, 10, 1_000_000) as line:
            near = socket.create_connection(("127.0.0.1", line.port))
            near.sendall(b"rows")
            cursor = mysql._Cursor(SimpleNamespace(fetchmany=fetchmany, description=["a"]), line)
            assert cursor.description == ["a"]
            for _ in range(batches):
                cursor.fetchmany(1)
                go_on.release()

    near = None
    with contextlib.nullcontext() if fits else pytest.raises(TooLarge, match="more than 1 MB at once"):
        load()
    near.close()


def test_a_server_that_is_not_there_is_reported():
    with socket.create_server(("127.0.0.1", 0)) as door:
        port = door.getsockname()[1]
    for wrong in (port, 99_999_999):
        with pytest.raises(SourceError, match="could not be reached"):
            talk(DB | {"host": "127.0.0.1", "port": wrong}, 2)


def little_postgres(caller, answers=True):
    """Just enough of the protocol for the real driver to sign in and run statements without rows."""
    def read(n):
        return caller.recv(n, socket.MSG_WAITALL)

    def say(kind, body=b""):
        caller.sendall(kind + struct.pack(">I", len(body) + 4) + body)

    while struct.unpack(">I", (first := read(struct.unpack(">I", read(4))[0] - 4))[:4])[0] in (80877103, 80877104):
        caller.sendall(b"N")  # no encryption here
    assert b"ann" in first
    say(b"R", bytes(4))
    say(b"Z", b"I")
    while kind := read(1):
        words = read(struct.unpack(">I", read(4))[0] - 4)
        if kind == b"Q" and answers:
            say(b"C", b"OK\0")
            say(b"Z", b"I" if words.startswith((b"COMMIT", b"ROLLBACK")) else b"T")


async def test_the_real_postgres_driver_works_over_a_line(server):
    assert await postgres.test_connection(server(little_postgres)) == (True, "Connection OK")


async def test_a_postgres_that_goes_quiet_after_the_sign_in_is_hung_up_on(server, monkeypatch):
    """The driver limits only the sign-in. Without the line this would wait for as long as the server likes."""
    monkeypatch.setattr(guard, "TEST_SECONDS", 1)
    started = clock.monotonic()
    ok, message = await postgres.test_connection(server(lambda caller: little_postgres(caller, answers=False)))
    assert not ok and message.startswith("The database took too long to answer") and clock.monotonic() - started < 6
    async with guard.testing(), guard.testing():  # both threads are free again
        assert await asyncio.wait_for(guard.in_test_thread(lambda: 1), 1) == 1


async def test_connection_tests_do_not_wait_for_ever(monkeypatch):
    monkeypatch.setattr(guard, "_TEST_WAIT", 0.05)
    async with guard.testing(), guard.testing():
        with pytest.raises(SourceError, match="Other connections are being tested"):
            async with guard.testing():
                pass


@pytest.fixture
def dialled(monkeypatch):
    """Where connections go, without making them. Addresses in `down` do not answer."""
    calls = []

    def dial(address, timeout):
        calls.append(address)
        if address[0] == "93.184.216.1":
            raise ConnectionRefusedError
        return socket.socketpair()[0]

    monkeypatch.setattr(socket, "create_connection", dial)
    return calls


async def test_postgres_connects_to_the_checked_address_under_its_own_name(lookups, dialled, monkeypatch):
    asked = {}

    def connect(**kwargs):
        asked.update(kwargs)
        raise psycopg.OperationalError('connection to "93.184.216.1" failed: password authentication failed for user "ann"')

    monkeypatch.setattr(psycopg, "connect", connect)
    lookups.append(["93.184.216.1", "93.184.216.2"])
    ok, message = await postgres.test_connection(DB)
    assert (ok, message) == (False, "The database refused the user name or the password.")
    assert dialled == [("93.184.216.1", 5432), ("93.184.216.2", 5432)]
    # Through our own line, but the certificate is still checked against the name.
    assert asked["host"] == "db.example.com" and asked["hostaddr"] == "127.0.0.1" and asked["port"] not in (None, 5432)
    assert asked["connect_timeout"] == 10


@pytest.mark.parametrize("connector", [postgres, mysql])
async def test_testing_a_connection_never_raises(lookups, dialled, monkeypatch, connector):
    def odd(*args, **kwargs):
        raise ValueError("embedded null character in pw-sekret")

    monkeypatch.setattr(psycopg, "connect", odd)
    monkeypatch.setattr(mysql, "_driver", lambda: SimpleNamespace(Error=DriverError, connect=odd))
    lookups.append(["93.184.216.2"])
    ok, message = await connector.test_connection(DB)
    assert not ok and "sekret" not in message and message.endswith(".")


@pytest.mark.parametrize("call", [postgres.list_tables, mysql.list_tables])
async def test_listing_tables_checks_the_address_too(lookups, call):
    lookups.append(["10.0.0.5"])
    with pytest.raises(net.BlockedHost):
        await call(DB)


class Cursor:
    """Hands out rows in batches and remembers what was asked of it."""

    def __init__(self, script):
        self.script, self.asked, self.rows, self.most = script, [], [], 0
        self.description = []

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else query.as_string(None)
        self.asked.append(text)
        for part, (columns, rows) in self.script.items():
            if part in text:
                if isinstance(rows, Exception):
                    raise rows
                self.description = [_Column(c) for c in columns]
                self.rows = list(rows)
                break
        return self

    def fetchmany(self, size):
        out, self.rows = self.rows[:size], self.rows[size:]
        self.most = max(self.most, len(out))
        return out

    def fetchone(self):
        return next(iter(self.fetchmany(1)), None)

    def fetchall(self):
        return self.fetchmany(len(self.rows))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class _Column(tuple):
    """psycopg gives an object with a name, the MySQL driver a tuple."""

    def __new__(cls, name):
        return super().__new__(cls, (name,))

    @property
    def name(self):
        return self[0]


class Connection(Cursor):
    undone = 0

    def cursor(self, name=None):
        return self

    def rollback(self):
        self.undone += 1


ORDERS = [(i, date(2026, 3, 1), Decimal("2.50"), datetime(2026, 3, 1, 12, tzinfo=UTC), None) for i in range(250)]
COLUMNS = ["id", "order_date", "total", "updated_at", "note"]


async def test_postgres_asks_once_for_the_newest_rows(lookups, monkeypatch):
    lookups.append(["93.184.216.1"])
    conn = Connection({
        "information_schema": ([], [("id", "integer"), ("updated_at", "timestamp"), ("order_date", "date")]),
        "FROM": (COLUMNS, ORDERS),
    })
    monkeypatch.setattr(postgres, "_connect", lambda cfg, addresses: conn)
    df, by = await postgres.load_table(DB, 'or"ders', 240)
    loads = [q for q in conn.asked if q.startswith("SELECT *")]
    assert loads == ['SELECT * FROM "or""ders" ORDER BY "order_date" DESC NULLS LAST LIMIT 240']
    assert by == "order_date" and df.shape == (240, 5) and conn.most < 240
    assert df.row(0) == (0, date(2026, 3, 1), 2.5, datetime(2026, 3, 1, 12), None)


async def test_postgres_loads_without_an_order_when_sorting_takes_too_long(lookups, monkeypatch):
    lookups.append(["93.184.216.1"])
    conn = Connection({
        "information_schema": ([], [("order_date", "date")]), "ORDER BY": ([], psycopg.errors.QueryCanceled("timeout")),
        "SELECT *": (COLUMNS, ORDERS),
    })
    monkeypatch.setattr(postgres, "_connect", lambda cfg, addresses: conn)
    df, by = await postgres.load_table(DB, "orders", 1000)
    assert by is None and len(df) == 250 and conn.undone == 1


@pytest.mark.parametrize(("fault", "says"), [
    (psycopg.errors.UndefinedTable('relation "orders" does not exist'), "no table called 'orders'"),
    (psycopg.errors.InsufficientPrivilege("permission denied"), "not allowed to read"),
    (psycopg.OperationalError('connection to server at "93.184.216.1" failed: timeout'), "could not be reached"),
    (psycopg.errors.QueryCanceled("statement timeout"), "too long"),
    (psycopg.errors.SyntaxError("near pw-sekret"), "code 42601"),
])
async def test_postgres_errors_are_sentences(lookups, monkeypatch, fault, says):
    lookups.append(["93.184.216.1"])
    conn = Connection({"information_schema": ([], []), "SELECT *": ([], fault)})
    monkeypatch.setattr(postgres, "_connect", lambda cfg, addresses: conn)
    with pytest.raises(SourceError, match=says) as caught:
        await postgres.load_table(DB, "orders")
    assert "93.184" not in str(caught.value) and "sekret" not in str(caught.value)


class DriverError(Exception):
    def __init__(self, errno, text=""):
        super().__init__(text)
        self.errno = errno


@pytest.fixture
def driver(lookups, dialled, monkeypatch):
    """Stands in for mysql.connector, which is optional."""
    lookups.append(["93.184.216.1", "93.184.216.2"])
    fake = SimpleNamespace(Error=DriverError, asked=[], conn=None)

    def connect(**kwargs):
        fake.asked.append(kwargs)
        if isinstance(fake.conn, Exception):
            raise fake.conn
        fake.conn.close = lambda: None
        return fake.conn

    fake.connect = connect
    monkeypatch.setattr(mysql, "_driver", lambda: fake)
    return fake


async def test_mysql_asks_once_for_the_newest_rows(driver, dialled):
    driver.conn = Connection({
        "SHOW COLUMNS": ([], [("id", b"int"), ("order_date", "date"), ("secret_invisible", "text")]),
        "max_execution_time": ([], DriverError(1193, "unknown variable")), "SELECT *": (COLUMNS, ORDERS),
    })
    df, by = await mysql.load_table(DB, "or`ders", 100_000)
    assert dialled == [("93.184.216.1", 3306), ("93.184.216.2", 3306)]
    assert [(a["host"], a["allow_local_infile"]) for a in driver.asked] == [("127.0.0.1", False)]
    assert [q for q in driver.conn.asked if q.startswith("SELECT")] == [
        "SELECT * FROM `or``ders` ORDER BY `order_date` DESC LIMIT 100000"]
    assert by == "order_date" and df.shape == (250, 5) and driver.conn.most <= 250


async def test_mysql_has_a_ceiling_for_what_it_sends_at_once(driver, monkeypatch):
    driver.conn = Connection({"SHOW COLUMNS": ([], []), "SELECT *": (COLUMNS, ORDERS)})
    ceilings, line = [], guard.Line

    def watched(hosts, port, seconds, most):
        ceilings.append(most)
        return line(hosts, port, seconds, most)

    monkeypatch.setattr(guard, "Line", watched)
    await mysql.load_table(DB, "orders")
    assert ceilings == [mysql._MOST_AT_ONCE]


async def test_mysql_falls_back_and_explains_itself(driver, lookups):
    driver.conn = Connection({
        "SHOW COLUMNS": ([], [("order_date", "date")]), "ORDER BY": ([], DriverError(3024)), "SELECT *": (COLUMNS, ORDERS),
    })
    df, by = await mysql.load_table(DB, "orders")
    assert by is None and len(df) == 250
    driver.conn = DriverError(1045, "Access denied for user 'ann'@'1.2.3.4' (using password: pw-sekret)")
    lookups.append(["93.184.216.2"])
    assert await mysql.test_connection(DB) == (False, "The database refused the user name or the password.")


async def test_a_server_with_endless_tables_is_only_listed_in_part(driver):
    driver.conn = Connection({"SHOW TABLES": ([], [(f"t{i}",) for i in range(9000)])})
    assert len(await mysql.list_tables(DB)) == 5000 and len(driver.conn.rows) == 4000


def test_wide_rows_come_in_smaller_batches_and_stop_at_the_limit():
    cursor = Cursor({"q": (["id", "note"], [(i, "x" * 100_000) for i in range(2000)])}).execute("q")
    with pytest.raises(TooLarge, match="Connect a view"):
        fetch(cursor, ["id", "note"], 100_000)
    assert cursor.most <= 40 and len(cursor.rows) > 1200


def test_the_first_row_comes_alone_and_batches_grow_slowly():
    class Asked(Cursor):
        sizes = []

        def fetchmany(self, size):
            self.sizes.append(size)
            return super().fetchmany(size)

    rows = [(None, None)] * 30 + [(i, "x" * 100_000) for i in range(60)]  # nothing in the first ones says what comes
    fetch(Asked({"q": (["id", "note"], rows)}).execute("q"), ["id", "note"], 100_000)
    assert Asked.sizes[:3] == [1, 10, 100] and max(Asked.sizes[3:]) <= 60
    Asked.sizes = []
    assert len(fetch(Asked({"q": (["id"], [(1,)] * 12_000)}).execute("q"), ["id"], 100_000)) == 12_000
    assert Asked.sizes[:5] == [1, 10, 100, 1000, 5000]


def test_columns_that_change_type_between_batches_keep_their_values():
    rows = [(None, 1)] * 100 + [("a", 2.5)] * 100 + [(7, None)]
    df = fetch(Cursor({"q": (["a", "b"], rows)}).execute("q"), ["a", "b"], 1000)
    assert df["a"].to_list() == [None] * 100 + ["a"] * 100 + ["7"] and df["b"].dtype == pl.Float64
    assert rows_to_frame([], ["a"]).shape == (0, 1)
    assert rows_to_frame([(2**70, uuid.UUID(int=1), b"\x01", {"k": 1}, True)], list("abcde")).row(0) == (
        str(2**70), str(uuid.UUID(int=1)), "01", '{"k": 1}', True)


async def test_a_table_cut_short_by_its_width_says_so(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CELLS", 100)
    raw = pl.DataFrame({"order_date": ["2026-03-01"] * 50, "n": range(50)})

    async def load(dataset):
        return raw, "order_date"

    monkeypatch.setattr(etl_service, "load_universal", load)
    source = SimpleNamespace(source_type="postgres")
    df, report = await etl_service.load_clean(source, await etl_service.fetch(source))
    assert len(df) == 50 and report["row_limit"] == {"rows": 50, "newest_first": True}
    assert report["warnings"][0].startswith("Only the newest 50 rows by order_date were loaded")


# ── Storage ───────────────────────────────────────────────────────────


@pytest.fixture
def bucket(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "s3")
    calls = []

    class Client:
        def __getattr__(self, name):
            def call(*args, **kwargs):
                calls.append((name, kwargs))
                return {"Body": SimpleNamespace(iter_chunks=lambda size: iter([b"ab", b"c"]))}
            return call

    monkeypatch.setattr(storage_service, "_build_client", Client)
    return calls


async def test_production_uploads_do_not_look_for_the_bucket(bucket, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    await storage_service.upload_bytes(b"x", "a.csv", uuid.uuid4())
    assert [name for name, _ in bucket] == ["put_object"]
    await storage_service.download_to("k", str(tmp_path / "f"))
    assert (tmp_path / "f").read_bytes() == b"abc"


async def test_one_client_with_short_timeouts_signs_links(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "s3")
    monkeypatch.setattr(settings, "AWS_ENDPOINT_URL_S3", "https://storage.example")
    storage_service._build_client.cache_clear()
    try:
        client = storage_service._client()
        assert client is storage_service._client()
        assert (client.meta.config.connect_timeout, client.meta.config.read_timeout) == (5, 20)
        assert client.meta.config.retries["total_max_attempts"] == 3  # the first try and two more
        plain = await storage_service.presigned_url("a/b.pdf")
        assert plain.startswith("https://storage.example/") and "disposition" not in plain
        named = httpx.URL(await storage_service.presigned_url("a/b.pdf", filename='Q1 "x"\r\nSet-Cookie: März.pdf'))
        assert named.params["response-content-disposition"] == 'attachment; filename="Q1 _x_Set-Cookie_ M_rz.pdf"'
    finally:
        storage_service._build_client.cache_clear()


async def test_a_local_link_carries_a_signed_name(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    plain = httpx.URL(await storage_service.presigned_url("a/b.pdf"))
    assert set(plain.params) == {"expires", "sig"}
    assert plain.params["sig"] == storage_service.sign_local("a/b.pdf", int(plain.params["expires"]))
    link = httpx.URL(await storage_service.presigned_url("a/b.pdf", filename="Sales: March.pdf"))
    expires, name = int(link.params["expires"]), link.params["name"]
    assert name == "Sales_ March.pdf" and link.path == "/local-files/a/b.pdf"
    assert link.params["sig"] == storage_service.sign_local("a/b.pdf", expires, name)
    assert link.params["sig"] != storage_service.sign_local("a/b.pdf", expires, "other.pdf")
    # A key that ends in a number is not mistaken for a shorter key with a name.
    assert storage_service.sign_local("a:1", 2) != storage_service.sign_local("a", 1, "2")
