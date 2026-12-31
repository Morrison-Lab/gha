# check-one-function-per-file: allow-multiple
"""Tests for merge_sync_prs.py, against canned API answers."""

import base64
import json
import runpy
import sys
import urllib.error
from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import merge_sync_prs as msp  # noqa: E402
from test_sync_overview import a_node, an_answer  # noqa: E402

NOW = datetime(2026, 12, 29, 4, 0, tzinfo=timezone.utc)
REPO = "Morrison-Lab/mds"
SHA = "a" * 40
VERDICT_RUN = {"name": "review / require-clean-verdict", "status": "completed", "conclusion": "success"}
BUILD_RUN = {"name": "build / build", "status": "completed", "conclusion": "success"}


def a_commit(author="github-actions[bot]", message="chore: sync vendored fragments from o/r", minutes=60):
    date = (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"sha": SHA, "author": {"login": author}, "commit": {"message": message, "committer": {"date": date}}}


def a_pull(ref="automated/sync-site-scaffolding", repo=REPO, labels=(), opened="2026-12-29T03:00:00Z"):
    head = {"ref": ref, "sha": SHA, "repo": {"full_name": repo} if repo else None}
    return {"number": 7, "head": head, "labels": [{"name": name} for name in labels], "created_at": opened}


def answers(commits=None, files=("offwhite.scss",), listed=("offwhite.scss",), runs=(VERDICT_RUN, BUILD_RUN), total=None):
    """A fetch() that answers as GitHub does for one pull request."""
    changed = [f if isinstance(f, dict) else {"filename": f, "status": "modified"} for f in files]
    manifest = {"files": [{"path": path} for path in listed]}

    def fetch(url):
        if "/commits?" in url:
            return commits or [a_commit()]
        if "/files?" in url:
            return changed
        if "/contents/" in url:
            assert url.endswith(f"?ref={SHA}")
            return {"content": base64.b64encode(json.dumps(manifest).encode()).decode()}
        assert "/check-runs?" in url, url
        return {"check_runs": list(runs) if url.endswith("&page=1") else [], "total_count": len(runs) if total is None else total}

    return fetch


def test_a_ready_sync_may_merge():
    assert msp.hold_reason(REPO, a_pull(), NOW, answers()) == ""


@pytest.mark.parametrize("pull, given, reason", [
    (a_pull(labels=["hold-sync"]), {}, "carries the `hold-sync` label"),
    (a_pull(ref="other"), {}, "not the site's own sync branch"),
    (a_pull(repo="someone/mds"), {}, "not the site's own sync branch"),
    (a_pull(repo=None), {}, "not the site's own sync branch"),
    (a_pull(), {"commits": [a_commit(), a_commit(author="d-morrison")]}, "is not the sync's own"),
    (a_pull(), {"commits": [a_commit(message="Fix the theme")]}, "is not the sync's own"),
    (a_pull(), {"commits": [a_commit(minutes=5)]}, "under 15 minutes old"),
    (a_pull(), {"files": ["offwhite.scss", "index.qmd"]}, "does not list index.qmd"),
    (a_pull(), {"files": [".github/workflows/x.yml"], "listed": [".github/workflows/x.yml"]}, "changes the workflow"),
    (a_pull(), {"runs": [BUILD_RUN]}, "no clean review"),
    (a_pull(), {"runs": [BUILD_RUN, VERDICT_RUN | {"conclusion": "skipped"}]}, "no clean review"),
    (a_pull(), {"runs": [VERDICT_RUN, BUILD_RUN | {"conclusion": "failure"}]}, "build / build is failure"),
    (a_pull(), {"runs": [VERDICT_RUN, BUILD_RUN | {"status": "queued", "conclusion": None}]}, "build / build is queued"),
    (a_pull(), {"total": 5}, "read 2 of 5 check runs"),
])
def test_holds(pull, given, reason):
    assert reason in msp.hold_reason(REPO, pull, NOW, answers(**given))


def test_a_file_the_sync_deleted_does_not_hold_it():
    gone = {"filename": "_extensions/o/e/old.lua", "status": "removed"}
    assert msp.hold_reason(REPO, a_pull(), NOW, answers(files=[gone, msp.MANIFEST])) == ""


@pytest.mark.parametrize("opened, labels, stuck", [
    ("2026-12-28T04:00:00Z", [], True),
    ("2026-12-28T04:00:01Z", [], False),
    ("2026-12-20T04:00:00Z", ["hold-sync"], False),
    ("2026-12-20T04:00:00Z", ["other"], True),
])
def test_a_held_pull_request_is_stuck_a_day_after_it_opened(opened, labels, stuck):
    assert msp.is_stuck(a_pull(opened=opened, labels=labels), NOW) is stuck


def one_of_three(number):
    labels = {8: ["hold-sync"], 9: ["it waits"]}.get(number, [])
    return a_pull(labels=labels, opened="2026-12-01T03:00:00Z") | {"number": number}


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """Run main() over three pull requests: 7 is ready, 8 has the hold label, and 9 is held.

    Return its output, the merges, and the requests that change a gha issue.
    The caller may set `open_issues`, `issue_error`, and `exit_code`.
    """
    merges, issue_calls = [], []

    def fake_request(url, token, method="GET", body=None):
        if "/repos/Morrison-Lab/gha/issues" in url:
            assert token == "built-in"
            if method == "GET":
                assert "state=all" not in url
                return go.open_issues[:100] if url.endswith("&page=1") else go.open_issues[100:]
            if go.issue_error:
                raise urllib.error.HTTPError(url, 502, "Bad Gateway", {}, BytesIO(b"{}"))
            issue_calls.append((method, url, body))
            return {}
        assert token == "secret"
        if method == "PUT":
            merges.append((url, body))
            return {"merged": True}
        if url.endswith("/graphql"):
            assert method == "POST" and body["variables"]["head"] == f"refs/heads/{msp.BRANCH}"
            # The second one has no sync branch, so no list of it is read.
            return {"data": an_answer(a_node(REPO, synced=True), a_node("Morrison-Lab/none"))}
        if "/pulls?" in url:
            assert url == f"{msp.API}/repos/{REPO}/pulls?state=open&head=Morrison-Lab:{msp.BRANCH}"
            return [one_of_three(n) for n in (7, 8, 9)]
        return one_of_three(int(url[-1]))

    monkeypatch.setattr(msp, "request", fake_request)
    monkeypatch.setattr(msp.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(msp, "hold_reason", lambda repo, pull, now, fetch: "it waits" if pull["labels"] else "")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("ISSUE_TOKEN", "built-in")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))

    def go(*args):
        monkeypatch.setattr(sys, "argv", ["merge_sync_prs.py", *args])
        assert msp.main() == go.exit_code
        return capsys.readouterr().out, merges, issue_calls

    go.open_issues, go.issue_error, go.exit_code = [], False, 0
    return go


def test_main_merges_only_the_ready_one_at_the_judged_commit(run):
    out, merges, _ = run()
    assert merges == [(f"{msp.API}/repos/{REPO}/pulls/7/merge", {"merge_method": "squash", "sha": SHA})]
    assert f"- {REPO}#7: merged." in out and f"- {REPO}#8: held, because it waits." in out


def test_main_lists_only_the_held_one_without_the_label_in_the_issue(run):
    out, _, issue_calls = run()
    [(method, url, body)] = issue_calls
    assert (method, url) == ("POST", f"{msp.API}/repos/Morrison-Lab/gha/issues")
    assert f"- {REPO}#9, open since 2026-12-01 03:00 UTC: it waits." in body["body"]
    assert f"{REPO}#7" not in body["body"] and f"{REPO}#8" not in body["body"]
    assert "Opened an issue that lists 1 held pull request(s)." in out


def test_main_updates_the_issue_that_is_already_open(run):
    ours = {"number": 5, "title": msp.held_prs_issue.TITLE, "user": {"login": "github-actions[bot]"}, "body": "old"}
    # On the second page of open issues, so the listing has to read them all.
    run.open_issues = [ours | {"number": n, "title": "other"} for n in range(100, 200)] + [ours]
    _, _, issue_calls = run()
    issues = f"{msp.API}/repos/Morrison-Lab/gha/issues"
    assert [call[:2] for call in issue_calls] == [("POST", f"{issues}/5/comments"), ("PATCH", f"{issues}/5")]


def test_a_failure_to_write_the_issue_keeps_the_record_of_the_merge(run, capsys, tmp_path):
    run.issue_error = True
    with pytest.raises(urllib.error.HTTPError):
        run()
    assert f"- {REPO}#7: merged." in capsys.readouterr().out
    assert f"- {REPO}#7: merged." in (tmp_path / "summary").read_text()


@pytest.mark.parametrize("error, reason", [
    (urllib.error.HTTPError("u", 404, "no", {}, BytesIO(b'{"message": "Not Found"}')), "GitHub answered 404 to u: Not Found"),
    (urllib.error.URLError("no route"), "of an error: `URLError('no route')`"),
    (TimeoutError("timed out"), "of an error: `TimeoutError('timed out')`"),
    (json.JSONDecodeError("Bad", "x", 0), "of an error: `JSONDecodeError("),
    (IncompleteRead(b"cut", 9), "of an error: `IncompleteRead("),
])
def test_a_failure_on_one_pull_request_does_not_stop_the_others(run, monkeypatch, error, reason):
    answer = msp.request

    def fail_on_the_ready_one(url, *args):
        if url.endswith("/pulls/7"):
            raise error
        return answer(url, *args)

    monkeypatch.setattr(msp, "request", fail_on_the_ready_one)
    run.exit_code = 1
    out, merges, [(_, _, body)] = run()
    assert not merges and "::error::An error held 1 pull request(s)." in out
    assert f"{REPO}#7, open since 2026-12-01 03:00 UTC: {reason}" in body["body"]
    assert f"{REPO}#9, open since" in body["body"]


def test_a_dry_run_merges_nothing_and_leaves_the_issue_alone(run, monkeypatch):
    monkeypatch.delenv("ISSUE_TOKEN")
    out, merges, issue_calls = run("--dry-run")
    assert "3 open sync pull request(s) in 2 repositories." in out
    assert not issue_calls and "1 pull request(s) held for over 24 hours." in out
    assert not merges and f"- {REPO}#7: would merge." in out


@pytest.mark.parametrize("missing", ["GITHUB_TOKEN", "ISSUE_TOKEN"])
def test_no_token_is_an_error(monkeypatch, capsys, missing):
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("ISSUE_TOKEN", "built-in")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(msp, "request", None)
    monkeypatch.setattr(sys, "argv", ["merge_sync_prs.py"])
    assert msp.main() == 1
    assert f"{missing} is not set" in capsys.readouterr().out


@pytest.mark.parametrize("code, held", [(405, True), (409, True), (403, False)])
def test_a_refused_merge_is_a_hold_and_another_error_is_raised(monkeypatch, code, held):
    def refuse(*args):
        raise urllib.error.HTTPError("u", code, "no", {}, BytesIO(b'{"message": "Head branch was modified"}'))

    monkeypatch.setattr(msp, "request", refuse)
    if held:
        assert "Head branch was modified" in msp.merge(REPO, a_pull(), "t")
    else:
        with pytest.raises(urllib.error.HTTPError):
            msp.merge(REPO, a_pull(), "t")


@pytest.mark.parametrize("body, reason", [(b'{"message": "API rate limit exceeded"}', "API rate limit exceeded"), (b"<html>", "Forbidden"), (b"[]", "Forbidden")])
def test_a_refusal_names_the_address_and_the_reason(body, reason):
    error = urllib.error.HTTPError("https://api.github.com/x", 403, "Forbidden", {}, BytesIO(body))
    assert msp.explain(error) == f"GitHub answered 403 to https://api.github.com/x: {reason}"


@pytest.mark.parametrize("codes, tries, passes", [([], 1, True), ([403, 502], 3, True), ([403] * 5, 5, False), ([401], 1, False)])
def test_a_read_waits_out_a_passing_refusal(monkeypatch, codes, tries, passes):
    left, calls, waits = list(codes), [], []

    def answer(url, token, method, body):
        assert (method, body) == ("GET", None)
        calls.append(url)
        if left:
            raise urllib.error.HTTPError(url, left.pop(0), "no", {}, BytesIO(b"{}"))
        return "ok"

    monkeypatch.setattr(msp, "request", answer)
    monkeypatch.setattr(msp.time, "sleep", waits.append)
    if passes:
        assert msp.read("u", "t", iter(msp.WAITS)) == "ok"
    else:
        with pytest.raises(urllib.error.HTTPError):
            msp.read("u", "t", iter(msp.WAITS))
    assert len(calls) == tries and waits == list(msp.WAITS[: tries - 1])


def test_a_run_shares_its_waits_between_all_its_reads(run, monkeypatch):
    answer, waits = msp.request, []

    def refuse_each_pull_request(url, *args):
        if url[-2:] in ("/7", "/8", "/9"):
            raise urllib.error.HTTPError(url, 503, "no", {}, BytesIO(b"{}"))
        return answer(url, *args)

    monkeypatch.setattr(msp, "request", refuse_each_pull_request)
    monkeypatch.setattr(msp.time, "sleep", waits.append)
    run.exit_code = 1
    out, _, _ = run()
    assert waits == list(msp.WAITS) and "::error::An error held 3 pull request(s)." in out


def test_a_label_added_after_the_list_was_read_keeps_it_out_of_the_issue(run, monkeypatch):
    answer = msp.request

    def label_nine_late(url, *args):
        fresh = answer(url, *args)
        return fresh | {"labels": [{"name": "hold-sync"}]} if url.endswith("/pulls/9") else fresh

    monkeypatch.setattr(msp, "request", label_nine_late)
    _, merges, issue_calls = run()
    assert len(merges) == 1 and issue_calls == []


@pytest.mark.parametrize("answer, value", [(b"", None), (b'{"merged": true}', {"merged": True})])
def test_a_request_may_get_an_empty_answer(monkeypatch, answer, value):
    monkeypatch.setattr(msp.urllib.request, "urlopen", lambda call, timeout: BytesIO(answer))
    assert msp.request("https://api.github.com/x", "t", "POST", {}) == value


def refusal(code=403, remaining="0", reset="1798696625"):
    headers = {"X-RateLimit-Remaining": remaining, "X-RateLimit-Reset": reset}
    return urllib.error.HTTPError("u", code, "no", headers, BytesIO(b"{}"))


@pytest.mark.parametrize("error, limited", [
    (refusal(), True),
    (refusal(code=429), True),
    (refusal(remaining="12"), False),
    (refusal(code=404), False),
    (refusal(reset=None), False),
])
def test_only_a_used_up_limit_stops_the_run(monkeypatch, error, limited):
    def refuse(call, timeout):
        raise error

    monkeypatch.setattr(msp.urllib.request, "urlopen", refuse)
    with pytest.raises(msp.LimitReached if limited else urllib.error.HTTPError) as raised:
        msp.request("https://api.github.com/x", "t")
    assert not limited or str(raised.value) == "GitHub's hourly request limit is used up until 05:57 UTC"


def test_a_used_up_limit_ends_the_run_at_once_and_leaves_the_issue_alone(run, monkeypatch, capsys, tmp_path):
    answer, calls, waits = msp.request, [], []

    def limit_at_the_second(url, *args):
        calls.append(url)
        if url.endswith("/pulls/8"):
            raise msp.LimitReached(NOW)
        return answer(url, *args)

    monkeypatch.setattr(msp, "request", limit_at_the_second)
    monkeypatch.setattr(msp.time, "sleep", waits.append)
    monkeypatch.setattr(sys, "argv", ["merge_sync_prs.py"])
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    assert msp.stop_at_limit(msp.main) == 0
    out = capsys.readouterr().out
    assert f"- {REPO}#7: merged." in out and "Stopped early: GitHub's hourly request limit is used up until 04:00 UTC." in out
    # Nothing after the refusal: no wait, no third pull request, and no rewrite of the issue from half a list.
    assert calls[-1].endswith("/pulls/8") and not waits
    assert (tmp_path / "output").read_text() == "limited=true\n"


def test_an_error_before_the_limit_still_fails_the_run(run, monkeypatch, capsys):
    answer = msp.request

    def fail_then_limit(url, *args):
        if url.endswith("/pulls/7"):
            raise refusal(remaining="12")
        if url.endswith("/pulls/8"):
            raise msp.LimitReached(NOW)
        return answer(url, *args)

    monkeypatch.setattr(msp, "request", fail_then_limit)
    monkeypatch.setattr(sys, "argv", ["merge_sync_prs.py"])
    assert msp.stop_at_limit(msp.main) == 1
    assert "::error::1 error(s) came before the limit." in capsys.readouterr().out


def test_a_limit_on_the_built_in_token_leaves_the_rest_of_the_job_alone(run, monkeypatch):
    answer = msp.request

    def limit_the_issues(url, *args):
        if "/issues" in url:
            raise msp.LimitReached(NOW)
        return answer(url, *args)

    monkeypatch.setattr(msp, "request", limit_the_issues)
    out, merges, _ = run()
    assert len(merges) == 1 and "Left the issue about held pull requests as it is" in out


def test_the_script_itself_stops_at_the_limit(monkeypatch, capsys):
    def refuse(call, timeout):
        raise refusal()

    monkeypatch.setattr(msp.urllib.request, "urlopen", refuse)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setattr(sys, "argv", ["merge_sync_prs.py"])
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("ISSUE_TOKEN", "t")
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(msp.__file__, run_name="__main__")
    assert ended.value.code == 0 and "Stopped early" in capsys.readouterr().out


def test_a_run_that_meets_no_limit_keeps_its_exit_code(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    assert [msp.stop_at_limit(lambda code=code: code) for code in (0, 1)] == [0, 1]
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("answer, error, text", [
    ({"data": None, "errors": [{"type": "RATE_LIMITED"}]}, msp.LimitReached, "until 05:57 UTC"),
    ({"errors": [{"type": "RATE_LIMIT", "code": "graphql_rate_limit"}]}, msp.LimitReached, "until 05:57 UTC"),
    # Half an answer is an error, or a site missing from it would seem to need nothing.
    ({"data": {"organization": {}}, "errors": [{"message": "Something went wrong"}]}, ValueError, "Something went wrong"),
])
def test_a_query_that_fails_is_an_error(monkeypatch, answer, error, text):
    def request(url, token, method, body):
        return {"resources": {"graphql": {"reset": 1798696625}}} if url.endswith("/rate_limit") else answer

    monkeypatch.setattr(msp, "request", request)
    with pytest.raises(error, match=text):
        msp.ask("query", {}, "t", iter(()))


def test_a_query_is_asked_again_after_a_passing_error(monkeypatch):
    answers, slept = iter([{"data": None, "errors": [{"message": "Something went wrong"}]}, {"data": {"a": 1}}]), []
    monkeypatch.setattr(msp, "request", lambda *args: next(answers))
    monkeypatch.setattr(msp.time, "sleep", slept.append)
    assert msp.ask("query", {}, "t", iter((20,))) == {"a": 1} and slept == [20]
