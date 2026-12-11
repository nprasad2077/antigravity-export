"""Tests for the validation checks."""

import unittest

from antigravity_export.markdown_structure import analyze_markdown
from antigravity_export.validate import FAIL, PASS, WARN, ValidationReport
from antigravity_export.validate import validate_html, validate_markdown, validate_pdf

from tests.support import make_pdf, text_page

MATCHING_MD = "# Intro\n\n## Details\n\n| a | b |\n|---|---|\n\n```python\nx = 1\n```\n"
MATCHING_HTML = (
    '<nav id="TOC" role="doc-toc"><ul>'
    '<li><a href="#intro">Intro</a><ul><li><a href="#details">Details</a></li></ul></li>'
    "</ul></nav>"
    '<h1 id="intro">Intro</h1><h2 id="details">Details</h2>'
    "<table><tbody><tr><td>a</td><td>b</td></tr></tbody></table>"
    '<div class="sourceCode"><pre class="sourceCode"><code>x = 1</code></pre></div>'
)


def html_statuses(markdown, html, toc=True, toc_depth=3):
    report = ValidationReport()
    validate_html(html, analyze_markdown(markdown), toc=toc, toc_depth=toc_depth, report=report)
    return {check.name: check.status for check in report.checks}, report


def pdf_statuses(markdown, data, outline=True):
    report = ValidationReport()
    validate_pdf(data, analyze_markdown(markdown), outline=outline, report=report)
    return {check.name: check.status for check in report.checks}, report


class ValidateMarkdownTest(unittest.TestCase):
    def test_a_sound_document_passes(self):
        report = ValidationReport()
        validate_markdown(analyze_markdown("# A\n"), report)

        self.assertTrue(report.ok())

    def test_an_unclosed_fence_fails(self):
        report = ValidationReport()
        validate_markdown(analyze_markdown("# A\n\n```\n"), report)

        self.assertEqual([check.name for check in report.failed], ["markdown:code-fences-balanced"])

    def test_no_headings_only_warns(self):
        report = ValidationReport()
        validate_markdown(analyze_markdown("Just text.\n"), report)

        self.assertEqual([check.name for check in report.warnings], ["markdown:has-headings"])
        self.assertTrue(report.ok())
        self.assertFalse(report.ok(strict=True))


class ValidateHtmlTest(unittest.TestCase):
    def test_faithful_html_passes_every_check(self):
        statuses, report = html_statuses(MATCHING_MD, MATCHING_HTML)

        self.assertEqual(len(statuses), 4)
        self.assertEqual(set(statuses.values()), {PASS})
        self.assertTrue(report.ok(strict=True))

    def test_a_dropped_heading_fails(self):
        html = MATCHING_HTML.replace('<h2 id="details">Details</h2>', "")
        statuses, report = html_statuses(MATCHING_MD, html)

        self.assertEqual(statuses["html:headings-match-markdown"], FAIL)
        self.assertFalse(report.ok())

    def test_an_altered_heading_fails(self):
        html = MATCHING_HTML.replace(">Details</h2>", ">Particulars</h2>")
        statuses, _ = html_statuses(MATCHING_MD, html)

        self.assertEqual(statuses["html:headings-match-markdown"], FAIL)

    def test_heading_text_is_compared_ignoring_inline_markup(self):
        markdown = "## The `OPTIMIZE` command\n"
        html = '<h2 id="x">The <code>OPTIMIZE</code> command</h2>'
        statuses, _ = html_statuses(markdown, html, toc=False)

        self.assertEqual(statuses["html:headings-match-markdown"], PASS)

    def test_a_missing_table_fails(self):
        html = MATCHING_HTML.replace("<table>", "<div>").replace("</table>", "</div>")
        statuses, _ = html_statuses(MATCHING_MD, html)

        self.assertEqual(statuses["html:tables-match-markdown"], FAIL)

    def test_extra_pre_blocks_only_warn(self):
        html = MATCHING_HTML + "<pre>indented code</pre>"
        statuses, report = html_statuses(MATCHING_MD, html)

        self.assertEqual(statuses["html:code-blocks-match-markdown"], WARN)
        self.assertTrue(report.ok())
        self.assertFalse(report.ok(strict=True))

    def test_table_of_contents_must_match_the_requested_depth(self):
        _, report = html_statuses(MATCHING_MD, MATCHING_HTML, toc_depth=1)

        self.assertIn("html:table-of-contents", [check.name for check in report.failed])
        self.assertIn("lists 2", report.failed[0].message)

    def test_a_missing_table_of_contents_fails_when_requested(self):
        html = MATCHING_HTML.replace('<nav id="TOC" role="doc-toc">', "<nav>")
        statuses, _ = html_statuses(MATCHING_MD, html)

        self.assertEqual(statuses["html:table-of-contents"], FAIL)

    def test_table_of_contents_checks_are_skipped_when_disabled(self):
        statuses, _ = html_statuses(MATCHING_MD, "<h1>Intro</h1><h2>Details</h2>", toc=False)

        self.assertNotIn("html:table-of-contents", statuses)


class ValidatePdfTest(unittest.TestCase):
    MD = "# Intro\n\n## Details\n"

    def test_a_complete_pdf_passes(self):
        data = make_pdf([text_page(), text_page()], outline_titles=[b"Intro", b"Details"])
        statuses, report = pdf_statuses(self.MD, data)

        self.assertEqual(set(statuses.values()), {PASS})
        self.assertTrue(report.ok(strict=True))

    def test_a_truncated_file_fails_and_stops(self):
        data = make_pdf([text_page()])[:-40]
        statuses, _ = pdf_statuses(self.MD, data)

        self.assertEqual(statuses, {"pdf:file-complete": FAIL})

    def test_missing_bookmarks_fail_with_a_hint(self):
        data = make_pdf([text_page()])
        statuses, report = pdf_statuses(self.MD, data)

        self.assertEqual(statuses["pdf:bookmarks-match-markdown"], FAIL)
        self.assertIn("--no-outline", report.failed[0].message)

    def test_a_missing_bookmark_is_named(self):
        data = make_pdf([text_page()], outline_titles=[b"Intro"])
        statuses, report = pdf_statuses(self.MD, data)

        self.assertEqual(statuses["pdf:bookmarks-match-markdown"], FAIL)
        self.assertIn("'Details'", report.failed[0].message)

    def test_bookmark_comparison_ignores_lost_line_wraps(self):
        data = make_pdf([text_page()], outline_titles=[b"Intro", b"De tails"])
        statuses, _ = pdf_statuses("# Intro\n\n## De tails\n", data)

        self.assertEqual(statuses["pdf:bookmarks-match-markdown"], PASS)

    def test_blank_pages_only_warn(self):
        data = make_pdf([text_page(), b"", text_page()], outline_titles=[b"Intro", b"Details"])
        statuses, report = pdf_statuses(self.MD, data)

        self.assertEqual(statuses["pdf:no-blank-pages"], WARN)
        self.assertTrue(report.ok())

    def test_bookmarks_are_not_required_when_disabled(self):
        data = make_pdf([text_page()])
        statuses, report = pdf_statuses(self.MD, data, outline=False)

        self.assertNotIn("pdf:bookmarks-match-markdown", statuses)
        self.assertTrue(report.ok())


class ReportTest(unittest.TestCase):
    def test_to_dict_reflects_the_outcome(self):
        report = ValidationReport()
        report.add("a:pass", True, "fine")
        report.add("a:warn", None, "hmm")
        self.assertEqual(report.to_dict()["ok"], True)
        self.assertEqual(report.to_dict(strict=True)["ok"], False)
        self.assertEqual(report.to_dict()["checks"][0], {"name": "a:pass", "status": "pass", "message": "fine"})
        report.add("a:fail", False)
        self.assertFalse(report.to_dict()["ok"])


if __name__ == "__main__":
    unittest.main()
