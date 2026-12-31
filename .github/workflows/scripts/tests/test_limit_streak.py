# check-one-function-per-file: allow-multiple
"""Tests for limit_streak.py, against canned API answers."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import limit_streak  # noqa: E402

NOW = datetime(2026, 12, 31, 5, 0, tzinfo=timezone.utc)
WORKFLOW = Path(__file__).resolve().parents[2] / "merge-sync-prs.yml"


def answers(*runs):
    """A fetch() for past runs, newest first, as (hours ago, conclusion of the marker step).

    The conclusion None stands for a run from before the step existed, and
    "cancelled" for a run that a newer one replaced, which has no jobs.
    """
    def fetch(url):
        if url.startswith(limit_streak.RUNS):
            assert "branch=main&status=completed" in url
            return {"workflow_runs": [
                {"conclusion": "cancelled" if step == "cancelled" else "success", "jobs_url": str(i),
                 "created_at": (NOW - timedelta(hours=hours)).isoformat()}
                for i, (hours, step) in enumerate(runs)
            ]}
        fetch.read.append(int(url))
        step = runs[int(url)][1]
        steps = [{"name": "Check out repository", "conclusion": "success"}]
        return {"jobs": [{"steps": steps + ([{"name": limit_streak.STEP, "conclusion": step}] if step else [])}]}

    fetch.read = []
    return fetch


@pytest.mark.parametrize("runs, hours", [
    ([], 0),
    ([(1, "skipped"), (4, "success")], 0),
    ([(1, None), (4, "success")], 0),
    ([(1, "success"), (2, "success"), (2.5, "skipped"), (4, "success")], 2),
    ([(1, "success"), (2, "cancelled"), (3.5, "success")], 3.5),
    # A run that failed at this very step was stopped too.
    ([(1, "failure"), (4, "failure")], 4),
])
def test_the_series_ends_at_the_last_run_the_limit_did_not_stop(runs, hours):
    assert limit_streak.stopped_since(NOW, answers(*runs)) == NOW - timedelta(hours=hours)


def test_it_reads_no_more_runs_than_it_needs():
    fetch = answers((1, "success"), (3, "success"), (5, "success"))
    limit_streak.stopped_since(NOW, fetch)
    assert fetch.read == [0, 1]


@pytest.mark.parametrize("hours, exit_code", [(2.9, 0), (3.1, 1)])
def test_main_fails_only_after_hours(monkeypatch, capsys, hours, exit_code):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(limit_streak, "stopped_since", lambda now, fetch: since)
    assert limit_streak.main() == exit_code
    assert ("::error::GitHub's request limit has stopped every run since" in capsys.readouterr().out) == bool(exit_code)


def test_no_token_is_an_error(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert limit_streak.main() == 1 and "GITHUB_TOKEN is not set" in capsys.readouterr().out


def test_the_workflow_runs_it_in_the_step_it_looks_for():
    [job] = yaml.safe_load(WORKFLOW.read_text())["jobs"].values()
    [step] = [step for step in job["steps"] if "limit_streak.py" in step.get("run", "")]
    assert step["name"] == limit_streak.STEP
    # Each step that can set the output has the id the condition reads.
    limited = {s["id"] for s in job["steps"] if "merge_sync_prs.py" in s.get("run", "") or "start_stale_syncs.py" in s.get("run", "")}
    assert limited == {"merge", "start"} and all(f"steps.{name}.outputs.limited == 'true'" in step["if"] for name in limited)
