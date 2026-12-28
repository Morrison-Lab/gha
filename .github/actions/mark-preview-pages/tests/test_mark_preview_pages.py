#!/usr/bin/env python3
"""Tests for mark_preview_pages.py and for its place in preview-deploy.yml.

Usage:
    python3 test_mark_preview_pages.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ACTION = Path(__file__).resolve().parents[1]
ROOT = ACTION.parents[2]
NOINDEX = '<meta name="robots" content="noindex">'
# As Quarto writes it, on a site with cookie consent.
LOADER = (
    '<script async="" src="https://www.googletagmanager.com/gtag/js?id=G-TEST"></script>'
)
INLINE = '<script type="text/plain" cookie-consent="tracking">\ngtag("js", new Date());\n</script>'
OTHER = '<script src="site_libs/quarto.js"></script>'
PAGE = f"<!DOCTYPE html>\n<html><head>\n<title>T</title>{OTHER}{LOADER}{INLINE}</head><body><header>H</header></body></html>"


class MarkPreviewPages(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.site = Path(self.tmp.name, "site")
        self.site.mkdir()

    def run_script(self, site: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ACTION / "mark_preview_pages.py")],
            env={**os.environ, "SITE_DIR": str(site or self.site)},
            capture_output=True,
            text=True,
            check=False,
        )

    def write(self, name: str, text: str) -> Path:
        page = self.site / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")
        return page

    def marked(self, name: str, text: str) -> str:
        page = self.write(name, text)
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        return page.read_text(encoding="utf-8")

    def test_noindex_goes_inside_head(self) -> None:
        self.assertIn(f"<head>{NOINDEX}", self.marked("chapters/a.html", PAGE))

    def test_only_the_analytics_loader_is_removed(self) -> None:
        self.assertEqual(
            self.marked("a.html", PAGE).replace(NOINDEX, ""), PAGE.replace(LOADER, "")
        )

    def test_head_with_attributes(self) -> None:
        self.assertIn(
            f'<head lang="en">{NOINDEX}', self.marked("a.html", '<head lang="en"></head>')
        )

    def test_second_run_changes_nothing(self) -> None:
        once = self.marked("a.html", PAGE)
        self.run_script()
        self.assertEqual((self.site / "a.html").read_text(encoding="utf-8"), once)

    def test_fragment_without_head_is_left_alone(self) -> None:
        fragment = "<header>H</header>"
        self.assertEqual(self.marked("a.html", fragment), fragment)

    def test_other_files_are_left_alone(self) -> None:
        self.assertEqual(self.marked("a.txt", PAGE), PAGE)

    def test_bytes_that_are_not_utf8_survive(self) -> None:
        page = self.site / "a.html"
        page.write_bytes(b"<head></head>\xff\r\n")
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(page.read_bytes(), f"<head>{NOINDEX}</head>".encode() + b"\xff\r\n")

    def test_symlinks_are_not_followed(self) -> None:
        outside = Path(self.tmp.name, "outside")
        outside.mkdir()
        target = outside / "a.html"
        target.write_text(PAGE, encoding="utf-8")
        (self.site / "link.html").symlink_to(target)
        (self.site / "linked-dir").symlink_to(outside)
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), PAGE)

    def test_missing_directory_fails(self) -> None:
        self.assertEqual(self.run_script(self.site / "missing").returncode, 1)

    def test_workflow_marks_the_pages_before_the_push(self) -> None:
        workflow = ROOT / ".github" / "workflows" / "preview-deploy.yml"
        steps = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]["deploy"]["steps"]
        uses = [step.get("uses", "") for step in steps]
        mark = uses.index("Morrison-Lab/gha/.github/actions/mark-preview-pages@v3")
        push = next(i for i, step in enumerate(steps) if step.get("id") == "push")
        self.assertLess(mark, push)
        self.assertEqual(steps[mark]["with"]["site-dir"], steps[push]["with"]["source-dir"])
        self.assertEqual(steps[mark]["if"], "steps.meta.outputs.action == 'deploy'")


if __name__ == "__main__":
    unittest.main()
