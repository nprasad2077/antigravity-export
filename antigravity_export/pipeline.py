"""The export pipeline: Markdown -> HTML -> PDF, validated at every stage."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .chromium import find_browser, render_pdf
from .errors import ExportError
from .markdown_structure import MarkdownStructure, analyze_markdown, normalize_text
from .pandoc import build_html
from .pdfparse import PdfInfo, inspect_pdf
from .validate import ValidationReport, validate_html, validate_markdown, validate_pdf

DEFAULT_CSS = Path(__file__).resolve().parent / "styles" / "default.css"


@dataclass
class ExportOptions:
    input: Path
    #: Where the PDF is written (defaults to ``<input>.pdf``).
    output: Path | None = None
    #: Replaces the built-in print stylesheet.
    css: Path | None = None
    toc: bool = True
    toc_depth: int = 3
    outline: bool = True
    #: Pandoc input format: ``gfm`` (GitHub-Flavored) or ``markdown`` (Pandoc's own).
    source_format: str = "gfm"
    #: Document / PDF metadata title; defaults to the first heading.
    title: str | None = None
    pandoc_bin: str = "pandoc"
    #: Chromium-based browser; auto-detected when omitted.
    browser: str | None = None
    #: Keeps the intermediate HTML at this path.
    html_output: Path | None = None
    #: Keeps the intermediate HTML next to the PDF (``<pdf>.html``).
    keep_html: bool = False
    timeout: float = 180.0
    #: Treat validation warnings as failures.
    strict: bool = False

    def resolved_output(self) -> Path:
        return self.output if self.output is not None else self.input.with_suffix(".pdf")

    def resolved_html(self) -> Path | None:
        """Where the HTML is kept, or ``None`` when it is temporary."""
        if self.html_output is not None:
            return self.html_output
        if self.keep_html:
            return self.resolved_output().with_suffix(".html")
        return None


@dataclass
class ExportResult:
    output: Path
    structure: MarkdownStructure
    report: ValidationReport
    #: The intermediate HTML, when it was kept.
    html_path: Path | None = None
    pdf: PdfInfo | None = None
    #: Commands that were run, for logs and debugging.
    commands: list[list[str]] = field(default_factory=list)

    def ok(self, strict: bool = False) -> bool:
        return self.report.ok(strict)


def export_markdown(options: ExportOptions, log=None) -> ExportResult:
    """Run the pipeline and return its report.

    Raises :class:`ExportError` when the input or a required tool is unusable.
    Validation failures are reported through ``result.report``; the pipeline
    stops at the first stage that fails.
    """
    log = log or (lambda message: None)
    source = options.input
    if not source.is_file():
        raise ExportError(f"Input file not found: {source}")
    text = source.read_text(encoding="utf-8")
    if not text.strip():
        raise ExportError(f"Input file is empty: {source}")

    structure = analyze_markdown(text)
    report = ValidationReport()
    output = options.resolved_output()
    result = ExportResult(output, structure, report)
    validate_markdown(structure, report)
    if report.failed:
        return result

    browser = find_browser(options.browser)
    log(f"browser: {browser}")

    kept_html = options.resolved_html()
    with tempfile.TemporaryDirectory(prefix="antigravity-export-") as workdir:
        html_path = kept_html or Path(workdir) / f"{source.stem}.html"
        first_heading = next((normalize_text(t) for _, t in structure.headings if t.strip()), None)
        result.commands.append(
            build_html(
                source,
                html_path,
                css=options.css or DEFAULT_CSS,
                toc=options.toc,
                toc_depth=options.toc_depth,
                source_format=options.source_format,
                title=options.title or first_heading or source.stem,
                pandoc_bin=options.pandoc_bin,
                timeout=options.timeout,
            )
        )
        log(" ".join(result.commands[-1]))
        result.html_path = html_path if kept_html else None

        validate_html(
            html_path.read_text(encoding="utf-8"),
            structure,
            toc=options.toc,
            toc_depth=options.toc_depth,
            report=report,
        )
        if report.failed:
            return result

        output.parent.mkdir(parents=True, exist_ok=True)
        result.commands.append(
            render_pdf(html_path, output, browser, outline=options.outline, timeout=options.timeout)
        )
        log(" ".join(result.commands[-1]))

    data = output.read_bytes()
    validate_pdf(data, structure, outline=options.outline, report=report)
    result.pdf = inspect_pdf(data)
    return result
