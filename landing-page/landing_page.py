#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
# (a small CLI: parse the links, render the page, and a main that wires them)
"""Write a site's landing page: a title, a line of text, and a row of buttons.

The page offers the lab's four themes (Light, Off-white, Parchment, Dark).
Light, Off-white and Parchment use the palettes of qwt's offwhite.scss;
the Dark palette is new here, since the notes sites carry no matching one.
The page keeps the reader's choice under "lds-theme" (reading the older
"mln-theme" as a fallback), the key the lab's notes sites share on one origin.
Off-white is the default.

Settings come from the environment, so a caller's text is never parsed by a
shell:

  LP_SITE_DIR     directory to write index.html into (default: site)
  LP_TITLE        the page title and heading (required)
  LP_DESCRIPTION  one line under the heading (default: none)
  LP_LINKS        one button per line, "label|href" or "label|href|secondary"
  LP_NOINDEX      "true" (default) adds a robots noindex tag
"""

import html
import os
import sys
from pathlib import Path

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
{robots}  <title>{title}</title>
  <style>
    :root {{ --page: #f5f2ea; --ink: #2b2a27; --muted: #5f666d; --btn: #1a64b8; --btn-hover: #134a88;
            --btn2: #5f666d; --btn2-hover: #4c5258; --btn-ink: #fff; }}
    html[data-theme="light"] {{ --page: #fff; --ink: #333; --muted: #5f666d; --btn: #0066cc;
            --btn-hover: #0052a3; --btn2: #6c757d; --btn2-hover: #5a6268; }}
    html[data-theme="parchment"] {{ --page: #f1e8d0; --ink: #3a2f1f; --muted: #6b5a43; --btn: #8a3b0f;
            --btn-hover: #5e2808; --btn2: #6b5a43; --btn2-hover: #544634; }}
    html[data-theme="dark"] {{ --page: #222; --ink: #f2f2f2; --muted: #b8b8b8; --btn: #2c6fbb;
            --btn-hover: #1f5a9c; --btn2: #555; --btn2-hover: #6a6a6a; color-scheme: dark; }}
    body {{ font-family: sans-serif; max-width: 600px; margin: 6em auto; text-align: center;
           background: var(--page); color: var(--ink); }}
    h1 {{ font-size: 2em; margin-bottom: 0.25em; }}
    p {{ color: var(--muted); margin-bottom: 2em; }}
    .btn-group {{ display: flex; justify-content: center; gap: 1.5em; flex-wrap: wrap; }}
    a.btn {{ display: inline-block; padding: 1em 2.5em; background: var(--btn); color: var(--btn-ink);
            text-decoration: none; border-radius: 8px; font-size: 1.1em; font-weight: bold;
            transition: background 0.2s; }}
    a.btn:hover {{ background: var(--btn-hover); }}
    a.btn.secondary {{ background: var(--btn2); }}
    a.btn.secondary:hover {{ background: var(--btn2-hover); }}
    .theme {{ position: absolute; top: 1em; right: 1em; color: var(--muted); font-size: 0.9em; }}
    .theme select {{ background: var(--page); color: var(--ink); border: 1px solid var(--muted);
                    border-radius: 4px; padding: 0.2em 0.4em; }}
  </style>
  <script>
    // Set before first paint, so a stored choice does not flash the default.
    (function () {{
      var t = null;
      try {{ t = localStorage.getItem("lds-theme") || localStorage.getItem("mln-theme"); }} catch (e) {{}}
      if (["light", "offwhite", "parchment", "dark"].indexOf(t) < 0) t = "offwhite";
      document.documentElement.setAttribute("data-theme", t);
    }})();
  </script>
</head>
<body>
  <label class="theme">Theme
    <select id="theme" aria-label="Colour theme">
      <option value="light">Light</option>
      <option value="offwhite">Off-white</option>
      <option value="parchment">Parchment</option>
      <option value="dark">Dark</option>
    </select>
  </label>
  <h1>{title}</h1>
{description}  <div class="btn-group">
{buttons}  </div>
  <script>
    var picker = document.getElementById("theme");
    picker.value = document.documentElement.getAttribute("data-theme");
    picker.addEventListener("change", function () {{
      document.documentElement.setAttribute("data-theme", picker.value);
      try {{ localStorage.setItem("lds-theme", picker.value); }} catch (e) {{}}
    }});
  </script>
</body>
</html>
"""


def parse_links(text):
    """Return (label, href, secondary) for each non-blank line of text."""
    links = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) not in (2, 3) or not parts[0] or not parts[1]:
            raise ValueError(
                f"links line {number} must be 'label|href' or "
                f"'label|href|secondary', got: {line!r}"
            )
        style = parts[2] if len(parts) == 3 else ""
        if style not in ("", "secondary"):
            raise ValueError(f"links line {number}: unknown style {style!r}")
        links.append((parts[0], parts[1], style == "secondary"))
    return links


def render(title, description, links, noindex):
    """Return the landing page's HTML."""
    esc = html.escape
    buttons = "".join(
        '    <a class="btn{}" href="{}">{}</a>\n'.format(
            " secondary" if secondary else "", esc(href, quote=True), esc(label)
        )
        for label, href, secondary in links
    )
    return TEMPLATE.format(
        robots='  <meta name="robots" content="noindex">\n' if noindex else "",
        title=esc(title),
        description=f"  <p>{esc(description)}</p>\n" if description else "",
        buttons=buttons,
    )


def main():
    title = os.environ.get("LP_TITLE", "").strip()
    if not title:
        sys.exit("::error::the title input is required")
    try:
        links = parse_links(os.environ.get("LP_LINKS", ""))
    except ValueError as err:
        sys.exit(f"::error::{err}")
    if not links:
        sys.exit("::error::the links input needs at least one 'label|href' line")
    noindex = os.environ.get("LP_NOINDEX", "true").strip().lower() != "false"
    site = Path(os.environ.get("LP_SITE_DIR", "site"))
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text(
        render(title, os.environ.get("LP_DESCRIPTION", "").strip(), links, noindex),
        encoding="utf-8",
    )
    (site / ".nojekyll").touch()
    print(f"Wrote {site / 'index.html'} with {len(links)} link(s).")


if __name__ == "__main__":
    main()
