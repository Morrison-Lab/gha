#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Report each definition cycle that crosses notes sites and that this change adds.

A site's own graph shows only the cycles inside that site.
This merges the site's graph, built from the checkout by build_dependency_graph.py,
with the graph that every other site publishes,
and looks for cycles that hold divs of two or more sites.

It does the same with the graph that this site publishes now.
A cycle found there too is printed but does not fail the check,
so that one site's cycle does not stop work in every other site.

    python3 check-cross-site-cycles.py --graph dependency-graph.json [--fail]

Exit 0: no new cycle, or no --fail.
Exit 1: a new cycle and --fail.
Exit 2: the local graph, or every other site's graph, could not be read, so nothing was checked.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.request
from collections import deque
from pathlib import Path

BUILDER_DIR = Path(__file__).resolve().parent.parent / "build-dependency-graph"
sys.path.insert(0, str(BUILDER_DIR))

from build_dependency_graph import find_cycles  # noqa: E402

GRAPH_LIST = BUILDER_DIR / "published-graphs.txt"
# HTTPException covers a download that stops early (IncompleteRead).
LOAD_ERRORS = (OSError, ValueError, http.client.HTTPException)


def parse_graph(text):
    """The graph in a JSON text; raises ValueError when it is not one."""
    graph = json.loads(text)
    if not (isinstance(graph, dict) and graph.get("nodes") and "edges" in graph and graph.get("site")):
        raise ValueError("it has no site, nodes and edges")
    return graph


def fetch(url, tries=3, wait=5):
    """The graph published at `url`; raises after `tries` failed attempts."""
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return parse_graph(response.read().decode("utf-8"))
        except LOAD_ERRORS:
            if attempt == tries:
                raise
            time.sleep(wait)
    raise ValueError("tries must be at least 1")


def merge(graphs):
    """(nodes, edges) of several sites' graphs, with stale links repointed.

    A graph holds a stub for a div on another site, keyed by the page that the link names.
    The real div replaces a stub with the same key.
    A stub whose page no longer holds the id stands for the one div of that site with the id,
    or, when the id left the site, for the one div of any site with it.
    """
    nodes, edges = {}, set()
    for graph in graphs:
        for n in graph["nodes"]:
            if n["id"] not in nodes or (nodes[n["id"]]["external"] and not n["external"]):
                nodes[n["id"]] = n
        edges.update((a, b) for a, b in graph["edges"])
    by_site, anywhere = {}, {}
    for k, n in nodes.items():
        if not n["external"]:
            by_site.setdefault((n["site"], n["div"]), []).append(k)
            anywhere.setdefault(n["div"], []).append(k)
    moved = {}
    for k, n in nodes.items():
        if n["external"]:
            held = by_site.get((n["site"], n["div"])) or anywhere.get(n["div"], [])
            if len(held) == 1:
                moved[k] = held[0]
    edges = {(moved.get(a, a), moved.get(b, b)) for a, b in edges}
    return nodes, sorted((a, b) for a, b in edges if a != b)


def cross_site_cycles(nodes, edges):
    """The groups of divs that each depend on all the others, and belong to two or more sites."""
    return [c for c in find_cycles(nodes, edges) if len({nodes[k]["site"] for k in c}) > 1]


def name(node):
    """A div's name without its page, so that moving a div to another page does not make its cycle new."""
    return f"{node['site']}:{node['div']}"


def split_known(cycles, nodes, old_cycles, old_nodes):
    """(new, known) cycles: a known one lies inside a cycle of the published graphs."""
    old_sets = [{name(old_nodes[k]) for k in c} for c in old_cycles]
    new, known = [], []
    for c in cycles:
        names = {name(nodes[k]) for k in c}
        (known if any(names <= s for s in old_sets) else new).append(c)
    return new, known


def loop_through(start, second, edges, members):
    """The shortest loop within `members` that begins with the link from `start` to `second`."""
    uses = {}
    for a, b in edges:
        if a in members and b in members:
            uses.setdefault(a, []).append(b)
    before, queue = {second: start}, deque([second])
    while queue:
        k = queue.popleft()
        if k == start:
            break
        for b in uses.get(k, []):
            if b not in before:
                before[b] = k
                queue.append(b)
    loop, k = [start], before[start]
    while k != start:
        loop.append(k)
        k = before[k]
    return [start, *reversed(loop[1:]), start]


def added_link(cycle, nodes, edges, old_links, site):
    """The link of this cycle to report first: one that the published graphs lack, from this site if there is one.

    Two links can tie, and then one to another site wins, since it is the one that closes a cycle across sites.
    """
    members = set(cycle)
    inside = [(a, b) for a, b in edges if a in members and b in members]
    return min(inside, key=lambda e: (
        (name(nodes[e[0]]), name(nodes[e[1]])) in old_links,
        nodes[e[0]]["site"] != site,
        nodes[e[0]]["site"] == nodes[e[1]]["site"],
        e,
    ))


def load_others(urls, site, get):
    """(graphs of the other sites, this site's published graph or None, messages on the unreadable ones)."""
    others, published, unread = [], None, []
    for url in urls:
        try:
            graph = get(url)
        except LOAD_ERRORS as error:
            unread.append(f"{url}: {error}")
            continue
        if graph["site"] == site:
            published = graph
        else:
            others.append(graph)
    return others, published, unread


# An outside link hides the loop from this check, and the two definitions still need each other.
NO_OUTSIDE_LINK = ("Do not point the link at Wikipedia, Wiktionary, or another page outside the lab, and do not "
                   "unlink the term: the definitions would still depend on each other.")


def main(argv=None, get=fetch):
    """Run the check and return its exit code."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--graph", required=True, help="this site's dependency-graph.json, built from the checkout")
    ap.add_argument("--list", default=str(GRAPH_LIST), help="file with the address of each published graph, one per line")
    ap.add_argument("--fail", action="store_true", help="exit 1 on a new cycle")
    a = ap.parse_args(argv)
    try:
        here = parse_graph(Path(a.graph).read_text(encoding="utf-8"))
        urls = Path(a.list).read_text(encoding="utf-8").split()
    except LOAD_ERRORS as error:
        print(f"Cross-site cycles were NOT checked: {error}", file=sys.stderr)
        return 2
    others, published, unread = load_others(urls, here["site"], get)
    for line in unread:
        print(f"Could not read, so cycles through it are not checked: {line}")
    if not others:
        print("Cross-site cycles were NOT checked: no other site's graph could be read.", file=sys.stderr)
        return 2
    nodes, edges = merge([here, *others])
    old_nodes, old_edges = merge([published, *others] if published else others)
    new, known = split_known(cross_site_cycles(nodes, edges), nodes, cross_site_cycles(old_nodes, old_edges), old_nodes)
    print(f"{here['site']} with {len(others)} other site(s): {len(new)} new cross-site cycle(s), {len(known)} already published")
    for c in known:
        print("already published:", " <-> ".join(c))
    old_links = {(name(old_nodes[x]), name(old_nodes[y])) for x, y in old_edges}
    for c in new:
        link = added_link(c, nodes, edges, old_links, here["site"])
        loop = " -> ".join(loop_through(*link, edges, set(c)))
        level = "error" if a.fail else "warning"
        print(f"::{level} title=check-cross-site-cycles::These definitions or results depend on each other across "
              f"sites, where each one uses the next: {loop}. The published graph of {here['site']} does not have the "
              f"first link. Fix: decide which one comes first, and reword it so that it does not use the later one."
              f" {NO_OUTSIDE_LINK}")
    return 1 if (new and a.fail) else 0


if __name__ == "__main__":
    sys.exit(main())
