#!/usr/bin/env python3
"""Tests for audit_agent_context.py. Run this file directly."""

import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "audit_agent_context.py"
LIMIT = 40_000
LINKS = "[notes](docs/a.md)\n"


class AuditAgentContext(unittest.TestCase):
    def audit(self, files: dict[str, str]) -> tuple[int, str]:
        """Write ``files`` into a new directory and audit it."""
        with tempfile.TemporaryDirectory() as root:
            for name, text in files.items():
                path = pathlib.Path(root, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            run = subprocess.run([sys.executable, SCRIPT, root], capture_output=True, text=True, check=False)
        return run.returncode, run.stdout + run.stderr

    def test_small_manual_with_linked_notes_passes(self):
        code, out = self.audit({"CLAUDE.md": LINKS, "docs/a.md": "x\n", "check-x/NOTES.md": "x\n"})
        self.assertEqual(code, 0, out)

    def test_size_limit_is_inclusive_and_counts_characters(self):
        # A two-byte character per position: a byte count would fail this.
        code, out = self.audit({"CLAUDE.md": "\u00e9" * LIMIT})
        self.assertEqual(code, 0, out)
        code, out = self.audit({"CLAUDE.md": "\u00e9" * (LIMIT + 1)})
        self.assertEqual(code, 1, out)
        self.assertIn(f"{LIMIT + 1} characters", out)

    def test_unlinked_doc_fails(self):
        code, out = self.audit({"CLAUDE.md": LINKS, "docs/a.md": "x\n", "docs/sub/b.md": "x\n"})
        self.assertEqual(code, 1, out)
        self.assertIn("docs/sub/b.md has no link", out)
        self.assertNotIn("docs/a.md has no link", out)

    def test_link_inside_code_does_not_count(self):
        for text in (
            "`[notes](docs/a.md)`\n",
            "```\n[notes](docs/a.md)\n```\n",
            "~~~\n[notes](docs/a.md)\n~~~\n",
            "- x\n\n  ```\n  [notes](docs/a.md)\n  ```\n",
            "````\n```\n[notes](docs/a.md)\n```\n````\n",
            "```\n```text\n[notes](docs/a.md)\n```\n",
            "<!--\n[notes](docs/a.md)\n-->\n",
        ):
            with self.subTest(text=text):
                code, out = self.audit({"CLAUDE.md": text, "docs/a.md": "x\n"})
                self.assertEqual(code, 1, out)

    def test_stray_backticks_hide_no_later_link(self):
        # A run in prose must not pair with a later one and swallow the text between.
        for stray in ("A ``` run in prose.\n", "``` `x` ``` opens a line.\n", "One ` alone.\n"):
            with self.subTest(stray=stray):
                code, out = self.audit({"CLAUDE.md": f"{stray}\n[gone](missing.md)\n\nAnother `x`.\n"})
                self.assertEqual(code, 1, out)

    def test_link_after_a_fence_is_read(self):
        code, out = self.audit({"CLAUDE.md": "```\nx\n```\n[gone](missing.md)\n"})
        self.assertEqual(code, 1, out)

    def test_every_link_form_is_read(self):
        forms = {
            '[x](docs/a.md "Title")\n': "docs/a.md",
            "[x][ref]\n\n[ref]: docs/a.md\n": "docs/a.md",
            "[x][ref]\n\n[ref]: <docs/a.md>\n": "docs/a.md",
            "[x](<docs/a b.md>)\n": "docs/a b.md",
            "[x](docs/a%20b.md)\n": "docs/a b.md",
            "[x](docs/a_(b).md)\n": "docs/a_(b).md",
            "[x](docs/a.md?plain=1#L2)\n": "docs/a.md",
            "[x](/docs/a.md)\n": "docs/a.md",
        }
        for text, name in forms.items():
            with self.subTest(text=text):
                code, out = self.audit({"CLAUDE.md": text, name: "x\n"})
                self.assertEqual(code, 0, out)
                code, out = self.audit({"CLAUDE.md": text})
                self.assertEqual(code, 1, out)

    def test_a_leading_slash_is_the_repository_root(self):
        code, out = self.audit({"CLAUDE.md": "[x](/etc/hosts)\n"})
        self.assertEqual(code, 1, out)
        self.assertIn("links to /etc/hosts", out)

    def test_link_whose_text_is_code_counts(self):
        code, out = self.audit({"CLAUDE.md": "[`docs/a.md`](docs/a.md#top)\n", "docs/a.md": "x\n"})
        self.assertEqual(code, 0, out)

    def test_broken_link_fails_in_each_kind_of_file(self):
        for name in ("CLAUDE.md", "docs/a.md", "check-x/NOTES.md"):
            files = {"CLAUDE.md": LINKS, "docs/a.md": "x\n"}
            files[name] = files.get(name, "") + "[gone](missing.md)\n"
            code, out = self.audit(files)
            self.assertEqual(code, 1, out)
            self.assertIn(f"{name} links to missing.md", out)

    def test_vendored_notes_are_skipped(self):
        files = {"CLAUDE.md": LINKS, "docs/a.md": "x\n", "node_modules/p/NOTES.md": "[gone](missing.md)\n"}
        code, out = self.audit(files)
        self.assertEqual(code, 0, out)

    def test_links_resolve_from_the_file_that_holds_them(self):
        files = {"CLAUDE.md": LINKS, "docs/a.md": "[up](../README.md)\n", "README.md": "x\n"}
        code, out = self.audit(files)
        self.assertEqual(code, 0, out)

    def test_urls_and_anchors_are_not_files(self):
        code, out = self.audit({"CLAUDE.md": "[a](https://example.org/x) [b](#here) [c](mailto:x)\n"})
        self.assertEqual(code, 0, out)

    def test_missing_manual_is_an_error(self):
        code, out = self.audit({"README.md": "x\n"})
        self.assertEqual(code, 2, out)


if __name__ == "__main__":
    unittest.main()
