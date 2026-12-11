"""Tests for browser discovery, PDF printing and the Pandoc command line.

A fake browser script stands in for Chromium so these tests need no real
browser; the real tools are exercised by the end-to-end tests.
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

from antigravity_export.chromium import find_browser, render_pdf
from antigravity_export.errors import ExportError
from antigravity_export.pandoc import build_html, compatibility_flags, pandoc_version

from tests.support import browser_args, write_fake_browser


class FindBrowserTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_an_explicit_path_is_used_when_it_exists(self):
        browser = self.root / "Browser"
        browser.write_text("#!/bin/sh\n")

        self.assertEqual(find_browser(str(browser)), str(browser))

    def test_an_explicit_program_name_is_resolved_on_the_path(self):
        self.assertEqual(find_browser("my-chromium", which=lambda name: f"/usr/bin/{name}"), "/usr/bin/my-chromium")

    def test_a_missing_explicit_browser_is_an_error(self):
        with self.assertRaises(ExportError):
            find_browser(str(self.root / "missing"), which=lambda name: None)

    def test_the_environment_variable_wins_over_installed_browsers(self):
        chosen = self.root / "Chosen"
        chosen.write_text("")

        found = find_browser(None, environ={"ANTIGRAVITY_BROWSER": str(chosen)}, candidates=())

        self.assertEqual(found, str(chosen))

    def test_installed_browsers_are_tried_in_order(self):
        second = self.root / "Second"
        second.write_text("")

        found = find_browser(None, environ={}, candidates=(str(self.root / "First"), str(second)))

        self.assertEqual(found, str(second))

    def test_a_browser_on_the_path_is_the_last_resort(self):
        found = find_browser(None, environ={}, candidates=(), path_names=("chromium",), which=lambda name: "/opt/" + name)

        self.assertEqual(found, "/opt/chromium")

    def test_no_browser_at_all_is_an_error_with_guidance(self):
        with self.assertRaises(ExportError) as context:
            find_browser(None, environ={}, candidates=(), which=lambda name: None)

        self.assertIn("--browser", str(context.exception))


class RenderPdfTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.html = self.root / "doc.html"
        self.html.write_text("<h1>Hi</h1>")
        self.pdf = self.root / "out" / "doc.pdf"

    def test_prints_headlessly_without_headers_and_with_bookmarks(self):
        browser = write_fake_browser(self.root)

        command = render_pdf(self.html, self.pdf, str(browser))

        # "$@" in the script excludes the program itself.
        self.assertEqual(browser_args(self.root), command[1:])
        for flag in ("--headless=new", "--no-pdf-header-footer", "--generate-pdf-document-outline"):
            self.assertIn(flag, command)
        self.assertIn(f"--print-to-pdf={self.pdf}", command)
        self.assertTrue(self.pdf.read_bytes().startswith(b"%PDF"))

    def test_bookmarks_are_optional(self):
        browser = write_fake_browser(self.root)

        command = render_pdf(self.html, self.pdf, str(browser), outline=False)

        self.assertNotIn("--generate-pdf-document-outline", command)

    def test_uses_a_private_profile_and_a_file_url(self):
        browser = write_fake_browser(self.root)

        command = render_pdf(self.html, self.pdf, str(browser))

        profile = next(arg for arg in command if arg.startswith("--user-data-dir="))
        self.assertNotIn("Application Support", profile)
        self.assertEqual(command[-1], self.html.resolve().as_uri())

    def test_a_stale_pdf_is_not_left_behind_when_the_render_fails(self):
        browser = self.root / "broken"
        browser.write_text("#!/bin/sh\nexit 3\n")
        browser.chmod(0o755)
        self.pdf.parent.mkdir()
        self.pdf.write_bytes(b"%PDF stale")

        with self.assertRaises(ExportError) as context:
            render_pdf(self.html, self.pdf, str(browser))

        self.assertIn("status 3", str(context.exception))
        self.assertFalse(self.pdf.exists())

    def test_a_browser_that_writes_nothing_is_an_error(self):
        browser = self.root / "silent"
        browser.write_text("#!/bin/sh\ntrue\n")
        browser.chmod(0o755)

        with self.assertRaises(ExportError):
            render_pdf(self.html, self.pdf, str(browser))

    def test_a_hanging_browser_times_out(self):
        browser = self.root / "hang"
        browser.write_text("#!/bin/sh\nsleep 30\n")
        browser.chmod(0o755)

        with self.assertRaises(ExportError) as context:
            render_pdf(self.html, self.pdf, str(browser), timeout=0.5, runner=subprocess.run)

        self.assertIn("timed out", str(context.exception))


class PandocCommandTest(unittest.TestCase):
    def fake_runner(self, stdout="", returncode=0):
        def run(command, **kwargs):
            if command[1] == "--version":
                return subprocess.CompletedProcess(command, returncode, stdout, "")
            Path(command[command.index("--output") + 1]).write_text("<html></html>")
            return subprocess.CompletedProcess(command, returncode, "", "")

        return run

    def test_version_is_parsed(self):
        version = pandoc_version(runner=self.fake_runner("pandoc 3.14\nFeatures: ...\n"))

        self.assertEqual(version, (3, 14))

    def test_an_old_pandoc_is_rejected(self):
        with self.assertRaises(ExportError):
            pandoc_version(runner=self.fake_runner("pandoc 1.19.2"))

    def test_flags_follow_the_pandoc_version(self):
        self.assertEqual(compatibility_flags((3, 14)), ["--syntax-highlighting", "--embed-resources"])
        self.assertEqual(compatibility_flags((3, 4)), ["--highlight-style", "--embed-resources"])
        self.assertEqual(compatibility_flags((2, 9)), ["--highlight-style", "--self-contained"])

    def test_builds_a_self_contained_document_with_a_table_of_contents(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "in.md").write_text("# A\n")
            css = root / "style.css"
            css.write_text("h1{}")

            command = build_html(root / "in.md", root / "out.html", css=css, title="My doc", runner=self.fake_runner("pandoc 3.14"))

        self.assertEqual(command[1], str(root / "in.md"))
        for flag in ("--standalone", "--embed-resources", "--syntax-highlighting=tango", "--toc", "--toc-depth=3", "--variable", "pagetitle=My doc"):
            self.assertIn(flag, command)
        self.assertEqual(command[command.index("--css") + 1], str(css))

    def test_table_of_contents_and_highlighting_can_be_disabled(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "in.md").write_text("# A\n")

            command = build_html(root / "in.md", root / "out.html", toc=False, highlight_style=None, runner=self.fake_runner("pandoc 3.14"))

        self.assertNotIn("--toc", command)
        self.assertIn("--no-highlight", command)

    def test_a_failing_pandoc_reports_its_error_output(self):
        def run(command, **kwargs):
            if command[1] == "--version":
                return subprocess.CompletedProcess(command, 0, "pandoc 3.14", "")
            return subprocess.CompletedProcess(command, 2, "", "Error: bad input")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "in.md").write_text("# A\n")
            with self.assertRaises(ExportError) as context:
                build_html(root / "in.md", root / "out.html", runner=run)

        self.assertIn("bad input", str(context.exception))


class FakeBrowserSanityTest(unittest.TestCase):
    def test_the_fake_browser_acts_like_the_real_interface(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            browser = write_fake_browser(root)
            target = root / "x.pdf"

            subprocess.run([str(browser), f"--print-to-pdf={target}", "--flag"], check=True)

            self.assertTrue(target.read_bytes().startswith(b"%PDF"))
            self.assertEqual(browser_args(root), [f"--print-to-pdf={target}", "--flag"])


if __name__ == "__main__":
    unittest.main()
