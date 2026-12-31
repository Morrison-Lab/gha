# check-one-function-per-file: allow-multiple
"""Tests for sync_overview.py, against canned answers in the shape GraphQL gives."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sync_overview  # noqa: E402


def a_node(name="Morrison-Lab/mds", branch="main", workflow="jobs: {}", synced=False):
    """A repository's part of the answer."""
    return {
        "nameWithOwner": name,
        "defaultBranchRef": {"name": branch} if branch else None,
        "workflow": {"text": workflow} if workflow else None,
        "syncBranch": {"name": "automated/sync-site-scaffolding"} if synced else None,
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
    "after: $after, isArchived: false",
    "workflow: object(expression: $workflow)",
    "syncBranch: ref(qualifiedName: $head)",
])
def test_the_query_asks_for_each_part_that_decides_something(part):
    """No canned answer can show that a filter is gone from the query."""
    assert part in sync_overview.QUERY


@pytest.mark.parametrize("synced", [True, False])
def test_a_summary_says_whether_the_sync_branch_exists(synced):
    assert sync_overview.summary(a_node(synced=synced)) == {
        "name": "Morrison-Lab/mds", "branch": "main", "workflow": "jobs: {}", "has_sync_branch": synced,
    }


def test_a_repository_may_be_empty_or_have_no_sync():
    repo = sync_overview.summary(a_node(branch="", workflow=""))
    assert repo["branch"] == "" and repo["workflow"] == ""
