# check-one-function-per-file: allow-multiple
"""Tests for sync_overview.py, against canned answers in the shape GraphQL gives."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sync_overview  # noqa: E402


def a_pull_node(number, fork=False, labels=(), opened="2026-12-29T03:00:00Z"):
    return {"number": number, "isCrossRepository": fork, "createdAt": opened, "labels": {"nodes": [{"name": name} for name in labels]}}


def a_node(name="Morrison-Lab/mds", branch="main", workflow="jobs: {}", pulls=()):
    """A repository's part of the answer."""
    return {
        "nameWithOwner": name,
        "defaultBranchRef": {"name": branch} if branch else None,
        "workflow": {"text": workflow} if workflow else None,
        "pullRequests": {"nodes": list(pulls)},
    }


def an_answer(*nodes, more=False):
    return {"organization": {"repositories": {"pageInfo": {"hasNextPage": more, "endCursor": "next"}, "nodes": list(nodes)}}}


def test_it_reads_every_page_and_names_the_branch_and_the_workflow():
    asked = []

    def ask(query, variables):
        asked.append(variables)
        return an_answer(a_node("o/b")) if variables["after"] else an_answer(a_node("o/a"), more=True)

    assert [repo["name"] for repo in sync_overview.repositories("o", "sync", "s.yml", ask)] == ["o/a", "o/b"]
    first = {"org": "o", "branch": "sync", "workflow": "HEAD:.github/workflows/s.yml", "after": None}
    assert asked == [first, first | {"after": "next"}]


def test_a_pull_request_has_the_shape_that_rest_gives_it():
    assert sync_overview.summary(a_node(pulls=[a_pull_node(7, labels=["hold-sync"])])) == {
        "name": "Morrison-Lab/mds", "branch": "main", "workflow": "jobs: {}",
        "pulls": [{"number": 7, "created_at": "2026-12-29T03:00:00Z", "labels": [{"name": "hold-sync"}]}],
    }


def test_a_pull_request_from_a_fork_is_left_out():
    assert [pull["number"] for pull in sync_overview.summary(a_node(pulls=[a_pull_node(7, fork=True), a_pull_node(8)]))["pulls"]] == [8]


def test_a_repository_may_be_empty_or_have_no_sync():
    repo = sync_overview.summary(a_node(branch="", workflow=""))
    assert repo["branch"] == "" and repo["workflow"] == ""
