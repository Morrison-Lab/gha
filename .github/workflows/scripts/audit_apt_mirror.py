#!/usr/bin/env python3
"""Fail when a step installs apt packages before the mirror check (gha#3322).

apt leaves a mirror only when it fails, not when it is slow.  One publish spent
38 minutes on a download that took 4 seconds in the next attempt, and reached
its time limit, because ``scripts/pick-apt-mirror.sh`` ran only after that download.

Three kinds of step install through apt: a ``run:`` script that calls
``apt-get install``, one that calls ``playwright install --with-deps``, and
``r-lib/actions/setup-r``.  Each needs the mirror check earlier in the same
script, or in an earlier step of the same job or composite action.  A workflow that runs in the caller's checkout has no copy of the
script.  It calls the ``install-packages`` action, which checks the mirror
itself, or fetches the script with ``install-gha-scripts``.

Reads the workflows and every ``action.yml``.  It does not read a ``.sh`` file
that a step calls, or any other action from another repository.  It also does not compare the two steps' ``if:``
conditions, so check by hand that the mirror check runs whenever the install
does.

Usage::

    python3 audit_apt_mirror.py [--workflows-dir DIR] [--root DIR]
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
    discover_actions,
    iter_action_steps,
    iter_steps,
    load_workflow,
    require_workflows,
    skip_if_restored,
)

LABEL = "audit-apt-mirror"
INSTALL = re.compile(r"\bapt(?:-get)?\s[^\n;&|]*?\binstall\b|--with-deps\b")
MIRROR_CHECK = re.compile(r"\bbash\s[^\n;&|]*?pick-apt-mirror\.sh\b")
APT_ACTION = "r-lib/actions/setup-r@"


def late_installs(steps) -> list[int]:
    """Return the index of each step that installs before any mirror check."""
    late = []
    for index, step in steps:
        code = "\n".join(
            line
            for line in str(step.get("run") or "").splitlines()
            if not line.lstrip().startswith("#")
        ).replace("\\\n", " ")
        check = MIRROR_CHECK.search(code)
        install = INSTALL.search(code)
        if install and not (check and check.start() < install.start()):
            late.append(index)
        if str(step.get("uses") or "").startswith(APT_ACTION):
            late.append(index)
        if check:
            break  # every later step has its mirror check
    return late


def workflow_problems(path: pathlib.Path, doc) -> list[str]:
    """Check each job of a workflow."""
    jobs: dict[str, list] = {}
    for job_id, index, step in iter_steps(path, doc):
        jobs.setdefault(job_id, []).append((index, step))
    return [
        f"{path}: job '{job_id}' step {index} installs apt packages "
        "before pick-apt-mirror.sh"
        for job_id, steps in jobs.items()
        for index in late_installs(steps)
    ]


def action_problems(path: pathlib.Path, doc) -> list[str]:
    """Check the steps of a composite action."""
    return [
        f"{path}: step {index} installs apt packages before pick-apt-mirror.sh"
        for index in late_installs(iter_action_steps(path, doc))
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflows-dir", default=".github/workflows", type=pathlib.Path)
    parser.add_argument("--root", default=".", type=pathlib.Path)
    args = parser.parse_args(argv)

    if skip_if_restored(args.workflows_dir, LABEL):
        return 0

    found = []
    try:
        workflows = require_workflows(args.workflows_dir)
        actions = discover_actions(args.root)
        for path in workflows:
            found.extend(workflow_problems(path, load_workflow(path)))
        for path in actions:
            found.extend(action_problems(path, load_workflow(path)))
    except (Discovery, Unparsable) as exc:
        print(f"::error::{LABEL}: {exc}", file=sys.stderr)
        return 2

    if found:
        for line in found:
            print(line)
        print(
            "::error::A step above can stall on a slow Ubuntu mirror (gha#3322). "
            "Run scripts/pick-apt-mirror.sh first; "
            f"{pathlib.Path(__file__).name}'s header shows how."
        )
        return 1

    print(
        "Every apt install comes after the mirror check "
        f"({len(workflows)} workflow(s) and {len(actions)} action(s) examined)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
