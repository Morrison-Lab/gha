#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when a dependency-graph node links to a page or anchor the rendered site lacks.

`dependency-graph.js` links each node of this site to `<pages><page>.html#<div>`,
resolved against the folder of `dependency-graph.json`.
This check resolves every such link the same way in the rendered site and fails
when the page is missing or has no element with that id (Morrison-Lab/mcs#390).
A node of another site carries its own URL, which a link checker covers.

Usage: check_dependency_links.py --site _site [--json dependency-graph.json]
(--json is relative to --site; give the path the site publishes the graph at.)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def ids_in(html: str) -> set[str]:
    return set(re.findall(r"""\bid\s*=\s*["']([^"']+)["']""", html))


def broken_links(site: Path, graph_path: Path) -> tuple[list[str], int]:
    """The broken links, and how many links were examined."""
    g = json.loads(graph_path.read_text(encoding="utf-8"))
    if not isinstance(g.get("pages"), str):
        return [f"{graph_path}: no \"pages\" key; rebuild it with the current build_dependency_graph.py"], 0
    folder = graph_path.parent
    cache: dict[Path, set[str] | None] = {}
    broken, examined = [], 0
    for n in g.get("nodes", []):
        if n.get("site") != g.get("site") or n.get("url") or n.get("external"):
            continue
        examined += 1
        target = (folder / (g["pages"] + n["page"] + ".html")).resolve()
        if target not in cache:
            cache[target] = ids_in(target.read_text(encoding="utf-8", errors="replace")) if target.is_file() else None
        ids = cache[target]
        try:
            shown = target.relative_to(site.resolve()).as_posix()
        except ValueError:
            shown = str(target)
            ids = None  # outside the site: the published link would 404
        if ids is None:
            broken.append(f"{n['id']}: {shown} is not in the rendered site")
        elif n["div"] not in ids:
            broken.append(f"{n['id']}: {shown} has no id \"{n['div']}\"")
    return broken, examined


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", default="_site", help="the rendered site's folder (default: _site)")
    ap.add_argument("--json", default="dependency-graph.json",
                    help="the graph's path inside --site (default: dependency-graph.json)")
    a = ap.parse_args()
    site = Path(a.site)
    graph_path = site / a.json
    if not graph_path.is_file():
        print(f"::error::{graph_path} not found: render the site first, or pass --json")
        return 2
    broken, examined = broken_links(site, graph_path)
    for b in broken:
        print(f"::error::dependency-graph link: {b}")
    print(f"Examined {examined} dependency-graph link(s) of {graph_path}: {len(broken)} broken.")
    if examined == 0 and not broken:
        print("::error::no links examined: the graph has no nodes of its own site")
        return 1
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
