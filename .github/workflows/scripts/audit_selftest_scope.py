#!/usr/bin/env python3
"""Fail when a selftest step scans this whole repository by accident (gha#2567).

A step that calls a local check with ``whole-tree: 'true'`` is there to test the
check against a ``_ci-*`` fixture.  Without ``globs`` or ``paths``, or with a
pattern such as ``*.qmd`` that matches in any directory, it reads every file in
the checkout, so it annotates this repository's real files on every pull
request, and each owner has to explain annotations no fixture produced.

A step may scan the whole tree on purpose, to assert that this repository is
clean.  Say so with a comment inside the step, and give the reason::

    - name: Check the whole tree, which is fully labeled
      # whole-tree-ok: asserts that this repository has no unlabeled equation
      uses: ./check-equation-labels

A check whose ``action.yml`` declares neither input cannot be limited this way,
so its steps are counted and skipped.  A check that scans the whole tree by
default, with no ``whole-tree`` input set, is not seen here.

Usage::

    python3 audit_selftest_scope.py [--root DIR]
"""

from __future__ import annotations

import argparse
import pathlib
import re
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, os.pardir, os.pardir, "check-common"))
import diffscope  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from workflow_discovery import (  # noqa: E402
    Discovery,
    Unparsable,
    iter_steps,
    load_workflow,
    require_workflows,
    skip_if_restored,
)

LABEL = "audit-selftest-scope"
LIMITS = ("globs", "paths")
ALLOW = re.compile(r"^[ \t]*#[ \t]*whole-tree-ok:[ \t]*\S", re.MULTILINE)
WILDCARD = re.compile(r"[*?\[]")


def step_texts(path: pathlib.Path) -> dict[tuple[str, int], tuple[int, str]]:
    """Map ``(job_id, step_index)`` to the step's first line number and raw text.

    Parsing drops comments, so the allow comment is read from the source lines
    the step's own node spans.
    """
    import yaml

    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    texts = {}
    jobs = mapping_value(yaml.compose(source, Loader=yaml.SafeLoader), "jobs")
    for job_key, job in jobs.value:
        steps = mapping_value(job, "steps")
        for index, step in enumerate(steps.value if steps else ()):
            # A block node's end mark can sit past the comments that introduce
            # the next step, so stop at the last line of the step's last value.
            first, last = step.start_mark.line, step.value[-1][1]
            while last.value and not isinstance(last, yaml.ScalarNode):
                last = last.value[-1]
                last = last[1] if isinstance(last, tuple) else last
            texts[(job_key.value, index)] = (
                first + 1,
                "\n".join(lines[first : last.start_mark.line + 1]),
            )
    return texts


def is_limited(value) -> bool:
    """Whether every pattern in an input starts at a named directory or file."""
    patterns = re.split(r"[\s,]+", str(value or "").strip())
    return all(
        first not in ("", ".") and not WILDCARD.search(first)
        for first in (p.split("/")[0] for p in patterns)
    )


def mapping_value(node, key: str):
    return next((v for k, v in node.value if k.value == key), None)


def declared_inputs(root: pathlib.Path, uses: str) -> set[str]:
    action = root / uses / "action.yml"
    if not action.is_file():
        raise Unparsable(f"{action} not found, so '{uses}' could not be examined")
    return {str(name) for name in load_workflow(action).get("inputs") or {}}


def audit(root: pathlib.Path, path: pathlib.Path) -> tuple[list[str], int, int]:
    """Return the findings, and how many whole-tree steps were read and skipped."""
    findings, examined, unlimited = [], 0, 0
    texts = None
    for job_id, index, step in iter_steps(path, load_workflow(path)):
        uses = step.get("uses")
        inputs = step.get("with") or {}
        if not isinstance(inputs, dict):
            raise Unparsable(f"{path}: job '{job_id}' step {index} has a bad 'with'")
        if not str(uses).startswith("./"):
            continue
        if str(inputs.get("whole-tree", "")).lower() != "true":
            continue
        examined += 1
        limits = declared_inputs(root, uses).intersection(LIMITS)
        if not limits:
            unlimited += 1
            continue
        if any(is_limited(inputs.get(name)) for name in limits):
            continue
        texts = texts or step_texts(path)
        line, text = texts[(job_id, index)]
        if ALLOW.search(text):
            continue
        findings.append(
            f"::error file={diffscope.escape_property(path.relative_to(root))},line={line}::job '{job_id}', step "
            f"'{step.get('name', index)}' runs {uses} over the whole repository. "
            "Add globs: '_ci-<fixture>/**', or a '# whole-tree-ok: <reason>' "
            "comment inside the step when the whole tree is the point (gha#2567)."
        )
    return findings, examined, unlimited


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", type=pathlib.Path)
    root = parser.parse_args(argv).root
    workflows = root / ".github" / "workflows"

    if skip_if_restored(workflows, LABEL):
        return 0

    findings, examined, unlimited = [], 0, 0
    try:
        files = [p for p in require_workflows(workflows) if p.name.startswith("_selftest")]
        for path in files:
            found, read, skipped = audit(root, path)
            findings += found
            examined += read
            unlimited += skipped
    except (Discovery, Unparsable) as exc:
        print(f"::error::{LABEL}: {exc}", file=sys.stderr)
        return 2

    # Zero steps means the walk or the input name is wrong, not a clean tree.
    if not examined:
        print(f"::error::{LABEL}: no whole-tree selftest step found", file=sys.stderr)
        return 2
    print("\n".join(findings))
    print(
        f"{LABEL}: read {examined} whole-tree step(s) in {len(files)} file(s); "
        f"{unlimited} call a check with no globs or paths input; "
        f"{len(findings)} unscoped."
    )
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
