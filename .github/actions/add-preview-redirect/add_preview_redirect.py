#!/usr/bin/env python3
"""Make a site's 404 page send a removed PR preview's pages to the main site.

A site without a `404.html` gets one. A site with its own keeps it, with the
redirect script added first in its head, unless it already handles
`pr-preview` paths.

Configuration (environment variables, set by action.yml):
  SITE_DIR            The rendered main site to edit in place. Required.
  GITHUB_REPOSITORY   `owner/name`, for the link to the home page. Required.
"""

from __future__ import annotations

import html
import os
import re
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("preview-redirect.js")
# The `\s` or `>` after `head` keeps `<header>` from matching.
HEAD = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
{script}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found</title>
</head>
<body>
<main>
<h1>Page not found</h1>
<p>This site has no page at this address. Go to <a href="{home}">the home page</a>.</p>
</main>
</body>
</html>
"""


def script_tag() -> str:
    """Return the redirect as an inline script element."""
    return f"<script>\n{SCRIPT.read_text(encoding='utf-8')}</script>\n"


def home_path(site: Path, repository: str) -> str:
    """Return the path the site's home page is served at.

    An owner's own Pages repository, and a site with a custom domain, are
    served from the root. Every other site is served from its repository's name.
    """
    name = repository.rpartition("/")[2]
    if name.lower().endswith(".github.io") or (site / "CNAME").is_file():
        return "/"
    return f"/{name}/"


def add_redirect(site: Path, repository: str) -> str:
    """Give `site` a 404 page with the redirect; return what was done."""
    page = site / "404.html"
    if not page.exists():
        home = html.escape(home_path(site, repository))
        page.write_text(PAGE.format(script=script_tag(), home=home), encoding="utf-8")
        return "added a 404.html"
    text = page.read_text(encoding="utf-8")
    if "pr-preview" in text:
        return "left 404.html as it is: it already handles pr-preview paths"
    head = HEAD.search(text)
    if head is None:
        return "left 404.html as it is: it has no <head> to hold the script"
    # First in the head, so it runs before any redirect the page has already.
    text = text[: head.end()] + "\n" + script_tag() + text[head.end() :]
    page.write_text(text, encoding="utf-8")
    return "added the script to the site's own 404.html"


def main() -> int:
    site_dir = os.environ.get("SITE_DIR", "")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    if not site_dir or not Path(site_dir).is_dir():
        print("::error::SITE_DIR does not name a directory.", file=sys.stderr)
        return 1
    if not repository:
        print("::error::GITHUB_REPOSITORY is not set.", file=sys.stderr)
        return 1
    print(f"Preview redirect: {add_redirect(Path(site_dir), repository)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
