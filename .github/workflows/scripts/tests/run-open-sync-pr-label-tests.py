#!/usr/bin/env python3
"""Tests for the labels that open-sync-pr puts on its pull request. Needs PyYAML.

Runs the step's own script with stand-ins for `git` and `gh`. The `gh` stand-in
fails `gh pr edit`, as the older gh on the lab's runners does.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
STEP = "Push and open or update the PR"
GH = """#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$*" in
  "pr list"*) ;;
  "pr create"*) echo https://github.com/o/r/pull/7 ;;
  *"o/r/labels?"*) [ -z "$LIST_FAILS" ] && printf 'bug\\nNo Changelog\\n' ;;
  *"issues/7/labels"*) [ -z "$ADD_FAILS" ] ;;
  *) exit 1 ;;
esac
"""


def run_step(labels, list_fails="", add_fails=""):
    """The step's log, and the label names it posted."""
    action = yaml.safe_load((ROOT / "open-sync-pr/action.yml").read_text())
    script = next(s["run"] for s in action["runs"]["steps"] if s["name"] == STEP)
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in (("gh", GH), ("git", "#!/bin/sh\n")):
            stub = Path(tmp, name)
            stub.write_text(body)
            stub.chmod(0o755)
        calls = Path(tmp, "calls")
        done = subprocess.run(
            ["bash", "-c", script], capture_output=True, text=True,
            env={
                **os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "CALLS": str(calls),
                "LIST_FAILS": list_fails, "ADD_FAILS": add_fails,
                "BRANCH": "b", "BASE": "main", "PR_TITLE": "t", "PR_BODY": "", "LABELS": labels,
                "REPO": "o/r", "GITHUB_OUTPUT": f"{tmp}/out", "GITHUB_STEP_SUMMARY": f"{tmp}/summary",
                "SPLIT_SCRIPT": str(ROOT / ".github/workflows/scripts/split-csv-list.sh"),
            })
        assert done.returncode == 0, done.stdout + done.stderr
        marker = "labels[]="
        added = [line.split(marker)[1] for line in calls.read_text().splitlines() if marker in line]
    return done.stdout, added


def main():
    log, added = run_step("no changelog, bug")
    assert added == ["no changelog", "bug"] and "::warning" not in log, log
    log, added = run_step("missing, bug")
    assert added == ["bug"] and "Could not add label 'missing'" in log, log
    log, added = run_step("bug", list_fails="yes")
    assert added == [] and "Could not add label 'bug'" in log, log
    log, added = run_step("bug", add_fails="yes")
    assert added == ["bug"] and "Could not add label 'bug'" in log, log
    log, added = run_step("")
    assert added == [] and "::warning" not in log, log
    print("open-sync-pr label tests: 5 passed")


if __name__ == "__main__":
    sys.exit(main())
