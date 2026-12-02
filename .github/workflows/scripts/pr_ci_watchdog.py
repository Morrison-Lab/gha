#!/usr/bin/env python3
"""Start the CI that never started on an open pull request's head (gha#2293).

GitHub sometimes delivers no `pull_request` event for a push, so a PR head
carries no run of a workflow that should have run on it
(Morrison-Lab/ai-config#6385).
Such a head cannot be re-run, since there is no run, and the agent rules
forbid an empty commit or a close and reopen to restart CI.

For each open, non-draft PR whose head is older than `--min-age` minutes,
this script compares the workflows named in `--workflows` with the runs that
exist for the head commit.
A workflow counts as run when any run of it, from any event, exists for that
commit and did not end in `startup_failure`.
For each missing workflow it dispatches the workflow on the PR's branch, when
the branch is in this repository and the workflow file at the head declares
`workflow_dispatch`, so its check runs attach to the same commit.
It then comments once per head commit, naming what it dispatched and what it
could not, so the PR's owner is told by a PR event.
A head that already carries that comment is left alone, so each head gets
one attempt.

Every GitHub read and write goes through `gh api`.
A read that fails stops the run with exit 2, since a watchdog that cannot
read a PR has not checked it.
"""

import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

MARKER = "<!-- pr-ci-watchdog: {sha} -->"
DISPATCH_RE = re.compile(r"^[^#\n]*\bworkflow_dispatch\b", re.MULTILINE)

Api = Callable[..., Any]


class WatchdogError(Exception):
    """A GitHub read or write failed."""


def gh_api(path: str, method: str = "GET", body: Optional[Dict[str, Any]] = None) -> Any:
    """Parsed JSON of one `gh api` call; a failure raises WatchdogError."""
    cmd = ["gh", "api", "-X", method, path]
    if body is not None:
        cmd += ["--input", "-"]
    proc = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise WatchdogError(f"gh api -X {method} {path}: {proc.stderr.strip()}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def get_all(api: Api, path: str, key: Optional[str] = None) -> List[Any]:
    """Every item of a paginated list, read 100 at a time."""
    items: List[Any] = []
    sep = "&" if "?" in path else "?"
    page = 1
    while True:
        data = api(f"{path}{sep}per_page=100&page={page}")
        batch = data.get(key, []) if key else data
        if not isinstance(batch, list):
            raise WatchdogError(f"{path} returned {type(batch).__name__}, not a list")
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def parse_time(stamp: str) -> dt.datetime:
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def head_age_minutes(api: Api, repo: str, pr: Dict[str, Any], now: dt.datetime) -> float:
    """Minutes since the later of the PR's creation and its head commit."""
    commit = api(f"repos/{repo}/commits/{pr['head']['sha']}")
    committed = parse_time(commit["commit"]["committer"]["date"])
    latest = max(committed, parse_time(pr["created_at"]))
    return (now - latest).total_seconds() / 60


def workflows_run(api: Api, repo: str, sha: str) -> set:
    """File names of the workflows with a started run on *sha*."""
    runs = get_all(api, f"repos/{repo}/actions/runs?head_sha={sha}", key="workflow_runs")
    return {os.path.basename(r.get("path") or "") for r in runs
            if r.get("conclusion") != "startup_failure"}


def undispatchable(api: Api, repo: str, workflow: str, sha: str) -> Optional[str]:
    """Why the workflow file at *sha* cannot be dispatched, or None when it can.

    A failed read is a reason, reported on the PR, rather than a stop: one
    missing workflow file must not keep the other PRs from being checked.
    """
    try:
        data = api(f"repos/{repo}/contents/.github/workflows/{workflow}?ref={sha}")
    except WatchdogError as exc:
        return f"its file could not be read at this head ({exc})"
    text = base64.b64decode(data.get("content") or "").decode("utf-8", "replace")
    if not DISPATCH_RE.search(text):
        return "it has no `workflow_dispatch` trigger at this head"
    return None


def already_handled(api: Api, repo: str, number: int, sha: str) -> bool:
    marker = MARKER.format(sha=sha)
    comments = get_all(api, f"repos/{repo}/issues/{number}/comments")
    return any(marker in (c.get("body") or "") for c in comments)


def dispatch(api: Api, repo: str, workflow: str, branch: str) -> Optional[str]:
    """Dispatch *workflow* on *branch*; the error text, or None on success."""
    try:
        api(f"repos/{repo}/actions/workflows/{workflow}/dispatches",
            method="POST", body={"ref": branch})
    except WatchdogError as exc:
        return str(exc)
    return None


def comment_body(sha: str, dispatched: Sequence[str], failed: Dict[str, str]) -> str:
    lines = [MARKER.format(sha=sha),
             f"No run of these workflows had started on head `{sha[:12]}`."]
    if dispatched:
        lines.append("Dispatched on this branch: " + ", ".join(f"`{w}`" for w in dispatched) + ".")
    for workflow, reason in failed.items():
        lines.append(f"Could not dispatch `{workflow}`: {reason}.")
    if failed:
        lines.append("Start those by hand, for example by merging the base branch.")
    lines.append("")
    lines.append("_Posted by the `pr-ci-watchdog` workflow (gha#2293), once per head._")
    return "\n".join(lines)


def handle_pr(api: Api, repo: str, pr: Dict[str, Any], required: Sequence[str],
              dry_run: bool) -> Optional[str]:
    """Act on one PR whose head is old enough; a summary line, or None."""
    sha = pr["head"]["sha"]
    missing = [w for w in required if w not in workflows_run(api, repo, sha)]
    if not missing or already_handled(api, repo, pr["number"], sha):
        return None
    same_repo = (pr["head"].get("repo") or {}).get("full_name") == repo
    dispatched: List[str] = []
    failed: Dict[str, str] = {}
    for workflow in missing:
        reason = ("the branch is in a fork" if not same_repo
                  else undispatchable(api, repo, workflow, sha))
        if reason:
            failed[workflow] = reason
        elif dry_run:
            dispatched.append(workflow)
        else:
            error = dispatch(api, repo, workflow, pr["head"]["ref"])
            if error:
                failed[workflow] = error
            else:
                dispatched.append(workflow)
    if not dry_run:
        api(f"repos/{repo}/issues/{pr['number']}/comments", method="POST",
            body={"body": comment_body(sha, dispatched, failed)})
    verb = "would dispatch" if dry_run else "dispatched"
    return (f"#{pr['number']} at {sha[:12]}: missing {', '.join(missing)}; "
            f"{verb} {', '.join(dispatched) or 'none'}; not dispatchable: "
            f"{', '.join(failed) or 'none'}")


def run(api: Api, repo: str, required: Sequence[str], min_age: float,
        now: dt.datetime, dry_run: bool) -> List[str]:
    """Summary lines for every PR acted on; the first line counts what was examined."""
    prs = get_all(api, f"repos/{repo}/pulls?state=open")
    eligible = [p for p in prs if not p.get("draft")
                and head_age_minutes(api, repo, p, now) >= min_age]
    acted = [line for line in (handle_pr(api, repo, p, required, dry_run) for p in eligible)
             if line]
    header = (f"Examined {len(eligible)} of {len(prs)} open PR(s) "
              f"(non-draft, head at least {min_age:g} minutes old); acted on {len(acted)}.")
    return [header] + acted


def split_workflows(raw: str) -> List[str]:
    names = [w.strip() for w in re.split(r"[,\s]+", raw) if w.strip()]
    for name in names:
        if "/" in name or not name.endswith((".yml", ".yaml")):
            raise ValueError(f"{name!r} is not a workflow file name such as ci.yml")
    return names


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--workflows", required=True,
                        help="comma- or space-separated workflow file names")
    parser.add_argument("--min-age", type=float, default=20.0)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    try:
        required = split_workflows(args.workflows)
    except ValueError as exc:
        print(f"::error::{exc}")
        return 2
    if not required:
        print("::error::--workflows named no workflow")
        return 2
    try:
        lines = run(gh_api, args.repo, required, args.min_age,
                    dt.datetime.now(dt.timezone.utc), args.dry_run)
    except WatchdogError as exc:
        print(f"::error::{exc}")
        return 2
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("## PR CI watchdog\n\n" + "\n".join(f"- {line}" for line in lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
