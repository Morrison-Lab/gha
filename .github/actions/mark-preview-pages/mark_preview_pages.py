#!/usr/bin/env python3
"""Mark a PR preview's pages `noindex` and remove their Google Analytics loader.

A preview is a copy of the live site, so it carries the live site's Analytics
tag, and search engines can index it beside the page it copies.

Configuration (environment variable, set by action.yml):
  SITE_DIR   The rendered preview to edit in place. Required.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Iterator

NOINDEX = b'<meta name="robots" content="noindex">'
# The `\s` or `>` after `head` keeps `<header>` from matching.
HEAD = re.compile(rb"<head(?:\s[^>]*)?>", re.IGNORECASE)
# Without this script, the inline gtag() calls only fill an array that nothing
# reads, so they can stay.
ANALYTICS_LOADER = re.compile(
    rb"<script\b[^>]*\bsrc=[\"']https://www\.googletagmanager\.com/gtag/js[^>]*>\s*</script>",
    re.IGNORECASE,
)


def html_pages(site: Path) -> Iterator[Path]:
    """Yield the HTML files under `site`, never following a symlink.

    The artifact is untrusted, and writing through a link could change a file
    outside it.
    """
    for folder, _, names in os.walk(site, followlinks=False):
        for name in sorted(names):
            page = Path(folder, name)
            if name.lower().endswith(".html") and page.is_file() and not page.is_symlink():
                yield page


def mark(html: bytes) -> bytes:
    """Return `html` without the Analytics loader and with a noindex tag."""
    html = ANALYTICS_LOADER.sub(b"", html)
    head = HEAD.search(html)
    # A fragment with no <head> is not a page of its own.
    if head is None or NOINDEX in html:
        return html
    return html[: head.end()] + NOINDEX + html[head.end() :]


def main() -> int:
    site = Path(os.environ.get("SITE_DIR", ""))
    if not os.environ.get("SITE_DIR") or site.is_symlink() or not site.is_dir():
        print("::error::SITE_DIR does not name a directory.", file=sys.stderr)
        return 1
    changed = 0
    for page in html_pages(site):
        before = page.read_bytes()
        after = mark(before)
        if after != before:
            page.write_bytes(after)
            changed += 1
    print(f"Marked {changed} preview page(s) noindex, without Google Analytics.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
