#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when GitHub's request limit has stopped every run of merge-sync-prs.yml for hours.

One stopped run is no trouble, since the limit resets each hour and a later run
does the rest. A limit that is always used up would stop every run, and each one
would end green (gha#3304).

The workflow runs this only in a run that the limit stopped. So an earlier run was
stopped too if its step of the same name was not skipped.

Usage::

    GITHUB_TOKEN=... limit_streak.py
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_sync_prs as sync_prs  # noqa: E402

RUNS = f"{sync_prs.API}/repos/{sync_prs.ISSUES_REPO}/actions/workflows/merge-sync-prs.yml/runs"
STEP = "Fail if the request limit has stopped every run for hours"
# Longer than the hour in which the limit resets, so a busy hour or two is not a failure.
STREAK_HOURS = 3
# This run included. On a quiet day two runs in a row can be eight hours apart.
STREAK_RUNS = 3


def was_stopped(jobs: list[dict]) -> bool:
    """Whether the request limit stopped a run, given its jobs."""
    steps = [step for job in jobs for step in job["steps"]]
    return any(step["name"] == STEP and step["conclusion"] in ("success", "failure") for step in steps)


def is_long(now: datetime, since: datetime, count: int) -> bool:
    """Whether a series of stopped runs is long enough to be a failure."""
    return count >= STREAK_RUNS and now - since >= timedelta(hours=STREAK_HOURS)


def stopped_since(now: datetime, fetch: sync_prs.Fetch) -> tuple[datetime, int]:
    """When the unbroken series of stopped runs that ends with this one began, and how many it has.

    It reads back only until the series is long.
    """
    since, count = now, 1
    # Newest first.
    for run in fetch(f"{RUNS}?branch=main&status=completed&per_page=100")["workflow_runs"]:  # type: ignore[index]
        # A person, or a newer run in the queue, ended it. That says nothing about the limit.
        if run["conclusion"] == "cancelled":
            continue
        if is_long(now, since, count) or not was_stopped(fetch(run["jobs_url"])["jobs"]):  # type: ignore[index]
            break
        since, count = sync_prs.timestamp(run["created_at"]), count + 1
    return since, count


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::GITHUB_TOKEN is not set. It needs to read gha's workflow runs.")
        return 1
    waits = iter(sync_prs.WAITS)
    now = datetime.now(timezone.utc)
    since, count = stopped_since(now, lambda url: sync_prs.read(url, token, waits))
    if not is_long(now, since, count):
        return 0
    print(f"::error::GitHub's request limit has stopped every run since {since:%Y-%m-%d %H:%M} UTC. "
          "Find what uses up the requests of WORKFLOW_TOKEN's account.")
    return 1


if __name__ == "__main__":
    # Not through stop_at_limit(): a check that could not judge must not pass.
    sys.exit(main())
