#!/usr/bin/env python3
"""Start the CI that never started on an open pull request's head (gha#2293).

GitHub sometimes delivers no `pull_request` event for a push, so a PR head
carries no run of a workflow that should have run on it
(Morrison-Lab/ai-config#6385).
Such a head cannot be re-run, since there is no run, and the agent rules
forbid an empty commit or a close and reopen to restart CI.

For each open, non-draft PR whose head was pushed at least `--min-age`
minutes ago, this script compares the workflows named in `--workflows` with
the runs that exist for the head commit.
A workflow counts as run when any run of it, from any event, exists for that
commit and did not end in `startup_failure`; a queued, skipped or cancelled
run counts.

A dispatched run is a `workflow_dispatch` run, not a `pull_request` one:
`github.event.pull_request` is empty, so a workflow that diffs against the
PR's base, or gates a job on the event, does something else when dispatched.
So a workflow is dispatched only when its file at the head declares a
`workflow_dispatch` input named `pr_number`, the contract that says it
reproduces its PR behaviour from that number; the script passes the PR's
number in it.
It dispatches only on a PR whose branch is in this repository, whose author
is a human owner, member or collaborator, and which edits no workflow file,
since a dispatched run gets the repository's secrets where a `pull_request`
run from a bot does not (gha#598, gha#921).
It skips a PR that conflicts with its base, where GitHub runs no PR
workflows at all (gha#859), and says so instead.
It re-reads the PR just before dispatching, and dispatches nothing when the
head moved.

It comments once per head commit, naming what it dispatched and what it
could not, so the PR's owner is told by a PR event.
A head that already carries that comment is left alone, so each head gets
one attempt.

Every GitHub read and write goes through `gh api`.
A read that fails stops the run with exit 2, since a watchdog that cannot
read a PR has not checked it.
A comment that cannot be posted is reported and the run goes on to the next
PR, then exits 1.
"""

import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import yaml

MARKER = "<!-- pr-ci-watchdog: {sha} -->"
INPUT = "pr_number"
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
WORKFLOW_FILE_RE = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")
FILES_CAP = 3000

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
    if not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise WatchdogError(f"gh api -X {method} {path}: invalid JSON: {exc}") from exc


def get_all(api: Api, path: str, key: Optional[str] = None) -> List[Any]:
    """Every item of a paginated list, read 100 at a time."""
    items: List[Any] = []
    sep = "&" if "?" in path else "?"
    page = 1
    while True:
        data = api(f"{path}{sep}per_page=100&page={page}")
        if key:
            # A missing key is a malformed answer, not an empty page: reading it
            # as empty would report a workflow as never run and dispatch it.
            if not isinstance(data, dict) or key not in data:
                raise WatchdogError(f"{path} returned no {key!r} field")
            batch = data[key]
        else:
            batch = data
        if not isinstance(batch, list):
            raise WatchdogError(f"{path} returned {type(batch).__name__}, not a list")
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def parse_time(stamp: str) -> dt.datetime:
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def head_pushed_at(api: Api, repo: str, pr: Dict[str, Any]) -> dt.datetime:
    """The latest evidence of when the head arrived.

    A commit's committer date is when it was made, not pushed, so a commit
    made an hour before its push would read as an hour old.
    The PR's creation, the head's earliest check suite (created at the push
    when any app reacts to it) and the PR's latest force push each bound the
    push time from below, so the latest of them is used.
    """
    sha = pr["head"]["sha"]
    stamps = [parse_time(pr["created_at"])]
    commit = api(f"repos/{repo}/commits/{sha}")
    stamps.append(parse_time(commit["commit"]["committer"]["date"]))
    suites = get_all(api, f"repos/{repo}/commits/{sha}/check-suites", key="check_suites")
    suite_times = [parse_time(s["created_at"]) for s in suites if s.get("created_at")]
    if suite_times:
        stamps.append(min(suite_times))
    events = get_all(api, f"repos/{repo}/issues/{pr['number']}/timeline")
    stamps += [parse_time(e["created_at"]) for e in events
               if e.get("event") == "head_ref_force_pushed" and e.get("created_at")]
    return max(stamps)


def workflows_run(api: Api, repo: str, sha: str) -> set:
    """File names of the workflows with a started run on *sha*."""
    runs = get_all(api, f"repos/{repo}/actions/runs?head_sha={sha}", key="workflow_runs")
    return {os.path.basename(r.get("path") or "") for r in runs
            if r.get("conclusion") != "startup_failure"}


def dispatch_inputs(text: str) -> Optional[Dict[str, Any]]:
    """The `workflow_dispatch` inputs a workflow declares, or None without the trigger.

    YAML 1.1 reads a bare `on` key as the boolean True, so both are tried.
    """
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict):
        return None
    on = doc.get("on", doc.get(True))
    if on == "workflow_dispatch":
        return {}
    if isinstance(on, list):
        return {} if "workflow_dispatch" in on else None
    if isinstance(on, dict) and "workflow_dispatch" in on:
        spec = on["workflow_dispatch"] or {}
        if not isinstance(spec, dict):
            return {}
        # Only a missing or null `inputs:` means none; a falsy non-mapping such
        # as `[]` or `false` goes on to undispatchable's mapping check.
        raw = spec.get("inputs")
        return {} if raw is None else raw
    return None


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
    try:
        inputs = dispatch_inputs(text)
    except yaml.YAMLError:
        return "its file is not valid YAML at this head"
    if inputs is None:
        return "it has no `workflow_dispatch` trigger at this head"
    if not isinstance(inputs, dict):
        # A list passes the membership test below and then has no .items().
        return "its `workflow_dispatch` inputs are not a mapping at this head"
    if INPUT not in inputs:
        return (f"its `workflow_dispatch` declares no `{INPUT}` input, so a dispatched run "
                "would not check this PR the way its `pull_request` run does")
    others = [name for name, spec in inputs.items() if name != INPUT
              and isinstance(spec, dict) and spec.get("required") and "default" not in spec]
    if others:
        return "its `workflow_dispatch` requires other inputs: " + ", ".join(sorted(others))
    return None


def edits_workflows(api: Api, repo: str, number: int) -> Optional[bool]:
    """Whether the PR edits a top-level workflow file; None when the list is incomplete."""
    files = get_all(api, f"repos/{repo}/pulls/{number}/files")
    if len(files) >= FILES_CAP:
        return None
    return any(WORKFLOW_FILE_RE.match(f.get("filename") or "") for f in files)


def pr_reason(api: Api, repo: str, pr: Dict[str, Any]) -> Optional[str]:
    """Why nothing may be dispatched for this PR, or None."""
    if (pr["head"].get("repo") or {}).get("full_name") != repo:
        return "the branch is in a fork"
    if (pr.get("user") or {}).get("type") != "User":
        return "the PR's author is a bot, and a dispatched run would get secrets its own run does not"
    if pr.get("author_association") not in TRUSTED:
        return "the PR's author is not an owner, member or collaborator of this repository"
    edits = edits_workflows(api, repo, pr["number"])
    if edits is None:
        return "its changed-file list is too long to check for workflow edits"
    if edits:
        return "it edits a workflow file, and a dispatch would run that unreviewed file with secrets"
    return None


def already_handled(api: Api, repo: str, number: int, sha: str) -> bool:
    marker = MARKER.format(sha=sha)
    comments = get_all(api, f"repos/{repo}/issues/{number}/comments")
    return any(marker in (c.get("body") or "") for c in comments)


def dispatch(api: Api, repo: str, workflow: str, branch: str, number: int) -> Optional[str]:
    """Dispatch *workflow* on *branch* for PR *number*; the error text, or None."""
    try:
        api(f"repos/{repo}/actions/workflows/{workflow}/dispatches", method="POST",
            body={"ref": f"refs/heads/{branch}", "inputs": {INPUT: str(number)}})
    except WatchdogError as exc:
        return str(exc)
    return None


def comment_body(sha: str, number: int, dispatched: Sequence[str],
                 failed: Dict[str, str], note: Optional[str]) -> str:
    lines = [MARKER.format(sha=sha),
             f"No run of these workflows had started on head `{sha[:12]}`."]
    if note:
        lines.append(note)
    if dispatched:
        lines.append(f"Dispatched as `workflow_dispatch` runs with `{INPUT}: {number}`: "
                     + ", ".join(f"`{w}`" for w in dispatched) + ".")
    for workflow, reason in failed.items():
        lines.append(f"Could not dispatch `{workflow}`: {reason}.")
    if failed and not note:
        lines.append("Start those by hand, for example by merging the base branch.")
    lines.append("")
    lines.append("_Posted by the `pr-ci-watchdog` workflow (gha#2293), once per head._")
    return "\n".join(lines)


def plan(api: Api, repo: str, pr: Dict[str, Any], missing: Sequence[str],
         dry_run: bool) -> Tuple[List[str], Dict[str, str], Optional[str]]:
    """Dispatch what may be dispatched; (dispatched, failed, note)."""
    sha = pr["head"]["sha"]
    fresh = api(f"repos/{repo}/pulls/{pr['number']}")
    if fresh["head"]["sha"] != sha:
        return [], {}, None
    if fresh.get("mergeable_state") == "dirty":
        note = ("This PR conflicts with its base, and GitHub runs no PR workflows until "
                "the conflict is resolved, so nothing was dispatched.")
        return [], {}, note
    # Judge the guards on the PR as it is now, not as it was listed.
    reason = pr_reason(api, repo, fresh)
    dispatched: List[str] = []
    failed: Dict[str, str] = {}
    for workflow in missing:
        why = reason or undispatchable(api, repo, workflow, sha)
        if why:
            failed[workflow] = why
        elif dry_run:
            dispatched.append(workflow)
        else:
            error = dispatch(api, repo, workflow, fresh["head"]["ref"], pr["number"])
            if error:
                failed[workflow] = error
            else:
                dispatched.append(workflow)
    return dispatched, failed, None


def handle_pr(api: Api, repo: str, pr: Dict[str, Any], required: Sequence[str],
              dry_run: bool) -> Tuple[Optional[str], bool]:
    """Act on one PR whose head is old enough; (summary line or None, posted ok)."""
    sha = pr["head"]["sha"]
    missing = [w for w in required if w not in workflows_run(api, repo, sha)]
    if not missing or already_handled(api, repo, pr["number"], sha):
        return None, True
    dispatched, failed, note = plan(api, repo, pr, missing, dry_run)
    if not (dispatched or failed or note):
        return f"#{pr['number']}: head moved past {sha[:12]} before dispatch; left for the next run", True
    ok = True
    if not dry_run:
        try:
            api(f"repos/{repo}/issues/{pr['number']}/comments", method="POST",
                body={"body": comment_body(sha, pr["number"], dispatched, failed, note)})
        except WatchdogError as exc:
            print(f"::warning::could not comment on #{pr['number']}: {exc}")
            ok = False
    verb = "would dispatch" if dry_run else "dispatched"
    line = (f"#{pr['number']} at {sha[:12]}: missing {', '.join(missing)}; "
            f"{verb} {', '.join(dispatched) or 'none'}; not dispatchable: "
            f"{', '.join(failed) or 'none'}")
    if note:
        line += "; conflicts with its base"
    if not ok:
        line += "; COMMENT FAILED"
    return line, ok


def run(api: Api, repo: str, required: Sequence[str], min_age: float,
        now: dt.datetime, dry_run: bool) -> Tuple[List[str], bool]:
    """(summary lines, every comment posted); the first line counts what was examined."""
    prs = get_all(api, f"repos/{repo}/pulls?state=open")
    eligible = [p for p in prs if not p.get("draft")
                and (now - head_pushed_at(api, repo, p)).total_seconds() / 60 >= min_age]
    acted: List[str] = []
    all_ok = True
    for p in eligible:
        line, ok = handle_pr(api, repo, p, required, dry_run)
        all_ok = all_ok and ok
        if line:
            acted.append(line)
    header = (f"Examined {len(eligible)} of {len(prs)} open PR(s) "
              f"(non-draft, head pushed at least {min_age:g} minutes ago); acted on {len(acted)}.")
    return [header] + acted, all_ok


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
        lines, all_ok = run(gh_api, args.repo, required, args.min_age,
                            dt.datetime.now(dt.timezone.utc), args.dry_run)
    except WatchdogError as exc:
        print(f"::error::{exc}")
        return 2
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("## PR CI watchdog\n\n" + "\n".join(f"- {line}" for line in lines) + "\n")
    if not all_ok:
        print("::error::at least one PR's comment could not be posted; see the warnings")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
