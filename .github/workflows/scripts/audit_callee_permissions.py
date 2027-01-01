#!/usr/bin/env python3
"""Fail when reusable workflows add permission keys or widen permission levels.

A reusable workflow's job-level (and workflow-level) ``permissions:`` block is
part of its caller contract: a nested job cannot request more than its caller
grants, so adding a permission -- even a ``read`` -- fails every caller written
against the old contract at **parse time** (``startup_failure``) with no
API-visible diagnostic (gha#685, gha#830, gha#831, gha#836).

This audit parses reusable workflows (``on: workflow_call``) across two git refs
(or a base ref and the working tree), compares the effective permissions of
each callee job and workflow level, and reports violations when:
1. A callee job or workflow level gains a new permission key that did not exist
   at the base ref (for a job, one beyond the union in 5).
2. An existing permission value is widened (e.g. ``read`` -> ``write``, or
   dict -> ``write-all``), for a job beyond the union in 5.
3. A job gains a ``permissions:`` block where it previously had none (explicitly
   declaring keys that were previously unconstrained or inherited).
4. A job loses its ``permissions:`` block when the base ref had one (reverting
   to caller/workflow inheritance, which widens permission scope).
5. A job added since the base ref, or an existing job that had a block,
   requests a key or level beyond the union of
   what the base ref's jobs requested. Callers already grant that union (a
   job skipped by its ``if:`` still counts), so splitting a job in two needs
   no new caller grant. When some base job has no block at either level, it
   inherits the caller's whole grant, the union is unknown, and any new job
   requesting permissions is reported.

Narrowings (``write`` -> ``read``, ``read`` -> ``none``) and removed keys
are permitted, as they do not require callers to grant anything new.
Brand-new reusable workflows added since the base ref have no existing callers
pinned to that base ref, and are exempt.

``--verified-widenings FILE`` passes a change that FILE lists, because someone
checked that every caller grants it (gha#3381, ``verified_widenings.py``). An
entry covers one added or widened permission of one job, never a whole block
that a job gains or drops. FILE is read at the head ref when one is given.

Usage::

    python3 audit_callee_permissions.py --base-ref <ref> [--head-ref <ref>]
        [--workflows-dir DIR] [--verified-widenings FILE]
"""

from __future__ import annotations

import argparse
import datetime
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from verified_widenings import Widening, read_verified  # noqa: E402
from workflow_discovery import (  # noqa: E402
    Unparsable,
    discover_workflows,
    is_workflows_restored,
    load_workflow,
    require_workflows,
    skip_if_restored,
)

# Level scale for comparing permission values: higher number means broader access.
# none < read < write.
LEVELS = {
    "none": 1,
    "read": 2,
    "write": 3,
}

# Standard GitHub Actions permission scopes covered by shorthand `read-all` / `write-all`.
# NOTE: GitHub documentation explicitly notes that `id-token` is NOT included in
# `read-all` or `write-all` and must always be requested explicitly.
# Conversely, `vulnerability-alerts` is covered.
SHORTHAND_KEYS = frozenset(
    [
        "actions",
        "attestations",
        "checks",
        "contents",
        "deployments",
        "discussions",
        "issues",
        "models",
        "packages",
        "pages",
        "pull-requests",
        "repository-projects",
        "security-events",
        "statuses",
        "vulnerability-alerts",
    ]
)


def load_yaml_str(content: str, filename: str) -> dict:
    """Safely parse YAML content string with PyYAML, failing closed with Unparsable."""
    try:
        import yaml
    except ImportError:  # pragma: no cover
        print(
            "::error::PyYAML is required to parse workflows but is not "
            "installed (install it with `python3 -m pip install pyyaml`).",
            file=sys.stderr,
        )
        sys.exit(2)

    try:
        doc = yaml.safe_load(content)
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise Unparsable(f"{filename}: YAML parse error: {exc}") from exc

    if doc is None:
        return {}
    if not isinstance(doc, dict):
        raise Unparsable(f"{filename}: top level is {type(doc).__name__}, not a mapping")
    return doc


def is_reusable_workflow(doc: dict) -> bool:
    """Return True if the workflow declares on: workflow_call."""
    # PyYAML parses a bare `on:` key as the boolean True, so check both spellings.
    triggers = doc.get(True, doc.get("on"))
    return isinstance(triggers, dict) and "workflow_call" in triggers


def normalize_permissions_block(p: object, context: str) -> dict[str, str] | None:
    """Convert raw permissions block to a mapping of scope -> level string ('none', 'read', 'write').

    Returns None if no permissions block was declared (inherits caller/top-level).
    Empty dict {} means all permissions are set to none.
    """
    if p is None:
        return None
    if p == "read-all":
        return {k: "read" for k in sorted(SHORTHAND_KEYS)}
    if p == "write-all":
        return {k: "write" for k in sorted(SHORTHAND_KEYS)}
    if isinstance(p, dict):
        res = {}
        for k, v in p.items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise Unparsable(
                    f"{context}: permission entry {k!r}: {v!r} is not string:string"
                )
            v_norm = v.lower().strip()
            if v_norm not in LEVELS:
                raise Unparsable(
                    f"{context}: unknown permission value {v!r} for key {k!r} "
                    f"(expected one of: {', '.join(sorted(LEVELS))})"
                )
            res[k] = v_norm
        return res

    raise Unparsable(f"{context}: unexpected permissions type: {type(p).__name__}")


def extract_callee_permissions(doc: dict, filename: str) -> dict[str, dict[str, str] | None]:
    """Extract declared permissions for workflow level and each job in a reusable workflow.

    Returns mapping:
      "(workflow)" -> normalized permissions dict or None
      "<job_id>" -> normalized permissions dict or None
    """
    res: dict[str, dict[str, str] | None] = {}
    top_p = normalize_permissions_block(doc.get("permissions"), f"{filename}: top-level permissions")
    res["(workflow)"] = top_p

    jobs = doc.get("jobs")
    if jobs is None or not isinstance(jobs, dict):
        raise Unparsable(f"{filename}: missing or invalid 'jobs' mapping")

    for job_id, job in sorted(jobs.items()):
        if not isinstance(job, dict):
            raise Unparsable(f"{filename}: job '{job_id}' is not a mapping")
        job_p = normalize_permissions_block(job.get("permissions"), f"{filename}: job '{job_id}' permissions")
        res[str(job_id)] = job_p

    return res


def union_of_job_grants(
    base_jobs: dict[str, dict[str, str] | None],
    workflow_p: dict[str, str] | None,
) -> dict[str, str] | None:
    """Return the highest level each base job requests, per permission key.

    A job with no ``permissions:`` block takes the workflow-level block. When
    neither exists the job inherits the caller's whole grant, which this audit
    cannot see, so the union is unknown and ``None`` is returned.
    """
    union: dict[str, str] = {}
    for job_p in base_jobs.values():
        effective = job_p if job_p is not None else workflow_p
        if effective is None:
            return None
        for key, val in effective.items():
            if key not in union or LEVELS[val] > LEVELS[union[key]]:
                union[key] = val
    return union


def compare_target_permissions(
    base_p: dict[str, str] | None,
    head_p: dict[str, str] | None,
    target_name: str,
    path: str,
    verified: frozenset[tuple[str, str, str]] = frozenset(),
) -> list[str]:
    """Compare base vs head permissions for a single target (job or workflow).

    ``verified`` holds this target's (permission, old level, new level) changes
    whose callers all grant them, with ``none`` for a key the base lacks.

    Returns a list of violation messages.
    """
    violations: list[str] = []

    # Case 1: Job had no permissions block, but head added one.
    # Adding an explicit permissions block introduces new required grants on callers.
    if base_p is None and head_p is not None:
        added_keys = [k for k, v in head_p.items() if v != "none"]
        if added_keys:
            violations.append(
                f"{path}: {target_name} gained permissions block requesting: "
                f"{', '.join(f'{k}: {head_p[k]}' for k in sorted(added_keys))}"
            )
        return violations

    # Case 2: Job had permissions block, but head dropped it entirely.
    # Dropping permissions block means it falls back to workflow/caller permissions,
    # which widens access compared to the previous explicit restrictions.
    if base_p is not None and head_p is None:
        violations.append(
            f"{path}: {target_name} dropped its permissions block (reverts to unconstrained inheritance)"
        )
        return violations

    # Case 3: Both are None -> unchanged inheritance.
    if base_p is None and head_p is None:
        return violations

    # Case 4: Both are dicts. Check for added keys and escalated values.
    assert base_p is not None and head_p is not None

    for key, head_val in sorted(head_p.items()):
        if head_val == "none":
            # Explicitly declaring 'none' narrows access and never demands caller grants.
            continue
        if (key, base_p.get(key, "none"), head_val) in verified:
            continue
        if key not in base_p:
            violations.append(
                f"{path}: {target_name} added permission '{key}: {head_val}' (not in base)"
            )
        else:
            base_val = base_p[key]
            head_level = LEVELS[head_val]
            base_level = LEVELS[base_val]
            if head_level > base_level:
                violations.append(
                    f"{path}: {target_name} widened permission '{key}': "
                    f"'{base_val}' -> '{head_val}'"
                )

    return violations


def git_show(ref: str, path: str, cwd: pathlib.Path | None = None) -> str:
    """Read file content at a git ref using git show."""
    try:
        proc = subprocess.run(
            ["git", "show", f"{ref}:{path}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            cwd=cwd,
        )
        return proc.stdout
    except subprocess.CalledProcessError as exc:
        raise FileNotFoundError(f"Failed to read {path} at {ref}: {exc.stderr.strip()}") from exc


def get_git_workflows(ref: str, workflows_dir: str = ".github/workflows", cwd: pathlib.Path | None = None) -> list[str]:
    """List workflow files present at a given git ref, matching discover_workflows rules."""
    try:
        proc = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", ref, workflows_dir],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            cwd=cwd,
        )
        files = []
        target_posix = pathlib.PurePosixPath(workflows_dir).as_posix()
        for line in proc.stdout.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            p = pathlib.PurePosixPath(line)
            # Reuses discover_workflows rules: .yml/.yaml, no dotfiles, direct child of workflows_dir
            if p.suffix in (".yml", ".yaml") and not p.name.startswith(".") and p.parent.as_posix() == target_posix:
                files.append(line)
        return sorted(files)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"Failed to list workflows at ref {ref}: {exc.stderr.strip()}") from exc


def verified_for(
    verified: set[Widening], wf_path: str, job_id: str
) -> frozenset[tuple[str, str, str]]:
    """Return one job's verified changes as (permission, old level, new level)."""
    name = pathlib.PurePosixPath(wf_path).name
    return frozenset(
        (w.permission, w.old, w.new) for w in verified if (w.workflow, w.job) == (name, job_id)
    )


def audit_permissions(
    base_ref: str,
    head_ref: str | None = None,
    workflows_dir: str = ".github/workflows",
    cwd: pathlib.Path | None = None,
    exempt_workflows: list[str] | set[str] | None = None,
    verified: set[Widening] | None = None,
) -> tuple[list[str], int, int, list[str]]:
    """Audit callee permissions between base_ref and head_ref (or working tree).

    Returns:
      (violations, examined_workflows_count, examined_jobs_count, notes)
    """
    base_files = set(get_git_workflows(base_ref, workflows_dir, cwd=cwd))

    if head_ref is not None:
        head_files = set(get_git_workflows(head_ref, workflows_dir, cwd=cwd))
    else:
        # Working tree: use discover_workflows from workflow_discovery.py
        target_dir = (cwd / workflows_dir) if cwd else pathlib.Path(workflows_dir)
        discovered = discover_workflows(target_dir)
        head_files = set(
            (p.relative_to(cwd) if cwd else p).as_posix()
            for p in discovered
        )

    # Detect workflows added or removed since base ref
    common_workflows = sorted(base_files & head_files)
    base_only = sorted(base_files - head_files)
    head_only = sorted(head_files - base_files)

    notes: list[str] = []
    if base_only or head_only:
        # Check if any base_only or head_only files are reusable workflows
        for b in base_only:
            try:
                b_content = git_show(base_ref, b, cwd=cwd)
                if is_reusable_workflow(load_yaml_str(b_content, f"{b}@{base_ref}")):
                    notes.append(
                        f"Notice: reusable workflow '{b}' was removed or renamed since {base_ref}; verify callers by hand."
                    )
            except Exception:
                pass
        for h in head_only:
            try:
                if head_ref is not None:
                    h_content = git_show(head_ref, h, cwd=cwd)
                else:
                    h_content = (cwd / h if cwd else pathlib.Path(h)).read_text(encoding="utf-8")
                if is_reusable_workflow(load_yaml_str(h_content, f"{h}@(head)")):
                    notes.append(
                        f"Notice: reusable workflow '{h}' was added or renamed since {base_ref} (exempt: no callers pinned to {base_ref})."
                    )
            except Exception:
                pass

    exempt_set = set()
    if exempt_workflows:
        for ew in exempt_workflows:
            ew_clean = str(ew).strip()
            if ew_clean:
                exempt_set.add(pathlib.PurePosixPath(ew_clean).as_posix())
                exempt_set.add(pathlib.PurePosixPath(ew_clean).name)

    verified = verified or set()
    all_violations: list[str] = []
    examined_workflows = 0
    examined_jobs = 0

    for wf_path in common_workflows:
        # Load base workflow
        base_content = git_show(base_ref, wf_path, cwd=cwd)
        base_doc = load_yaml_str(base_content, f"{wf_path}@{base_ref}")
        if not is_reusable_workflow(base_doc):
            continue

        # Load head workflow
        if head_ref is not None:
            head_content = git_show(head_ref, wf_path, cwd=cwd)
            head_doc = load_yaml_str(head_content, f"{wf_path}@{head_ref}")
        else:
            file_disk = (cwd / wf_path) if cwd else pathlib.Path(wf_path)
            head_doc = load_workflow(file_disk)

        if not is_reusable_workflow(head_doc):
            continue

        if wf_path in exempt_set or pathlib.PurePosixPath(wf_path).name in exempt_set:
            notes.append(
                f"Notice: reusable workflow '{wf_path}' is exempt from permission widening audit."
            )
            continue

        examined_workflows += 1
        base_perms = extract_callee_permissions(base_doc, f"{wf_path}@{base_ref}")
        head_perms = extract_callee_permissions(head_doc, f"{wf_path}@(head)")

        # Compare workflow-level permissions
        v = compare_target_permissions(
            base_perms.get("(workflow)"),
            head_perms.get("(workflow)"),
            "workflow level",
            wf_path,
            verified_for(verified, wf_path, "(workflow)"),
        )
        all_violations.extend(v)

        # Compare all jobs in head that existed in base
        base_jobs = {k: v for k, v in base_perms.items() if k != "(workflow)"}
        head_jobs = {k: v for k, v in head_perms.items() if k != "(workflow)"}

        base_union = union_of_job_grants(base_jobs, base_perms.get("(workflow)"))

        for job_id, head_p in sorted(head_jobs.items()):
            examined_jobs += 1
            job_verified = verified_for(verified, wf_path, job_id)
            if job_id not in base_jobs:
                # Job added in an existing reusable workflow. Every caller
                # already grants what each base job requests (a skipped job
                # still counts), so a new job within that union needs no new
                # caller grant; compare against it when it is known.
                if head_p is not None and base_union is not None:
                    all_violations.extend(
                        compare_target_permissions(
                            base_union,
                            head_p,
                            f"new job '{job_id}' (against the union of base jobs)",
                            wf_path,
                            job_verified,
                        )
                    )
                elif head_p is not None:
                    added_keys = [k for k, val in head_p.items() if val != "none"]
                    if added_keys:
                        all_violations.append(
                            f"{wf_path}: new job '{job_id}' added with permissions: "
                            f"{', '.join(f'{k}: {head_p[k]}' for k in sorted(added_keys))}"
                        )
            else:
                base_p = base_jobs[job_id]
                if base_p is not None and head_p is not None and base_union is not None:
                    # The same reasoning as for a new job: callers already
                    # grant the union, so an existing job taking a key another
                    # base job requests needs no new caller grant (gha#1365).
                    v = compare_target_permissions(
                        base_union,
                        head_p,
                        f"job '{job_id}' (against the union of base jobs)",
                        wf_path,
                        job_verified,
                    )
                else:
                    v = compare_target_permissions(
                        base_p,
                        head_p,
                        f"job '{job_id}'",
                        wf_path,
                        job_verified,
                    )
                all_violations.extend(v)

    return all_violations, examined_workflows, examined_jobs, notes


def load_verified(path: str | None, head_ref: str | None) -> tuple[set[Widening], list[str]]:
    """Read the verified changes at ``head_ref``, or from the working tree."""
    if path is None:
        return set(), []
    if head_ref is not None:
        content = git_show(head_ref, path)
    else:
        content = pathlib.Path(path).read_text(encoding="utf-8")
    return read_verified(content, path, datetime.datetime.now(datetime.timezone.utc).date())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit callee reusable workflow permissions for added keys or widened levels."
    )
    parser.add_argument(
        "--base-ref",
        required=True,
        help="Base git reference or tag to compare against (e.g. v2 or origin/main).",
    )
    parser.add_argument(
        "--head-ref",
        default=None,
        help="Head git reference (e.g. HEAD or commit SHA). Defaults to inspecting working tree.",
    )
    parser.add_argument(
        "--workflows-dir",
        default=".github/workflows",
        help="Directory containing GitHub Actions workflows (default: .github/workflows).",
    )
    parser.add_argument(
        "--exempt-workflow",
        action="append",
        default=[],
        help="Path or filename of reusable workflow exempt from widening audit (e.g. major version bump).",
    )
    parser.add_argument(
        "--verified-widenings",
        default=None,
        metavar="FILE",
        help="YAML list of changes whose callers all grant them (.github/verified-permission-widenings.yml).",
    )

    args = parser.parse_args(argv)

    workflows_dir_path = pathlib.Path(args.workflows_dir)
    if skip_if_restored(workflows_dir_path, "callee permissions audit"):
        return 0

    try:
        verified, stale_notes = load_verified(args.verified_widenings, args.head_ref)
        violations, w_count, j_count, notes = audit_permissions(
            base_ref=args.base_ref,
            head_ref=args.head_ref,
            workflows_dir=args.workflows_dir,
            exempt_workflows=args.exempt_workflow,
            verified=verified,
        )
    except Exception as exc:
        print(f"::error::Audit failed with error: {exc}", file=sys.stderr)
        return 2

    for note in notes + stale_notes:
        print(f"::notice::{note}")

    if violations:
        print(
            f"::error::Found {len(violations)} permission widening violation(s) "
            f"across callee workflows compared to {args.base_ref}:",
            file=sys.stderr,
        )
        for v in violations:
            print(f"::error::{v}", file=sys.stderr)
        return 1

    target_desc = args.head_ref if args.head_ref else "working tree"
    beyond = f" beyond the {len(verified)} that {args.verified_widenings} lists" if verified else ""
    print(
        f"OK: No permission widenings detected between {args.base_ref} and {target_desc}{beyond} "
        f"(examined {j_count} jobs across {w_count} reusable workflows)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
