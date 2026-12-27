# check-one-function-per-file: allow-multiple
"""Compare a report-main-failure caller's workflow list with the workflows (gha#3047).

``workflow_run`` takes workflow names, not globs, so the caller lists each one
by hand. A workflow left off the list fails on ``main`` unseen, and a listed
name that no workflow has never fires. A workflow stays off on purpose with a
comment in the caller, which must give a reason:

    # not-watched: Nightly experiment -- fails often, read by hand
"""

from __future__ import annotations

import fnmatch
import re

CALLEE = "report-main-failure.yml"
NOT_WATCHED_RE = re.compile(r"^\s*#\s*not-watched:\s*(?P<name>.+?)\s+--\s+\S", re.MULTILINE)
# GitHub runs these itself, and no file in the repository holds them.
BUILT_IN = {"pages-build-deployment", "Dependabot Updates", "CodeQL"}


def as_list(value: object) -> list:
    """A YAML value that may be one item or a list of them, as a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def triggers(doc: dict) -> dict:
    """A workflow's ``on:`` block as a mapping of event to its filters."""
    # PyYAML parses a bare `on:` key as the boolean True.
    on = doc.get(True, doc.get("on"))
    if isinstance(on, dict):
        return on
    return {event: None for event in as_list(on)}


def matches(branch: str, patterns: list) -> bool:
    """Whether GitHub's branch filter ``patterns`` admits ``branch``; the last match wins."""
    admitted = False
    for pattern in map(str, patterns):
        if fnmatch.fnmatchcase(branch, pattern.removeprefix("!")):
            admitted = not pattern.startswith("!")
    return admitted


def runs_on_branch(doc: dict, branch: str) -> bool:
    """Whether a push to ``branch`` or a schedule can start this workflow."""
    on = triggers(doc)
    if "schedule" in on:
        return True
    if "push" not in on:
        return False
    push = on["push"] or {}
    if "branches" in push:
        return matches(branch, as_list(push["branches"]))
    if "branches-ignore" in push:
        return not matches(branch, as_list(push["branches-ignore"]))
    # A filter on tags alone leaves out every push to a branch.
    return not ("tags" in push or "tags-ignore" in push)


def check_watch_list(caller: str, text: str, docs: dict[str, dict]) -> list[str]:
    """Return an error line for each mistake in one caller's workflow list.

    ``text`` is the caller's file, and ``docs`` maps each workflow file's path
    to its parsed content, the caller's own included.
    """
    run = triggers(docs[caller]).get("workflow_run") or {}
    listed = [str(name) for name in as_list(run.get("workflows"))]
    branches = [str(b) for b in as_list(run.get("branches"))] or ["main"]
    # A workflow without a `name:` goes by its path.
    names = {str(doc.get("name") or path): doc for path, doc in docs.items()}
    excused = {m["name"] for m in NOT_WATCHED_RE.finditer(text)}
    lines = [
        f"{caller}: lists '{name}', but no workflow here has that name, so it never "
        "reports a failure. Correct the name, or drop it."
        for name in listed if name not in names and name not in BUILT_IN
    ]
    lines += [
        f"{caller}: does not list '{name}', which runs on {branches[0]}, so its failures there stay "
        f"unseen. Add it under 'workflows:', or say why not in a comment: "
        f"'# not-watched: {name} -- <reason>'."
        for name, doc in sorted(names.items())
        if name not in listed and name not in excused
        and any(runs_on_branch(doc, branch) for branch in branches)
    ]
    return lines
