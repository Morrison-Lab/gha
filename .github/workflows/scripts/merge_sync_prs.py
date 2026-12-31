#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Merge the shared-file sync pull requests of the lab's sites once they are ready.

`sync-shared-fragments.yml` opens one pull request per site, on the branch
`automated/sync-site-scaffolding`. Ezra approved merging them with no person
involved on 2026-12-26, for every site (gha#3009). This runs in gha rather than
in each site, so no site needs a workflow for it, or a list of required checks.

A pull request merges only when all of these hold:

1. it is a sync pull request: its branch is in the site itself, and every commit
   on it names the sync as its author and carries its message. Git does not prove
   an author, so this catches a hand-made change, not a forged one; forging one
   takes push access to the site;
2. every file it changes is one its manifest lists, or the manifest itself, and
   none is a workflow;
3. its newest commit is SETTLE_MINUTES old, so its checks have all started;
4. every check run on that commit is done and green or skipped, and the review's
   `require-clean-verdict` passed;
5. it does not carry the `hold-sync` label.

Anything else is a hold, printed with its reason, and the pull request waits for
the next run or a person. Only an error fails the run, such as a
failed request, and one about a single pull request does so after the others are
judged. When the account has no requests left for the hour, the run stops at once,
and that alone is no failure, since the next run does the rest (gha#3304).
A pull request still held STUCK_HOURS after it opened is listed in one gha issue
(held_prs_issue.py), unless it carries the `hold-sync` label.

Usage::

    GITHUB_TOKEN=... ISSUE_TOKEN=... merge_sync_prs.py [--dry-run]

`GITHUB_TOKEN` merges in the sites. `ISSUE_TOKEN` is gha's built-in token: an
issue opened with a person's own token would not notify that person.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_slide_readiness as readiness  # noqa: E402
import held_prs_issue  # noqa: E402
import sync_overview  # noqa: E402

API = "https://api.github.com"
ORG = "Morrison-Lab"
ISSUES_REPO = f"{ORG}/gha"
BRANCH = "automated/sync-site-scaffolding"
WORKFLOW = "sync-site-scaffolding.yml"
MANIFEST = ".github/site-scaffolding.json"
SYNC_AUTHOR = "github-actions[bot]"
SYNC_MESSAGE = "chore: sync vendored fragments from "
VERDICT = "require-clean-verdict"
HOLD_LABEL = "hold-sync"
SETTLE_MINUTES = 15
STUCK_HOURS = 24
# What GitHub answers when it is busy, or limits an account for a short while.
PASSING = {403, 429, 500, 502, 503, 504}
# One run shares these waits between all its reads, so they add at most 200 seconds.
WAITS = (20, 60, 60, 60)

Fetch = Callable[[str], object]


class LimitReached(Exception):
    """The account behind the token has used up its requests until `resets`.

    `failed` counts the errors a script had met before, which still fail its run.
    """

    failed = 0

    def __init__(self, resets: datetime) -> None:
        super().__init__(f"GitHub's hourly request limit is used up until {resets:%H:%M} UTC")


def raise_if_limit_reached(error: urllib.error.HTTPError) -> None:
    """Tell a used-up hourly limit from missing access, or from a limit that passes in a minute."""
    resets = error.headers.get("X-RateLimit-Reset")
    if error.code in (403, 429) and error.headers.get("X-RateLimit-Remaining") == "0" and resets:
        raise LimitReached(datetime.fromtimestamp(int(resets), timezone.utc)) from error


def request(url: str, token: str, method: str = "GET", body: dict | None = None) -> object:
    call = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(call, timeout=30) as response:  # noqa: S310
            text = response.read()
    except urllib.error.HTTPError as error:
        raise_if_limit_reached(error)
        raise
    # GitHub answers some writes, such as starting a workflow, with no text.
    return json.loads(text) if text else None


def read(url: str, token: str, waits: Iterator[int], body: dict | None = None) -> object:
    """A read that waits out a passing refusal, which would otherwise turn main red.

    A read with a `body` is a GraphQL query, which GitHub takes as a POST.
    """
    while True:
        try:
            return request(url, token, "POST" if body else "GET", body)
        except urllib.error.HTTPError as error:
            wait = next(waits, None) if error.code in PASSING else None
            if wait is None:
                raise
        time.sleep(wait)


def ask(query: str, variables: dict, token: str, waits: Iterator[int]) -> dict:
    """The data that answers a GraphQL query.

    GitHub reports a failed query, and a used-up limit, in an answer with status 200.
    """
    while True:
        answer = read(f"{API}/graphql", token, waits, {"query": query, "variables": variables})
        errors = answer.get("errors")  # type: ignore[attr-defined]
        if not errors:
            return answer["data"]  # type: ignore[index]
        # GitHub has used both names.
        if any(error.get("type") in ("RATE_LIMIT", "RATE_LIMITED") for error in errors):
            # Asking about the limits does not count against them.
            limits = read(f"{API}/rate_limit", token, waits)
            raise LimitReached(datetime.fromtimestamp(limits["resources"]["graphql"]["reset"], timezone.utc))  # type: ignore[index]
        wait = next(waits, None)
        if wait is None:
            # Not the part of the data that did arrive: a repository missing from it would look like one with no sync.
            raise ValueError(f"GitHub could not answer a query: {errors[0].get('message')}")
        time.sleep(wait)


def all_repositories(token: str, waits: Iterator[int]) -> list[dict]:
    """Every repository of the lab, as sync_overview.summary() gives it."""
    return sync_overview.repositories(ORG, BRANCH, WORKFLOW, lambda query, variables: ask(query, variables, token, waits))


def sync_pull_requests(repo: dict, fetch: Fetch) -> list[dict]:
    """The open pull requests from a repository's own sync branch, newest first."""
    if not repo["has_sync_branch"]:
        return []
    return fetch(f"{API}/repos/{repo['name']}/pulls?state=open&head={ORG}:{BRANCH}")  # type: ignore[return-value]


def all_pages(url: str, fetch: Fetch) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        batch = fetch(f"{url}?per_page=100&page={page}")
        items += batch  # type: ignore[arg-type]
        if len(batch) < 100:  # type: ignore[arg-type]
            return items
        page += 1


def explain(error: Exception) -> str:
    """What failed and why. For a refusal, the bare status does not tell a rate limit from missing access."""
    if not isinstance(error, urllib.error.HTTPError):
        # In backticks, since Markdown would drop `<urlopen error ...>` as a tag.
        return f"of an error: `{error!r}`"
    try:
        reason = json.load(error).get("message", error.reason)
    except Exception:  # noqa: BLE001 - the answer's text can fail to arrive too; its status still says enough
        reason = error.reason
    return f"GitHub answered {error.code} to {error.url}: {reason}"


def not_a_sync(repo: str, pull: dict, commits: list[dict]) -> str:
    """Why this is not a pull request that only the sync has written, or ''."""
    head = pull["head"]
    if head["ref"] != BRANCH or (head["repo"] or {}).get("full_name") != repo:
        return "its branch is not the site's own sync branch"
    for commit in commits:
        author = (commit["author"] or {}).get("login")
        if author != SYNC_AUTHOR or not commit["commit"]["message"].startswith(SYNC_MESSAGE):
            return f"commit {commit['sha'][:9]} is not the sync's own"
    return ""


def unexpected_files(files: list[dict], manifest: dict) -> str:
    """Which changed files keep it from merging by itself, or ''."""
    listed = {record["path"] for record in manifest["files"]} | {MANIFEST}
    for changed in files:
        path = changed["filename"]
        if path.startswith(".github/workflows/"):
            return f"it changes the workflow {path}"
        # The sync deletes a file that its repository dropped, and its record goes too.
        if path not in listed and changed["status"] != "removed":
            return f"its manifest does not list {path}"
    return ""


def unready_checks(repo: str, sha: str, fetch: Fetch) -> str:
    """Why the commit's checks do not allow a merge, or ''."""
    runs, total = readiness.list_check_runs(repo, sha, fetch)  # type: ignore[arg-type]
    if len(runs) < total:
        return f"read {len(runs)} of {total} check runs"
    blockers = readiness.blocking_runs(runs, set())
    if blockers:
        names = ", ".join(f"{run['name']} is {run.get('conclusion') or run['status']}" for run in blockers[:5])
        return f"{len(blockers)} of {len(runs)} checks block it: {names}"
    if not any(run["name"].endswith(VERDICT) and run.get("conclusion") == "success" for run in runs):
        return "no clean review ran on it"
    return ""


def is_labeled_hold(pull: dict) -> bool:
    return any(label["name"] == HOLD_LABEL for label in pull["labels"])


def timestamp(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def is_stuck(pull: dict, now: datetime) -> bool:
    """Whether a held pull request has waited so long that a person should hear of it.

    It counts from the opening, not the newest commit: the sync pushes to an open
    pull request again, and would start the clock over each time.
    """
    return not is_labeled_hold(pull) and now - timestamp(pull["created_at"]) >= timedelta(hours=STUCK_HOURS)


def hold_reason(repo: str, pull: dict, now: datetime, fetch: Fetch) -> str:
    """Why this pull request may not merge now, or '' when it may."""
    base = f"{API}/repos/{repo}"
    sha = pull["head"]["sha"]
    if is_labeled_hold(pull):
        return f"it carries the `{HOLD_LABEL}` label"
    commits = all_pages(f"{base}/pulls/{pull['number']}/commits", fetch)
    if reason := not_a_sync(repo, pull, commits):
        return reason
    pushed = timestamp(commits[-1]["commit"]["committer"]["date"])
    if now - pushed < timedelta(minutes=SETTLE_MINUTES):
        return f"its newest commit is under {SETTLE_MINUTES} minutes old"
    content = fetch(f"{base}/contents/{MANIFEST}?ref={sha}")
    manifest = json.loads(base64.b64decode(content["content"]))  # type: ignore[index]
    files = all_pages(f"{base}/pulls/{pull['number']}/files", fetch)
    return unexpected_files(files, manifest) or unready_checks(repo, sha, fetch)


def merge(repo: str, pull: dict, token: str) -> str:
    """Merge the judged commit, and return why GitHub refused, or ''."""
    # `sha` makes GitHub refuse if a push landed after the checks were read.
    body = {"merge_method": "squash", "sha": pull["head"]["sha"]}
    try:
        request(f"{API}/repos/{repo}/pulls/{pull['number']}/merge", token, "PUT", body)
    except urllib.error.HTTPError as error:
        if error.code not in (405, 409):
            raise
        return f"GitHub refused the merge: {json.load(error).get('message', error.reason)}"
    return ""


def report_stuck(stuck: dict[str, str], token: str, waits: Iterator[int], dry_run: bool) -> str:
    """Bring gha's issue about stuck pull requests up to date, and say what was done."""
    if dry_run:
        return f"{len(stuck)} pull request(s) held for over {STUCK_HOURS} hours. A dry run leaves the issue alone."
    base = f"{API}/repos/{ISSUES_REPO}"

    def send(method: str, path: str, body: dict) -> object:
        return request(f"{base}/{path}", token, method, body)

    open_issues = all_pages(f"{base}/issues", lambda url: read(url, token, waits))
    return held_prs_issue.update(stuck, open_issues, send)


def settle(repo: str, pull: dict, now: datetime, token: str, fetch: Fetch, dry_run: bool) -> tuple[str, bool]:
    """Merge a pull request that is ready. Return why it is still open, or '', and whether an error did it.

    An error holds only this pull request, so the others are still judged. A used-up
    request limit would meet each of them too, so it ends the run.
    `pull` comes from the list, and is brought up to date here.
    """
    try:
        # Read again: a person may have added the label since the list was read.
        pull.update(fetch(f"{API}/repos/{repo}/pulls/{pull['number']}"))  # type: ignore[call-overload]
        reason = hold_reason(repo, pull, now, fetch)
        if not reason and not dry_run:
            reason = merge(repo, pull, token)
    except LimitReached:
        raise
    # Any error: a request can fail in many ways, and main() still fails the run.
    except Exception as error:  # noqa: BLE001
        return explain(error), True
    return reason, False


def report(line: str) -> None:
    """Show a line in the log and the job summary, at once, so a run that dies later keeps it."""
    # Plain lines, not ::notice::, since a hold is the usual state while checks run.
    print(line, flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"{line}\n")


def stop_at_limit(run: Callable[[], int]) -> int:
    """Run a script's main(), and end it early when the request limit is used up.

    That fails the run only for the errors before it. The output `limited` tells
    the workflow, which skips what is left.
    """
    try:
        return run()
    except LimitReached as limit:
        report(f"\nStopped early: {limit}. The next run does the rest.")
        failed = limit.failed
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("limited=true\n")
    if failed:
        print(f"::error::{failed} error(s) came before the limit. Each one's line above says why.")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="say what would merge, and merge nothing")
    dry_run = parser.parse_args().dry_run
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::GITHUB_TOKEN is not set. It needs write access to the sites.")
        return 1
    issue_token = os.environ.get("ISSUE_TOKEN", "")
    if not (issue_token or dry_run):
        print("::error::ISSUE_TOKEN is not set. It needs write access to gha's issues.")
        return 1

    waits = iter(WAITS)

    def fetch(url: str) -> object:
        return read(url, token, waits)

    repos = all_repositories(token, waits)
    pulls = [(repo["name"], pull) for repo in repos for pull in sync_pull_requests(repo, fetch)]
    report(f"{len(pulls)} open sync pull request(s) in {len(repos)} repositories.\n")
    stuck, failed = {}, 0
    now = datetime.now(timezone.utc)
    for repo, pull in pulls:
        name = f"{repo}#{pull['number']}"
        try:
            reason, broke = settle(repo, pull, now, token, fetch, dry_run)
        except LimitReached as limit:
            limit.failed = failed
            raise
        failed += broke
        if reason and is_stuck(pull, now):
            stuck[held_prs_issue.entry(name, timestamp(pull["created_at"]))] = reason
        done = "would merge" if dry_run else "merged"
        report(f"- {name}: " + (f"held, because {reason}." if reason else f"{done}."))
    try:
        report("\n" + report_stuck(stuck, issue_token, waits, dry_run))
    except LimitReached as limit:
        # The built-in token's own limit, so the sites' token can still work.
        report(f"\nLeft the issue about held pull requests as it is: {limit}.")
    if failed:
        print(f"::error::An error held {failed} pull request(s). Each one's line above says why.")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(stop_at_limit(main))
    except urllib.error.HTTPError as refused:
        sys.exit(f"::error::{explain(refused)}")
