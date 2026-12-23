#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Warn about each page whose html would be published without its code.

Usage: warn_slides_first.py PROJECT_DIR
Run before a project render that names no format. The Quarto profile, if any,
is read from QUARTO_PROFILE. Quarto runs a page's formats in the order it lists
them, and with `freeze` on its html reuses the result of the slides that ran
first, which hide code by default (gha#2621). Only the page can fix that order,
so this names the page and its remedy, and never fails the render.
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from per_file.escape_property import escape_property  # noqa: E402
from per_file.html_loses_code import html_loses_code  # noqa: E402
from per_file.quarto_inspect import quarto_inspect  # noqa: E402
from per_file.slides_before_html import slides_before_html  # noqa: E402
from per_file.source_pages import source_pages  # noqa: E402


def main(argv):
    if len(argv) != 2:
        raise SystemExit(__doc__)
    try:
        warn(argv[1])
    except Exception as err:  # advice only: the render must go on without it
        print(f"Stopped looking for pages that run their slides first ({type(err).__name__}: {err}).")
    return 0


def warn(project):
    """Print one warning for each page whose html would show no code."""
    pages = [rel for rel in source_pages(project) if slides_before_html(project, rel)]
    # Each `quarto inspect` takes about a second, so most sites run none.
    listing = quarto_inspect(project, ".") if pages else None
    if listing is not None:
        inputs = {os.path.realpath(path) for path in listing["files"]["input"]}
        pages = [rel for rel in pages
                 if os.path.realpath(os.path.join(project, rel)) in inputs]
    for rel in pages:
        slides = html_loses_code(quarto_inspect(project, rel) or {})
        if slides:
            path = os.path.normpath(os.path.join(project, rel))
            print(f"::warning file={escape_property(path)},line=1::"
                  f"This page lists {slides} before html, so with `freeze` on its html page "
                  "reuses the slides' result, which hides the code. "
                  "Fix: list html first, or set `echo: true` for the slides.", flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
