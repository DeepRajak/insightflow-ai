"""Get the words out of a PDF, Word file, slide deck or text file. Nothing is stored."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePath
from xml.etree import ElementTree

SUFFIXES = {".pdf", ".docx", ".pptx", ".txt", ".md"}
MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 60
MAX_CHARS = 20_000
# An Office file is a zip. A small one can unpack to gigabytes, so parts are capped.
_MAX_PART = 8 * 1024 * 1024


class CannotRead(ValueError):
    """The message is safe to show."""


def _part(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    with archive.open(name) as part:
        body = part.read(_MAX_PART + 1)
    if len(body) > _MAX_PART:
        raise CannotRead("This file is too large to read once unpacked.")
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise CannotRead("This file is not laid out like a normal Office file.")
    return ElementTree.fromstring(body)


def _paragraphs(root: ElementTree.Element) -> list[str]:
    """Word and PowerPoint both keep text in `t` inside `p`, under different namespaces."""
    out = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            pieces = [
                (node.text or "") if node.tag.endswith("}t") else " "
                for node in p.iter() if node.tag.endswith(("}t", "}tab", "}br"))
            ]
            text = "".join(pieces).strip()
            if text:
                out.append(text)
    return out


def _office(body: bytes, suffix: str) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            if suffix == ".docx":
                return "\n\n".join(_paragraphs(_part(archive, "word/document.xml")))
            slides = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            slides.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
            return "\n\n".join("\n".join(_paragraphs(_part(archive, n))) for n in slides[:MAX_PAGES])
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise CannotRead("This file could not be opened. Save it again, or paste the text.") from exc


def _pdf(body: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted and not reader.decrypt(""):
            raise CannotRead("This PDF has a password. Remove it, or paste the text.")
        return "\n\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PAGES])
    except CannotRead:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise CannotRead("This PDF could not be read. Paste the text instead.") from exc


def tidy(text: str) -> str:
    """Join lines that were only broken to fit the page, and drop runs of blank space."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    out: list[str] = []
    for line in lines:
        wrapped = out and len(out[-1]) >= 60 and not re.search(r"[.:;!?]$", out[-1]) and line[:1].islower()
        if wrapped:
            out[-1] += f" {line}"
        else:
            out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def read(filename: str, body: bytes) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix not in SUFFIXES:
        raise CannotRead("Use a PDF, Word file, PowerPoint file or plain text.")
    if len(body) > MAX_BYTES:
        raise CannotRead("This file is over 10 MB. Paste the part you want checked.")
    if suffix == ".pdf":
        text = _pdf(body)
    elif suffix in (".docx", ".pptx"):
        text = _office(body, suffix)
    else:
        text = body.decode("utf-8", errors="replace")
    text = tidy(text)
    if not text:
        raise CannotRead("There is no text in this file. If it is a scan, paste the text instead.")
    return text
