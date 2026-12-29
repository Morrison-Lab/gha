#!/usr/bin/env python3
"""Offline unit tests for audit_slide_readiness.py.

Cases:
- all green or skipped passes
- a pending, queued, failed or cancelled run blocks
- the Dependabot updater run is exempt, pending or not (the 2026-10-28 rule)
- a site-preview run is exempt, and its name matches its workflow's job id
- a run GitHub left in progress after it ended is judged by its conclusion (gha#2485)
- the sync-merge run is exempt, and its name matches its workflow's job id
- a similarly named run is not exempt
- a caller-named exemption (the slide job itself) is honoured
- a listing shorter than total_count fails closed, as does an empty one
- paging reads every page

Usage::

    python3 run-audit-slide-readiness-tests.py
"""

from __future__ import annotations

import contextlib
import io
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_slide_readiness as readiness  # noqa: E402

failures = 0
cases = 0


def check(name: str, got, want) -> None:
    global failures, cases
    cases += 1
    if got != want:
        failures += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")


def run(name: str, status: str = "completed", conclusion: str | None = "success") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion}


def pager(runs: list[dict], total: int | None = None):
    """A fake fetch that serves `runs` in pages of the script's page size."""
    size = readiness.PAGE_SIZE

    def fetch(url: str) -> dict:
        page = int(url.rsplit("page=", 1)[1])
        chunk = runs[(page - 1) * size : page * size]
        return {"total_count": len(runs) if total is None else total, "check_runs": chunk}

    return fetch


def audit(runs: list[dict], exempt=("Dependabot",), total: int | None = None) -> int:
    with contextlib.redirect_stdout(io.StringIO()):
        return readiness.audit("o/r", "abc", set(exempt), pager(runs, total))


green = [run("test"), run("lint", conclusion="skipped"), run("docs", conclusion="neutral")]
check("all green or skipped passes", audit(green), 0)
check("in-progress blocks", audit(green + [run("build", "in_progress", None)]), 1)
stuck = run("build", "in_progress") | {"completed_at": "2026-12-16T09:39:54Z"}
check("an ended run stuck in progress passes", audit(green + [stuck]), 0)
check("an ended run stuck in progress still blocks on failure", audit(green + [stuck | {"conclusion": "failure"}]), 1)
check("a conclusion with no end time blocks", audit(green + [run("build", "in_progress")]), 1)
check("queued blocks", audit(green + [run("build", "queued", None)]), 1)
check("failure blocks", audit(green + [run("build", conclusion="failure")]), 1)
check("cancelled blocks", audit(green + [run("build", conclusion="cancelled")]), 1)
check(
    "Dependabot pending is exempt",
    audit(green + [run("Dependabot", "in_progress", None)]),
    0,
)
check(
    "similarly named run is not exempt",
    audit(green + [run("Dependabot / check", "in_progress", None)]),
    1,
)
check(
    "caller-named exemption is honoured",
    audit(green + [run("slide", "in_progress", None)], exempt=("Dependabot", "slide")),
    0,
)
check(
    "site-preview runs are exempt",
    audit(
        green + [run(name, "in_progress", None) for name in readiness.PREVIEW_RUNS],
        exempt=readiness.DEFAULT_EXEMPT,
    ),
    0,
)
check(
    "another workflow's check / check still blocks",
    audit(green + [run("check / check", "in_progress", None)], exempt=readiness.DEFAULT_EXEMPT),
    1,
)


def job_ids(name: str) -> list[str]:
    """The job ids of a workflow: the two-space keys under `jobs:`.

    A job-level `name:` or matrix changes the check run's name, so it is marked.
    """
    path = pathlib.Path(__file__).resolve().parents[2] / name
    jobs = path.read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
    if re.search(r"^    (name|strategy):", jobs, re.MULTILINE):
        return [f"{name}: a job sets name or strategy"]
    return re.findall(r"^  ([\w-]+):", jobs, re.MULTILINE)


# A caller job's check runs are named "<caller job id> / <callee job id>", so
# renaming a job on either side would silently end the exemption.
expected = [
    f"{caller} / {callee}"
    for caller_file, callee_file in (
        ("website-check-equation-renders.yml", "check-equation-renders.yml"),
        ("website-preview-deploy.yml", "preview-deploy.yml"),
    )
    for caller in job_ids(caller_file)
    for callee in job_ids(callee_file)
]
check("preview names match the workflows' job ids", sorted(readiness.PREVIEW_RUNS), sorted(expected))

check("sync-merge name matches its workflow's job id", job_ids("merge-sync-prs.yml"), [readiness.SYNC_MERGE_RUN])
check(
    "the sync-merge run is exempt",
    audit(green + [run("merge", "in_progress", None)], exempt=readiness.DEFAULT_EXEMPT),
    0,
)
check(
    "a called workflow's merge job still blocks",
    audit(green + [run("preview / merge", "in_progress", None)], exempt=readiness.DEFAULT_EXEMPT),
    1,
)

check("a short listing fails closed", audit(green, total=len(green) + 1), 2)
check("no runs fails closed", audit([]), 2)

many = [run(f"job-{i}") for i in range(250)]
fetched, total = readiness.list_check_runs("o/r", "abc", pager(many))
check("paging reads every page", (len(fetched), total), (250, 250))
check("a blocker on the last page is found", audit(many + [run("late", "in_progress", None)]), 1)

print(f"{cases - failures} of {cases} cases passed")
sys.exit(1 if failures else 0)
