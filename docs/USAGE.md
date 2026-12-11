# Usage Guide

This guide walks through installing `antigravity-export`, exporting your first
Markdown document to PDF, reading the validation report, customizing the layout,
and exporting Google Antigravity conversations.

For a complete flag reference and architecture notes, see
[README.md](../README.md).

---

## 1. Set up and verify your tools

You need Python 3.9+, Pandoc 2.0+, and a Chromium-based browser (Chrome,
Chromium, Brave, or Edge).

Check Pandoc:

```sh
pandoc --version | head -1
```

On macOS, check that a supported browser is installed (for example Chrome or
Chromium):

```sh
ls -d "/Applications/Google Chrome.app" "/Applications/Chromium.app" 2>/dev/null
```

Run the CLI straight from the repository to confirm it starts:

```sh
./bin/antigravity-export --version
```

If you prefer an installed command:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install .
antigravity-export --version
```

---

## 2. Your first PDF export

Export the sample document included in the repository:

```sh
./bin/antigravity-export tests/fixtures/sample.md -o sample.pdf
```

Expected output:

```text
[ ok ] markdown:code-fences-balanced
[ ok ] markdown:has-headings: 8 heading(s)
[ ok ] html:headings-match-markdown: 9 heading(s) rendered
[ ok ] html:tables-match-markdown: 2 table(s)
[ ok ] html:code-blocks-match-markdown: 2 code block(s)
[ ok ] html:table-of-contents: 7 entries up to depth 3
[ ok ] pdf:file-complete: valid header and trailer
[ ok ] pdf:has-pages: 4 page(s)
[ ok ] pdf:no-blank-pages: all 4 page(s) contain text
[ ok ] pdf:bookmarks-match-markdown: 9 bookmark(s), one per heading

Wrote sample.pdf (4 pages, 9 bookmarks).
```

If you omit `-o`, the PDF is written next to the input file as
`tests/fixtures/sample.pdf`.

---

## 3. Reading the validation report

Each line has a status:

- `[ ok ]` — check passed.
- `[WARN]` — something unusual (for example, a blank page or a document with
  no headings). The export still succeeds with exit code `0` unless you pass
  `--strict`.
- `[FAIL]` — something was lost or broken. The command exits `1`.

When a stage fails, later stages do not run:

- A Markdown failure (such as an unclosed `` ``` `` fence) stops before Pandoc.
- An HTML failure (such as a dropped heading) stops before the browser.

Use `-v` to see the exact Pandoc and browser commands that ran, or `--json` for
machine-readable output in scripts.

---

## 4. Common recipes

### Control the table of contents and bookmarks

```sh
# Include only h1 and h2 in the table of contents
antigravity-export report.md --toc-depth 2

# Omit the table of contents (keeps PDF bookmarks)
antigravity-export report.md --no-toc

# Omit both TOC and PDF bookmarks (good for one-page handouts)
antigravity-export report.md --no-toc --no-outline
```

### Set the PDF document title

```sh
antigravity-export notes.md --title "Q3 Architecture Review" -o q3-review.pdf
```

`--title` sets the PDF metadata title (shown in PDF viewers and browser tabs)
without adding a duplicate heading to the body.

### Keep the intermediate HTML for debugging

```sh
antigravity-export report.md --keep-html
# writes report.pdf and report.html
```

Or write the HTML to a specific path (create the directory first):

```sh
mkdir -p build
antigravity-export report.md --html build/report.html -o build/report.pdf
```

### Strict mode for CI

```sh
antigravity-export docs/spec.md -o dist/spec.pdf --strict --json
```

In `--strict` mode, any `[WARN]` causes exit code `1`.

### Batch export a folder of Markdown files

```sh
mkdir -p pdfs
for f in docs/*.md; do
  antigravity-export "$f" -o "pdfs/$(basename "${f%.md}.pdf")" --strict
done
```

---

## 5. Customizing the print stylesheet

Dump the built-in stylesheet to a file, edit it, and pass it with `--css`:

```sh
antigravity-export --dump-css > custom.css
$EDITOR custom.css
antigravity-export report.md --css custom.css -o report.pdf
```

Useful adjustments in `custom.css`:

- **US Letter instead of A4:**
  ```css
  @page { size: Letter; margin: 18mm; }
  ```
- **No forced page breaks before `h1`:**
  ```css
  h1 { break-before: auto; }
  ```
- **Scroll/clip long code lines instead of wrapping:**
  ```css
  pre { white-space: pre; }
  ```

---

## 6. Exporting a Google Antigravity conversation

The repository includes a standalone extractor at
`src/export_conversation/export_agy.py`.

1. Find your conversation ID. Databases live under
   `~/.gemini/antigravity/conversations/<CONV_ID>.db`:

   ```sh
   ls ~/.gemini/antigravity/conversations/
   ```

2. Extract the conversation to Markdown:

   ```sh
   CONV_ID=<your-conv-id> python3 src/export_conversation/export_agy.py
   ```

   This writes `<CONV_ID>.md` in your current working directory.

3. Review `<CONV_ID>.md` (the extractor keeps printable ASCII runs of 8+
   characters, so you may want to trim tool/JSON noise or fix headings).

4. Render it to a validated PDF:

   ```sh
   ./bin/antigravity-export "<CONV_ID>.md" -o "<CONV_ID>.pdf" \
     --title "Conversation <CONV_ID>"
   ```

If `<CONV_ID>.md` is empty, inspect the SQLite database directly:

```sh
sqlite3 ~/.gemini/antigravity/conversations/<CONV_ID>.db \
  "SELECT idx, step_type, length(step_payload) FROM steps ORDER BY idx;"
```

---

## 7. Troubleshooting quick-check

- **Browser not found:** pass `--browser /path/to/chrome` or export
  `ANTIGRAVITY_BROWSER=/path/to/chrome`.
- **Pandoc not found:** install Pandoc 2.0+ or pass `--pandoc /path/to/pandoc`.
- **Unclosed code fence error:** check the Markdown for a missing closing
  ```` ``` ```` or `~~~`.
- **No PDF bookmarks:** your Chromium build may be too old for
  `--generate-pdf-document-outline`; upgrade it or pass `--no-outline`.
- **`--html build/page.html` fails:** create `build/` with `mkdir -p build`
  before running.
