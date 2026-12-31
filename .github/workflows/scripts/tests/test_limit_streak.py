# check-one-function-per-file: allow-multiple
"""Tests for limit_streak.py, against canned API answers."""

import runpy
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from io import BytesIO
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


@pytest.mark.parametrize("runs, hours, count", [
    ([], 0, 1),
    ([(1, "skipped"), (4, "success")], 0, 1),
    ([(1, None), (4, "success")], 0, 1),
    ([(1, "success"), (2, "success"), (2.5, "skipped"), (4, "success")], 2, 3),
    ([(1, "success"), (2, "cancelled"), (3.5, "success")], 3.5, 3),
    # A run that failed at this very step was stopped too.
    ([(1, "failure"), (4, "failure")], 4, 3),
])
def test_the_series_ends_at_the_last_run_the_limit_did_not_stop(runs, hours, count):
    assert limit_streak.stopped_since(NOW, answers(*runs)) == (NOW - timedelta(hours=hours), count)


def test_it_reads_no_more_runs_than_it_needs():
    fetch = answers((1, "success"), (3, "success"), (5, "success"))
    limit_streak.stopped_since(NOW, fetch)
    assert fetch.read == [0, 1]


# Two stopped runs, eight hours apart, are two busy hours and no series.
@pytest.mark.parametrize("hours, count, exit_code", [(2.9, 9, 0), (3.1, 3, 1), (8, 2, 0)])
def test_main_fails_only_after_hours_and_several_runs(monkeypatch, capsys, hours, count, exit_code):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(limit_streak, "stopped_since", lambda now, fetch: (since, count))
    assert limit_streak.main() == exit_code
    assert ("::error::GitHub's request limit has stopped every run since" in capsys.readouterr().out) == bool(exit_code)


def test_a_check_that_cannot_read_the_runs_does_not_pass(monkeypatch):
    def refuse(call, timeout):
        raise urllib.error.HTTPError("u", 403, "no", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1"}, BytesIO(b"{}"))

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    with pytest.raises(limit_streak.sync_prs.LimitReached):
        runpy.run_path(limit_streak.__file__, run_name="__main__")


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
    # It reads the earlier runs with the built-in token.
    assert job["permissions"]["actions"] == "read" and step["env"] == {"GITHUB_TOKEN": "${{ github.token }}"}
    [start] = [s for s in job["steps"] if s.get("id") == "start"]
    assert "steps.merge.outputs.limited != 'true'" in start["if"]
