#!/usr/bin/env python3
"""Fail when a push token can reach the runner user's credential helper (gha#2019).

git hands a token written in a URL to every configured credential helper.  On a
self-hosted runner whose ``~/.gitconfig`` sets ``credential.helper = cache``:

- the token stays in a cache that every job on that runner shares, and
- a cache daemon with a stale socket prints ``fatal: unable to connect to cache
  daemon``.  The push itself lands, but the deploy actions below read any
  ``fatal:`` on stderr as a failed push, so the job fails.

An empty ``credential.helper`` value resets the helpers.  Two places need one:

- a step that uses a deploy action in ``DEPLOY_ACTIONS``, through the
  environment, since the action runs git itself::

      env:
        GIT_CONFIG_COUNT: 1
        GIT_CONFIG_KEY_0: credential.helper
        GIT_CONFIG_VALUE_0: ""

- a ``run:`` script that writes a URL with an ``x-access-token`` credential, on
  each git command that talks to a remote (or through the same environment)::

      git -c credential.helper= push "https://x-access-token:${TOKEN}@..."

Reads the workflows and every ``action.yml``.  It does not read a ``.sh`` file
that a step calls, so those have tests of their own.

Usage::

    python3 audit_credential_helper.py [--workflows-dir DIR] [--root DIR]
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
    require_jobs,
    require_workflows,
    skip_if_restored,
)

LABEL = "audit-credential-helper"
DEPLOY_ACTIONS = ("jamesives/github-pages-deploy-action", "rossjrw/pr-preview-action")
TOKEN_URL = re.compile(r"://x-access-token:")
WORD = r"(?:\"[^\"]*\"|[^\s\"])+"
# Each option can be read in one way only, so a long line can't make the search
# slow: "-c" and "-C" always take the next word, and any other option never does.
REMOTE_COMMAND = re.compile(
    rf"\bgit(?P<options>(?:\s+(?:-[cC]\s+{WORD}|(?!-[cC]\s)-{WORD}))*)"
    r"\s+(?P<name>push|fetch|clone|pull|ls-remote)\b"
)
RESET_OPTION = re.compile(r"-c\s+\"?credential\.helper=\"?(?=\s|$)")


def env_resets_helper(env: dict) -> bool:
    """Whether a merged ``env`` gives git an empty ``credential.helper``."""
    count = str(env.get("GIT_CONFIG_COUNT", ""))
    if not count.isdigit():
        return False
    return any(
        str(env.get(f"GIT_CONFIG_KEY_{n}", "")).lower() == "credential.helper"
        and env.get(f"GIT_CONFIG_VALUE_{n}", None) == ""
        for n in range(int(count))
    )


def merged_env(where: str, *holders) -> dict:
    """Merge the ``env`` of a workflow, a job, and a step, the last one winning."""
    merged: dict = {}
    for holder in holders:
        env = holder.get("env")
        if env is None or isinstance(env, str):
            continue  # a string is one expression, which can't be read here
        if not isinstance(env, dict):
            raise Unparsable(f"{where} has 'env' as {type(env).__name__}, not a mapping")
        merged.update(env)
    return merged


def unreset_commands(script: str) -> list[str]:
    """Name the remote git commands of a token-URL script that keep the helpers."""
    code = "\n".join(
        line for line in script.splitlines() if not line.lstrip().startswith("#")
    )
    if not TOKEN_URL.search(code):
        return []
    code = code.replace("\\\n", " ")
    return [
        match["name"]
        for match in REMOTE_COMMAND.finditer(code)
        if not RESET_OPTION.search(match["options"])
    ]


def step_problems(where: str, step: dict, env: dict) -> list[str]:
    """Describe what one step does that lets a token reach a credential helper."""
    if env_resets_helper(env):
        return []
    uses = str(step.get("uses") or "")
    if uses.partition("@")[0].lower() in DEPLOY_ACTIONS:
        return [
            f"{where} uses {uses.partition('@')[0]} without resetting "
            "credential.helper in its environment"
        ]
    return [
        f"{where} runs 'git {name}' beside a URL with a token, without "
        "'-c credential.helper='"
        for name in unreset_commands(str(step.get("run") or ""))
    ]


def workflow_problems(path: pathlib.Path, doc) -> list[str]:
    """Check every step of a workflow."""
    jobs = {str(job_id): job for job_id, job in require_jobs(path, doc).items()}
    found = []
    for job_id, index, step in iter_steps(path, doc):
        where = f"{path}: job '{job_id}' step {index}"
        found.extend(
            step_problems(where, step, merged_env(where, doc, jobs[job_id], step))
        )
    return found


def action_problems(path: pathlib.Path, doc) -> list[str]:
    """Check every step of a composite action, whose caller's env is unknown."""
    runs = doc.get("runs") if isinstance(doc, dict) else None
    if not isinstance(runs, dict):
        raise Unparsable(f"{path}: 'runs' is not a mapping")
    steps = runs.get("steps") or []
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        raise Unparsable(f"{path}: 'runs.steps' is not a list of mappings")
    found = []
    for index, step in enumerate(steps):
        where = f"{path}: step {index}"
        found.extend(step_problems(where, step, merged_env(where, step)))
    return found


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
        actions = sorted(
            path
            for pattern in ("action.yml", "action.yaml")
            for path in args.root.rglob(pattern)
            if "node_modules" not in path.parts
        )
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
            "::error::A step above lets git hand a token to the runner user's "
            "credential helper (gha#2019). Reset the helpers; "
            f"{pathlib.Path(__file__).name}'s header shows how."
        )
        return 1

    print(
        "No step lets git hand a token to a credential helper "
        f"({len(workflows)} workflow(s) and {len(actions)} action(s) examined)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
