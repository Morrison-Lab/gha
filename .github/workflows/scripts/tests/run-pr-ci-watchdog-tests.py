#!/usr/bin/env python3
"""Offline tests for pr_ci_watchdog.py (gha#2293), against a fake `gh api`.

The negative cases are the ones to keep: a head pushed too recently, a draft,
a head whose workflows all ran, and a head already commented on must each be
left alone, since a watchdog that acts on them dispatches duplicate CI or
spams the PR.
So must a bot's PR, an untrusted author's PR and a PR that edits a workflow
file, since a dispatched run gets secrets their own runs would not.
A failed read must stop the run rather than read as "nothing missing".
"""

import base64
import contextlib
import datetime as dt
import io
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


def pr(number, sha, *, draft=False, fork=False, created=OLD, user_type="User",
       association="MEMBER"):
    return {"number": number, "draft": draft, "created_at": created,
            "user": {"type": user_type}, "author_association": association,
            "head": {"sha": sha, "ref": f"b{number}",
                     "repo": {"full_name": "fork/r" if fork else REPO}}}


DISPATCH_PR = "  workflow_dispatch:\n    inputs:\n      pr_number:\n        type: string\n"


def workflow_file(text=None):
    text = text if text is not None else "on:\n  pull_request:\n" + DISPATCH_PR
    return {"content": base64.b64encode(text.encode()).decode()}


def paged(items, path):
    page = int(path.split("page=")[-1].split("&")[0])
    return items[(page - 1) * 100:page * 100]


class FakeApi:
    def __init__(self, prs, runs=None, files=None, comments=None, commit_dates=None,
                 fail_dispatch=(), fail_path=None, fail_comment=(), suites=None,
                 timeline=None, pr_files=None, fresh=None):
        self.prs = prs
        self.runs = runs or {}
        self.files = files or {}
        self.comments = comments or {}
        self.commit_dates = commit_dates or {}
        self.fail_dispatch = set(fail_dispatch)
        self.fail_path = fail_path
        self.fail_comment = set(fail_comment)
        self.suites = suites or {}
        self.timeline = timeline or {}
        self.pr_files = pr_files or {}
        self.fresh = fresh or {}
        self.posts = []

    def __call__(self, path, method="GET", body=None):
        if self.fail_path and self.fail_path in path:
            raise wd.WatchdogError(f"HTTP 502 on {path}")
        if method == "POST":
            for name in self.fail_dispatch:
                if f"/workflows/{name}/dispatches" in path:
                    raise wd.WatchdogError("HTTP 422 Unexpected inputs")
            for number in self.fail_comment:
                if path == f"repos/{REPO}/issues/{number}/comments":
                    raise wd.WatchdogError("HTTP 403 locked")
            self.posts.append((path, body))
            return None
        base = path.split("?")[0]
        parts = base.split("/")
        if base == f"repos/{REPO}/pulls":
            return paged(self.prs, path)
        if len(parts) == 5 and parts[3] == "pulls":
            number = int(parts[4])
            original = next(p for p in self.prs if p["number"] == number)
            return self.fresh.get(number, original)
        if len(parts) == 6 and parts[3] == "pulls" and parts[5] == "files":
            return paged(self.pr_files.get(int(parts[4]), []), path)
        if base.startswith(f"repos/{REPO}/commits/") and base.endswith("/check-suites"):
            return {"check_suites": paged(self.suites.get(parts[4], []), path)}
        if base.startswith(f"repos/{REPO}/commits/"):
            return {"commit": {"committer": {"date": self.commit_dates.get(parts[4], OLD)}}}
        if base == f"repos/{REPO}/actions/runs":
            sha = path.split("head_sha=")[1].split("&")[0]
            return {"workflow_runs": paged(self.runs.get(sha, []), path)}
        if base.startswith(f"repos/{REPO}/contents/.github/workflows/"):
            name = base.rsplit("/", 1)[1]
            if name not in self.files:
                raise wd.WatchdogError("HTTP 404")
            return self.files[name]
        if base.endswith("/timeline"):
            return paged(self.timeline.get(int(parts[4]), []), path)
        if base.startswith(f"repos/{REPO}/issues/") and base.endswith("/comments"):
            return paged(self.comments.get(int(parts[4]), []), path)
        raise AssertionError(f"unexpected read {path}")

    def dispatches(self):
        return [p for p, _ in self.posts if p.endswith("/dispatches")]

    def comment_bodies(self):
        return [b["body"] for p, b in self.posts if p.endswith("/comments")]


def go(api, dry_run=False):
    lines, _ok = wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=dry_run)
    return lines


def run_run(name, path):
    return {"path": f".github/workflows/{name}", "conclusion": "success", "html_url": path}


REQUIRED = ["ci.yml", "lint.yml"]
FILES = {"ci.yml": workflow_file(), "lint.yml": workflow_file()}

# A head with no runs at all: both workflows are dispatched and one comment is posted.
api = FakeApi([pr(1, "a" * 40)], files=FILES)
lines = go(api)
check("no runs: both workflows dispatched", len(api.dispatches()) == 2)
check("no runs: dispatched on the branch ref with the PR number",
      all(b == {"ref": "refs/heads/b1", "inputs": {"pr_number": "1"}}
          for p, b in api.posts if p.endswith("/dispatches")))
check("no runs: one comment with the head's marker",
      len(api.comment_bodies()) == 1 and wd.MARKER.format(sha="a" * 40) in api.comment_bodies()[0])
check("no runs: the comment says the runs are dispatches", "workflow_dispatch" in api.comment_bodies()[0])
check("no runs: the summary counts what it examined", lines[0].startswith("Examined 1 of 1 open PR(s)"))

# Only the missing workflow is dispatched.
api = FakeApi([pr(2, "b" * 40)], runs={"b" * 40: [run_run("ci.yml", "x")]}, files=FILES)
go(api)
check("one run present: only the other is dispatched",
      api.dispatches() == [f"repos/{REPO}/actions/workflows/lint.yml/dispatches"])

# A startup failure is not a run.
startup = dict(run_run("ci.yml", "x"), conclusion="startup_failure")
api = FakeApi([pr(3, "c" * 40)], runs={"c" * 40: [startup, run_run("lint.yml", "y")]}, files=FILES)
go(api)
check("startup_failure counts as not started",
      api.dispatches() == [f"repos/{REPO}/actions/workflows/ci.yml/dispatches"])

# A run on the second page of runs is found.
filler = [dict(run_run("other.yml", str(i))) for i in range(100)]
api = FakeApi([pr(15, "0" * 40)], files=FILES,
              runs={"0" * 40: filler + [run_run("ci.yml", "x"), run_run("lint.yml", "y")]})
go(api)
check("runs on page 2 are read", api.posts == [])

# Negative controls: nothing is posted.
all_ran = {"d" * 40: [run_run("ci.yml", "x"), run_run("lint.yml", "y")]}
cases = {
    "every workflow ran": FakeApi([pr(4, "d" * 40)], runs=all_ran, files=FILES),
    "a draft PR": FakeApi([pr(5, "e" * 40, draft=True)], files=FILES),
    "a young head": FakeApi([pr(6, "f" * 40)], files=FILES, commit_dates={"f" * 40: NEW}),
    "a young PR on an old commit": FakeApi([pr(7, "9" * 40, created=NEW)], files=FILES),
    "an old commit pushed recently (check suite)": FakeApi(
        [pr(16, "aa" * 20)], files=FILES, suites={"aa" * 20: [{"created_at": NEW}]}),
    "an old commit force-pushed recently": FakeApi(
        [pr(17, "bb" * 20)], files=FILES,
        timeline={17: [{"event": "head_ref_force_pushed", "created_at": NEW}]}),
    "a head already commented on": FakeApi(
        [pr(8, "8" * 40)], files=FILES,
        comments={8: [{"body": wd.MARKER.format(sha="8" * 40) + "\nearlier"}]}),
}
for label, fake in cases.items():
    go(fake)
    check(f"left alone: {label}", fake.posts == [])

# A marker for an older head does not stop a new head.
api = FakeApi([pr(9, "7" * 40)], files=FILES,
              comments={9: [{"body": wd.MARKER.format(sha="6" * 40)}]})
go(api)
check("an older head's marker does not stop a new head", len(api.dispatches()) == 2)

# PRs that may not be dispatched for: reported, never dispatched.
refused = {
    "fork": (pr(10, "5" * 40, fork=True), {}, "fork"),
    "bot author": (pr(18, "cc" * 20, user_type="Bot"), {}, "bot"),
    "untrusted author": (pr(19, "dd" * 20, association="CONTRIBUTOR"), {}, "not an owner"),
    "workflow edit": (pr(20, "ee" * 20), {20: [{"filename": ".github/workflows/ci.yml"}]},
                      "edits a workflow file"),
}
for label, (the_pr, pr_files, phrase) in refused.items():
    api = FakeApi([the_pr], files=FILES, pr_files=pr_files)
    go(api)
    check(f"{label}: nothing dispatched", api.dispatches() == [])
    check(f"{label}: the comment says why", phrase in api.comment_bodies()[0])

api = FakeApi([pr(21, "ff" * 20)], files=FILES,
              pr_files={21: [{"filename": ".github/workflows/scripts/fixture.yml"}]})
go(api)
check("a nested workflows/ path is not a workflow edit", len(api.dispatches()) == 2)

# A conflicting PR: nothing dispatched, and the comment says why.
the_pr = pr(22, "ab" * 20)
api = FakeApi([the_pr], files=FILES, fresh={22: dict(the_pr, mergeable_state="dirty")})
go(api)
check("conflicting PR: nothing dispatched", api.dispatches() == [])
check("conflicting PR: the comment names the conflict", "conflicts with its base" in api.comment_bodies()[0])

# The head moved between the read and the dispatch: nothing dispatched or posted.
the_pr = pr(23, "ac" * 20)
moved = dict(the_pr, head=dict(the_pr["head"], sha="ad" * 20))
api = FakeApi([the_pr], files=FILES, fresh={23: moved})
lines = go(api)
check("moved head: nothing posted", api.posts == [])
check("moved head: the summary says so", "head moved" in lines[1])

# Workflow files that do not meet the dispatch contract.
contract = {
    "no workflow_dispatch": ("on:\n  pull_request:\n  # workflow_dispatch: off\n", "no `workflow_dispatch`"),
    "the word only in a condition": (
        "on: pull_request\njobs:\n  a:\n    if: github.event_name == 'workflow_dispatch'\n",
        "no `workflow_dispatch`"),
    "no pr_number input": ("on:\n  workflow_dispatch:\n", "no `pr_number` input"),
    "another required input": (
        "on:\n" + DISPATCH_PR + "      other:\n        required: true\n", "requires other inputs: other"),
    "invalid YAML": ("on: [\n", "not valid YAML"),
    "inputs as a list": (
        "on:\n  workflow_dispatch:\n    inputs:\n      - pr_number\n", "inputs are not a mapping"),
    "inputs as a scalar": (
        "on:\n  workflow_dispatch:\n    inputs: pr_number\n", "inputs are not a mapping"),
    "inputs as an empty list": (
        "on:\n  workflow_dispatch:\n    inputs: []\n", "inputs are not a mapping"),
    "inputs as false": (
        "on:\n  workflow_dispatch:\n    inputs: false\n", "inputs are not a mapping"),
    "null inputs": ("on:\n  workflow_dispatch:\n    inputs:\n", "no `pr_number` input"),
}
for label, (text, phrase) in contract.items():
    api = FakeApi([pr(11, "4" * 40)], files={"ci.yml": workflow_file(text), "lint.yml": workflow_file()})
    go(api)
    body = api.comment_bodies()[0]
    check(f"{label}: ci.yml not dispatched",
          api.dispatches() == [f"repos/{REPO}/actions/workflows/lint.yml/dispatches"])
    check(f"{label}: reported", phrase in body)

check("flow-style on: list with workflow_dispatch has no inputs",
      wd.dispatch_inputs("on: [pull_request, workflow_dispatch]\n") == {})
check("a bare `on: workflow_dispatch` is the trigger", wd.dispatch_inputs("on: workflow_dispatch\n") == {})

api = FakeApi([pr(24, "ae" * 20)], files={"lint.yml": workflow_file()})
go(api)
check("a missing workflow file is reported, not raised", "could not be read" in api.comment_bodies()[0])

api = FakeApi([pr(12, "3" * 40)], files=FILES, fail_dispatch=["ci.yml"])
go(api)
body = api.comment_bodies()[0]
check("a refused dispatch is reported", "Could not dispatch `ci.yml`" in body and "422" in body)
check("a refused dispatch does not stop the other", "`lint.yml`." in body)

# A failed comment does not stop the next PR, and fails the run at the end.
api = FakeApi([pr(25, "af" * 20), pr(26, "bc" * 20)], files=FILES, fail_comment=[25])
lines, ok = wd.run(api, REPO, REQUIRED, 20, NOW, dry_run=False)
check("failed comment: the next PR is still handled", len(api.comment_bodies()) == 1)
check("failed comment: the run reports failure", not ok and "COMMENT FAILED" in lines[1])

# Dry run posts nothing and says what it would do.
api = FakeApi([pr(13, "2" * 40)], files=FILES)
lines = go(api, dry_run=True)
check("dry run posts nothing", api.posts == [])
check("dry run reports what it would dispatch", "would dispatch ci.yml, lint.yml" in lines[1])

# A failed read stops the run.
api = FakeApi([pr(14, "1" * 40)], files=FILES, fail_path="actions/runs")
try:
    go(api)
    raised = False
except wd.WatchdogError:
    raised = True
check("a failed runs read raises rather than reading as nothing missing", raised and api.posts == [])

# A keyed list answer missing its key is a failed read, not an empty page.
try:
    wd.get_all(lambda path: {"message": "oops"}, f"repos/{REPO}/actions/runs?head_sha=x",
               key="workflow_runs")
    raised = False
except wd.WatchdogError:
    raised = True
check("a runs answer with no workflow_runs field raises", raised)

# Non-JSON output from gh api is a WatchdogError, not a traceback.
real_run = wd.subprocess.run
wd.subprocess.run = lambda *a, **k: type("P", (), {"returncode": 0, "stdout": "<html>", "stderr": ""})()
try:
    wd.gh_api("repos/o/r")
    raised = False
except wd.WatchdogError:
    raised = True
finally:
    wd.subprocess.run = real_run
check("invalid JSON from gh api raises WatchdogError", raised)

# The guards are judged on the re-read PR: an author who lost access since the
# listing gets nothing dispatched.
the_pr = pr(27, "bd" * 20)
api = FakeApi([the_pr], files=FILES,
              fresh={27: dict(the_pr, author_association="CONTRIBUTOR")})
go(api)
check("guards read the fresh PR: nothing dispatched", api.dispatches() == [])
check("guards read the fresh PR: the comment says why", "not an owner" in api.comment_bodies()[0])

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
# Mute the expected ::error:: line, so a passing run adds no annotation.
with contextlib.redirect_stdout(io.StringIO()) as refused:
    code = wd.main(["--repo", REPO, "--workflows", " "])
check("main refuses an empty workflow list",
      code == 2 and "named no workflow" in refused.getvalue())

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
