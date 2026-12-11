"""Tests for the HTML structure inspection."""

import unittest

from antigravity_export.htmlinspect import inspect_html

HTML = """
<html><head><title>T</title></head><body>
<nav id="TOC" role="doc-toc">
<ul>
<li><a href="#a" id="toc-a">Alpha</a>
<ul><li><a href="#b" id="toc-b">Beta</a></li></ul></li>
<li><a href="#c" id="toc-c">Gamma</a></li>
</ul>
</nav>
<h1 id="a">Alpha</h1>
<p>Text with <code>&lt;h1&gt;not a heading&lt;/h1&gt;</code> is just code.</p>
<table>
<thead><tr><th>H</th></tr></thead>
<tbody><tr><td>cell</td></tr></tbody>
</table>
<h2 id="b">Beta <em>and</em> <strong>bold</strong></h2>
<div class="sourceCode"><pre class="sourceCode"><code>x = 1</code></pre></div>
<h3 id="c">The <code>a * b</code> case</h3>
</body></html>
"""


class InspectHtmlTest(unittest.TestCase):
    def test_headings_tables_and_code_blocks_are_counted(self):
        structure = inspect_html(HTML)

        self.assertEqual(structure.headings, [(1, "Alpha"), (2, "Beta and bold"), (3, "The a * b case")])
        self.assertEqual(structure.tables, 1)
        self.assertEqual(structure.code_blocks, 1)

    def test_table_of_contents_entries_are_counted_and_excluded_from_the_body(self):
        structure = inspect_html(HTML)

        self.assertEqual(structure.toc_entries, 3)

    def test_table_of_contents_is_optional(self):
        structure = inspect_html("<h1>Only</h1>")

        self.assertEqual(structure.toc_entries, -1)
        self.assertEqual(structure.headings, [(1, "Only")])

    def test_entities_and_tags_inside_headings(self):
        structure = inspect_html("<h2 id=\"x\">Tips &amp; tricks &mdash; <code>x &lt; y</code></h2>")

        self.assertEqual(structure.headings, [(2, "Tips & tricks — x < y")])


if __name__ == "__main__":
    unittest.main()
