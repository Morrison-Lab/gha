#!/usr/bin/env python3
"""Fail when a partial checkout leaves out a folder its action reads (gha#3332).

Some reusable workflows check out a few folders of this repository and run an
action from there, as in ``uses: ./_gha/check-slide-overflow``.  The action can
read a sibling folder: ``$GITHUB_ACTION_PATH/../<folder>`` in ``action.yml``,
``../<folder>/`` in an import, ``os.pardir, "<folder>"`` in Python.  When the
``sparse-checkout`` list lacks that folder, the action stops in every caller,
while this repository's selftests pass, because they run from a full checkout.

Reads the ``action.yml``, ``.mjs``, and ``.py`` files at the top of the action's
folder.  Check a path spelled in another way by hand.

Usage::

    python3 audit_sparse_checkout.py [--workflows-dir DIR] [--root DIR]
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from workflow_discovery import (  # noqa: E402
    Discovery,
    Unparsable,
    iter_steps,
    load_workflow,
    require_workflows,
    skip_if_restored,
)

LABEL = "audit-sparse-checkout"
SIBLING = {
    ".yml": re.compile(
        r"(?:\$\{?GITHUB_ACTION_PATH\}?|\$\{\{\s*github\.action_path\s*\}\})"
        r"/\.\./([\w.-]+)"
    ),
    ".mjs": re.compile(r"""\b(?:from|import)\s*\(?\s*["']\.\./([\w.-]+)/"""),
    ".py": re.compile(r"""\bpardir,\s*["']([\w.-]+)["']"""),
}


def sparse_folders(step) -> tuple[str, set[str]] | None:
    """Return a partial checkout's path and folders, or None for another step."""
    inputs = step.get("with") or {}
    if not str(step.get("uses") or "").startswith("actions/checkout@"):
        return None
    if not (inputs.get("sparse-checkout") and inputs.get("path")):
        return None
    folders = str(inputs["sparse-checkout"]).split()
    path = pathlib.PurePosixPath(inputs["path"]).as_posix()
    return path, {f.strip("/") for f in folders}


def sibling_folders(action_dir: pathlib.Path) -> set[str]:
    """Return the folders beside the action that its files read."""
    found = set()
    for path in sorted(action_dir.iterdir()):
        if path.suffix not in SIBLING:
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        code = "\n".join(
            line for line in lines if not line.lstrip().startswith(("#", "//"))
        )
        found.update(SIBLING[path.suffix].findall(code))
    return found


def local_actions(path: pathlib.Path, doc):
    """Yield ``(job_id, action, folders)`` for each action run from a partial checkout."""
    checkouts: dict[tuple[str, str], set[str]] = {}
    for job_id, _index, step in iter_steps(path, doc):
        checkout = sparse_folders(step)
        if checkout:
            checkouts[job_id, checkout[0]] = checkout[1]
            continue
        uses = str(step.get("uses") or "")
        if not uses.startswith("./"):
            continue
        base, _, action = uses[2:].partition("/")
        if (job_id, base) in checkouts:
            yield job_id, action.strip("/"), checkouts[job_id, base]


def workflow_problems(path: pathlib.Path, doc, root: pathlib.Path) -> tuple[list[str], int]:
    """Return one line per missing folder, and how many actions were examined."""
    found = []
    examined = 0
    for job_id, action, folders in local_actions(path, doc):
        examined += 1
        if not (root / action / "action.yml").is_file():
            found.append(f"{path}: job '{job_id}' runs {action}, which has no action.yml")
            continue
        needed = sibling_folders(root / action) | {action}
        found.extend(
            f"{path}: job '{job_id}' runs {action}, "
            f"but its sparse-checkout lacks {folder}"
            for folder in sorted(needed - folders)
        )
    return found, examined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflows-dir", default=".github/workflows", type=pathlib.Path)
    parser.add_argument("--root", default=".", type=pathlib.Path)
    args = parser.parse_args(argv)

    if skip_if_restored(args.workflows_dir, LABEL):
        return 0

    found = []
    examined = 0
    try:
        for path in require_workflows(args.workflows_dir):
            problems, count = workflow_problems(path, load_workflow(path), args.root)
            found.extend(problems)
            examined += count
        if not examined:
            raise Discovery("no workflow runs an action from a partial checkout")
    except (Discovery, Unparsable) as exc:
        print(f"::error::{LABEL}: {exc}", file=sys.stderr)
        return 2

    if found:
        for line in found:
            print(line)
        print(
            "::error::An action above stops in every caller (gha#3332). "
            "Add the folder to the workflow's sparse-checkout list."
        )
        return 1

    print(
        "Every partial checkout holds the folders its action reads "
        f"({examined} action(s) examined)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
