"""Point links at a site's old address to its current one (gha#2344).

A stable build renders a release tag, whose sources can still name the address
the docs had then.  The tag cannot change, so its rendered HTML is rewritten.

Reads DOCS_DIR, LEGACY_BASE_URLS (one URL per line) and DOCS_BASE_URL.
"""

import os
import re
import sys
from pathlib import Path

URL_RE = re.compile(r"https?://[^/\s?#\"'<>]+(?:/[^\s?#\"'<>]*)?")
# What can follow the address without making it another one: `/rpt` must not
# match in `/rpt-extra`, `/rpt2` or `/rpt.html`, but does at a sentence's end.
END = r"(?![\w~%-]|\.\w|:\d)"


def read_legacy_urls(text):
    """Return the addresses in `text`, one per line, with no final slash."""
    urls = [line.strip() for line in text.splitlines() if line.strip()]
    for url in urls:
        if not URL_RE.fullmatch(url):
            sys.exit(f"::error::legacy-base-urls: '{url}' is not an http(s) address of a site.")
    return [url.rstrip("/") for url in urls]


def rewrite(html, legacy, base):
    """Return `html` with each legacy address replaced, and how many were."""
    base = base.rstrip("/")
    # The current address is matched too, and kept: it can start with a legacy
    # one, as when a site moves from `x.org/` to `x.org/docs/`.
    known = sorted({base, *legacy}, key=len, reverse=True)
    pattern = re.compile("(?:" + "|".join(map(re.escape, known)) + ")" + END)
    count = 0

    def replace(match):
        nonlocal count
        count += match[0] != base
        return base

    return pattern.sub(replace, html), count


def main():
    docs_dir = Path(os.environ["DOCS_DIR"])
    base = os.environ["DOCS_BASE_URL"]
    legacy = read_legacy_urls(os.environ["LEGACY_BASE_URLS"])
    if not legacy:
        print("No legacy base URLs given; nothing to rewrite.")
        return
    if not docs_dir.is_dir():
        sys.exit(f"::error::No rendered docs at '{docs_dir}'.")
    total = pages = 0
    for path in sorted(docs_dir.rglob("*.html")):
        # surrogateescape and newline="" keep every other byte as it was.
        with path.open(encoding="utf-8", errors="surrogateescape", newline="") as file:
            html = file.read()
        changed, count = rewrite(html, legacy, base)
        if count:
            with path.open("w", encoding="utf-8", errors="surrogateescape", newline="") as file:
                file.write(changed)
            total += count
            pages += 1
    print(f"Pointed {total} link(s) in {pages} page(s) at {base}")


if __name__ == "__main__":
    main()
