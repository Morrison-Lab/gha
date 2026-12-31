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


def was_stopped(jobs: list[dict]) -> bool:
    """Whether the request limit stopped a run, given its jobs."""
    steps = [step for job in jobs for step in job["steps"]]
    return any(step["name"] == STEP and step["conclusion"] in ("success", "failure") for step in steps)


def stopped_since(now: datetime, fetch: sync_prs.Fetch) -> datetime:
    """When the unbroken series of stopped runs that ends with this one began."""
    since = now
    # Newest first.
    for run in fetch(f"{RUNS}?branch=main&status=completed&per_page=100")["workflow_runs"]:  # type: ignore[index]
        # A newer run took its place in the queue, so it says nothing about the limit.
        if run["conclusion"] == "cancelled":
            continue
        if now - since >= timedelta(hours=STREAK_HOURS) or not was_stopped(fetch(run["jobs_url"])["jobs"]):  # type: ignore[index]
            break
        since = sync_prs.timestamp(run["created_at"])
    return since


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::GITHUB_TOKEN is not set. It needs to read gha's workflow runs.")
        return 1
    waits = iter(sync_prs.WAITS)
    now = datetime.now(timezone.utc)
    since = stopped_since(now, lambda url: sync_prs.read(url, token, waits))
    if now - since < timedelta(hours=STREAK_HOURS):
        return 0
    print(f"::error::GitHub's request limit has stopped every run since {since:%Y-%m-%d %H:%M} UTC. "
          "Find what uses up the requests of WORKFLOW_TOKEN's account.")
    return 1


if __name__ == "__main__":
    sys.exit(sync_prs.stop_at_limit(main))
