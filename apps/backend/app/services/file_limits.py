"""Refuse data that would not fit in memory, before the memory is spent.

The whole app runs in one process on a small server, so a file that unpacks to more than the
server holds would end every session, not only the upload. A compressed file is measured by what
is in it, never by what it says about itself, and all data is measured again once it is read.
"""
from __future__ import annotations

import functools
import mmap
import os
import posixpath
import re
import struct
import zipfile
from array import array
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple
from xml.parsers import expat

import polars as pl

from app.config import settings
from app.services.connectors.errors import SourceError, TooLarge

MAX_COLUMNS = 1_000  # each one is profiled, stored and described to the AI
EXPORT_LESS = "Export the last two years, or fewer columns."
_CHUNK = 1 << 20


def max_unpacked_bytes() -> int:
    """Text and numbers after unpacking. Cleaning can need twice this, next to the app and DuckDB."""
    return settings.MAX_UPLOAD_MB * 6 * 1_000_000


def max_sheet_cells() -> int:
    """A spreadsheet cell takes 80 bytes while it is read, or 160 with text in it. A CSV cell takes 16."""
    return settings.MAX_CELLS // 5


def max_rows(columns: int) -> int:
    return settings.MAX_CELLS // max(columns, 1)


def check_file_size(size: int) -> None:
    if size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise TooLarge(
            f"This file is {size / 1024 / 1024:,.1f} MB and the limit is {settings.MAX_UPLOAD_MB} MB. {EXPORT_LESS}"
        )


def check_cells(rows: int, columns: int = 1, limit: int | None = None, advice: str = EXPORT_LESS) -> None:
    if columns > MAX_COLUMNS:
        raise TooLarge(f"This data has {columns:,} columns and the limit is {MAX_COLUMNS:,}. {advice}")
    limit = limit or settings.MAX_CELLS
    if rows * columns > limit:
        raise TooLarge(f"This data holds {rows * columns:,} cells (rows x columns) and the limit is {limit:,}. {advice}")


def check_unpacked(size: int, advice: str = "") -> None:
    if size > max_unpacked_bytes():
        raise TooLarge(
            f"This data takes more than {max_unpacked_bytes() // 1_000_000} MB once it is unpacked, which is the limit. "
            + (advice or "Export the last two years, or leave out columns with long text.")
        )


def check_frame(df: pl.DataFrame) -> pl.DataFrame:
    """Measure what was read. A repeated text is held once until something changes it, then once per row."""
    check_cells(df.height, df.width)
    size = df.estimated_size()
    for name, dtype in df.schema.items():
        if dtype in (pl.Categorical, pl.Enum):
            text = pl.col(name).cast(pl.Utf8).str.len_bytes().cast(pl.UInt64)
            size += df.group_by(name).len("rows").select((text * pl.col("rows")).sum()).item() or 0
    check_unpacked(int(size))
    return df


# ── Parquet ───────────────────────────────────────────────────────────

_PARQUET_DAMAGED = "This Parquet file is damaged. Write it again, or export it as CSV."
_DIFFERENCES = 7  # DELTA_BYTE_ARRAY: each text says how much of the last one to repeat


def check_parquet(path: str) -> None:
    """Add up the pages. The totals at the end of the file are only a claim; a page that is larger than
    its own header says cannot be unpacked. Reading a batch to measure it would unpack whole pages first.
    """
    import pyarrow.parquet as pq

    meta = pq.read_metadata(path)
    check_cells(meta.num_rows, max(meta.num_columns, 1))
    groups = [meta.row_group(g) for g in range(meta.num_row_groups)]
    check_cells(sum(group.num_rows for group in groups), max(meta.num_columns, 1))
    values = entries = unpacked = packed = 0
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for group in groups:
            for c in range(group.num_columns):
                column = group.column(c)
                start = column.dictionary_page_offset if column.has_dictionary_page else column.data_page_offset
                packed += column.total_compressed_size
                # More than the file holds means the same bytes for several columns.
                if packed > os.path.getsize(path) or min(start, column.total_compressed_size) < 0:
                    raise SourceError(_PARQUET_DAMAGED)
                width = _fixed_width(meta.schema.column(c))
                for page in _pages(data, start, start + column.total_compressed_size):
                    values += page.values  # more than the rows when a column holds lists
                    entries += page.entries
                    unpacked += max(page.size, page.values * width)  # one stored value can stand for many
    check_cells(max(values, entries))
    check_unpacked(unpacked)


def _fixed_width(column: Any) -> int:
    return max(column.length, 0) if column.physical_type == "FIXED_LEN_BYTE_ARRAY" else 0


class _Page(NamedTuple):
    size: int
    values: int
    entries: int  # in a dictionary, for the values of other pages


def _pages(data: mmap.mmap, at: int, end: int) -> Iterator[_Page]:
    while at < end:
        try:
            header, at = _struct(data, at)
            size, stored = header[2], header[3]
            plain, dictionary, second = header.get(5, {}), header.get(7, {}), header.get(8, {})
            page = _Page(size, plain.get(1, 0) + second.get(1, 0), dictionary.get(1, 0))
        except (IndexError, KeyError, RecursionError) as exc:
            raise SourceError(_PARQUET_DAMAGED) from exc
        if not all(0 <= n < 1 << 31 for n in (stored, *page)):
            raise SourceError(_PARQUET_DAMAGED)
        if _DIFFERENCES in (plain.get(2), second.get(4)):
            raise SourceError(
                "This Parquet file stores its text with delta encoding, whose size cannot be known in advance. "
                "Write it again without that, or export it as CSV."
            )
        yield page
        at += stored


def _struct(data: mmap.mmap, at: int) -> tuple[dict[int, Any], int]:
    """One Thrift structure in the compact form: {field number: value}, and where it ends."""
    fields: dict[int, Any] = {}
    number = 0
    while data[at]:
        kind, step = data[at] & 15, data[at] >> 4
        at += 1
        if step:
            number += step
        else:
            number, at = _integer(data, at)
        if kind in (4, 5, 6):
            fields[number], at = _integer(data, at)
        elif kind == 8:  # text, such as the smallest value on the page
            length, at = _varint(data, at)
            at += length
        elif kind == 12:
            fields[number], at = _struct(data, at)
        elif kind not in (1, 2):  # yes and no have no value of their own; nothing else belongs here
            raise KeyError(kind)
    return fields, at + 1


def _integer(data: mmap.mmap, at: int) -> tuple[int, int]:
    n, at = _varint(data, at)
    return (n >> 1) ^ -(n & 1), at


def _varint(data: mmap.mmap, at: int) -> tuple[int, int]:
    n = shift = 0
    while data[at] > 127:
        n |= (data[at] & 127) << shift
        shift, at = shift + 7, at + 1
        if shift > 63:
            raise IndexError
    return n | data[at] << shift, at + 1


# ── Excel ─────────────────────────────────────────────────────────────

NOT_A_WORKBOOK = "This file is named .xlsx but is not an Excel workbook. Save it again from Excel, or export it as CSV."
PROTECTED = "This workbook is protected with a password. Remove the password in Excel, save it, and upload it again."
_DAMAGED = "This workbook is damaged. Open it in Excel, save it again, and upload the new copy."
_BACKWARDS = "The rows of this sheet are stored out of order. Open it in Excel, save it again, and upload the new copy."
_SAVE_AS_CSV = "Delete stray cells far from the table, save it as CSV, or export fewer rows or columns."
_MOST_LISTED = 4 * _CHUNK  # for the parts that only list the others
_PLACE = re.compile(r"([A-Za-z]{1,3})([0-9]{1,7})")
_ROW = re.compile(r"[0-9]{1,7}")
_UTF_16 = re.compile(rb"\xff\xfe|\xfe\xff|\0|.\0", re.DOTALL)

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WORKBOOK = (
    f'<workbook xmlns="{_MAIN}" xmlns:r="{_LINKS}"><workbookPr date1904="%d"/>'
    '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
)
_WORKBOOK_LINKS = (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId1" Type="{_LINKS}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
)


def copy_first_sheet(path: str, target: str) -> None:
    """Write the first sheet of a workbook to a new one, measured on the way. Only the copy should be read.

    Two programs can see different things in one archive: parts under the same name, links that
    appear twice, two lists of contents. So measuring the original says little about what a reader
    will find in it.
    """
    room = max_unpacked_bytes()
    with zipfile.ZipFile(path) as book, zipfile.ZipFile(target, "w") as copy:
        parts = {i.filename.lower(): i for i in book.infolist()}

        def unpack(name: str, to: str = "", parser: Any = None, check: Callable[[], None] | None = None) -> None:
            nonlocal room
            info = parts[name]
            # The size in a zip's index is only a claim. Raising it makes the reader go to the real end.
            info.file_size = room + 2 * _CHUNK
            begun = False
            with book.open(info) as stream:
                output = copy.open(to, "w") if to else None
                try:
                    while piece := stream.read(_CHUNK):
                        room -= len(piece)
                        check_unpacked(max_unpacked_bytes() - room)
                        if parser:
                            if not begun and _UTF_16.match(piece):  # expat would follow it, the reader would not
                                raise SourceError(_DAMAGED)
                            begun = True
                            parser.Parse(piece)
                        if check:
                            check()
                        if output:
                            output.write(piece)
                    if parser:
                        parser.Parse(b"", True)
                finally:
                    if output:
                        output.close()

        def listed(name: str, *wanted: str) -> list[tuple[str, dict[str, str]]]:
            found: list[tuple[str, dict[str, str]]] = []

            def start(tag: str, attributes: dict[str, str]) -> None:
                if _local(tag) in wanted:
                    found.append((_local(tag), attributes))

            before = room

            def check() -> None:
                if before - room > _MOST_LISTED:
                    raise SourceError(
                        "This workbook holds more names than can be read here. Copy the table into a new workbook."
                    )

            unpack(name, parser=_parser(start), check=check)
            return found

        if "xl/workbook.xml" not in parts or "xl/_rels/workbook.xml.rels" not in parts:
            raise SourceError(NOT_A_WORKBOOK)
        about = listed("xl/workbook.xml", "sheet", "workbookPr")
        links = [a for _, a in listed("xl/_rels/workbook.xml.rels", "Relationship")]
        sheet = _first_table([a for tag, a in about if tag == "sheet"], links)
        if sheet not in parts:
            raise SourceError(_DAMAGED)

        text = array("L")  # length of each shared text, so repeats of a long one can be added up
        if "xl/sharedstrings.xml" in parts:
            unpack("xl/sharedstrings.xml", "xl/sharedStrings.xml", *_measure_texts(text))
        if "xl/styles.xml" in parts:  # says which numbers are dates
            unpack("xl/styles.xml", "xl/styles.xml")
        unpack(sheet, "xl/worksheets/sheet1.xml", *_measure_cells(text))
        since_1904 = any(a.get("date1904") in ("1", "true") for tag, a in about if tag == "workbookPr")
        copy.writestr("xl/workbook.xml", _WORKBOOK % since_1904)
        copy.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_LINKS)


def _first_table(sheets: list[dict[str, str]], links: list[dict[str, str]]) -> str:
    """The part that holds the first sheet. A chart can have a sheet to itself, which has no cells."""
    by_id = {link.get("Id"): link for link in links}
    if len(by_id) < len(links):
        raise SourceError(_DAMAGED)
    for sheet in sheets:
        link = by_id.get(next((v for k, v in sheet.items() if k.endswith(":id")), None), {})
        if not link.get("Type", "").endswith("/chartsheet"):
            return posixpath.normpath(posixpath.join("/xl", link.get("Target", ""))).lstrip("/").lower()
    raise SourceError(_DAMAGED)


def _parser(start: Callable[..., None], end: Callable[[str], None] | None = None) -> Any:
    """Reads names the way the Excel reader does: as written, in UTF-8, whatever the file declares."""
    def refuse(*_: Any) -> None:  # Excel never writes one, and it is what makes a small file expand
        raise SourceError(_DAMAGED)

    parser = expat.ParserCreate("utf-8")
    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler = start
    if end:
        parser.EndElementHandler = end
    return parser


@functools.lru_cache(maxsize=1000)  # asked four times for every cell
def _local(tag: str) -> str:
    return tag.rpartition(":")[2]


def _measure_texts(lengths: array[int]) -> tuple[Any, Callable[[], None]]:
    def start(tag: str, _: dict[str, str]) -> None:
        if _local(tag) == "si":
            lengths.append(0)

    def text(data: str) -> None:
        if lengths:
            lengths[-1] += len(data) if data.isascii() else len(data.encode())

    parser = _parser(start)
    parser.CharacterDataHandler = text
    return parser, lambda: check_cells(len(lengths), 1, max_sheet_cells(), _SAVE_AS_CSV)


def _measure_cells(text: array[int]) -> tuple[Any, Callable[[], None]]:
    """The reader makes room for every cell from the first to the last one in use, so a sheet with
    two filled cells in opposite corners asks for 17 billion.

    A cell or a row that leaves out its address follows the one before it, by the reader's own rules.
    """
    limit = max_sheet_cells()
    row = column = here = rows = columns = filled = size = 0
    first = last = None  # rows of the first and the last filled cell
    inside = finished = waiting = shared = False
    digits: list[str] = []

    def start(tag: str, attributes: dict[str, str]) -> None:
        nonlocal row, column, here, rows, columns, filled, first, last, inside, waiting, shared
        name = _local(tag)
        if not inside:
            inside = name == "sheetData" and not finished
        elif name == "c":
            here, waiting, shared = row, True, attributes.get("t") == "s"
            if "r" in attributes:
                place = _PLACE.fullmatch(attributes["r"])
                if not place:
                    raise SourceError(_DAMAGED)
                column, here = _column_number(place[1]), int(place[2]) - 1
                if here < 0:
                    raise SourceError(_DAMAGED)
        elif name == "row":
            if "r" in attributes:
                if not _ROW.fullmatch(attributes["r"]):
                    raise SourceError(_DAMAGED)
                row = int(attributes["r"]) - 1
        elif name in ("v", "is", "f"):
            if waiting:  # a cell with a format and nothing in it is skipped, so it has not counted until now
                waiting = False
                filled += 1
                if here >= rows:
                    rows = here + 1
                if column >= columns:
                    columns = column + 1
                first, last = here if first is None else first, here
            if shared and name == "v":
                digits.clear()
                parser.CharacterDataHandler = digits.append

    def end(tag: str) -> None:
        nonlocal row, column, size, inside, finished, waiting
        name = _local(tag)
        if not inside:
            return
        if name == "c":
            column, waiting = column + 1, False
        elif name == "row":
            row, column = row + 1, 0
        elif name == "v" and shared:
            parser.CharacterDataHandler = None
            at = int("".join(digits) or 0)
            size += text[at] if 0 <= at < len(text) else 0
        elif name == "sheetData":
            inside, finished = False, True
            _in_order(first, last)

    def check() -> None:
        check_cells(rows, columns, limit, _SAVE_AS_CSV)
        check_cells(filled, 1, limit, _SAVE_AS_CSV)
        check_unpacked(size)

    parser = _parser(start, end)
    return parser, check


def _in_order(first: int | None, last: int | None) -> None:
    """The reader takes the last cell's row minus the first one's. Below zero, that wraps round to four billion."""
    if first is not None and last is not None and last < first:
        raise SourceError(_BACKWARDS)


@functools.lru_cache(maxsize=MAX_COLUMNS)
def _column_number(letters: str) -> int:
    """Counted from zero."""
    n = 0
    for letter in letters.upper():
        n = n * 26 + ord(letter) - 64
    return n - 1


# ── Excel 97-2003 ─────────────────────────────────────────────────────

_END = 0xFFFFFFFA  # sector numbers from here on are markers, not places


def check_xls(path: str) -> None:
    """The same for the old format: a small file system holding one list of records."""
    with open(path, "rb") as f:
        body = f.read()
    try:
        book = _workbook_stream(body)
    except (struct.error, IndexError, ValueError) as exc:
        raise ValueError("Not a readable .xls workbook") from exc
    limit = max_sheet_cells()
    cell_kinds = {0x0006, 0x00BD, 0x00D6, 0x00FD, 0x0203, 0x0204, 0x0205, 0x027E}
    # Every sheet is read, each as a full block of cells, so they are added up.
    earlier_sheets = rows = columns = at = 0
    first = last = None
    while at + 4 <= len(book):
        kind, length = struct.unpack_from("<HH", book, at)
        whole = at + 4 + length <= len(book)
        if kind == 0x0809:  # a new sheet
            _in_order(first, last)
            earlier_sheets, rows, columns, first, last = earlier_sheets + rows * columns, 0, 0, None, None
        elif kind == 0x002F:
            raise SourceError(PROTECTED)
        elif kind in cell_kinds and length >= 6 and whole:
            row, column = struct.unpack_from("<HH", book, at + 4)
            if kind == 0x00BD:  # several cells side by side; the last two bytes say where they end
                column = max(column, struct.unpack_from("<H", book, at + 2 + length)[0])
            rows, columns = max(rows, row + 1), max(columns, column + 1)
            first, last = row if first is None else first, row
        elif kind == 0x0200 and length >= 12 and whole:  # the size the sheet claims, which is also trusted
            _, end, _, last = struct.unpack_from("<IIHH", book, at + 4)
            check_cells(end, last, limit, _SAVE_AS_CSV)
        check_cells(earlier_sheets + rows * columns, 1, limit, _SAVE_AS_CSV)
        at += 4 + length
    _in_order(first, last)


def _workbook_stream(body: bytes) -> bytes:
    size = 1 << struct.unpack_from("<H", body, 30)[0]
    if size not in (512, 4096):
        raise ValueError("sector size")
    per_sector = size // 4

    def sector(n: int) -> bytes:
        return body[(n + 1) * size:(n + 2) * size]

    def numbers(n: int) -> tuple[int, ...]:
        return struct.unpack(f"<{per_sector}I", sector(n))

    table = [n for n in struct.unpack_from("<109I", body, 76) if n < _END]
    more, left = struct.unpack_from("<II", body, 68)
    while more < _END and left and len(table) <= len(body) // size:
        *entries, more = numbers(more)
        table += [n for n in entries if n < _END]
        left -= 1
    following = [n for place in table for n in numbers(place)]

    def chain(n: int) -> bytes:
        out = []
        while n < _END:
            out.append(sector(n))
            n = following[n]
            if len(out) > len(following):
                raise ValueError("the file loops")
        return b"".join(out)

    directory = chain(struct.unpack_from("<I", body, 48)[0])
    for at in range(0, len(directory) - 127, 128):
        entry = directory[at:at + 128]
        name = entry[:max(struct.unpack_from("<H", entry, 64)[0] - 2, 0)].decode("utf-16-le", "replace")
        if name.lower() in ("workbook", "book"):
            start, length = struct.unpack_from("<II", entry, 116)
            if length < struct.unpack_from("<I", body, 56)[0]:
                raise ValueError("too small to hold a sheet")
            return chain(start)[:length]
    raise ValueError("no workbook inside")
