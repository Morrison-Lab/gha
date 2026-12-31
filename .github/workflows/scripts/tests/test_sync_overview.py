# check-one-function-per-file: allow-multiple
"""Tests for sync_overview.py, against canned answers in the shape GraphQL gives."""

import sys
from pathlib import Path

import pytest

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
        "head": {"associatedPullRequests": {"nodes": list(pulls)}} if pulls else None,
    }


def an_answer(*nodes, more=False):
    return {"organization": {"repositories": {"pageInfo": {"hasNextPage": more, "endCursor": "next"}, "nodes": list(nodes)}}}


def test_it_reads_every_page_and_names_the_branch_and_the_workflow():
    asked = []

    def ask(query, variables):
        asked.append(variables)
        return an_answer(a_node("o/b")) if variables["after"] else an_answer(a_node("o/a"), more=True)

    assert [repo["name"] for repo in sync_overview.repositories("o", "sync", "s.yml", ask)] == ["o/a", "o/b"]
    first = {"org": "o", "head": "refs/heads/sync", "workflow": "HEAD:.github/workflows/s.yml", "after": None}
    assert asked == [first, first | {"after": "next"}]


@pytest.mark.parametrize("part", [
    "isArchived: false",
    "after: $after",
    "object(expression: $workflow)",
    # The site's own branch: forks could otherwise fill the list and hide its pull request.
    "ref(qualifiedName: $head)",
    "associatedPullRequests(states: OPEN, first: 5, orderBy: {field: CREATED_AT, direction: DESC})",
    "nodes { number isCrossRepository createdAt labels(first: 20) { nodes { name } } }",
])
def test_the_query_asks_for_each_part_that_decides_something(part):
    """No canned answer can show that a filter is gone from the query."""
    assert part in sync_overview.QUERY


def test_a_pull_request_has_the_shape_that_rest_gives_it():
    assert sync_overview.summary(a_node(pulls=[a_pull_node(7, labels=["hold-sync"])])) == {
        "name": "Morrison-Lab/mds", "branch": "main", "workflow": "jobs: {}",
        "pulls": [{"number": 7, "created_at": "2026-12-29T03:00:00Z", "labels": [{"name": "hold-sync"}]}],
    }


def test_a_pull_request_in_another_repository_is_left_out():
    assert [pull["number"] for pull in sync_overview.summary(a_node(pulls=[a_pull_node(7, fork=True), a_pull_node(8)]))["pulls"]] == [8]


def test_a_repository_may_be_empty_or_have_no_sync():
    repo = sync_overview.summary(a_node(branch="", workflow=""))
    assert repo["branch"] == "" and repo["workflow"] == ""
