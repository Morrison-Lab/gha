#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when a workflow calls a gha reusable workflow without the permissions it needs,
when a public repository's workflow names a self-hosted runner,
or when a report-main-failure caller's workflow list is wrong.

A nested job cannot request more than its caller grants, so a caller that
omits a permission the reusable workflow asks for fails at startup
(``startup_failure``) with no step run and no log. A scheduled caller then
stops silently: lds's weekly preview cleanup did this for a week because its
job lacked ``actions: read`` (Morrison-Lab/lds#1468).

The callee cannot warn from inside, so this check runs in the consumer
repository, reads each ``uses: Morrison-Lab/gha/.github/workflows/<name>@<ref>``
job, fetches that callee at that ref, and compares what the callee's jobs
request (the union, as ``audit_callee_permissions.py`` defines it) with what
the calling job grants. A caller job with no block takes the workflow-level
block; with neither, its grant is the repository default, which this check
cannot see, so that call is reported as unchecked and not as clean.

In a public repository it also reads each job's ``runs-on`` and the ``runs-on``
input a job passes to a reusable workflow, and fails on a self-hosted runner:
a pull request from a fork can run any code there (gha#1167). A caller copied
from a private repository brought ``vars.CI_RUNNER`` along that way
(Morrison-Lab/ai-config#4744).

For a caller of ``report-main-failure.yml`` it compares the listed workflow
names with the repository's workflows (``watched_workflows.py``, gha#3047).

Environment: CCP_WORKFLOWS_DIR (default .github/workflows), CCP_FAIL (default
true), CCP_PUBLIC (true when the repository is public), CCP_WATCH_LISTS (default
true; false for a folder of examples, which are not one repository's workflows),
CCP_GHA_DIR (a local gha checkout to read callees from instead of
fetching them, for tests and offline runs). By default each callee is read at
the ref its caller pins, from one archive of gha at that ref, so a repository
with many callers makes one request per ref and not one per workflow (gha#2935).
Every call's line says where its callee was read from, and setting CCP_GHA_DIR
prints a warning that the pinned refs are ignored.
"""

from __future__ import annotations

import functools
import http.client
import io
import os
import pathlib
import re
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zlib

_SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows" / "scripts"
sys.path[:0] = [str(_SCRIPTS), str(pathlib.Path(__file__).resolve().parent)]

from audit_callee_permissions import (  # noqa: E402
    LEVELS,
    extract_callee_permissions,
    is_reusable_workflow,
    load_yaml_str,
    normalize_permissions_block,
    union_of_job_grants,
)
from watched_workflows import CALLEE as REPORTER, check_watch_list  # noqa: E402
from workflow_discovery import Discovery, Unparsable, require_workflows  # noqa: E402

USES_RE = re.compile(
    r"^Morrison-Lab/gha/\.github/workflows/(?P<name>[^/@]+\.ya?ml)@(?P<ref>.+)$",
    re.IGNORECASE,
)
# The labels GitHub gives its own runners, such as ubuntu-24.04-arm.
HOSTED_RE = re.compile(r"^(ubuntu|windows|macos)-(latest|slim|[0-9])[\w.-]*$", re.IGNORECASE)
# What marks a self-hosted runner inside a ${{ }} expression, whose value is
# not known here: the label itself, or the variable that holds a private
# repository's label.
SELF_HOSTED_RE = re.compile(r"\bself-hosted\b|\bvars\.CI_RUNNER\w*", re.IGNORECASE)
# An expression that tests the repository's visibility already keeps a public
# repository off that runner, as gha's own workflows do.
GUARD_RE = re.compile(r"\brepository\.(private|visibility)\b")
ARCHIVE_URL = "https://codeload.github.com/Morrison-Lab/gha/tar.gz/{ref}"
# A workflow's path in that archive, below the one directory that holds the tree.
MEMBER_RE = re.compile(r"^[^/]+/\.github/workflows/(?P<name>[^/]+\.ya?ml)$")
# Seconds to wait before each retry of a failed download.
RETRY_DELAYS = (2, 5, 15)
# A response cut off part way can raise an HTTPException, which is not an OSError,
# or leave an archive that ends early.
DOWNLOAD_ERRORS = (OSError, http.client.HTTPException, EOFError, tarfile.TarError, zlib.error)


def is_transient(err: Exception) -> bool:
    """Whether a failed download may succeed if tried again.

    An HTTP status counts only when it is a 429 or a 5xx: a 404 means that the
    ref is wrong. An address that cannot be requested at
    all, such as one with a space in the ref, does not count either.
    """
    if isinstance(err, urllib.error.HTTPError):
        return err.code == 429 or err.code >= 500
    return not isinstance(err, http.client.InvalidURL)


def read_archive(url: str) -> dict[str, str]:
    """Return the text of each workflow in the archive at ``url``, in one attempt.

    The archive is read in memory, and nothing in it is written to disk.
    """
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
        data = resp.read()
    texts = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            match = MEMBER_RE.match(member.name)
            if match and member.isfile():
                texts[match["name"]] = archive.extractfile(member).read().decode("utf-8")
    return texts


@functools.cache
def download(url: str) -> dict[str, str]:
    """Return the workflows in the archive at ``url``, retrying a transient failure.

    Cached, so every job that calls gha at the same ref shares one download.
    """
    for delay in RETRY_DELAYS:
        try:
            return read_archive(url)
        except DOWNLOAD_ERRORS as err:
            if not is_transient(err):
                raise
            print(f"Could not download {url} ({err}); trying again in {delay} s.")
        time.sleep(delay)
    return read_archive(url)


def fetch_callee(name: str, ref: str, gha_dir: str | None) -> str:
    """Return the callee's text at ``ref``, from a local checkout or the web."""
    if gha_dir:
        return (pathlib.Path(gha_dir) / ".github" / "workflows" / name).read_text()
    texts = download(ARCHIVE_URL.format(ref=ref))
    if name not in texts:
        raise FileNotFoundError(f"gha has no workflow {name} at {ref}")
    return texts[name]


def source_label(ref: str, gha_dir: str | None) -> str:
    """Say where a callee was read from, so an override cannot pass unnoticed."""
    if gha_dir:
        return f"local checkout {gha_dir}, ignoring the pinned ref {ref}"
    return f"gha at {ref}"


def required_grants(callee_text: str, name: str) -> dict[str, str] | None:
    """The union of what the callee's jobs request, or None when unknown."""
    doc = load_yaml_str(callee_text, name)
    if not is_reusable_workflow(doc):
        raise Unparsable(f"{name}: not a reusable workflow (no on: workflow_call)")
    declared = extract_callee_permissions(doc, name)
    workflow_p = declared.pop("(workflow)")
    return union_of_job_grants(declared, workflow_p)


def missing_grants(required: dict[str, str], granted: dict[str, str]) -> list[str]:
    """Permissions the callee requests above what the caller grants."""
    return [
        f"{key}: {level}"
        for key, level in sorted(required.items())
        if LEVELS[level] > LEVELS[granted.get(key, "none")]
    ]


def self_hosted(runs_on) -> list[str]:
    """The self-hosted runners a ``runs-on`` value names, as the text that names them."""
    if isinstance(runs_on, dict):
        runs_on = runs_on.get("labels")
    found = []
    for label in runs_on if isinstance(runs_on, list) else [runs_on]:
        if not isinstance(label, str) or not label.strip():
            continue
        if "${{" not in label:
            if not HOSTED_RE.match(label.strip()):
                found.append(label.strip())
        elif not GUARD_RE.search(label):
            found += [m.group(0) for m in SELF_HOSTED_RE.finditer(label)]
    return found


def check_runners(path: pathlib.Path):
    """Yield an error line for each job in one workflow that names a self-hosted runner."""
    jobs = load_yaml_str(path.read_text(), str(path)).get("jobs")
    for job_id, job in sorted((jobs if isinstance(jobs, dict) else {}).items()):
        if not isinstance(job, dict):
            continue
        inputs = job.get("with") if isinstance(job.get("with"), dict) else {}
        for runner in self_hosted(job.get("runs-on")) + self_hosted(inputs.get("runs-on")):
            yield (
                f"{path}: job '{job_id}' names the self-hosted runner '{runner}' in a public "
                "repository, where a pull request from a fork can run any code on it. "
                "Drop the runs-on line, or use a GitHub-hosted label such as ubuntu-latest.")


def check_workflow(path: pathlib.Path, gha_dir: str | None):
    """Yield (kind, line) for each gha call in one caller workflow."""
    doc = load_yaml_str(path.read_text(), str(path))
    workflow_p = normalize_permissions_block(doc.get("permissions"), f"{path}: permissions")
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict):
        raise Unparsable(f"{path}: missing or invalid 'jobs' mapping")
    for job_id, job in sorted(jobs.items()):
        uses = job.get("uses") if isinstance(job, dict) else None
        match = USES_RE.match(uses) if isinstance(uses, str) else None
        if not match:
            continue
        name, ref = match["name"], match["ref"]
        job_p = normalize_permissions_block(job.get("permissions"), f"{path}: job '{job_id}'")
        granted = job_p if job_p is not None else workflow_p
        required = required_grants(fetch_callee(name, ref, gha_dir), name)
        where = f"{path}: job '{job_id}' calls {name}@{ref} (read from {source_label(ref, gha_dir)})"
        if granted is None:
            yield "unchecked", f"{where}: no permissions block at job or workflow level, so the grant is the repository default"
        elif required is None:
            yield "unchecked", f"{where}: the callee has a job with no permissions block, so what it needs is unknown"
        else:
            gaps = missing_grants(required, granted)
            if gaps:
                yield "missing", f"{where}: caller does not grant {', '.join(gaps)}"
            else:
                yield "ok", where


def calls_reporter(doc: dict) -> bool:
    """Whether a workflow has a job that calls gha's report-main-failure.yml."""
    jobs = doc.get("jobs")
    for job in (jobs if isinstance(jobs, dict) else {}).values():
        uses = job.get("uses") if isinstance(job, dict) else None
        match = USES_RE.match(uses) if isinstance(uses, str) else None
        if match and match["name"] == REPORTER:
            return True
    return False


def check_watch_lists(paths: list[pathlib.Path]) -> list[str]:
    """Return an error line for each mistake in a report-main-failure caller's list."""
    texts = {str(path): path.read_text() for path in paths}
    docs = {path: load_yaml_str(text, path) for path, text in texts.items()}
    lines = []
    for path, doc in docs.items():
        if calls_reporter(doc):
            lines += check_watch_list(path, texts[path], docs)
    return lines


def main() -> int:
    workflows_dir = pathlib.Path(os.environ.get("CCP_WORKFLOWS_DIR", ".github/workflows"))
    fail = os.environ.get("CCP_FAIL", "true").lower() in ("true", "1", "yes")
    gha_dir = os.environ.get("CCP_GHA_DIR") or None
    public = os.environ.get("CCP_PUBLIC", "false").lower() == "true"
    watch_lists = os.environ.get("CCP_WATCH_LISTS", "true").lower() == "true"
    counts = {"ok": 0, "unchecked": 0, "missing": 0}
    runners = 0
    if gha_dir:
        print(
            f"::warning::CCP_GHA_DIR={gha_dir} is set, so callees are read from that checkout "
            "and not at the refs the callers pin. The result may not match what runs."
        )
    try:
        paths = require_workflows(workflows_dir)
        watch = check_watch_lists(paths) if watch_lists else []
        for line in watch:
            print(f"::error::{line}", file=sys.stderr)
        for path in paths:
            for line in check_runners(path) if public else ():
                runners += 1
                print(f"::error::{line}", file=sys.stderr)
            for kind, line in check_workflow(path, gha_dir):
                counts[kind] += 1
                if kind == "missing":
                    print(f"::error::{line}", file=sys.stderr)
                elif kind == "unchecked":
                    print(f"::warning::{line}")
                else:
                    print(line)
    except (Discovery, Unparsable, *DOWNLOAD_ERRORS) as exc:
        print(f"::error::check-caller-permissions could not finish: {exc}", file=sys.stderr)
        return 2
    print(
        f"Examined {sum(counts.values())} call(s) of gha reusable workflows: "
        f"{counts['ok']} ok, {counts['missing']} missing a grant, {counts['unchecked']} unchecked."
    )
    print(
        f"Self-hosted runners named: {runners}." if public
        else "Runner labels not checked: the repository is not known to be public."
    )
    print(
        f"Mistakes in a report-main-failure workflow list: {len(watch)}." if watch_lists
        else "Lists of watched workflows not checked: CCP_WATCH_LISTS is false."
    )
    return 1 if (counts["missing"] or runners or watch) and fail else 0


if __name__ == "__main__":
    sys.exit(main())
