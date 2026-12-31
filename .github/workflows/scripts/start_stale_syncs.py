#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Start the shared-file sync of each site that holds an old copy of a shared file.

Each site runs `sync-site-scaffolding.yml` on Mondays, so a change made on Tuesday
waited six days, or an agent started the sync in every site by hand (gha#3234).
This runs in gha because the shared files live in several repositories, and none
of them then needs a workflow or a token for it.

It works out a site's files with the sync's own code (vendor_shared_files.py), from
the inputs in the site's workflow, and compares the copies with their sources by
the hash git keeps of each file, and whether it is executable. While a sync pull request is open, its branch is
what counts, since `main` stays old until it merges.

A site with an old copy is still left alone when:

1. its open sync pull request has the `hold-sync` label, or a commit that the sync
   did not make: the sync rebuilds that branch, and would throw the commit away;
2. its last sync started under WAIT_HOURS ago. Each new sync pull request costs the
   site a build and a review, so several changes in one day share one;
3. GitHub refuses to start the workflow, because someone turned it off.

A file that an extension dropped is not looked for. The Monday run deletes it.

Usage::

    GITHUB_TOKEN=... start_stale_syncs.py --bundles DIR [--dry-run]
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
import urllib.error
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import cache
from pathlib import Path, PurePosixPath

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "vendor-shared-files"))
import merge_sync_prs as sync_prs  # noqa: E402
import vendor_shared_files as vendor  # noqa: E402

WORKFLOW = "sync-site-scaffolding.yml"
SYNC = "Morrison-Lab/gha/.github/workflows/sync-shared-fragments.yml@"
WAIT_HOURS = 24

# {path: git's hash of the file, and whether it is executable}, with '' for a folder
Tree = dict[str, str]
ReadTree = Callable[[str, str], Tree]


def contents_id(entry: dict[str, str]) -> str:
    """What the sync copies of one tree entry: its text, and whether it is executable."""
    if entry["type"] != "blob":
        return ""
    return entry["sha"] + (" executable" if entry["mode"] == "100755" else "")


def in_tree(path: str) -> str:
    """A path as git writes it, since a caller may write `./x` or `a//x`."""
    return str(PurePosixPath(path))


def read_tree(repo: str, ref: str, fetch: sync_prs.Fetch) -> Tree:
    """Every file and folder of a repository."""
    tree = fetch(f"{sync_prs.API}/repos/{repo}/git/trees/{ref}?recursive=1")
    if tree["truncated"]:  # type: ignore[index]
        raise ValueError(f"the tree of {repo}@{ref} is too large to list in one call")
    return {entry["path"]: contents_id(entry) for entry in tree["tree"]}  # type: ignore[index]


def sync_inputs(workflow: str) -> dict[str, str]:
    """The inputs a site gives the sync, named as vendor_shared_files.py reads them. Empty if it does not call it."""
    for job in yaml.safe_load(workflow)["jobs"].values():
        if job.get("uses", "").startswith(SYNC):
            # An input left empty in YAML is None here, and '' to GitHub.
            return {name.upper().replace("-", "_"): "" if value is None else str(value) for name, value in job["with"].items()}
    return {}


def site_inputs(repo: str, fetch: sync_prs.Fetch) -> dict[str, str]:
    """The inputs in a repository's sync workflow, or {} when it has none."""
    try:
        content = fetch(f"{sync_prs.API}/repos/{repo}/contents/.github/workflows/{WORKFLOW}")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise
    return sync_inputs(base64.b64decode(content["content"]).decode())  # type: ignore[index]


def old_copies(inputs: dict[str, str], bundles: Path, site: Tree, tree_of: ReadTree) -> list[str]:
    """The files a sync would add or change in a site."""
    own_repo, own_ref = inputs.get("SOURCE_REPO", ""), inputs.get("SOURCE_REF") or "main"

    def exists(path: str) -> bool:
        return in_tree(path) in site

    plan = vendor.plan_files(inputs, bundles, exists)
    held_folders = [folder for folder, dest in plan.folders if exists(dest)]
    # Only the files: a folder's entry would look like one more file to copy.
    sources = {
        repo: {path: sha for path, sha in tree_of(repo, own_ref if repo == own_repo else "main").items() if sha}
        for repo in {source.repo for source in [*plan.files, *held_folders]}
    }
    # A file its source no longer has is not old: the sync leaves that copy alone.
    return [
        dest for source, dest in vendor.with_folders(plan, sources, exists)
        if source.path in sources[source.repo] and site.get(in_tree(dest)) != sources[source.repo][source.path]
    ]


def wait_reason(repo: str, now: datetime, fetch: sync_prs.Fetch) -> str:
    """Why this site's sync should not start yet, or ''."""
    runs = fetch(f"{sync_prs.API}/repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page=1")["workflow_runs"]  # type: ignore[index]
    if runs and now - sync_prs.timestamp(runs[0]["created_at"]) < timedelta(hours=WAIT_HOURS):
        return f"its last sync started under {WAIT_HOURS} hours ago"
    return ""


def start(repo: str, branch: str, token: str) -> str:
    """Start the site's sync, and return why GitHub refused, or ''."""
    try:
        sync_prs.request(f"{sync_prs.API}/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches", token, "POST", {"ref": branch})
    except urllib.error.HTTPError as error:
        # The answer for a workflow that is turned off, or cannot be started by hand.
        if error.code != 422:
            raise
        return sync_prs.explain(error)
    return ""


def settle(repo: str, branch: str, inputs: dict[str, str], bundles: Path, now: datetime, token: str,
           fetch: sync_prs.Fetch, tree_of: ReadTree, dry_run: bool) -> str:
    """Start one site's sync if it needs it. Return what was done, or '' when every copy is current."""
    pulls = fetch(f"{sync_prs.API}/repos/{repo}/pulls?state=open&head={sync_prs.ORG}:{sync_prs.BRANCH}")
    pull = pulls[0] if pulls else None  # type: ignore[index]
    old = old_copies(inputs, bundles, tree_of(repo, pull["head"]["sha"] if pull else branch), tree_of)
    if not old:
        return ""
    reason = ""
    if pull and sync_prs.is_labeled_hold(pull):
        reason = f"#{pull['number']} carries the `{sync_prs.HOLD_LABEL}` label"
    elif pull:
        commits = sync_prs.all_pages(f"{sync_prs.API}/repos/{repo}/pulls/{pull['number']}/commits", fetch)
        reason = sync_prs.not_a_sync(repo, pull, commits)
    reason = reason or wait_reason(repo, now, fetch)
    if not reason and not dry_run:
        reason = start(repo, branch, token)
    done = f"not started, because {reason}" if reason else "would start" if dry_run else "started"
    return f"{done}. Old: {', '.join(old)}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bundles", type=Path, required=True, help="folder with the released file lists")
    parser.add_argument("--dry-run", action="store_true", help="say which syncs would start, and start none")
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("::error::GITHUB_TOKEN is not set. It needs to start workflows in the sites.")
        return 1

    waits = iter(sync_prs.WAITS)

    def fetch(url: str) -> object:
        return sync_prs.read(url, token, waits)

    @cache
    def tree_of(repo: str, ref: str) -> Tree:
        return read_tree(repo, ref, fetch)

    now = datetime.now(timezone.utc)
    sites = current = failed = 0
    for listed in sync_prs.all_pages(f"{sync_prs.API}/orgs/{sync_prs.ORG}/repos", fetch):
        if listed["archived"]:
            continue
        repo = listed["full_name"]
        try:
            inputs = site_inputs(repo, fetch)
            if not inputs:
                continue
            sites += 1
            outcome = settle(repo, listed["default_branch"], inputs, args.bundles, now, token, fetch, tree_of, args.dry_run)
        except sync_prs.LimitReached as limit:
            limit.failed = failed
            raise
        # Any error, and the exit vendor_shared_files.py makes on inputs it cannot
        # read: the other sites are still judged, and the run fails at the end.
        except (Exception, SystemExit) as error:  # noqa: BLE001
            failed += 1
            outcome = f"not started, because {sync_prs.explain(error)}"
        if outcome:
            sync_prs.report(f"- {repo}: {outcome}.")
        else:
            current += 1
    sync_prs.report(f"\n{current} of {sites} site(s) with a shared-file sync have current copies.")
    if failed:
        print(f"::error::An error stopped the check of {failed} repositories. Each one's line above says why.")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(sync_prs.stop_at_limit(main))
    except urllib.error.HTTPError as refused:
        sys.exit(f"::error::{sync_prs.explain(refused)}")
