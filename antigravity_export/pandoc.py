"""Markdown to self-contained HTML with Pandoc."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .errors import ExportError

MINIMUM_VERSION = (2, 0)


def pandoc_version(pandoc_bin: str = "pandoc", runner=subprocess.run) -> tuple[int, ...]:
    """Version of the Pandoc binary, e.g. ``(3, 14)``."""
    try:
        process = runner(
            [pandoc_bin, "--version"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ExportError(f"Could not run Pandoc ({pandoc_bin!r}): {error}") from error
    if process.returncode != 0:
        raise ExportError(f"Pandoc exited with status {process.returncode}.")

    first_line = (process.stdout or "").splitlines()[0] if process.stdout else ""
    numbers = "".join(char if char.isdigit() or char == "." else " " for char in first_line)
    try:
        version = tuple(int(part) for part in numbers.split("."))
    except ValueError:
        version = ()
    if len(version) < 2:
        raise ExportError(f"Could not read the Pandoc version from {first_line!r}.")
    if version < MINIMUM_VERSION:
        raise ExportError(
            f"Pandoc {'.'.join(map(str, MINIMUM_VERSION))} or newer is required; "
            f"found {process.stdout.splitlines()[0]}."
        )
    return version


def compatibility_flags(version: tuple[int, ...]) -> list[str]:
    """Flags whose names changed between Pandoc releases."""
    return [
        "--syntax-highlighting" if version >= (3, 5) else "--highlight-style",
        "--embed-resources" if version >= (2, 19) else "--self-contained",
    ]


def build_html(
    source: Path,
    target: Path,
    *,
    css: Path | None = None,
    toc: bool = True,
    toc_depth: int = 3,
    source_format: str = "gfm",
    title: str | None = None,
    highlight_style: str | None = "tango",
    pandoc_bin: str = "pandoc",
    timeout: float = 120.0,
    runner=subprocess.run,
) -> list[str]:
    """Convert ``source`` to a standalone HTML file at ``target``.

    The stylesheet and syntax highlighting are embedded, so the HTML file is
    self-contained and can be opened or printed from anywhere.
    """
    highlighting, embedding = compatibility_flags(pandoc_version(pandoc_bin, runner))

    command = [
        pandoc_bin,
        str(source),
        "--from",
        source_format,
        "--to",
        "html5",
        "--standalone",
        embedding,
    ]
    command += ["--no-highlight"] if not highlight_style else [f"{highlighting}={highlight_style}"]
    if toc:
        command += ["--toc", f"--toc-depth={toc_depth}"]
    if css:
        command += ["--css", str(css)]
    if title:
        # ``pagetitle`` sets <title> (which becomes the PDF's document title)
        # without printing a title block that would duplicate the first heading.
        command += ["--variable", f"pagetitle={title}"]
    command += ["--output", str(target)]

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
        raise ExportError(f"Pandoc timed out after {timeout:g}s on {source.name}.") from error
    except OSError as error:
        raise ExportError(f"Could not run Pandoc ({pandoc_bin!r}): {error}") from error

    if process.returncode != 0:
        raise ExportError(
            f"Pandoc exited with status {process.returncode}.\n"
            + "\n".join((process.stderr or "").splitlines()[-10:])
        )
    if not target.is_file() or target.stat().st_size == 0:
        raise ExportError("Pandoc did not produce any HTML output.")
    return command
