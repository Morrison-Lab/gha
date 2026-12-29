# check-one-function-per-file: allow-multiple
"""Tests for held_prs_issue.py, which record the requests instead of sending them."""

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import held_prs_issue as hpi  # noqa: E402

OPENED = datetime(2026, 12, 28, 4, 5, tzinfo=timezone.utc)
RME = hpi.entry("Morrison-Lab/rme#20", OPENED)
MDS = hpi.entry("Morrison-Lab/mds#7", OPENED)


def an_issue(held=None, title=hpi.TITLE, author=hpi.AUTHOR, body=None):
    text = hpi.issue_body(held or {}) if body is None else body
    return {"number": 5, "title": title, "user": {"login": author}, "body": text}


def run(held, issues):
    calls = []
    said = hpi.update(held, issues, lambda method, path, body: calls.append((method, path, body)))
    return said, calls


def test_nothing_held_and_no_issue_sends_nothing():
    assert run({}, []) == (hpi.NONE_HELD, [])


def test_a_first_held_pull_request_opens_an_issue_with_its_reason():
    _, [(method, path, body)] = run({RME: "a check failed"}, [])
    assert (method, path, body["title"], body["labels"]) == ("POST", "issues", hpi.TITLE, ["P2"])
    assert body["assignees"] == ["d-morrison"]
    assert "- Morrison-Lab/rme#20, open since 2026-12-28 04:05 UTC: a check failed." in body["body"]


@pytest.mark.parametrize("other", [{"title": "Sync"}, {"author": "someone"}])
def test_another_issue_is_not_taken_for_ours(other):
    _, calls = run({RME: "x"}, [an_issue(**other)])
    assert [call[:2] for call in calls] == [("POST", "issues")]
    assert run({}, [an_issue(**other)])[1] == []


@pytest.mark.parametrize("body", [None, hpi.issue_body({RME: "x"}).replace("\n", "\r\n") + "\r\n"])
def test_an_unchanged_list_sends_nothing(body):
    said, calls = run({RME: "x"}, [an_issue({RME: "x"}, body=body)])
    assert calls == [] and said == "#5 lists 1 held pull request(s)."


def test_a_changed_reason_rewrites_the_body_with_no_comment():
    _, calls = run({RME: "y"}, [an_issue({RME: "x"})])
    assert calls == [("PATCH", "issues/5", {"body": hpi.issue_body({RME: "y"})})]


def test_one_that_left_the_list_is_dropped_with_no_comment():
    _, calls = run({RME: "x"}, [an_issue({RME: "x", MDS: "z"})])
    assert calls == [("PATCH", "issues/5", {"body": hpi.issue_body({RME: "x"})})]


@pytest.mark.parametrize("before", [{MDS: "z"}, {MDS: "z", hpi.entry("Morrison-Lab/rme#209", OPENED): "x"}])
def test_one_that_joins_gets_a_comment_and_then_the_body(before):
    _, [comment, rewrite] = run(before | {RME: "x"}, [an_issue(before)])
    assert comment[:2] == ("POST", "issues/5/comments")
    assert f"{RME}: x." in comment[2]["body"] and MDS not in comment[2]["body"]
    assert rewrite == ("PATCH", "issues/5", {"body": hpi.issue_body(before | {RME: "x"})})


def test_an_empty_list_closes_the_issue():
    said, [comment, close] = run({}, [an_issue({RME: "x"})])
    assert comment[:2] == ("POST", "issues/5/comments")
    assert close == ("PATCH", "issues/5", {"state": "closed", "state_reason": "completed"})
    assert said.startswith("Closed #5")


def test_an_issue_with_no_body_is_filled_in():
    _, calls = run({RME: "x"}, [an_issue() | {"body": None}])
    assert [call[:2] for call in calls] == [("POST", "issues/5/comments"), ("PATCH", "issues/5")]
