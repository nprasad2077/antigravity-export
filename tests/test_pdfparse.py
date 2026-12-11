"""Tests for the dependency-free PDF inspection."""

import unittest

from antigravity_export.pdfparse import _read_literal, inspect_pdf

from tests.support import make_pdf, text_page


class InspectPdfTest(unittest.TestCase):
    def test_counts_pages(self):
        data = make_pdf([text_page(), text_page(), text_page()])

        self.assertEqual(inspect_pdf(data).pages, 3)

    def test_an_empty_document_has_no_pages(self):
        self.assertEqual(inspect_pdf(b"%PDF-1.7\n%%EOF").pages, 0)

    def test_reads_bookmark_titles(self):
        data = make_pdf([text_page()], outline_titles=[b"Intro", b"Part two"])

        self.assertEqual(inspect_pdf(data).outline_titles, ["Intro", "Part two"])

    def test_the_document_information_title_is_not_a_bookmark(self):
        data = make_pdf([text_page()], document_title=b"Metadata title")

        self.assertEqual(inspect_pdf(data).outline_titles, [])

    def test_bookmark_titles_may_contain_escapes_and_parentheses(self):
        # In a PDF literal string, ``\(``, ``\)`` and ``\\`` are escapes.
        data = make_pdf(
            [text_page()],
            outline_titles=[b"Algebra \\(1\\)", b"Path C:\\\\temp", b"caf\xc3\xa9"],
        )

        self.assertEqual(
            inspect_pdf(data).outline_titles, ["Algebra (1)", "Path C:\\temp", "café"]
        )

    def test_bookmark_titles_may_be_utf16_hex_strings(self):
        title = b"<FEFF" + "Grün".encode("utf-16-be").hex().upper().encode() + b">"
        data = make_pdf([text_page()], raw_outline_titles=[title])

        self.assertEqual(inspect_pdf(data).outline_titles, ["Grün"])

    def test_pages_without_text_are_reported_by_number(self):
        data = make_pdf([text_page(), b"72 720 m 100 800 l S", text_page()])

        self.assertEqual(inspect_pdf(data).blank_pages, [2])

    def test_a_page_with_only_an_image_is_not_blank(self):
        plain_page = b"<< /Type /Page /Parent 2 0 R /Contents 60 0 R /Resources << >> >>"
        image_page = (
            b"<< /Type /Page /Parent 2 0 R /Contents 60 0 R "
            b"/Resources << /XObject << /Im0 5 0 R >> >> >>"
        )
        image = b"\n5 0 obj\n<< /Type /XObject /Subtype /Image /Width 1 /Height 1 >>\nendobj"
        data = make_pdf([b"q Q"]).replace(plain_page, image_page).replace(b"\nendstream\n", b"\nendstream\n" + image, 1)

        self.assertEqual(inspect_pdf(data).blank_pages, [])

    def test_page_count_falls_back_to_the_page_tree(self):
        data = b"%PDF-1.7\n1 0 obj\n<< /Type /Pages /Count 7 /Kids [] >>\nendobj\n%%EOF"

        self.assertEqual(inspect_pdf(data).pages, 7)


class ReadLiteralTest(unittest.TestCase):
    def test_nested_parentheses_and_escapes(self):
        source = b"(a (nested \\) \\n \\101) tail)x"

        raw, end = _read_literal(source, 0)

        # The ")" after \101 closes the inner parenthesis; the last one ends the string.
        self.assertEqual(raw, b"a (nested ) \n A) tail")
        self.assertEqual(source[end:], b"x")


if __name__ == "__main__":
    unittest.main()
