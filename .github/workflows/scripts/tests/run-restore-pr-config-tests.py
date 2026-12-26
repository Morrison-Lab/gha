#!/usr/bin/env python3
"""Run claude.yml's "Restore the PR's own config files" step in a local repository.

claude-code-action puts the base branch's config files back before the agent
runs, so a file the pull request deleted returns. The step must leave each
config path as the pull request has it, or the end-of-run commit pushes the
base branch's copy onto the pull request (ai-config#2403).

Usage:
    python3 run-restore-pr-config-tests.py
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:
    print("::error::PyYAML is required to run these tests.", file=sys.stderr)
    sys.exit(1)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "claude.yml"
STEP_NAME = "Restore the PR's own config files"
ENV = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": "/dev/null"}

BASE = {
    ".claude/hooks/old.sh": "base\n",
    ".claude/settings.json": "base\n",
    "CLAUDE.md": "base\n",
    "work.txt": "base\n",
}


def step_script() -> str:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    found = [
        step["run"]
        for job in doc["jobs"].values()
        for step in job.get("steps", [])
        if step.get("name") == STEP_NAME
    ]
    if len(found) != 1:
        raise SystemExit(f"::error::{len(found)} steps named {STEP_NAME!r} in {WORKFLOW}")
    return found[0]


def git(root: pathlib.Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t"]
    return subprocess.run(
        ["git", *identity, *args], cwd=root, env=ENV, check=True, capture_output=True, text=True
    ).stdout


def status_after(root: pathlib.Path, *, staged: bool) -> str:
    """The changes left to commit once the step has run after a config reset."""
    git(root, "init", "-q", "-b", "main")
    for name, text in BASE.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "switch", "-q", "-c", "pr")
    # The pull request deletes one file of a folder it keeps, deletes a whole
    # top-level file, and edits another.
    git(root, "rm", "-q", ".claude/hooks/old.sh", "CLAUDE.md")
    (root / ".claude/settings.json").write_text("pr\n", encoding="utf-8")
    git(root, "commit", "-q", "-am", "pr")
    # What the action does before the agent runs.
    git(root, "checkout", "-q", "main", "--", ".claude", "CLAUDE.md")
    if not staged:
        git(root, "reset", "-q")
    # What the agent leaves uncommitted.
    (root / "work.txt").write_text("agent\n", encoding="utf-8")
    (root / "new.txt").write_text("agent\n", encoding="utf-8")
    # GitHub runs a step with no `shell:` as `bash -e`.
    subprocess.run(["bash", "-e", "-c", step_script()], cwd=root, env=ENV, check=True)
    return git(root, "status", "--porcelain", "--untracked-files=all")


def main() -> int:
    failed = 0
    for staged in (False, True):
        with tempfile.TemporaryDirectory() as scratch:
            left = status_after(pathlib.Path(scratch), staged=staged).splitlines()
        expected = [" M work.txt", "?? new.txt"]
        how = "staged" if staged else "untracked"
        if left == expected:
            print(f"ok: {how} config files the action put back are gone, and the agent's work stays")
        else:
            print(f"::error::{how}: expected {expected}, got {left}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
