#!/usr/bin/env python3
"""Fail when a workflow starts claude-code-action in a way that can't work.

Two mistakes stay out of sight until the workflow first runs (gha#3389):

- No ``github_token``, in a job without ``id-token: write``.  The action then
  asks for an OIDC token, which the job may not have, and stops.
- A ``model`` input.  The action has none, so the model goes in
  ``claude_args``, and a ``model`` input does nothing.

Reads the workflow files only, not the composite actions, whose token comes
from their caller.

Usage::

    python3 audit_claude_action_token.py [--workflows-dir DIR]
"""

from __future__ import annotations

import argparse
import pathlib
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

LABEL = "audit-claude-action-token"
ACTION = "anthropics/claude-code-action@"


def grants_id_token(doc, job_id) -> bool:
    """Return whether the job may ask for an OIDC token."""
    job = doc["jobs"][job_id]
    # A job's own block replaces the workflow's, even for a scope it omits.
    permissions = job.get("permissions", doc.get("permissions"))
    if isinstance(permissions, dict):
        return permissions.get("id-token") == "write"
    return permissions == "write-all"


def workflow_problems(path: pathlib.Path, doc) -> tuple[list[str], int]:
    """Return one line per problem, and how many steps run the action."""
    found = []
    examined = 0
    for job_id, _index, step in iter_steps(path, doc):
        if not str(step.get("uses") or "").startswith(ACTION):
            continue
        examined += 1
        inputs = step.get("with") or {}
        where = f"{path}: job '{job_id}'"
        if not inputs.get("github_token") and not grants_id_token(doc, job_id):
            found.append(
                f"{where} gives claude-code-action no github_token "
                "and has no `id-token: write`"
            )
        if "model" in inputs:
            found.append(f"{where} gives claude-code-action a `model` input")
    return found, examined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflows-dir", default=".github/workflows", type=pathlib.Path)
    args = parser.parse_args(argv)

    if skip_if_restored(args.workflows_dir, LABEL):
        return 0

    found = []
    examined = 0
    try:
        for path in require_workflows(args.workflows_dir):
            problems, count = workflow_problems(path, load_workflow(path))
            found.extend(problems)
            examined += count
        if not examined:
            raise Discovery("no workflow runs claude-code-action")
    except (Discovery, Unparsable) as exc:
        print(f"::error::{LABEL}: {exc}", file=sys.stderr)
        return 2

    if found:
        for line in found:
            print(line)
        print(
            "::error::A step above can't run claude-code-action as written (gha#3389). "
            "Pass `github_token: ${{ github.token }}`, "
            "and put the model in claude_args as `--model <name>`."
        )
        return 1

    print(f"Every claude-code-action step has a token it can use ({examined} step(s) examined).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
