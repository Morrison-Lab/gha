#!/usr/bin/env python3
"""Tests for add_preview_redirect.py, its script, and its place in quarto-publish.yml.

Usage:
    python3 test_add_preview_redirect.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ACTION = Path(__file__).resolve().parents[1]
ROOT = ACTION.parents[2]
OWN_PAGE = '<!DOCTYPE html>\n<html><head lang="en">\n<script>old()</script></head><body><header>H</header></body></html>'

# Runs preview-redirect.js with a stand-in `location` and prints where it goes.
NODE = """
const [script, where] = process.argv.slice(1);
const url = new URL(where, "https://owner.github.io");
let target = null;
const location = {pathname: url.pathname, search: url.search, hash: url.hash,
                  replace: (to) => { target = to; }};
new Function("location", require("fs").readFileSync(script, "utf8"))(location);
console.log(JSON.stringify(target));
"""


class AddPreviewRedirect(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.site = Path(self.tmp.name, "site")
        self.site.mkdir()
        self.page = self.site / "404.html"

    def run_script(self, repository: str = "owner/notes", site: str | None = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "SITE_DIR": str(self.site) if site is None else site, "GITHUB_REPOSITORY": repository}
        return subprocess.run(
            [sys.executable, str(ACTION / "add_preview_redirect.py")],
            env=env, capture_output=True, text=True, encoding="utf-8", check=False,
        )

    def test_a_site_without_a_404_page_gets_one(self) -> None:
        self.assertEqual(self.run_script().returncode, 0)
        text = self.page.read_text(encoding="utf-8")
        self.assertIn("pr-preview", text)
        self.assertIn('<a href="/notes/">', text)

    def test_a_site_served_from_the_root_links_the_root(self) -> None:
        self.run_script("owner/owner.github.io")
        self.assertIn('<a href="/">', self.page.read_text(encoding="utf-8"))
        self.page.unlink()
        (self.site / "CNAME").write_text("notes.example.org", encoding="utf-8")
        self.run_script()
        self.assertIn('<a href="/">', self.page.read_text(encoding="utf-8"))

    def test_the_sites_own_404_page_keeps_its_content(self) -> None:
        self.page.write_text(OWN_PAGE, encoding="utf-8")
        self.run_script()
        text = self.page.read_text(encoding="utf-8")
        self.assertLess(text.index("pr-preview"), text.index("old()"))
        self.assertTrue(text.endswith("<body><header>H</header></body></html>"))

    def test_a_404_page_that_handles_previews_is_left_alone(self) -> None:
        self.run_script()
        before = self.page.read_bytes()
        self.run_script()
        self.assertEqual(self.page.read_bytes(), before)

    def test_a_404_page_without_a_head_is_left_alone(self) -> None:
        self.page.write_text("<header>gone</header>", encoding="utf-8")
        result = self.run_script()
        self.assertEqual(result.returncode, 0)
        self.assertIn("no <head>", result.stdout)
        self.assertEqual(self.page.read_text(encoding="utf-8"), "<header>gone</header>")

    def test_a_missing_site_fails(self) -> None:
        self.assertEqual(self.run_script(site="").returncode, 1)
        self.assertEqual(self.run_script(site="/no/such/folder").returncode, 1)


class Redirect(unittest.TestCase):
    def target(self, where: str) -> str | None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is not installed")
        result = subprocess.run(
            [node, "-e", NODE, str(ACTION / "preview-redirect.js"), where],
            capture_output=True, text=True, encoding="utf-8", check=True,
        )
        return json.loads(result.stdout)

    def test_a_preview_page_goes_to_the_same_page(self) -> None:
        cases = {
            "/notes/pr-preview/pr-12/a/b.html?q=1#def-x": "/notes/a/b.html?q=1#def-x",
            "/notes/pr-preview/pr-12/": "/notes/",
            "/notes/pr-preview/pr-12": "/notes/",
            # An owner's own Pages site, or a custom domain.
            "/pr-preview/pr-3/x.html": "/x.html",
        }
        for where, expected in cases.items():
            with self.subTest(where):
                self.assertEqual(self.target(where), expected)

    def test_any_other_missing_page_stays(self) -> None:
        for where in ("/notes/gone.html", "/notes/pr-preview/", "/notes/a/pr-preview/pr-1/x.html"):
            with self.subTest(where):
                self.assertIsNone(self.target(where))


class PublishWorkflow(unittest.TestCase):
    def test_the_redirect_is_added_before_the_deploy(self) -> None:
        path = ROOT / ".github/workflows/quarto-publish.yml"
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        steps = workflow["jobs"]["deploy"]["steps"]
        uses = [step.get("uses", "") for step in steps]
        added = next(i for i, use in enumerate(uses) if "/add-preview-redirect@" in use)
        deployed = next(i for i, use in enumerate(uses) if "github-pages-deploy-action@" in use)
        self.assertLess(added, deployed)
        self.assertEqual(steps[added]["with"]["site-dir"], steps[deployed]["with"]["folder"])
        self.assertEqual(steps[added]["if"], "inputs.preview-redirect")


if __name__ == "__main__":
    unittest.main()
