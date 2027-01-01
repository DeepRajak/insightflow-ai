"""Get the words out of a PDF, Word file, slide deck or text file. Nothing is stored.

A small file can unpack to gigabytes or ask for hours of work, and the whole app shares one small
server. So what comes out is measured on the way, one file is read at a time, and each has a few
seconds. A thread cannot be stopped from outside: it has to notice by itself that its time is up.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import re
import sys
import time
import zipfile
import zlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePath
from typing import Any
from xml.parsers import expat

SUFFIXES = {".pdf", ".docx", ".pptx", ".txt", ".md"}
MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 60
MAX_CHARS = 20_000
READ_SECONDS = 20
_WAIT_SECONDS = 45  # for the files of other people and for this one
_MAX_UNPACKED = 16 * 1024 * 1024  # all parts of an Office file together
_MAX_DRAWN = 8 * 1024 * 1024  # what the pages of a PDF draw, counted again for each page that uses it
_MAX_TEXT = 1_000_000  # before spaces are tidied. Far more than is checked, and little enough to hold
_MOST_PARTS = 10_000  # each takes half a kilobyte before anything is read
_MOST_NAMES = 5_000  # of tags and attributes. The XML parser keeps every one; Word uses a few hundred
_MAX_TAG = 1 << 20
_MAX_DEPTH = 250
_PIECE = 1 << 16

_reading = ThreadPoolExecutor(1, "document")


class CannotRead(ValueError):
    """The message is safe to show."""


_TOO_SLOW = "This file took too long to read. Paste the text instead."
_TOO_LARGE = "This file is too large to read once unpacked. Paste the part you want checked."
_ODD = "This file is not laid out like a normal Office file."


class _TimeUp(BaseException):
    """Not an Exception, or a library that carries on after a fault would carry on after this too."""


@contextlib.contextmanager
def _until(end: float) -> Iterator[None]:
    """Stop what runs in this thread once the time is up, wherever it is.

    Looking at the clock between two pages is not enough: one page can hold hours of work. Python
    calls `look` each time a function starts, and an error raised there ends the work.
    """
    def look(*_: Any) -> None:
        if time.monotonic() > end:
            raise _TimeUp

    before = sys.gettrace()
    sys.settrace(look)
    try:
        yield
    except _TimeUp:
        raise CannotRead(_TOO_SLOW) from None
    finally:
        sys.settrace(before)


# ── Word and PowerPoint ───────────────────────────────────────────────


class _Words:
    """Takes the paragraphs out of the XML while it is being unpacked, and keeps nothing else.

    Word and PowerPoint both keep text in `t` inside `p`, under different prefixes.
    """

    def __init__(self) -> None:
        self.paragraphs: list[str] = []
        self._open: list[tuple[int, list[str]]] = []  # a text box sits inside the paragraph it hangs on
        self._in_text = False
        self._depth = self._size = 0

    def parser(self) -> Any:
        parser = expat.ParserCreate()
        parser.StartDoctypeDeclHandler = self._refuse  # Office never writes one, and it is what makes a small file expand
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        parser.CharacterDataHandler = self._text
        return parser

    def _refuse(self, *_: Any) -> None:
        raise CannotRead(_ODD)

    def _start(self, tag: str, _: dict[str, str]) -> None:
        self._depth += 1
        if self._depth > _MAX_DEPTH:
            raise CannotRead(_ODD)
        name = tag.rpartition(":")[2]
        if name == "p":
            self._open.append((len(self.paragraphs), []))
            self.paragraphs.append("")  # its place, so that the order is that of the document
        elif self._open and name in ("tab", "br"):
            self._open[-1][1].append(" ")
        self._in_text = name == "t"

    def _text(self, data: str) -> None:
        if self._in_text and self._open:
            self._size += len(data)
            _check_length(self._size)
            self._open[-1][1].append(data)

    def _end(self, tag: str) -> None:
        self._depth -= 1
        self._in_text = False
        if tag.rpartition(":")[2] != "p" or not self._open:
            return
        place, pieces = self._open.pop()
        text = "".join(pieces).strip()
        if text:
            self.paragraphs[place] = text
        elif place == len(self.paragraphs) - 1:
            self.paragraphs.pop()


def _office(body: bytes, suffix: str, end: float) -> str:
    if body.count(b"PK\x01\x02") > _MOST_PARTS:
        raise CannotRead(_ODD)
    room = _MAX_UNPACKED

    def words(name: str) -> list[str]:
        nonlocal room
        part = archive.getinfo(name)
        if part.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):  # others can ask for any amount of memory
            raise CannotRead(_ODD)
        found = _Words()
        parser, taken = found.parser(), 0
        with archive.open(part) as stream:
            while piece := stream.read(_PIECE):
                room -= len(piece)
                if room < 0:
                    raise CannotRead(_TOO_LARGE)
                if time.monotonic() > end:
                    raise CannotRead(_TOO_SLOW)
                parser.Parse(piece)
                taken += len(piece)
                if len(parser.intern) > _MOST_NAMES or taken - max(parser.CurrentByteIndex, 0) > _MAX_TAG:
                    raise CannotRead(_ODD)
        parser.Parse(b"", True)
        return [text for text in found.paragraphs if text]

    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            if suffix == ".docx":
                return "\n\n".join(words("word/document.xml"))
            slides = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d{1,6}\.xml", n)]
            slides.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
            return "\n\n".join("\n".join(words(n)) for n in slides[:MAX_PAGES])
    except (zipfile.BadZipFile, zlib.error, expat.ExpatError, EOFError, KeyError, NotImplementedError, RuntimeError) as exc:
        raise CannotRead("This file could not be opened. Save it again, or paste the text.") from exc


# ── PDF ───────────────────────────────────────────────────────────────


def _pdf(body: bytes, end: float) -> str:
    from pypdf import PdfReader, apply_configuration
    from pypdf.errors import PyPdfError

    # The library allows 75 MB for each stream and two million steps, and both are held in memory.
    limits = dict.fromkeys((
        "zlib_maximum_output_length", "lzw_maximum_output_length", "run_length_maximum_output_length",
        "ascii85_maximum_output_length", "brotli_maximum_output_length", "array_based_stream_maximum_output_length",
    ), _MAX_UNPACKED)
    try:
        with _until(end), apply_configuration(
            **limits, stream_parsing_work_maximum_count=400_000, page_tree_maximum_page_entries=200_000,
        ):
            reader = PdfReader(io.BytesIO(body))
            if reader.is_encrypted and not reader.decrypt(""):
                raise CannotRead("This PDF has a password. Remove it, or paste the text.")
            pages = list(reader.pages[:MAX_PAGES])
            drawn = 0
            for page in pages:  # all of them first, so a file that is refused costs next to nothing
                for size in _sizes(page):
                    drawn += size
                    if drawn > _MAX_DRAWN:
                        raise CannotRead(_TOO_LARGE)
            texts, length = [], 0
            for page in pages:
                texts.append(page.extract_text() or "")
                length += len(texts[-1])
                _check_length(length)
            return "\n\n".join(texts)
    except CannotRead:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise CannotRead("This PDF could not be read. Paste the text instead.") from exc


def _sizes(page: Any) -> Iterator[int]:
    """Of each stream the page is drawn from. One that several pages share counts for each of them."""
    from pypdf.generic import ArrayObject, StreamObject

    content = page.get("/Contents")
    content = content.get_object() if content is not None else None
    for piece in content if isinstance(content, ArrayObject) else [content]:
        stream = piece.get_object() if piece is not None else None
        if isinstance(stream, StreamObject):
            yield len(stream.get_data())


# ── Any file ──────────────────────────────────────────────────────────


def _check_length(characters: int) -> None:
    if characters > _MAX_TEXT:
        raise CannotRead(
            f"This has more than {_MAX_TEXT:,} characters and the limit is {MAX_CHARS:,}. Paste the part you want checked."
        )


def tidy(text: str) -> str:
    """Join lines that were only broken to fit the page, and drop runs of blank space."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    out: list[str] = []
    last, length = "", 0  # the line before, and how long the joined one is so far
    for line in lines:
        wrapped = length >= 60 and not last.endswith((".", ":", ";", "!", "?")) and line[:1].islower()
        # Joined at the end: adding to one long text again and again would copy it each time.
        out += [" " if wrapped else "\n", line]
        last, length = line, length + 1 + len(line) if wrapped else len(line)
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def read(filename: str, body: bytes) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix not in SUFFIXES:
        raise CannotRead("Use a PDF, Word file, PowerPoint file or plain text.")
    if len(body) > MAX_BYTES:
        raise CannotRead("This file is over 10 MB. Paste the part you want checked.")
    end = time.monotonic() + READ_SECONDS
    if suffix == ".pdf":
        text = _pdf(body, end)
    elif suffix in (".docx", ".pptx"):
        text = _office(body, suffix, end)
    else:
        text = body.decode("utf-8", errors="replace")
        _check_length(len(text))
    text = tidy(text)
    if not text:
        raise CannotRead("There is no text in this file. If it is a scan, paste the text instead.")
    return text


async def read_in_turn(filename: str, body: bytes) -> str:
    """`read`, outside the event loop and one file at a time. Raises CannotRead when its turn does not come."""
    try:
        async with asyncio.timeout(_WAIT_SECONDS):
            return await asyncio.get_running_loop().run_in_executor(_reading, read, filename, body)
    except TimeoutError:
        raise CannotRead("Other files are being read right now. Try again in a minute, or paste the text.") from None
