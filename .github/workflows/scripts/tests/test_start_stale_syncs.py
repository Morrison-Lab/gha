# check-one-function-per-file: allow-multiple
"""Tests for start_stale_syncs.py, against canned API answers."""

import runpy
import sys
import urllib.error
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import start_stale_syncs as sss  # noqa: E402
from test_sync_overview import a_node, an_answer  # noqa: E402

SITE = "Morrison-Lab/mds"
BASE = f"{sss.sync_prs.API}/repos/{SITE}"
DISPATCH = f"{BASE}/actions/workflows/{sss.sync_prs.WORKFLOW}/dispatches"
CALLER = """
on: {workflow_dispatch: }
jobs:
  other: {runs-on: ubuntu-latest}
  sync:
    uses: Morrison-Lab/gha/.github/workflows/sync-shared-fragments.yml@v3
    with:
      bundles: |
        site
      source-repo: o/own
      source-ref: dev
      dest-files: |
        x.lua=filters/x.lua
"""
SOURCES = {
    ("o/r", "main"): {"theme.html": "1"},
    ("o/own", "dev"): {"x.lua": "2"},
    ("o/ext", "main"): {"e": "", "e/_extension.yml": "3", "e/sub": "", "e/sub/a.js": "4"},
}
CURRENT = {"theme.html": "1", "filters": "", "filters/x.lua": "2",
           "_extensions/e": "", "_extensions/e/_extension.yml": "3", "_extensions/e/sub": "", "_extensions/e/sub/a.js": "4"}


def without(path):
    return {name: sha for name, sha in CURRENT.items() if name != path}


def refusal(url, code):
    return urllib.error.HTTPError(url, code, "no", {}, BytesIO(b'{"message": "refused"}'))


def as_tree(entries):
    """A tree as GitHub lists it. A hash that ends in `x` stands for an executable file."""
    return {"truncated": False, "tree": [
        {"path": p, "sha": sha.rstrip("x") or "folder", "type": "blob" if sha else "tree", "mode": "100755" if sha.endswith("x") else "100644"}
        for p, sha in entries.items()
    ]}


@pytest.fixture
def bundles(tmp_path):
    head = "source_repo,source_path,destination\n"
    (tmp_path / "site.csv").write_text(f"{head}o/r,theme.html,theme.html\n")
    (tmp_path / "quarto-extensions.csv").write_text(f"{head}o/ext,e/,_extensions/e/\no/unused,u/,_extensions/u/\n")
    (tmp_path / "site-includes.csv").write_text(f"{head}o/unused,tabs.html,tabs.html\n")
    return tmp_path


@pytest.fixture
def run(monkeypatch, bundles, capsys):
    """Run main() over one site with the sync, and one repository without it.

    The caller may change what GitHub answers through the attributes set at the end.
    Return the output and the workflows started.
    """
    started = []

    def fake_request(url, token, method="GET", body=None):
        assert token == "secret"
        if url.endswith("/graphql"):
            assert body["variables"]["workflow"] == "HEAD:.github/workflows/sync-site-scaffolding.yml"
            site = a_node(SITE, "trunk", go.caller, synced=bool(go.pulls))
            return {"data": an_answer(site, a_node("Morrison-Lab/none", "trunk", go.other_caller))}
        if method == "POST":
            if go.start_code:
                raise refusal(url, go.start_code)
            started.append((url, body))
            return None
        path = url.removeprefix(f"{sss.sync_prs.API}/")
        if "/pulls?" in path:
            assert path == f"repos/{SITE}/pulls?state=open&head=Morrison-Lab:{sss.sync_prs.BRANCH}"
            return go.pulls
        if "/commits?" in path:
            return [{"sha": "c" * 40, "author": {"login": go.author}, "commit": {"message": "chore: sync vendored fragments from o/r"}}]
        if "/runs?" in path:
            assert path.startswith(f"repos/{SITE}/actions/workflows/sync-site-scaffolding.yml/")
            made = datetime.now(timezone.utc) - timedelta(hours=go.last_run_hours)
            return {"workflow_runs": [{"created_at": made.strftime("%Y-%m-%dT%H:%M:%SZ")}] if go.last_run_hours else []}
        repo, ref = path.removeprefix("repos/").removesuffix("?recursive=1").split("/git/trees/")
        if repo == "Morrison-Lab/none":
            raise refusal(url, 401)
        if repo == SITE:
            return as_tree(go.trees[ref]) | {"truncated": go.truncated}
        return as_tree(SOURCES[repo, ref])

    monkeypatch.setattr(sss.sync_prs, "request", fake_request)
    monkeypatch.setattr(sss.sync_prs.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def go(*args):
        monkeypatch.setattr(sys, "argv", ["start_stale_syncs.py", "--bundles", str(bundles), *args])
        assert sss.main() == go.exit_code
        return capsys.readouterr().out, started

    go.trees, go.pulls, go.caller, go.author = {"trunk": CURRENT}, [], CALLER, sss.sync_prs.SYNC_AUTHOR
    go.last_run_hours, go.start_code, go.other_caller, go.exit_code, go.truncated = 25, 0, "", 0, False
    return go


def a_pull(*labels):
    head = {"ref": sss.sync_prs.BRANCH, "sha": "head", "repo": {"full_name": SITE}}
    return {"number": 7, "head": head, "labels": [{"name": name} for name in labels]}


def test_a_site_with_current_copies_is_left_alone(run):
    out, started = run()
    assert not started and "1 of 1 site(s) with a shared-file sync have current copies." in out


@pytest.mark.parametrize("site, old", [
    (CURRENT | {"theme.html": "0"}, "theme.html"),
    (without("theme.html"), "theme.html"),
    (CURRENT | {"filters/x.lua": "0"}, "filters/x.lua"),
    (CURRENT | {"theme.html": "1x"}, "theme.html"),
    # Its folder is gone too, and is not a file to copy.
    ({p: s for p, s in CURRENT.items() if "/sub" not in p}, "_extensions/e/sub/a.js"),
])
def test_an_old_or_missing_copy_starts_the_sync(run, site, old):
    run.trees["trunk"] = site
    out, started = run()
    assert started == [(DISPATCH, {"ref": "trunk"})]
    assert f"- {SITE}: started. Old: {old}." in out and "0 of 1 site(s)" in out


def test_a_file_picked_from_an_extension_is_compared_alone(run):
    run.trees["trunk"] = without("_extensions/e/_extension.yml") | {"_extensions/e/sub/a.js": "0"}
    out, _ = run()
    assert "Old: _extensions/e/sub/a.js." in out


def test_a_file_that_its_source_no_longer_has_starts_nothing(run):
    run.caller += "        gone.lua=gone.lua\n"
    assert run()[1] == []


@pytest.mark.parametrize("line", ["        x.lua=./filters//x.lua\n", "        x.lua=filters/x.lua\n      dest-dir:\n"])
def test_a_caller_may_write_a_path_or_an_empty_input_another_way(run, line):
    run.caller = CALLER.replace("        x.lua=filters/x.lua\n", line)
    assert run.caller != CALLER and run()[1] == []


def test_a_site_that_never_ran_the_sync_starts_it(run):
    run.trees["trunk"], run.last_run_hours = without("theme.html"), 0
    assert len(run()[1]) == 1


def test_a_sync_started_within_a_day_is_not_repeated(run):
    run.trees["trunk"], run.last_run_hours = without("theme.html"), 23
    out, started = run()
    assert not started and "not started, because its last sync started under 24 hours ago. Old: theme.html." in out


def test_a_dry_run_starts_nothing(run):
    run.trees["trunk"] = without("theme.html")
    out, started = run("--dry-run")
    assert not started and f"- {SITE}: would start. Old: theme.html." in out


def test_an_open_pull_request_that_is_current_counts(run):
    run.trees |= {"trunk": without("theme.html"), "head": CURRENT}
    run.pulls = [a_pull()]
    assert run()[1] == []


@pytest.mark.parametrize("labels, author, reason", [
    ([], sss.sync_prs.SYNC_AUTHOR, ""),
    (["hold-sync"], sss.sync_prs.SYNC_AUTHOR, "#7 carries the `hold-sync` label"),
    ([], "d-morrison", "commit ccccccccc is not the sync's own"),
])
def test_an_open_pull_request_that_is_old(run, labels, author, reason):
    run.trees |= {"trunk": CURRENT, "head": without("theme.html")}
    run.pulls, run.author = [a_pull(*labels)], author
    out, started = run()
    assert len(started) == (0 if reason else 1)
    assert (f"not started, because {reason}" if reason else ": started") in out


@pytest.mark.parametrize("code, exit_code", [(422, 0), (403, 1)])
def test_a_workflow_that_is_turned_off_is_a_hold_and_another_refusal_an_error(run, code, exit_code):
    run.trees["trunk"], run.start_code, run.exit_code = without("theme.html"), code, exit_code
    out, _ = run()
    assert f"- {SITE}: not started, because GitHub answered {code} to {DISPATCH}: refused" in out
    assert ("::error::An error stopped the check of 1 repositories." in out) == bool(exit_code)


@pytest.mark.parametrize("change, reason", [
    ({"truncated": True}, "is too large to list in one call"),
    ({"caller": CALLER.replace("        site\n", "        nope\n")}, "There is no bundle named 'nope'"),
    ({"caller": "jobs: ["}, "ParserError"),
])
def test_a_site_that_cannot_be_judged_fails_the_run(run, change, reason):
    for name, value in change.items():
        setattr(run, name, value)
    run.exit_code = 1
    out, started = run()
    assert not started and f"- {SITE}: not started, because" in out and reason in out


def test_a_repository_that_cannot_be_read_does_not_stop_the_others(run):
    run.trees["trunk"], run.other_caller, run.exit_code = without("theme.html"), CALLER, 1
    out, started = run()
    assert len(started) == 1 and "- Morrison-Lab/none: not started, because GitHub answered 401" in out


def test_a_workflow_that_does_not_call_the_sync_is_not_a_site(run):
    run.caller = "jobs: {sync: {runs-on: ubuntu-latest}}"
    assert "0 of 0 site(s)" in run()[0]


def test_no_token_is_an_error(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(sys, "argv", ["start_stale_syncs.py", "--bundles", "x"])
    assert sss.main() == 1 and "GITHUB_TOKEN is not set" in capsys.readouterr().out


def test_a_used_up_limit_ends_the_run_at_once(run, monkeypatch, capsys):
    answer, calls = sss.sync_prs.request, []

    def limit(url, *args):
        calls.append(url)
        if url.endswith("/graphql"):
            return answer(url, *args)
        raise sss.sync_prs.LimitReached(datetime(2026, 12, 29, 4, tzinfo=timezone.utc))

    monkeypatch.setattr(sss.sync_prs, "request", limit)
    monkeypatch.setattr(sys, "argv", ["start_stale_syncs.py", "--bundles", "x"])
    assert sss.sync_prs.stop_at_limit(sss.main) == 0
    out = capsys.readouterr().out
    assert len(calls) == 2 and "until 04:00 UTC" in out and "::error::" not in out


def test_an_error_before_the_limit_still_fails_the_run(run, monkeypatch, capsys):
    answer, run.other_caller = sss.sync_prs.request, CALLER

    def fail_then_limit(url, *args):
        if f"/{SITE}/" in url:
            raise refusal(url, 401)
        if "/Morrison-Lab/none/" in url:
            raise sss.sync_prs.LimitReached(datetime.now(timezone.utc))
        return answer(url, *args)

    monkeypatch.setattr(sss.sync_prs, "request", fail_then_limit)
    monkeypatch.setattr(sys, "argv", ["start_stale_syncs.py", "--bundles", "x"])
    assert sss.sync_prs.stop_at_limit(sss.main) == 1
    assert "::error::1 error(s) came before the limit." in capsys.readouterr().out


def test_the_script_itself_stops_at_the_limit(monkeypatch, capsys):
    def refuse(call, timeout):
        raise urllib.error.HTTPError("u", 403, "no", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1"}, BytesIO(b"{}"))

    monkeypatch.setattr(sss.sync_prs.urllib.request, "urlopen", refuse)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setattr(sys, "argv", ["start_stale_syncs.py", "--bundles", "x"])
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(sss.__file__, run_name="__main__")
    assert ended.value.code == 0 and "Stopped early" in capsys.readouterr().out
