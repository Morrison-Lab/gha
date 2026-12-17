#!/usr/bin/env python3
"""Self-test for the "pages" key of build_dependency_graph.py and for check_dependency_links.py.

Pins mcs#390: a graph written at the site root, with its pages in chapters/,
links its nodes into chapters/, and the check fails a link to a missing page
or a missing anchor, and passes the links of the default layout.

Run it directly with ``python3`` (from the repository root, giving its path). Needs no pytest.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build_dependency_graph as bdg  # noqa: E402
import check_dependency_links as cdl  # noqa: E402


def graph(pages: str, nodes: list[dict]) -> str:
    return json.dumps({"site": "t", "pages": pages, "nodes": nodes, "edges": []})


NODES = [
    {"id": "t/a#def-one", "site": "t", "page": "a", "div": "def-one"},
    {"id": "pds/e#def-e", "site": "pds", "page": "e", "div": "def-e", "external": True,
     "url": "https://example.org/pds/e.html#def-e"},
]


def main() -> int:
    failures = []

    def check(name, ok):
        if not ok:
            failures.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        check("pages prefix from the root to chapters/",
              bdg.pages_prefix(root / "chapters", root / "dependency-graph.json") == "chapters/")
        check("pages prefix beside the pages is empty",
              bdg.pages_prefix(root / "chapters", root / "chapters" / "dependency-graph.json") == "")
        check("pages prefix from a subfolder climbs out",
              bdg.pages_prefix(root / "chapters", root / "tree" / "dependency-graph.json") == "../chapters/")

        site = root / "_site"
        (site / "chapters").mkdir(parents=True)
        (site / "chapters" / "a.html").write_text('<div id="def-one" class="x"></div>')

        # mcs's layout: graph at the root, pages in chapters/.
        (site / "dependency-graph.json").write_text(graph("chapters/", NODES))
        broken, n = cdl.broken_links(site, site / "dependency-graph.json")
        check("root graph linking into chapters/ passes, and only the own-site node is examined",
              broken == [] and n == 1)

        # The bug: links resolved beside the graph, where no page is.
        (site / "dependency-graph.json").write_text(graph("", NODES))
        broken, _ = cdl.broken_links(site, site / "dependency-graph.json")
        check("a link to a page the site lacks fails", len(broken) == 1 and "not in the rendered site" in broken[0])

        # Default layout: graph beside the pages.
        (site / "chapters" / "dependency-graph.json").write_text(graph("", NODES))
        broken, _ = cdl.broken_links(site, site / "chapters" / "dependency-graph.json")
        check("graph beside its pages passes", broken == [])

        missing = NODES + [{"id": "t/a#thm-gone", "site": "t", "page": "a", "div": "thm-gone"}]
        (site / "dependency-graph.json").write_text(graph("chapters/", missing))
        broken, _ = cdl.broken_links(site, site / "dependency-graph.json")
        check("a link to an anchor the page lacks fails", broken == ['t/a#thm-gone: chapters/a.html has no id "thm-gone"'])

        (site / "dependency-graph.json").write_text(graph("../", NODES))
        broken, _ = cdl.broken_links(site, site / "dependency-graph.json")
        check("a link that leaves the site fails", len(broken) == 1)

        (site / "dependency-graph.json").write_text(json.dumps({"site": "t", "nodes": NODES}))
        broken, _ = cdl.broken_links(site, site / "dependency-graph.json")
        check("a graph without the pages key fails", len(broken) == 1 and "pages" in broken[0])

    for f in failures:
        print("FAIL:", f)
    print("ok" if not failures else f"{len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
