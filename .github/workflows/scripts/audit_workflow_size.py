#!/usr/bin/env python3
"""Fail when a workflow file is over GitHub's size limit.

GitHub refuses a workflow file over 500 KB without starting any of its jobs.
The pull request then shows only the other workflows' checks, all green, so
nobody sees that these tests never ran (gha#1863, and again in gha#2891, where
a file of 511,086 bytes ran and one of 514,985 bytes did not).

Usage:
    python3 audit_workflow_size.py [--workflows-dir DIR]

Exit codes: 0 every file fits, 1 a file is over the limit, 2 nothing to read.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "check-common"))

import diffscope  # noqa: E402
from workflow_discovery import Discovery, require_workflows, skip_if_restored  # noqa: E402

LIMIT_BYTES = 512_000


def oversized(paths: list[pathlib.Path], limit: int = LIMIT_BYTES) -> list[tuple[pathlib.Path, int]]:
    """Return each file over the limit, with its size in bytes."""
    sizes = [(path, path.stat().st_size) for path in paths]
    return [(path, size) for path, size in sizes if size > limit]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workflows-dir", type=pathlib.Path, default=pathlib.Path(".github/workflows"))
    args = parser.parse_args(argv)
    if skip_if_restored(args.workflows_dir, "audit-workflow-size"):
        return 0
    try:
        paths = require_workflows(args.workflows_dir)
    except Discovery as exc:
        print(f"::error::audit-workflow-size: {exc}", file=sys.stderr)
        return 2
    found = oversized(paths)
    for path, size in found:
        print(
            f"::error file={diffscope.escape_property(path)}::{path.name} is {size:,} bytes, over GitHub's {LIMIT_BYTES:,}-byte "
            "workflow file limit, so none of its jobs will start. Fix: move some of its jobs to another workflow file."
        )
    largest = max(paths, key=lambda path: path.stat().st_size)
    print(f"audit-workflow-size: examined {len(paths)} file(s); the largest is {largest.name}, {largest.stat().st_size:,} bytes")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
