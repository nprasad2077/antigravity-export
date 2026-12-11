"""Validation checks for the Markdown source, the HTML and the PDF.

The central guarantee is that the PDF reflects the Markdown document: every
heading survives into the HTML, the table of contents and the PDF bookmarks.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .htmlinspect import inspect_html
from .markdown_structure import MarkdownStructure, normalize_text, squash
from .pdfparse import inspect_pdf

PASS, WARN, FAIL = "pass", "warn", "fail"


@dataclass
class Check:
    name: str
    status: str
    message: str = ""


@dataclass
class ValidationReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, ok: bool | None, message: str = "") -> Check:
        """Record a check: ``True`` passes, ``False`` fails, ``None`` warns."""
        status = PASS if ok else (FAIL if ok is False else WARN)
        self.checks.append(Check(name, status, message))
        return self.checks[-1]

    @property
    def failed(self) -> list[Check]:
        return [check for check in self.checks if check.status == FAIL]

    @property
    def warnings(self) -> list[Check]:
        return [check for check in self.checks if check.status == WARN]

    def ok(self, strict: bool = False) -> bool:
        """True when nothing failed (and, in strict mode, nothing warned)."""
        if self.failed:
            return False
        return not (strict and self.warnings)

    def to_dict(self, strict: bool = False) -> dict:
        return {
            "ok": self.ok(strict),
            "checks": [
                {"name": check.name, "status": check.status, "message": check.message}
                for check in self.checks
            ],
        }


def _describe(items) -> str:
    items = list(items)
    shown = ", ".join(f"{item!r}" for item in items[:5])
    return shown + (f" (+{len(items) - 5} more)" if len(items) > 5 else "")


def _compare(expected, actual) -> list:
    """Items expected but missing from ``actual``."""
    return list((Counter(expected) - Counter(actual)).elements())


def validate_markdown(structure: MarkdownStructure, report: ValidationReport) -> None:
    if structure.unbalanced_fence:
        report.add(
            "markdown:code-fences-balanced",
            False,
            f"a code fence ({structure.unbalanced_fence}) is never closed; "
            "everything after it would render as code",
        )
    else:
        report.add("markdown:code-fences-balanced", True)

    if structure.headings:
        report.add("markdown:has-headings", True, f"{len(structure.headings)} heading(s)")
    else:
        report.add(
            "markdown:has-headings",
            None,
            "no headings found: the table of contents and PDF bookmarks will be empty",
        )


def validate_html(
    html_text: str,
    structure: MarkdownStructure,
    *,
    toc: bool,
    toc_depth: int,
    report: ValidationReport,
) -> None:
    rendered = inspect_html(html_text)

    missing = _compare(
        ((level, squash(normalize_text(text))) for level, text in structure.headings),
        ((level, squash(text)) for level, text in rendered.headings),
    )
    report.add(
        "html:headings-match-markdown",
        not missing,
        f"{len(rendered.headings)} heading(s) rendered"
        if not missing
        else f"missing or altered: {_describe(missing)}",
    )

    report.add(
        "html:tables-match-markdown",
        rendered.tables == structure.tables,
        f"{rendered.tables} table(s)"
        if rendered.tables == structure.tables
        else f"Markdown has {structure.tables} table(s) but HTML has {rendered.tables}",
    )

    if rendered.code_blocks < structure.code_blocks:
        report.add(
            "html:code-blocks-match-markdown",
            False,
            f"Markdown has {structure.code_blocks} code block(s) but HTML has {rendered.code_blocks}",
        )
    elif rendered.code_blocks > structure.code_blocks:
        report.add(
            "html:code-blocks-match-markdown",
            None,
            f"HTML has {rendered.code_blocks} <pre> block(s) for {structure.code_blocks} fenced "
            "block(s); the extra ones are probably indented code or raw HTML",
        )
    else:
        report.add("html:code-blocks-match-markdown", True, f"{rendered.code_blocks} code block(s)")

    if not toc:
        return
    if rendered.toc_entries < 0:
        report.add("html:table-of-contents", False, "the table of contents is missing")
        return
    expected = structure.headings_up_to(toc_depth)
    if rendered.toc_entries == len(expected):
        report.add(
            "html:table-of-contents",
            True,
            f"{len(expected)} entr{'y' if len(expected) == 1 else 'ies'} up to depth {toc_depth}",
        )
    else:
        report.add(
            "html:table-of-contents",
            False,
            f"{len(expected)} heading(s) up to depth {toc_depth} but the table of contents "
            f"lists {rendered.toc_entries}",
        )


def validate_pdf(
    data: bytes,
    structure: MarkdownStructure,
    *,
    outline: bool,
    report: ValidationReport,
) -> None:
    complete = data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]
    report.add(
        "pdf:file-complete",
        complete,
        "valid header and trailer" if complete else "not a complete PDF file",
    )
    if not complete:
        return

    info = inspect_pdf(data)
    report.add(
        "pdf:has-pages",
        info.pages > 0,
        f"{info.pages} page(s)" if info.pages else "no pages found",
    )

    if info.blank_pages:
        report.add(
            "pdf:no-blank-pages",
            None,
            f"page(s) without text: {_describe(info.blank_pages)}",
        )
    else:
        report.add("pdf:no-blank-pages", True, f"all {info.pages} page(s) contain text")

    if not outline:
        return
    if not structure.headings:
        report.add("pdf:bookmarks-match-markdown", True, "document has no headings")
        return

    missing = _compare(
        (squash(normalize_text(text)) for _, text in structure.headings),
        (squash(title) for title in info.outline_titles),
    )
    if missing and not info.outline_titles:
        report.add(
            "pdf:bookmarks-match-markdown",
            False,
            "the PDF has no bookmarks; the browser may be too old "
            "(pass --no-outline to skip this check)",
        )
    elif missing:
        report.add(
            "pdf:bookmarks-match-markdown",
            False,
            f"{len(info.outline_titles)} bookmark(s), missing: {_describe(missing)}",
        )
    else:
        report.add(
            "pdf:bookmarks-match-markdown",
            True,
            f"{len(info.outline_titles)} bookmark(s), one per heading",
        )
