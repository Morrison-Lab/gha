#!/usr/bin/env python3
"""Tests for check-cross-site-cycles.py.  Run: python3 check-cross-site-cycles/tests/test_check_cross_site_cycles.py"""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check-cross-site-cycles.py"
spec = importlib.util.spec_from_file_location("check_cross_site_cycles", SCRIPT)
ccs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ccs)


def graph(site, *links, own=()):
    """A site's graph: each link is "page#div > page#div" or "page#div > other/page#div"."""
    nodes, edges = {}, []

    def add(text):
        key = text if "/" in text else f"{site}/{text}"
        home, rest = key.split("/", 1)
        page, div = rest.split("#")
        nodes[key] = {"id": key, "site": home, "page": page, "div": div, "external": home != site}
        return key

    for div in own:
        add(div)
    for link in links:
        edges.append([add(end.strip()) for end in link.split(">")])
    return {"site": site, "nodes": list(nodes.values()), "edges": edges}


class CrossSiteCycles(unittest.TestCase):
    def run_check(self, here, published, *flags):
        """(exit code, output) of the check, where `published` maps a site to its graph or to an error."""
        def get(url):
            found = published[url.split("/")[3]]
            if isinstance(found, Exception):
                raise found
            return found

        with tempfile.TemporaryDirectory() as tmp:
            graph_file, list_file = Path(tmp, "g.json"), Path(tmp, "list.txt")
            graph_file.write_text(json.dumps(here), encoding="utf-8")
            list_file.write_text("".join(f"https://x.io/{s}/dependency-graph.json\n" for s in published), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = ccs.main(["--graph", str(graph_file), "--list", str(list_file), *flags], get=get)
        return code, out.getvalue()

    B_USES_A = graph("b", "q#def-y > a/p#def-x")

    def test_a_link_that_closes_a_cycle_fails_and_is_named_first(self):
        here = graph("a", "p#def-x > p#def-w", "p#def-w > b/q#def-y")
        code, out = self.run_check(here, {"a": graph("a", "p#def-x > p#def-w"), "b": self.B_USES_A}, "--fail")
        self.assertEqual(code, 1, out)
        self.assertIn("::error title=check-cross-site-cycles::", out)
        self.assertIn(": a/p#def-w -> b/q#def-y -> a/p#def-x -> a/p#def-w.", out)
        self.assertIn("Do not point the link at Wikipedia", out)

    def test_a_new_link_inside_the_site_comes_before_an_old_link_that_leaves_it(self):
        here = graph("a", "p#def-aa > b/q#def-y", "p#def-zz > p#def-aa")
        others = {"a": graph("a", "p#def-aa > b/q#def-y", own=["p#def-zz"]), "b": graph("b", "q#def-y > a/p#def-zz")}
        code, out = self.run_check(here, others, "--fail")
        self.assertEqual(code, 1, out)
        self.assertIn(": a/p#def-zz -> a/p#def-aa -> b/q#def-y -> a/p#def-zz.", out)

    def test_without_fail_a_new_cycle_only_warns(self):
        here = graph("a", "p#def-x > b/q#def-y")
        code, out = self.run_check(here, {"a": graph("a", own=["p#def-x"]), "b": self.B_USES_A})
        self.assertEqual(code, 0, out)
        self.assertIn("::warning title=check-cross-site-cycles::", out)

    def test_a_published_cycle_passes_without_an_annotation(self):
        here = graph("a", "p#def-x > b/q#def-y")
        code, out = self.run_check(here, {"a": here, "b": self.B_USES_A}, "--fail")
        self.assertEqual(code, 0, out)
        self.assertIn("already published: a/p#def-x <-> b/q#def-y", out)
        self.assertNotIn("::", out)

    def test_a_cycle_of_two_other_sites_passes(self):
        others = {"b": graph("b", "q#def-y > c/r#def-z"), "c": graph("c", "r#def-z > b/q#def-y")}
        code, out = self.run_check(graph("a", own=["p#def-x"]), others, "--fail")
        self.assertEqual(code, 0, out)
        self.assertIn("already published", out)

    def test_moving_a_div_of_a_published_cycle_to_another_page_passes(self):
        here = graph("a", "new#def-x > b/q#def-y")
        code, out = self.run_check(here, {"a": graph("a", "p#def-x > b/q#def-y"), "b": self.B_USES_A}, "--fail")
        self.assertEqual(code, 0, out)
        self.assertIn("already published: a/new#def-x <-> b/q#def-y", out)

    def test_a_published_cycle_that_grows_fails(self):
        here = graph("a", "p#def-x > b/q#def-y", "p#def-x > p#def-w", "p#def-w > b/q#def-y")
        code, out = self.run_check(here, {"a": graph("a", "p#def-x > b/q#def-y"), "b": self.B_USES_A}, "--fail")
        self.assertEqual(code, 1, out)
        self.assertIn("def-w", out.split("uses the next:")[1])

    def test_a_cycle_inside_one_site_is_left_to_the_site_check(self):
        here = graph("a", "p#def-x > p#def-w", "p#def-w > p#def-x")
        code, out = self.run_check(here, {"b": self.B_USES_A}, "--fail")
        self.assertEqual(code, 0, out)
        self.assertIn("0 new cross-site cycle(s), 0 already published", out)

    def test_an_id_that_left_the_linked_site_is_found_where_it_is_now(self):
        here = graph("a", "p#def-x > b/old#def-y")
        others = {"b": graph("b", own=["q#def-other"]), "c": graph("c", "r#def-y > a/p#def-x")}
        code, out = self.run_check(here, others, "--fail")
        self.assertEqual(code, 1, out)
        self.assertIn("a/p#def-x -> c/r#def-y -> a/p#def-x", out)

    def test_an_unreadable_site_is_named_and_the_others_are_still_checked(self):
        here = graph("a", "p#def-x > b/q#def-y")
        code, out = self.run_check(here, {"b": self.B_USES_A, "c": OSError("404")}, "--fail")
        self.assertEqual(code, 1, out)
        self.assertIn("Could not read, so cycles through it are not checked: https://x.io/c/", out)

    def test_no_readable_site_is_an_error_not_a_pass(self):
        code, out = self.run_check(graph("a", own=["p#def-x"]), {"b": OSError("no network")}, "--fail")
        self.assertEqual(code, 2, out)
        self.assertIn("NOT checked", out)

    def test_text_that_is_not_a_graph_is_refused(self):
        for text in ("<html>", "[]", '{"site": "a", "nodes": [], "edges": []}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                ccs.parse_graph(text)

    def test_the_shared_list_names_each_site_once(self):
        urls = ccs.GRAPH_LIST.read_text(encoding="utf-8").split()
        sites = [u.split("/")[3] for u in urls]
        self.assertIn("lds", sites)
        self.assertEqual(len(sites), len(set(sites)))


if __name__ == "__main__":
    unittest.main()
