"""Self-tests for the shell step in action.yml, which lists the pages."""

import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parent.parent
CONFIG = ACTION / "tests" / "ruff.toml"
STEP = "    - name: Lint Python chunks\n"
BAD = "```{python}\nx = 1\nif x == None:\n    pass\n```\n"
NAMES = ["bad.qmd", "été.qmd", "two words.qmd"]


def step_script():
    """Return the shell code of the step, as the runner would run it."""
    step = (ACTION / "action.yml").read_text(encoding="utf-8").split(STEP)[1]
    return textwrap.dedent(step.split("      run: |\n")[1])


def git(repo, *args):
    """Run git in the repository with a test identity."""
    subprocess.run(
        ["git", "-C", repo, "-c", "user.name=t"]
        + ["-c", "user.email=t@e.org", *args],  # phi-allow
        check=True,
        capture_output=True,
    )


class ListingTest(unittest.TestCase):
    """Both listings read a page whose name git puts in quotation marks."""

    def lint(self, **env):
        """Run the step in a repository whose last commit adds the bad pages."""
        with tempfile.TemporaryDirectory() as repo:
            git(repo, "init", "-q")
            Path(repo, "README.md").write_text("base\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "base")
            for name in NAMES:
                Path(repo, name).write_text(BAD, encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "pages")
            settings = {
                "GITHUB_ACTION_PATH": str(ACTION),
                "PYTHONUTF8": "1",
                "QMD_CONFIG": str(CONFIG),
                "QMD_BASE_REF": "",
                "QMD_WHOLE_TREE": "false",
                "QMD_GLOBS": "*.qmd",
                "QMD_FAIL": "true",
            }
            return subprocess.run(
                ["bash", "-c", step_script()],
                cwd=repo,
                env={**os.environ, **settings, **env},
                capture_output=True,
                text=True,
                check=False,
            )

    def assert_every_page_is_reported(self, result):
        """Check for an annotation on each page."""
        self.assertEqual(result.returncode, 1, result.stderr)
        for name in NAMES:
            self.assertIn(f"::error file={name},line=3::E711", result.stdout)

    def test_whole_tree(self):
        """The whole-tree listing reads every page."""
        self.assert_every_page_is_reported(self.lint(QMD_WHOLE_TREE="true"))

    def test_changed_files(self):
        """The changed-files listing reads every page."""
        self.assert_every_page_is_reported(self.lint(QMD_BASE_REF="HEAD~1"))

    def test_an_older_finding_on_a_changed_page_is_not_reported(self):
        """Only the finding on a line the last commit adds is reported."""
        with tempfile.TemporaryDirectory() as repo:
            page = Path(repo, "page.qmd")
            git(repo, "init", "-q")
            page.write_text(BAD, encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "base")
            for added, status in [("y = 1\n", 0), ("f = lambda: 1\n", 1)]:
                page.write_text(
                    BAD + "\n```{python}\n" + added + "```\n", encoding="utf-8"
                )
                settings = {
                    "GITHUB_ACTION_PATH": str(ACTION),
                    "QMD_CONFIG": str(CONFIG),
                    "QMD_BASE_REF": "HEAD",
                    "QMD_WHOLE_TREE": "false",
                    "QMD_GLOBS": "*.qmd",
                    "QMD_FAIL": "true",
                }
                result = subprocess.run(
                    ["bash", "-c", step_script()],
                    cwd=repo,
                    env={**os.environ, **settings},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, status, result.stdout)
                self.assertNotIn("E711", result.stdout)
                self.assertEqual("line=8::E731" in result.stdout, status == 1)

    def test_no_matching_page(self):
        """An empty listing ends the step without a finding."""
        result = self.lint(QMD_WHOLE_TREE="true", QMD_GLOBS="*.rmd")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No matching .qmd files", result.stdout)


if __name__ == "__main__":
    unittest.main()
