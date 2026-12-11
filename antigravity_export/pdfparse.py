"""Minimal PDF inspection without third-party dependencies.

Only what validation needs: the page count, the bookmark (outline) titles and
which pages carry no text.  It relies on Chromium's PDF writer, which does not
put objects into compressed object streams; other producers still work as long
as page and outline objects are readable.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field

_OBJ_RE = re.compile(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b(.*?)endobj", re.DOTALL)
_PAGE_RE = re.compile(rb"/Type\s*/Page(?!s)")
_PAGE_TREE_RE = re.compile(rb"/Type\s*/Pages\b")
_COUNT_RE = re.compile(rb"/Count\s+(\d+)")
_CONTENTS_RE = re.compile(rb"/Contents\s*(\[[^\]]*\]|\d+\s+0\s+R)")
_REF_RE = re.compile(rb"(\d+)\s+0\s+R")
_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_TEXT_OP_RE = re.compile(rb"(?<![A-Za-z])(?:TJ|Tj)(?![A-Za-z])")
_IMAGE_RE = re.compile(rb"/Subtype\s*/Image\b")
_TITLE_RE = re.compile(rb"/Title\s*")
_OUTLINE_ITEM_RE = re.compile(rb"/Dest\b|/Parent\b|/First\b|/Next\b")

_STRING_ESCAPES = {
    0x62: b"\b",
    0x66: b"\f",
    0x6E: b"\n",
    0x72: b"\r",
    0x74: b"\t",
}


@dataclass
class PdfInfo:
    pages: int = 0
    outline_titles: list[str] = field(default_factory=list)
    #: 1-based numbers of pages that were checked and carry no text.
    blank_pages: list[int] = field(default_factory=list)


def inspect_pdf(data: bytes) -> PdfInfo:
    """Summarise a PDF file held in memory."""
    objects = {
        int(match.group(1)): match.group(3)
        for match in _OBJ_RE.finditer(data)
    }

    page_bodies = [body for body in objects.values() if _PAGE_RE.search(body)]
    page_count = len(page_bodies)
    if not page_count:
        # Page objects hidden in object streams: fall back to the page tree.
        counts = [
            int(found.group(1))
            for body in objects.values()
            if _PAGE_TREE_RE.search(body)
            for found in _COUNT_RE.finditer(body)
        ]
        page_count = max(counts, default=0)

    info = PdfInfo(pages=page_count)

    for number, body in enumerate(page_bodies, start=1):
        streams = _content_streams(objects, body)
        if streams is None:
            continue  # content not readable: do not claim the page is blank
        has_text = any(_TEXT_OP_RE.search(stream) for stream in streams)
        if not has_text and not _has_image(objects, body):
            info.blank_pages.append(number)

    for body in objects.values():
        if _TITLE_RE.search(body) and _OUTLINE_ITEM_RE.search(body):
            info.outline_titles.extend(_titles_after(body))
    return info


def _has_image(objects: dict[int, bytes], page_body: bytes) -> bool:
    """Whether the page draws an image, directly or through a referenced object."""
    if _IMAGE_RE.search(page_body):
        return True
    return any(
        _IMAGE_RE.search(objects[int(ref.group(1))])
        for ref in _REF_RE.finditer(page_body)
        if int(ref.group(1)) in objects
    )


def _content_streams(objects: dict[int, bytes], page_body: bytes) -> list[bytes] | None:
    """Decompressed content of a page, or ``None`` when nothing is readable."""
    match = _CONTENTS_RE.search(page_body)
    if not match:
        return None
    streams = []
    for ref in _REF_RE.finditer(match.group(1)):
        obj = objects.get(int(ref.group(1)))
        if obj is None:
            continue
        for stream in _STREAM_RE.finditer(obj):
            try:
                streams.append(zlib.decompress(stream.group(1)))
            except zlib.error:
                streams.append(stream.group(1))
    return streams or None


def _titles_after(body: bytes) -> list[str]:
    titles = []
    for marker in _TITLE_RE.finditer(body):
        position = marker.end()
        while position < len(body) and body[position] in b" \t\r\n":
            position += 1
        if position >= len(body) or body[position] not in (0x28, 0x3C):
            continue
        if body[position] == 0x28:
            raw, _ = _read_literal(body, position)
        else:
            end = body.find(b">", position)
            if end < 0:
                continue
            hex_digits = re.sub(rb"[^0-9A-Fa-f]", b"", body[position + 1 : end])
            raw = bytes.fromhex(hex_digits[: len(hex_digits) // 2 * 2].decode("ascii"))
        titles.append(_decode_string(raw))
    return titles


def _read_literal(data: bytes, start: int) -> tuple[bytes, int]:
    """Read a PDF literal string starting at ``data[start] == '('``."""
    depth, position, out = 1, start + 1, bytearray()
    while position < len(data) and depth:
        byte = data[position]
        if byte == 0x5C:  # backslash
            following = data[position + 1] if position + 1 < len(data) else None
            if following is None:
                break
            if following in _STRING_ESCAPES:
                out += _STRING_ESCAPES[following]
                position += 2
            elif 0x30 <= following <= 0x37:
                digits = data[position + 1 : position + 4]
                octal = re.match(rb"[0-7]{1,3}", digits).group(0)
                out.append(int(octal, 8) & 0xFF)
                position += 1 + len(octal)
            elif following in (0x0A, 0x0D):  # line continuation
                position += 2
                if following == 0x0D and data[position : position + 1] == b"\n":
                    position += 1
            else:
                out.append(following)
                position += 2
        elif byte == 0x28:
            depth += 1
            out.append(byte)
            position += 1
        elif byte == 0x29:
            depth -= 1
            position += 1
            if depth:
                out.append(byte)
        else:
            out.append(byte)
            position += 1
    return bytes(out), position


def _decode_string(raw: bytes) -> str:
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")
