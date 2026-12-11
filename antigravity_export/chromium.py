"""Rendering HTML to PDF with a headless Chromium-based browser."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .errors import ExportError

DEFAULT_CANDIDATES = (
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
PATH_NAMES = (
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "brave-browser",
    "microsoft-edge",
)


def find_browser(
    explicit: str | None = None,
    *,
    environ: dict | None = None,
    candidates: tuple[str, ...] = DEFAULT_CANDIDATES,
    path_names: tuple[str, ...] = PATH_NAMES,
    which=shutil.which,
) -> str:
    """Locate a Chromium-based browser: explicit path, ``ANTIGRAVITY_BROWSER``, or a known install."""
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return str(path)
        resolved = which(explicit)
        if resolved:
            return resolved
        raise ExportError(f"Browser not found: {explicit}")

    environ = os.environ if environ is None else environ
    from_env = environ.get("ANTIGRAVITY_BROWSER")
    if from_env:
        return find_browser(from_env)

    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    for name in path_names:
        resolved = which(name)
        if resolved:
            return resolved

    raise ExportError(
        "No Chromium-based browser found. Install Chromium, Google Chrome, Brave "
        "or Edge, or pass --browser PATH (or set ANTIGRAVITY_BROWSER)."
    )


def render_pdf(
    html_path: Path,
    pdf_path: Path,
    browser: str,
    *,
    outline: bool = True,
    timeout: float = 180.0,
    runner=subprocess.run,
) -> list[str]:
    """Print ``html_path`` to ``pdf_path``.

    Returns the command that was run.  A private, temporary browser profile is
    used so a browser the user has open is never touched.
    """
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    # A stale file must never be mistaken for a fresh render.
    pdf_path.unlink(missing_ok=True)

    command = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        f"--print-to-pdf={pdf_path}",
        "--no-pdf-header-footer",
    ]
    if outline:
        command.append("--generate-pdf-document-outline")

    with tempfile.TemporaryDirectory(prefix="antigravity-export-") as profile:
        command.insert(1, f"--user-data-dir={profile}")
        command.append(html_path.resolve().as_uri())
        try:
            process = runner(
                command,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise ExportError(
                f"Browser timed out after {timeout:g}s while printing {html_path.name}"
            ) from error
        except OSError as error:
            raise ExportError(f"Could not start browser {browser!r}: {error}") from error

    diagnostics = (process.stderr or process.stdout or "").strip()
    if process.returncode != 0:
        raise ExportError(
            f"Browser exited with status {process.returncode}.\n{_tail(diagnostics)}"
        )
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise ExportError(f"Browser did not produce a PDF file.\n{_tail(diagnostics)}")
    return command


def _tail(text: str, lines: int = 15) -> str:
    return "\n".join(text.splitlines()[-lines:])
