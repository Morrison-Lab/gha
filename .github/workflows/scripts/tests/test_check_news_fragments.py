"""Tests for the step of check-news.yml that looks for a changelog fragment."""

import os
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[2] / "check-news.yml"
STEP = "      - name: Check for added news/changelog fragments\n"


def step_script():
    """Return the shell code of the step, as the runner would run it."""
    step = WORKFLOW.read_text(encoding="utf-8").split(STEP)[1]
    body = step.split("        run: |\n")[1].split("\n      - name:")[0]
    return textwrap.dedent(body)


def git(repo, *args):
    """Run git in the repository with a test identity."""
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t"]
        + ["-c", "user.email=t@example.invalid", *args],  # phi-allow
        check=True,
        capture_output=True,
    )


def fragment_found(tmp_path, name, base_ref):
    """Run the step on a branch that adds one file; return its output."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("- A change.\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-c", step_script()],
        cwd=repo,
        env={
            **os.environ,
            "LC_ALL": "C.UTF-8",
            "BASE_REF": base_ref,
            "GITHUB_OUTPUT": str(output),
        },
        check=True,
        capture_output=True,
    )
    return output.read_text(encoding="utf-8").strip()


# The second base does not exist, so the step falls back to the last commit.
@pytest.mark.parametrize("base_ref", ["main", "gone"])
@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("changelog.d/fix.fixed.md", "true"),
        ("news.d/fix.md", "true"),
        ("changelog.d/été.fixed.md", "true"),
        ('news.d/say "hi".md', "true"),
        ("changelog.d/two words.md", "true"),
        (os.fsdecode(b"changelog.d/\xe9t\xe9.md"), "true"),
        ("changelog.d/été.txt", "false"),
        ("docs/changelog.d/été.md", "false"),
        ("été.md", "false"),
    ],
)
def test_fragment_is_found(tmp_path, name, found, base_ref):
    """A fragment counts whatever its name, and no other file does."""
    assert fragment_found(tmp_path, name, base_ref) == f"fragment_found={found}"
