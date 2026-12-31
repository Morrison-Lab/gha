# check-one-function-per-file: allow-multiple
"""Read what the sync jobs need to know of every repository, in one GraphQL query per 100 of them.

One REST request per repository, in each of two scripts, was about 300 requests a
run, and several runs in an hour used up a good part of the account's limit
(gha#3305). GraphQL counts its queries in a limit of its own.

The query says only whether a repository has the sync's branch, not which pull
requests are open from it. GraphQL's lists of those also hold ones from or in
other people's forks, and enough of them would hide the site's own. The REST list
takes an exact owner and branch, so merge_sync_prs.py reads that one.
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
        syncBranch: ref(qualifiedName: $head) { name }
      }
    }
  }
}
"""

# ask(query, variables) returns the answer's data
Ask = Callable[[str, dict], dict]


def summary(node: dict) -> dict:
    """What the sync jobs need to know of one repository."""
    return {
        "name": node["nameWithOwner"],
        # An empty repository has no default branch.
        "branch": (node["defaultBranchRef"] or {}).get("name", ""),
        "workflow": (node["workflow"] or {}).get("text") or "",
        "has_sync_branch": node["syncBranch"] is not None,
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
