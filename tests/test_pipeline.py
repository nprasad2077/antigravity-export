"""Tests for the pipeline's orchestration, with Pandoc and the browser faked."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from antigravity_export import pipeline
from antigravity_export.errors import ExportError
from antigravity_export.pipeline import ExportOptions, export_markdown

from tests.support import FIXTURES, make_pdf, text_page

MARKDOWN = (FIXTURES / "sample.md").read_text()
HEADING_TAGS = "".join(
    f"<h{level}>{title}</h{level}>"
    for level, title in [
        (1, "Sample Report"), (2, "Data"), (3, "Code"), (4, "Nested"), (2, "Notes"),
        (1, "Second Part"), (2, "The OPTIMIZE command"), (1, "Setext heading"),
    ]
)


def faithful_html():
    links = "".join(
        f'<li><a href="#{level}">{title}</a></li>'
        for level, title in [(1, "Sample Report"), (2, "Data"), (3, "Code"), (2, "Notes"),
                             (1, "Second Part"), (2, "The OPTIMIZE command"), (1, "Setext heading")]
    )
    return (
        f'<nav id="TOC"><ul>{links}</ul></nav>{HEADING_TAGS}'
        "<table></table><table></table><pre></pre><pre></pre>"
    )


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "doc.md"
        self.source.write_text(MARKDOWN)
        self.html = faithful_html()
        self.pdf = make_pdf([text_page()] * 3, outline_titles=[t.encode() for _, t in [
            (1, "Sample Report"), (2, "Data"), (3, "Code"), (4, "Nested"), (2, "Notes"),
            (1, "Second Part"), (2, "The OPTIMIZE command"), (1, "Setext heading")]])
        self.rendered = []

    def run_pipeline(self, **options):
        def fake_build_html(source, target, **kwargs):
            target.write_text(self.html)
            return ["pandoc", str(source)]

        def fake_render_pdf(html_path, pdf_path, browser, **kwargs):
            self.rendered.append(html_path)
            pdf_path.write_bytes(self.pdf)
            return ["browser", str(html_path)]

        # sys.executable is simply a file that exists, which is all discovery needs.
        options.setdefault("browser", __import__("sys").executable)
        with mock.patch.multiple(pipeline, build_html=fake_build_html, render_pdf=fake_render_pdf):
            return export_markdown(ExportOptions(input=self.source, **options))

    def test_a_faithful_export_passes_and_reports_the_pdf(self):
        result = self.run_pipeline()

        self.assertTrue(result.ok())
        self.assertEqual(result.pdf.pages, 3)
        self.assertEqual(len(result.pdf.outline_titles), 8)
        self.assertEqual(result.output, self.root / "doc.pdf")
        self.assertTrue((self.root / "doc.pdf").exists())
        self.assertIsNone(result.html_path)

    def test_the_html_is_temporary_unless_kept(self):
        kept = self.run_pipeline(keep_html=True)

        self.assertEqual(kept.html_path, self.root / "doc.html")
        self.assertTrue(kept.html_path.read_text().startswith("<nav"))

        explicit = self.root / "build" / "page.html"
        result = self.run_pipeline(html_output=explicit)
        self.assertEqual(result.html_path, explicit)
        self.assertTrue(explicit.exists())

    def test_the_output_location_is_honoured_and_created(self):
        target = self.root / "deep" / "nested" / "report.pdf"

        result = self.run_pipeline(output=target)

        self.assertTrue(target.exists())
        self.assertEqual(result.output, target)

    def test_a_problem_in_the_html_stops_before_printing(self):
        self.html = self.html.replace("<h1>Second Part</h1>", "")

        result = self.run_pipeline()

        self.assertFalse(result.ok())
        self.assertEqual(self.rendered, [])
        self.assertIsNone(result.pdf)
        self.assertEqual([c.name for c in result.report.failed], ["html:headings-match-markdown"])

    def test_a_problem_in_the_pdf_is_reported_with_the_page_count(self):
        self.pdf = make_pdf([text_page()])

        result = self.run_pipeline()

        self.assertFalse(result.ok())
        self.assertEqual([c.name for c in result.report.failed], ["pdf:bookmarks-match-markdown"])
        self.assertEqual(result.pdf.pages, 1)

    def test_an_unclosed_fence_stops_before_any_tool_runs(self):
        self.source.write_text("# A\n\n```\nunterminated\n")

        result = self.run_pipeline()

        self.assertFalse(result.ok())
        self.assertEqual(self.rendered, [])
        self.assertEqual([c.name for c in result.report.failed], ["markdown:code-fences-balanced"])

    def test_strict_mode_turns_warnings_into_failure(self):
        self.html = faithful_html().replace("<pre></pre><pre></pre>", "<pre></pre>" * 3)

        result = self.run_pipeline(strict=True)

        self.assertEqual(result.report.failed, [])
        self.assertTrue(len(result.report.warnings) == 1)
        self.assertFalse(result.ok())

    def test_a_missing_or_empty_input_is_an_error(self):
        with self.assertRaises(ExportError):
            export_markdown(ExportOptions(input=self.root / "missing.md"))
        (self.root / "empty.md").write_text("  \n")
        with self.assertRaises(ExportError):
            export_markdown(ExportOptions(input=self.root / "empty.md"))

    def test_an_unknown_browser_is_an_error_before_pandoc_runs(self):
        with mock.patch.object(pipeline, "build_html") as build:
            with self.assertRaises(ExportError):
                export_markdown(ExportOptions(input=self.source, browser=self.root / "no-such-browser"))

        build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
