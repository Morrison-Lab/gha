# check-one-function-per-file: allow-multiple
"""Read what the sync jobs need to know of every repository, in one GraphQL query per 100 of them.

One REST request per repository, in each of two scripts, was about 300 requests a
run, and several runs in an hour used up a good part of the account's limit
(gha#3305). One of these queries costs about 6 of the points that GraphQL counts
in a limit of its own.
"""

from __future__ import annotations

from collections.abc import Callable

QUERY = """
query($org: String!, $head: String!, $workflow: String!, $after: String) {
  organization(login: $org) {
    repositories(first: 100, after: $after, isArchived: false) {
      pageInfo { hasNextPage endCursor }
      nodes {
        nameWithOwner
        defaultBranchRef { name }
        workflow: object(expression: $workflow) { ... on Blob { text } }
        head: ref(qualifiedName: $head) {
          associatedPullRequests(states: OPEN, first: 5, orderBy: {field: CREATED_AT, direction: DESC}) {
            nodes { number isCrossRepository createdAt labels(first: 20) { nodes { name } } }
          }
        }
      }
    }
  }
}
"""
# It asks for the pull requests of the site's own branch. Anyone can open one from a
# fork, on a branch with the same name, and enough of those would hide the site's own.

# ask(query, variables) returns the answer's data
Ask = Callable[[str, dict], dict]


def summary(node: dict) -> dict:
    """One repository, with its open sync pull requests, newest first, in the shape that REST gives them."""
    # No sync branch, so no pull request from it.
    pulls = node["head"]["associatedPullRequests"]["nodes"] if node["head"] else []
    return {
        "name": node["nameWithOwner"],
        # An empty repository has no default branch.
        "branch": (node["defaultBranchRef"] or {}).get("name", ""),
        "workflow": (node["workflow"] or {}).get("text") or "",
        # A repository that is a fork could have opened one in the repository it came from.
        "pulls": [
            {"number": pull["number"], "created_at": pull["createdAt"], "labels": pull["labels"]["nodes"]}
            for pull in pulls if not pull["isCrossRepository"]
        ],
    }


def repositories(org: str, branch: str, workflow: str, ask: Ask) -> list[dict]:
    """Every repository of an organization that is not archived, as summary() gives it."""
    variables = {"org": org, "head": f"refs/heads/{branch}", "workflow": f"HEAD:.github/workflows/{workflow}", "after": None}
    found: list[dict] = []
    while True:
        page = ask(QUERY, variables)["organization"]["repositories"]
        found += [summary(node) for node in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        variables = variables | {"after": page["pageInfo"]["endCursor"]}
