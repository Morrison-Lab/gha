#!/usr/bin/env python3
"""Offline tests for pr_ci_watchdog.py (gha#2293), against a fake `gh api`.

The negative cases are the ones to keep: a head too young, a draft, a head
whose workflows all ran, and a head already commented on must each be left
alone, since a watchdog that acts on them dispatches duplicate CI or spams
the PR.
A failed read must stop the run rather than read as "nothing missing".
"""

import base64
import datetime as dt
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("watchdog", HERE.parent / "pr_ci_watchdog.py")
wd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wd)

REPO = "o/r"
NOW = dt.datetime(2026, 12, 2, 12, 0, tzinfo=dt.timezone.utc)
OLD = "2026-12-02T10:00:00Z"
NEW = "2026-12-02T11:55:00Z"
failures = 0
passes = 0


def check(name, cond):
    global failures, passes
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name}")


def pr(number, sha, *, draft=False, fork=False, created=OLD):
    return {"number": number, "draft": draft, "created_at": created,
            "head": {"sha": sha, "ref": f"b{number}",
                     "repo": {"full_name": "fork/r" if fork else REPO}}}


def workflow_file(dispatch=True):
    text = "on:\n  pull_request:\n" + ("  workflow_dispatch:\n" if dispatch else "  # workflow_dispatch: off\n")
    return {"content": base64.b64encode(text.encode()).decode()}


class FakeApi:
    def __init__(self, prs, runs=None, files=None, comments=None, commit_dates=None,
                 fail_dispatch=(), fail_path=None):
        self.prs = prs
        self.runs = runs or {}
        self.files = files or {}
        self.comments = comments or {}
        self.commit_dates = commit_dates or {}
        self.fail_dispatch = set(fail_dispatch)
        self.fail_path = fail_path
        self.posts = []

    def __call__(self, path, method="GET", body=None):
        if self.fail_path and self.fail_path in path:
            raise wd.WatchdogError(f"HTTP 502 on {path}")
        if method == "POST":
            self.posts.append((path, body))
            for name in self.fail_dispatch:
                if f"/workflows/{name}/dispatches" in path:
                    raise wd.WatchdogError("HTTP 422 Unexpected inputs")
            return None
        base = path.split("?")[0]
        if base == f"repos/{REPO}/pulls":
            return self.prs if "page=1" in path else []
        if base.startswith(f"repos/{REPO}/commits/"):
            sha = base.rsplit("/", 1)[1]
            return {"commit": {"committer": {"date": self.commit_dates.get(sha, OLD)}}}
        if base == f"repos/{REPO}/actions/runs":
            sha = path.split("head_sha=")[1].split("&")[0]
            return {"workflow_runs": self.runs.get(sha, [])}
        if base.startswith(f"repos/{REPO}/contents/.github/workflows/"):
            name = base.rsplit("/", 1)[1]
            if name not in self.files:
                raise wd.WatchdogError("HTTP 404")
            return self.files[name]
        if base.startswith(f"repos/{REPO}/issues/") and base.endswith("/comments"):
            number = int(base.split("/")[4])
            return self.comments.get(number, []) if "page=1" in path else []
        raise AssertionError(f"unexpected read {path}")

    def dispatches(self):
        return [p for p, _ in self.posts if p.endswith("/dispatches")]

    def comment_bodies(self):
        return [b["body"] for p, b in self.posts if p.endswith("/comments")]


def run_run(name, path):
    return {"path": f".github/workflows/{name}", "conclusion": "success", "html_url": path}


REQUIRED = ["ci.yml", "lint.yml"]
FILES = {"ci.yml": workflow_file(), "lint.yml": workflow_file()}

# A head with no runs at all: both workflows are dispatched and one comment is posted.
api = FakeApi([pr(1, "a" * 40)], files=FILES)
lines = wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("no runs: both workflows dispatched", len(api.dispatches()) == 2)
check("no runs: dispatched on the PR's branch", all(b == {"ref": "b1"} for p, b in api.posts if p.endswith("/dispatches")))
check("no runs: one comment with the head's marker",
      len(api.comment_bodies()) == 1 and wd.MARKER.format(sha="a" * 40) in api.comment_bodies()[0])
check("no runs: the summary counts what it examined", lines[0].startswith("Examined 1 of 1 open PR(s)"))

# Only the missing workflow is dispatched.
api = FakeApi([pr(2, "b" * 40)], runs={"b" * 40: [run_run("ci.yml", "x")]}, files=FILES)
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("one run present: only the other is dispatched",
      api.dispatches() == [f"repos/{REPO}/actions/workflows/lint.yml/dispatches"])

# A startup failure is not a run.
startup = dict(run_run("ci.yml", "x"), conclusion="startup_failure")
api = FakeApi([pr(3, "c" * 40)], runs={"c" * 40: [startup, run_run("lint.yml", "y")]}, files=FILES)
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("startup_failure counts as not started",
      api.dispatches() == [f"repos/{REPO}/actions/workflows/ci.yml/dispatches"])

# Negative controls: nothing is posted.
all_ran = {"d" * 40: [run_run("ci.yml", "x"), run_run("lint.yml", "y")]}
cases = {
    "every workflow ran": FakeApi([pr(4, "d" * 40)], runs=all_ran, files=FILES),
    "a draft PR": FakeApi([pr(5, "e" * 40, draft=True)], files=FILES),
    "a young head": FakeApi([pr(6, "f" * 40)], files=FILES, commit_dates={"f" * 40: NEW}),
    "a young PR on an old commit": FakeApi([pr(7, "9" * 40, created=NEW)], files=FILES),
    "a head already commented on": FakeApi(
        [pr(8, "8" * 40)], files=FILES,
        comments={8: [{"body": wd.MARKER.format(sha="8" * 40) + "\nearlier"}]}),
}
for label, fake in cases.items():
    wd.run(fake, REPO, REQUIRED, 20, NOW, dry_run=False)
    check(f"left alone: {label}", fake.posts == [])

# A marker for an older head does not stop a new head.
api = FakeApi([pr(9, "7" * 40)], files=FILES,
              comments={9: [{"body": wd.MARKER.format(sha="6" * 40)}]})
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("an older head's marker does not stop a new head", len(api.dispatches()) == 2)

# Not dispatchable: a fork, a file with no workflow_dispatch, a missing file, a refused dispatch.
api = FakeApi([pr(10, "5" * 40, fork=True)], files=FILES)
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("fork: nothing dispatched", api.dispatches() == [])
check("fork: the comment says why", "fork" in api.comment_bodies()[0])

api = FakeApi([pr(11, "4" * 40)], files={"ci.yml": workflow_file(dispatch=False)})
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
body = api.comment_bodies()[0]
check("a commented-out workflow_dispatch is not a trigger", api.dispatches() == [])
check("a missing workflow file is reported, not raised", "could not be read" in body)
check("no workflow_dispatch is reported", "no `workflow_dispatch`" in body)

api = FakeApi([pr(12, "3" * 40)], files=FILES, fail_dispatch=["ci.yml"])
wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
body = api.comment_bodies()[0]
check("a refused dispatch is reported", "Could not dispatch `ci.yml`" in body and "422" in body)
check("a refused dispatch does not stop the other", "Dispatched on this branch: `lint.yml`" in body)

# Dry run posts nothing and says what it would do.
api = FakeApi([pr(13, "2" * 40)], files=FILES)
lines = wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=True)
check("dry run posts nothing", api.posts == [])
check("dry run reports what it would dispatch", "would dispatch ci.yml, lint.yml" in lines[1])

# A failed read stops the run.
api = FakeApi([pr(14, "1" * 40)], files=FILES, fail_path="actions/runs")
try:
    wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
    raised = False
except wd.WatchdogError:
    raised = True
check("a failed runs read raises rather than reading as nothing missing", raised and api.posts == [])

# Input parsing.
check("workflows split on commas and spaces",
      wd.split_workflows("ci.yml, lint.yaml\nother.yml") == ["ci.yml", "lint.yaml", "other.yml"])
for bad in ("ci", ".github/workflows/ci.yml"):
    try:
        wd.split_workflows(bad)
        ok = False
    except ValueError:
        ok = True
    check(f"refuses {bad!r}", ok)
check("main refuses an empty workflow list", wd.main(["--repo", REPO, "--workflows", " "]) == 2)

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
