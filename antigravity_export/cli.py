"""Command line interface: ``antigravity-export DOCUMENT.md``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .errors import ExportError
from .pipeline import DEFAULT_CSS, ExportOptions, ExportResult, export_markdown

EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2

_LABELS = {"pass": " ok ", "warn": "WARN", "fail": "FAIL"}


def _heading_depth(value: str) -> int:
    try:
        depth = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not an integer") from None
    if not 1 <= depth <= 6:
        raise argparse.ArgumentTypeError("must be between 1 and 6")
    return depth


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="antigravity-export",
        description=(
            "Export a Markdown document to a print-ready PDF with a table of "
            "contents and bookmarks, validating that the PDF reflects the source."
        ),
    )
    parser.add_argument("input", type=Path, nargs="?", help="Markdown file to export")
    parser.add_argument("-o", "--output", type=Path, help="PDF to write (default: <input>.pdf)")
    parser.add_argument("--css", type=Path, help="print stylesheet replacing the built-in one")
    parser.add_argument(
        "--dump-css",
        action="store_true",
        help="print the built-in stylesheet (a starting point for --css) and exit",
    )
    parser.add_argument("--no-toc", action="store_true", help="omit the table of contents")
    parser.add_argument(
        "--toc-depth",
        type=_heading_depth,
        default=3,
        metavar="N",
        help="deepest heading level listed in the table of contents (default: 3)",
    )
    parser.add_argument("--no-outline", action="store_true", help="omit PDF bookmarks")
    parser.add_argument(
        "--from",
        dest="source_format",
        default="gfm",
        metavar="FORMAT",
        help="Pandoc input format (default: gfm; use 'markdown' for Pandoc's own)",
    )
    parser.add_argument("--title", help="document and PDF title (default: first heading)")
    parser.add_argument("--html", type=Path, metavar="PATH", help="also write the intermediate HTML here")
    parser.add_argument("--keep-html", action="store_true", help="keep the HTML next to the PDF")
    parser.add_argument("--pandoc", default="pandoc", help="Pandoc executable (default: pandoc)")
    parser.add_argument("--browser", help="Chromium-based browser used for printing (auto-detected)")
    parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        metavar="SECONDS",
        help="time allowed for each Pandoc and browser run (default: 180)",
    )
    parser.add_argument("--strict", action="store_true", help="treat validation warnings as failures")
    parser.add_argument("--json", action="store_true", dest="as_json", help="print the report as JSON")
    parser.add_argument("-v", "--verbose", action="store_true", help="show the commands that are run")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None, stdout=None, stderr=None) -> int:
    """Run the command line; returns the process exit code."""
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.dump_css:
        stdout.write(DEFAULT_CSS.read_text(encoding="utf-8"))
        return EXIT_OK
    if args.input is None:
        parser.error("a Markdown file is required")

    try:
        result = export_markdown(
            ExportOptions(
                input=args.input,
                output=args.output,
                css=args.css,
                toc=not args.no_toc,
                toc_depth=args.toc_depth,
                outline=not args.no_outline,
                source_format=args.source_format,
                title=args.title,
                pandoc_bin=args.pandoc,
                browser=args.browser,
                html_output=args.html,
                keep_html=args.keep_html,
                timeout=args.timeout,
                strict=args.strict,
            ),
            log=(lambda message: print(message, file=stderr)) if args.verbose else None,
        )
    except ExportError as error:
        if args.as_json:
            stdout.write(json.dumps({"ok": False, "error": str(error)}) + "\n")
        else:
            print(f"antigravity-export: error: {error}", file=stderr)
        return EXIT_FAILED

    if args.as_json:
        payload = result.report.to_dict(args.strict)
        payload.update(
            output=str(result.output),
            pages=result.pdf.pages if result.pdf else 0,
            bookmarks=len(result.pdf.outline_titles) if result.pdf else 0,
        )
        stdout.write(json.dumps(payload, indent=2) + "\n")
    else:
        _print_report(result, stdout, strict=args.strict)
    return EXIT_OK if result.ok(args.strict) else EXIT_FAILED


def _print_report(result: ExportResult, stream, strict: bool) -> None:
    for check in result.report.checks:
        message = f": {check.message}" if check.message else ""
        print(f"[{_LABELS[check.status]}] {check.name}{message}", file=stream)

    if not result.pdf:
        return
    pages = result.pdf.pages
    bookmarks = len(result.pdf.outline_titles)
    if result.ok(strict):
        print(f"\nWrote {result.output} ({pages} pages, {bookmarks} bookmarks).", file=stream)
    else:
        problems = result.report.failed + (result.report.warnings if strict else [])
        print(
            f"\nWrote {result.output} ({pages} pages), but {len(problems)} validation "
            f"check(s) did not pass.",
            file=stream,
        )
