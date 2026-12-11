"""Structural inspection of the HTML Pandoc produced."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from .markdown_structure import LITERAL_MARK, normalize_text

_TAG_RE = re.compile(r"<[^>]+>")
_CODE_RE = re.compile(r"<code\b[^>]*>(.*?)</code>", re.DOTALL)
_HEADING_RE = re.compile(r"<h([1-6])(?:\s[^>]*)?>(.*?)</h\1>", re.DOTALL)
_NAV_RE = re.compile(r'<nav\b[^>]*\bid="TOC"[^>]*>.*?</nav>', re.DOTALL)
_TOC_LINK_RE = re.compile(r'<a\s[^>]*\bhref="#')
_TABLE_RE = re.compile(r"<table(?=[\s>])")
_PRE_RE = re.compile(r"<pre(?=[\s>])")


@dataclass
class HtmlStructure:
    """What Pandoc rendered, mirroring :class:`MarkdownStructure`."""

    headings: list[tuple[int, str]]  # (level, plain text)
    tables: int
    code_blocks: int
    toc_entries: int  # ``-1`` when the document has no table of contents


def _plain_text(innerHTML: str) -> str:
    """Heading text without tags; ``<code>`` content is taken literally."""
    innerHTML = _CODE_RE.sub(
        lambda match: LITERAL_MARK + html.unescape(match.group(1)) + LITERAL_MARK, innerHTML
    )
    return normalize_text(_TAG_RE.sub("", innerHTML))


def inspect_html(html_text: str) -> HtmlStructure:
    """Count headings, tables, code blocks and TOC links in ``html_text``."""
    nav = _NAV_RE.search(html_text)
    toc_entries = -1
    body = html_text
    if nav:
        toc_entries = len(_TOC_LINK_RE.findall(nav.group(0)))
        body = html_text[: nav.start()] + html_text[nav.end() :]

    headings = [
        (int(match.group(1)), _plain_text(match.group(2)))
        for match in _HEADING_RE.finditer(body)
    ]
    return HtmlStructure(
        headings=headings,
        tables=len(_TABLE_RE.findall(body)),
        code_blocks=len(_PRE_RE.findall(body)),
        toc_entries=toc_entries,
    )
