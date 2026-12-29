# check-one-function-per-file: allow-multiple
"""Keep one gha issue that lists the sync pull requests merge_sync_prs.py keeps holding.

A held pull request shows only in the summary of a run that ends green, so
nobody hears of one that waits for days (gha#3207). A red run would tell people,
but it would turn main red.

The body is rewritten as the reasons change, which notifies nobody. A comment,
which does notify, is left only when a pull request joins the list. The
`open-failure-issue` action would comment on every run, many times a day.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

TITLE = "Sync pull requests that have waited over a day to merge"
AUTHOR = "github-actions[bot]"
LABELS = ["P2"]
# GitHub notifies the assignee of the issue and of each comment on it.
ASSIGNEES = ["d-morrison"]
FOOTER = "_Written by the [`merge-sync-prs.yml`](https://github.com/Morrison-Lab/gha/blob/main/.github/workflows/merge-sync-prs.yml) job._"
NONE_HELD = "No sync pull request without the `hold-sync` label has waited over a day."

# send(method, path under the gha repository, body)
Send = Callable[[str, str, dict], object]


def entry(name: str, opened: datetime) -> str:
    """How a pull request's line starts. It stays the same while the reason changes."""
    return f"- {name}, open since {opened:%Y-%m-%d %H:%M} UTC"


def issue_body(held: dict[str, str]) -> str:
    """The issue's text, for the held pull requests as {entry: reason}."""
    return "\n".join([
        "Each pull request below updates a site's copies of shared files.",
        "The job that merges them has held it for more than a day:",
        "",
        *[f"{start}: {reason}." for start, reason in held.items()],
        "",
        "Fix what the reason names; re-running a review that crashed is often enough.",
        "To leave one open on purpose, give it the `hold-sync` label.",
        "The job updates this list on each run, and closes the issue when the list is empty.",
        "",
        FOOTER,
    ])


def update(held: dict[str, str], open_issues: list[dict], send: Send) -> str:
    """Open, rewrite, or close the issue to match `held`, and say what was done."""
    # Anyone can open an issue with this title in a public repository.
    found = [i for i in open_issues if i["title"] == TITLE and i["user"]["login"] == AUTHOR]
    if not found:
        if not held:
            return NONE_HELD
        send("POST", "issues", {"title": TITLE, "body": issue_body(held), "labels": LABELS, "assignees": ASSIGNEES})
        return f"Opened an issue that lists {len(held)} held pull request(s)."
    number, old = found[0]["number"], found[0]["body"] or ""
    if not held:
        send("POST", f"issues/{number}/comments", {"body": f"{NONE_HELD}\n\n{FOOTER}"})
        send("PATCH", f"issues/{number}", {"state": "closed", "state_reason": "completed"})
        return f"Closed #{number}. {NONE_HELD}"
    if joined := [f"{start}: {reason}." for start, reason in held.items() if start not in old]:
        send("POST", f"issues/{number}/comments", {"body": "\n".join(["Now held too:", "", *joined, "", FOOTER])})
    # Last, so a run that fails at the comment tries it again next time.
    if issue_body(held) != old.replace("\r\n", "\n").strip():
        send("PATCH", f"issues/{number}", {"body": issue_body(held)})
    return f"#{number} lists {len(held)} held pull request(s)."
