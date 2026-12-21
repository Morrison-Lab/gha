#!/usr/bin/env python3
"""Decide whether an automatic run of slide-major-tag.yml should slide the major tag.

The automatic runs (gha#2292) fire when main's push CI completes, and on a
schedule as a backstop. Each run decides, for one commit, whether to slide:

1. the commit must still be main's tip, so a run never tags a commit a later
   merge has passed (that merge's own run handles it);
2. the tag must not already point at it;
3. the tag must be an ancestor of it, so the tag never moves backwards or
   sideways (an error, not a hold);
4. no PR merged since the tag may carry the hold label (`hold-slide` by
   default), which keeps the canary path #224 wanted for risky changes;
5. every check run on the commit must be done and green, the same bar
   audit_slide_readiness.py applies to a manual slide.

A failed condition other than 3 is a hold, not an error: the run writes
`slide=false` and the reason to $GITHUB_OUTPUT and the job summary, and exits 0,
since main is usually just still running CI. The permission audit that follows
in the workflow stays a hard failure.

Usage::

    GITHUB_TOKEN=... decide_auto_slide.py --repo OWNER/REPO --sha SHA \\
        --main-sha SHA --tag v3 [--hold-label hold-slide] [--exempt NAME ...]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_slide_readiness as readiness  # noqa: E402

API = "https://api.github.com"


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def tag_commit(tag: str) -> str:
    """Return the commit the tag points at, or '' when the tag does not exist."""
    result = git("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}")
    return result.stdout.strip() if result.returncode == 0 else ""


def is_ancestor(old: str, new: str) -> bool:
    return git("merge-base", "--is-ancestor", old, new).returncode == 0


def commits_since(tag_sha: str, sha: str) -> list[str]:
    """Commits the slide would add; with no tag yet, only the commit itself."""
    if not tag_sha:
        return [sha]
    result = git("rev-list", f"{tag_sha}..{sha}")
    if result.returncode != 0:
        raise RuntimeError(f"git rev-list failed: {result.stderr.strip()}")
    return result.stdout.split()


def held_prs(
    repo: str, commits: list[str], label: str, fetch: Callable[[str], object]
) -> list[int]:
    """Return the numbers of PRs behind these commits that carry the hold label."""
    held: set[int] = set()
    for commit in commits:
        pulls = fetch(f"{API}/repos/{repo}/commits/{commit}/pulls?per_page=100")
        for pull in pulls:  # type: ignore[union-attr]
            if any(lab["name"] == label for lab in pull.get("labels", [])):
                held.add(pull["number"])
    return sorted(held)


def decide(
    repo: str,
    sha: str,
    main_sha: str,
    tag: str,
    hold_label: str,
    exempt: set[str],
    fetch: Callable[[str], object],
) -> tuple[bool, str]:
    """Return (slide?, reason). Raises RuntimeError for a tag that would move backwards."""
    if sha != main_sha:
        return False, f"main has moved from {sha} to {main_sha}; the run for {main_sha} decides."
    current = tag_commit(tag)
    if current == sha:
        return False, f"{tag} already points at {sha}."
    if current and not is_ancestor(current, sha):
        raise RuntimeError(
            f"{tag} points at {current}, which is not an ancestor of {sha}; "
            "an automatic slide never moves the tag backwards or sideways."
        )
    held = held_prs(repo, commits_since(current, sha), hold_label, fetch)
    if held:
        names = ", ".join(f"#{n}" for n in held)
        return False, (
            f"{names} carries the `{hold_label}` label; slide by hand "
            "(workflow_dispatch) once the canary is done, or remove the label."
        )
    runs, total = readiness.list_check_runs(repo, sha, fetch)  # type: ignore[arg-type]
    if total == 0 or len(runs) < total:
        return False, f"read {len(runs)} of {total} check runs on {sha}; cannot judge readiness yet."
    blockers = readiness.blocking_runs(runs, exempt)
    if blockers:
        listed = "; ".join(
            f"{run['name']} is {run.get('conclusion') or run['status']}" for run in blockers[:10]
        )
        more = f" (and {len(blockers) - 10} more)" if len(blockers) > 10 else ""
        return False, f"{len(blockers)} of {len(runs)} check runs on {sha} block it: {listed}{more}."
    return True, f"all {len(runs)} check runs on {sha} are green or skipped; sliding {tag}."


def write_outputs(slide: bool, reason: str) -> None:
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as out:
            out.write(f"slide={'true' if slide else 'false'}\n")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as out:
            verdict = "Sliding" if slide else "Holding the slide"
            out.write(f"### Automatic tag slide\n\n{verdict}: {reason}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--main-sha", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--hold-label", default="hold-slide")
    parser.add_argument("--exempt", action="append", default=[])
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::GITHUB_TOKEN is not set.")
        return 2
    exempt = set(readiness.DEFAULT_EXEMPT) | set(args.exempt)
    try:
        slide, reason = decide(
            args.repo,
            args.sha,
            args.main_sha,
            args.tag,
            args.hold_label,
            exempt,
            lambda url: readiness.fetch_page(url, token),
        )
    except RuntimeError as err:
        print(f"::error::{err}")
        return 1
    print(("" if slide else "::notice::Holding the slide: ") + reason)
    write_outputs(slide, reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
