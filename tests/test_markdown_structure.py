"""Tests for the Markdown structure analysis."""

import unittest

from antigravity_export.markdown_structure import analyze_markdown, normalize_text, squash

from tests.support import FIXTURES


class AnalyzeMarkdownTest(unittest.TestCase):
    def test_counts_the_fixture_document(self):
        structure = analyze_markdown((FIXTURES / "sample.md").read_text())

        self.assertEqual(
            structure.headings,
            [
                (1, "Sample Report"),
                (2, "Data"),
                (3, "Code"),
                (4, "Nested"),
                (2, "Notes"),
                (1, "Second Part"),
                (2, "The `OPTIMIZE` command"),
                (1, "Setext heading"),
            ],
        )
        self.assertEqual(structure.tables, 2)
        self.assertEqual(structure.code_blocks, 2)
        self.assertIsNone(structure.unbalanced_fence)

    def test_headings_up_to_filters_by_level(self):
        structure = analyze_markdown("# A\n\n## B\n\n### C\n\n## D\n")

        self.assertEqual(structure.headings_up_to(2), [(1, "A"), (2, "B"), (2, "D")])
        self.assertEqual(len(structure.headings_up_to(3)), 4)

    def test_ignores_markdown_inside_code_fences(self):
        text = "# Real\n\n```md\n# Not a heading\n\n| a | b |\n|---|---|\n\n```\n\n# Also real\n"

        structure = analyze_markdown(text)

        self.assertEqual(structure.headings, [(1, "Real"), (1, "Also real")])
        self.assertEqual(structure.tables, 0)
        self.assertEqual(structure.code_blocks, 1)

    def test_tilde_fences_and_longer_fences(self):
        text = "# A\n\n~~~~\n```\n# hidden\n~~~\n~~~~\n\n# B\n````\nstill code\n````\n"

        structure = analyze_markdown(text)

        self.assertEqual([title for _, title in structure.headings], ["A", "B"])
        self.assertEqual(structure.code_blocks, 2)

    def test_reports_an_unclosed_fence(self):
        structure = analyze_markdown("# A\n\n```python\nprint(1)\n")

        self.assertEqual(structure.unbalanced_fence, "3 x '`'")
        self.assertEqual(structure.code_blocks, 1)

    def test_thematic_breaks_are_not_setext_headings(self):
        structure = analyze_markdown("Intro paragraph.\n\n---\n\n# Title\n")

        self.assertEqual(structure.headings, [(1, "Title")])

    def test_setext_headings_need_a_paragraph_directly_above(self):
        structure = analyze_markdown("Title one\n---------\n\ntext\n===\n\n---\n")

        self.assertEqual(structure.headings, [(2, "Title one"), (1, "text")])

    def test_hashes_without_a_space_or_more_than_six_are_not_headings(self):
        structure = analyze_markdown("#Hashtag\n\n####### Seven\n\n###### Six\n")

        self.assertEqual(structure.headings, [(6, "Six")])

    def test_closing_hashes_are_stripped_but_glued_hashes_are_kept(self):
        structure = analyze_markdown("## Title ##\n\n## C#\n\n## #\n")

        self.assertEqual([title for _, title in structure.headings], ["Title", "C#", "#"])

    def test_headings_inside_blockquotes_count(self):
        structure = analyze_markdown("> ## Quoted\n\n> # Deeper\n")

        self.assertEqual(structure.headings, [(2, "Quoted"), (1, "Deeper")])

    def test_table_separators_need_a_header_row_above(self):
        text = "| a | b |\n|---|---|\n\n|---|---|\n\n```\n|---|---|\n```\n\n| a | b | c |\n|:--|--:|:-:|\n"

        self.assertEqual(analyze_markdown(text).tables, 2)

    def test_raw_html_blocks_and_comments_are_skipped(self):
        text = "<!--\n# hidden\n-->\n\n<pre>\n# hidden too\n</pre>\n\n# shown\n"

        self.assertEqual(analyze_markdown(text).headings, [(1, "shown")])

    def test_yaml_front_matter_is_skipped(self):
        structure = analyze_markdown("---\ntitle: Not a heading\n---\n# Real\n")

        self.assertEqual(structure.headings, [(1, "Real")])

    def test_windows_line_endings(self):
        structure = analyze_markdown("# A\r\n\r\n## B\r\n")

        self.assertEqual(structure.headings, [(1, "A"), (2, "B")])


class NormalizeTextTest(unittest.TestCase):
    def test_strips_inline_markdown(self):
        self.assertEqual(normalize_text("The **`OPTIMIZE`** and _VACUUM_ commands"), "The OPTIMIZE and VACUUM commands")
        self.assertEqual(normalize_text("[A link](https://x.example) to ![an image](a.png)"), "A link to an image")

    def test_unescapes_html_entities(self):
        self.assertEqual(normalize_text("Tips &amp; tricks &lt;advanced&gt;"), "Tips & tricks <advanced>")

    def test_keeps_underscores_inside_words(self):
        self.assertEqual(normalize_text("Using my_var with another_value"), "Using my_var with another_value")

    def test_code_spans_and_escapes_are_taken_literally(self):
        self.assertEqual(normalize_text("Run `a * b` now"), "Run a * b now")
        self.assertEqual(normalize_text("Escaped \\*stars\\*"), "Escaped *stars*")
        self.assertEqual(normalize_text("The `OPTIMIZE` command"), "The OPTIMIZE command")

    def test_collapses_whitespace(self):
        self.assertEqual(normalize_text("  spaced   out\ttitle  "), "spaced out title")
        self.assertEqual(squash("a b\tc\n\xa0d"), "abcd")


if __name__ == "__main__":
    unittest.main()
