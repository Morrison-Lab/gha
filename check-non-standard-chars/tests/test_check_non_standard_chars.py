#!/usr/bin/env python3
import importlib.util
import os
import sys
import unittest
from pathlib import Path

# Load check-non-standard-chars.py as a module
script_path = Path(__file__).parent.parent / "check-non-standard-chars.py"
spec = importlib.util.spec_from_file_location("check_non_standard_chars", script_path)
cnsc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cnsc)


class TestCheckNonStandardChars(unittest.TestCase):
    def test_parse_extensions(self):
        self.assertEqual(cnsc.parse_extensions(""), [".qmd", ".R", ".md"])
        self.assertEqual(cnsc.parse_extensions(".qmd, .R, .md"), [".qmd", ".R", ".md"])
        self.assertEqual(cnsc.parse_extensions("qmd R md"), [".qmd", ".R", ".md"])
        self.assertEqual(cnsc.parse_extensions("txt, .md"), [".txt", ".md"])
        self.assertEqual(cnsc.parse_extensions("*"), [cnsc.ALL_FILES])
        self.assertEqual(cnsc.parse_extensions(".md, *"), [cnsc.ALL_FILES])

    def test_non_standard_chars_dict(self):
        self.assertIn("\u201C", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u201D", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u2018", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u2019", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u2013", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u2014", cnsc.NON_STANDARD_CHARS)
        self.assertIn("\u00d7", cnsc.NON_STANDARD_CHARS)

    def test_cp1252_console_does_not_crash(self):
        import subprocess
        res = subprocess.run(
            [sys.executable, str(script_path)],
            env=dict(os.environ, PYTHONIOENCODING="cp1252"),
            capture_output=True,
            text=False,
        )
        self.assertEqual(res.returncode, 0, f"script exited {res.returncode}: {res.stderr.decode('utf-8', errors='replace')}")

    def test_find_files_ignores_untracked_files_in_git_checkout(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "tracked.md").write_text("plain\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "tracked.md"], check=True)
            (root / "leftover").mkdir()
            (root / "leftover" / "untracked.md").write_text("a — b\n", encoding="utf-8")
            found = cnsc.find_files(root, [".md"])
            self.assertEqual([f.name for f in found], ["tracked.md"])

    def test_find_files_falls_back_to_glob_outside_git(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.md").write_text("x\n", encoding="utf-8")
            found = cnsc.find_files(root, [".md"])
            self.assertEqual([f.name for f in found], ["a.md"])

    def _all_files_tree(self, root):
        """A tree with source, binary, tool and build files; returns its root."""
        files = {
            "a.md": b"x\n",
            "LICENSE": b"x\n",
            "s.lua": b"x\n",
            "empty": b"",
            ".claude/skills/s.md": "a \u2014 b\n".encode("utf-8"),
            "renv/activate.R": b"x\n",
            "_site/index.html": b"x\n",
            "nul.bin": b"a\x00b",
            "latin1.txt": b"caf\xe9\n",
        }
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return root

    def _names(self, root, extensions):
        return [f.relative_to(root).as_posix()
                for f in cnsc.find_files(root, extensions)]

    def test_star_reads_every_text_file_and_claude_dir(self):
        import subprocess
        import tempfile
        expected = [".claude/skills/s.md", "LICENSE", "a.md", "empty", "s.lua"]
        with tempfile.TemporaryDirectory() as d:
            root = self._all_files_tree(Path(d))
            self.assertEqual(self._names(root, [cnsc.ALL_FILES]), expected)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "-A", "-f"], check=True)
            self.assertEqual(self._names(root, [cnsc.ALL_FILES]), expected)

    def test_listed_extensions_still_skip_claude_dir(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = self._all_files_tree(Path(d))
            self.assertEqual(self._names(root, [".md"]), ["a.md"])

    def test_star_fails_on_a_dash_in_the_claude_dir(self):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            root = self._all_files_tree(Path(d))
            for extensions, code in (("*", 1), (".md", 0)):
                res = subprocess.run(
                    [sys.executable, str(script_path)], cwd=root,
                    env=dict(os.environ, EXTENSIONS=extensions),
                    capture_output=True, encoding="utf-8",
                )
                self.assertEqual(res.returncode, code, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
