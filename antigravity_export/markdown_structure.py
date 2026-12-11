"""Light-weight structural analysis of a Markdown document.

The analysis follows CommonMark / GitHub-Flavored Markdown closely enough to
cross-check what Pandoc rendered.  It deliberately does not render anything.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

# ``#`` to ``######`` followed by a space (or nothing else on the line).
_ATX_RE = re.compile(r"^\s{0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
_SETEXT_RE = re.compile(r"^\s{0,3}(=+|-+)\s*$")
_QUOTE_RE = re.compile(r"^\s{0,3}>\s?")
_RAW_HTML_RE = re.compile(r"^\s{0,3}<(pre|script|style|textarea)\b", re.IGNORECASE)
_TABLE_JUNK_RE = re.compile(r"[^\s|:\-]")

# Wraps text that must be taken literally (code spans, backslash escapes) so
# that inline formatting is not stripped from inside it.
LITERAL_MARK = "\ue000"
_PROTECTED_RE = re.compile(f"({LITERAL_MARK}.*?{LITERAL_MARK})", re.DOTALL)
_PLACEHOLDER_BASE = 0xE100
_CODE_SPAN_RE = re.compile(r"(`+)[^`]*?\1")
_ESCAPE_RE = re.compile(r"\\[\\`*_{}\[\]()#+\-.!~|<>]")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_INLINE_MARKDOWN_PATTERNS = (
    r"\*\*(.+?)\*\*",
    r"__(.+?)__",
    r"\*(.+?)\*",
    r"(?<!\w)_(.+?)_(?!\w)",  # intra-word underscores are not emphasis
    r"~~(.+?)~~",
)


@dataclass
class MarkdownStructure:
    """What the source document contains, in document order."""

    headings: list[tuple[int, str]] = field(default_factory=list)  # (level, raw text)
    tables: int = 0
    code_blocks: int = 0
    #: Description of a code fence that is never closed, if any.
    unbalanced_fence: str | None = None

    def headings_up_to(self, max_level: int) -> list[tuple[int, str]]:
        return [h for h in self.headings if h[0] <= max_level]


def normalize_text(text: str) -> str:
    """Reduce heading text to a form comparable across Markdown, HTML and PDF.

    ``text`` is Markdown source for a heading.  Regions wrapped by
    :func:`protect_literal` (code spans, escapes) are kept as they are.
    """
    text = html.unescape(text)
    # Each literal region is hidden behind one placeholder character so that
    # formatting can be stripped from the rest of the string as a whole.
    literals: list[str] = []

    def _hide(match) -> str:
        region = match.group(1)[1:-1]  # without the surrounding marks
        literals.append(region[1:] if region.startswith("\\") else region.strip("`"))
        return chr(_PLACEHOLDER_BASE + len(literals) - 1)

    hidden = _PROTECTED_RE.sub(_hide, protect_literal(text))
    hidden = _IMAGE_RE.sub(r"\1", hidden)
    hidden = _LINK_RE.sub(r"\1", hidden)
    for pattern in _INLINE_MARKDOWN_PATTERNS:
        hidden = re.sub(pattern, r"\1", hidden)
    for index, literal in enumerate(literals):
        hidden = hidden.replace(chr(_PLACEHOLDER_BASE + index), literal)
    return " ".join(hidden.split())


def protect_literal(text: str) -> str:
    """Mark code spans and backslash escapes in Markdown ``text`` as literal."""
    text = _CODE_SPAN_RE.sub(lambda match: f"{LITERAL_MARK}{match.group(0)}{LITERAL_MARK}", text)
    return _ESCAPE_RE.sub(lambda match: f"{LITERAL_MARK}{match.group(0)}{LITERAL_MARK}", text)


def squash(text: str) -> str:
    """Comparison key that ignores all whitespace (PDF titles may lose wraps)."""
    return re.sub(r"\s+", "", text)


def _closes_fence(line: str, open_fence: tuple[str, int]) -> bool:
    match = _FENCE_RE.match(line)
    if not match:
        return False
    marker, info = match.group(1), match.group(2)
    return marker[0] == open_fence[0] and len(marker) >= open_fence[1] and not info.strip()


def _is_table_separator(line: str, previous: str) -> bool:
    """A pipe-table separator row directly below a header row.

    Only pipes, colons, dashes and spaces, with at least one dash per rule
    used by both Pandoc and GitHub.
    """
    if "|" not in line or "-" not in line or _TABLE_JUNK_RE.search(line):
        return False
    if not previous.strip() or _FENCE_RE.match(previous) or _ATX_RE.match(previous):
        return False
    return True


def analyze_markdown(text: str) -> MarkdownStructure:
    """Count headings, pipe tables and fenced code blocks in ``text``."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    structure = MarkdownStructure()

    open_fence: tuple[str, int] | None = None
    raw_html_tag: str | None = None
    in_comment = False
    in_front_matter = bool(lines) and lines[0].strip() == "---"

    for index, line in enumerate(lines):
        if in_front_matter:
            if index > 0 and line.strip() in ("---", "..."):
                in_front_matter = False
            continue

        # --- inside a multi-line construct: only look for its end -----------
        if open_fence is not None:
            if _closes_fence(line, open_fence):
                open_fence = None
            continue
        if raw_html_tag is not None:
            if f"</{raw_html_tag}" in line.lower():
                raw_html_tag = None
            continue
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue

        # --- multi-line constructs that start here --------------------------
        stripped = line.lstrip()
        if stripped.startswith("<!--"):
            in_comment = "-->" not in line
            continue
        raw_html = _RAW_HTML_RE.match(line)
        if raw_html:
            tag = raw_html.group(1).lower()
            if f"</{tag}" not in line.lower():
                raw_html_tag = tag
            continue
        fence = _FENCE_RE.match(line)
        if fence and not (fence.group(1)[0] == "`" and "`" in fence.group(2)):
            open_fence = (fence.group(1)[0], len(fence.group(1)))
            structure.code_blocks += 1
            continue

        # --- single-line constructs -----------------------------------------
        content = _QUOTE_RE.sub("", line)  # headings inside blockquotes count too
        previous = lines[index - 1] if index else ""

        atx = _ATX_RE.match(content)
        if atx:
            # An optional closing run of ``#`` is not part of the title, but a
            # trailing ``#`` glued to a word (``C#``) is.
            title = re.sub(r"\s+#+$", "", atx.group(1) or "")
            level = len(content) - len(content.lstrip("#"))
            structure.headings.append((level, title))
            continue

        if index and previous.strip():
            setext = _SETEXT_RE.match(line)
            if setext and not _ATX_RE.match(previous) and not _SETEXT_RE.match(previous):
                level = 1 if setext.group(1).startswith("=") else 2
                structure.headings.append((level, _QUOTE_RE.sub("", previous).strip()))
                continue
            if _is_table_separator(line, previous):
                structure.tables += 1

    if open_fence is not None:
        structure.unbalanced_fence = f"{open_fence[1]} x '{open_fence[0]}'"
    return structure
