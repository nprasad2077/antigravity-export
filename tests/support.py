"""Shared helpers for the test suite."""

from __future__ import annotations

import os
import zlib
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# A stand-in for a Chromium binary: records its arguments and writes a file
# where --print-to-pdf points, which is all the pipeline needs from a browser.
FAKE_BROWSER = r"""#!/bin/sh
printf '%s\n' "$@" > "@ARGS@"
target=$(printf '%s\n' "$@" | sed -n 's/^--print-to-pdf=//p')
printf '%s' '@PAYLOAD@' > "$target"
echo "fake browser: written" >&2
"""


def write_fake_browser(directory: Path, payload: str = "%PDF-1.4 fake") -> Path:
    args_file = directory / "browser-args.txt"
    script = directory / "fake-browser"
    script.write_text(FAKE_BROWSER.replace("@ARGS@", str(args_file)).replace("@PAYLOAD@", payload))
    script.chmod(0o755)
    return script


def browser_args(directory: Path) -> list[str]:
    return (directory / "browser-args.txt").read_text().splitlines()


def _stream(content: bytes) -> bytes:
    compressed = zlib.compress(content)
    return b"<< /Length %d >>\nstream\n" % len(compressed) + compressed + b"\nendstream"


def make_pdf(
    page_contents: list[bytes],
    outline_titles: list[bytes] | None = None,
    document_title: bytes = b"Document title",
    raw_outline_titles: list[bytes] | None = None,
) -> bytes:
    """Build a small PDF resembling Chromium's output: page objects, content
    streams, bookmarks and an information dictionary.

    ``outline_titles`` are plain title bytes placed inside parentheses;
    ``raw_outline_titles`` are complete PDF string objects, e.g. ``b"<FEFF...>"``.
    """
    objects: dict[int, bytes] = {}
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R /Outlines 100 0 R >>"
    kids = b" ".join(b"%d 0 R" % (10 + index) for index in range(len(page_contents)))
    objects[2] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(page_contents), kids)
    for index, content in enumerate(page_contents):
        objects[10 + index] = (
            b"<< /Type /Page /Parent 2 0 R /Contents %d 0 R /Resources << >> >>" % (60 + index)
        )
        objects[60 + index] = _stream(content)

    titles = [b"(" + title + b")" for title in (outline_titles or [])] + (raw_outline_titles or [])
    first = b"/First 110 0 R /Last %d 0 R" % (110 + len(titles) - 1) if titles else b""
    objects[100] = b"<< /Type /Outlines /Count %d %s >>" % (len(titles), first)
    for index, title in enumerate(titles):
        objects[110 + index] = (
            b"<< /Title " + title + b" /Parent 100 0 R /Dest [ 10 0 R /XYZ 0 0 0 ] >>"
        )
    objects[900] = b"<< /Title (%s) /Producer (test) >>" % document_title

    data = b"%PDF-1.7\n"
    for number in sorted(objects):
        data += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    return data + b"trailer\n<< /Size 1000 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"


def text_page(text: bytes = b"hello") -> bytes:
    return b"BT /F1 12 Tf 72 720 Td (" + text + b") Tj ET"


def skip_unless_tools():
    """Return (reason, pandoc, browser) for end-to-end tests."""
    from antigravity_export.chromium import find_browser
    from antigravity_export.errors import ExportError

    pandoc = os.environ.get("ANTIGRAVITY_TEST_PANDOC", "pandoc")
    if not _runnable(pandoc):
        return "Pandoc is not installed", None, None
    try:
        browser = find_browser()
    except ExportError:
        return "No Chromium-based browser is installed", None, None
    return None, pandoc, browser


def _runnable(program: str) -> bool:
    import shutil
    import subprocess

    try:
        subprocess.run([program, "--version"], capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True
