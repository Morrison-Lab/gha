#!/usr/bin/env python3
"""Fail when committed generated files no longer match their source.

A repository that keeps one fact in one data file and writes every other copy
of it with a generator (a calendar table, a variables file, a diagram) needs
CI to fail when someone edits the data file and forgets to rerun the
generator, or edits a generated file by hand.  This check runs the
generator, then lists every path under ``paths`` that the run changed,
deleted or created.  Any such path is stale (Morrison-Lab/ai-config#6610).

Inputs, from the environment:

- ``CGF_COMMAND``: the generator, run with ``bash -c`` from the repository
  root.  Required.
- ``CGF_PATHS``: space-separated git pathspecs to compare; empty compares the
  whole tree.
- ``CGF_FAIL``: ``false`` reports stale files as warnings; anything else
  fails.

Exit status: 0 when nothing is stale (or ``fail`` is off), 1 when a file is
stale, and 2, whatever ``fail`` says, when the check cannot judge: no
command, a tree that was already changed before the generator ran, or a
generator that exited non-zero.
"""
# check-one-function-per-file: allow-multiple
# (two short git helpers that only main() calls; the script is one entry point)

import os
import subprocess
import sys
from typing import List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402  (path set just above)

DIFF_LINES_SHOWN = 200


def changed_paths(pathspecs: List[str]) -> Optional[List[str]]:
    """Tracked paths that differ from ``HEAD``, and untracked new paths.

    Untracked paths honour ``.gitignore``, so build output the repository
    ignores is not reported.  None when git fails.
    """
    tail = ["--", *pathspecs] if pathspecs else []
    tracked = diffscope.git_paths(["diff", "--name-only", "HEAD", *tail])
    untracked = diffscope.git_paths(
        ["ls-files", "--others", "--exclude-standard", *tail])
    if tracked is None or untracked is None:
        return None
    return sorted(set(tracked) | set(untracked))


def show_diff(pathspecs: List[str]) -> None:
    """Print the start of the diff, so the log shows what the generator changed."""
    tail = ["--", *pathspecs] if pathspecs else []
    diff = diffscope.run_git(["diff", "--stat", "--patch", "HEAD", *tail]) or ""
    lines = diff.splitlines()
    for line in lines[:DIFF_LINES_SHOWN]:
        print(line)
    if len(lines) > DIFF_LINES_SHOWN:
        print("... (%d more diff lines)" % (len(lines) - DIFF_LINES_SHOWN))


def main() -> int:
    command = os.environ.get("CGF_COMMAND", "").strip()
    pathspecs = os.environ.get("CGF_PATHS", "").split()
    # Fail-closed: only an explicit `false` makes the check advisory, so a
    # typo cannot downgrade the gate.
    fail = os.environ.get("CGF_FAIL", "").strip().lower() != "false"
    if not command:
        print("::error::check-generated-files: no `command` given; "
              "name the generator to run")
        return 2

    before = changed_paths(pathspecs)
    if before is None:
        print("::error::check-generated-files: git could not list changes; "
              "run the check inside a git checkout")
        return 2
    if before:
        print("::error::check-generated-files: the tree already differs from "
              "HEAD before the generator ran (%s), so a stale file cannot be "
              "told apart from an earlier step's change" % ", ".join(before[:10]))
        return 2

    print("check-generated-files: running `%s`" % command, flush=True)
    run = subprocess.run(["bash", "-c", command], check=False)
    if run.returncode != 0:
        print("::error::check-generated-files: `%s` exited %d, so the check "
              "could not compare its output" % (command, run.returncode))
        return 2

    stale = changed_paths(pathspecs)
    if stale is None:
        print("::error::check-generated-files: git could not list changes "
              "after the generator ran")
        return 2
    scope = " ".join(pathspecs) if pathspecs else "the whole tree"
    if not stale:
        print("check-generated-files: generated files under %s match `%s`"
              % (scope, command))
        return 0

    level = "error" if fail else "warning"
    for path in stale:
        print("::%s file=%s::%s is not what `%s` writes. Edit the generator's "
              "source rather than this file, rerun `%s`, and commit the result."
              % (level, diffscope.escape_property(path), path, command, command))
    show_diff(pathspecs)
    print("check-generated-files: %d stale file(s) under %s"
          % (len(stale), scope))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
