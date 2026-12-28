#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Drop from a staged preview every page that matches the published site.

Why this exists
---------------
A preview is a full copy of the site, so a branch holding many previews grows
by the site's size with each one. Morrison-Lab/lds's gh-pages held 19 previews
of about 287 MB each beside its 287 MB main site, past GitHub Pages' 1 GB site
limit, and its deploys hit Pages' 10-minute timeout (gha#2307). Almost every
page in a preview is the main site's page, so this script keeps only the
pages the PR changes, plus every non-page file (`site_libs/`, `search.json`,
data and images), which the kept pages load by relative path.

A link from a kept page to a dropped one lands on the preview's missing path.
The caller's root `404.html` must send such a path to the same page on the main
site, or the reader sees a 404.

What counts as unchanged
------------------------
An HTML page is unchanged when the deployed branch holds a page at the same
path whose text matches after normalization: the built-in volatile patterns of
`_preview_substrate.py` (htmlwidget ids, build stamps), the caller's
`NORMALIZE_PATTERNS`, and the lines of each `<style>` block sorted, because
`coatless-quarto/custom-callout` writes its rules in a different order on each
render (gha#2307). A page whose bytes match is unchanged with no read of the
published copy.

With a page, the script drops:

- each sibling with the same stem and another extension (`page.md`) whose
  bytes match the published copy, since it is the same page in another format;
- the page's `<stem>_files/` directory, when no kept page names it.

`KEEP` pages are never dropped (default `index.html`): the preview comment
links the preview's home page, and lds's `404.html` reads it to tell a live
preview from a removed one. A page whose HTML stays the same while a data file it
fetches changes belongs there too, or the reader lands on the main site's page,
which reads the main site's data (gha#2475).

Every doubt keeps the page. A missing deployed branch prunes nothing, and a git
failure prunes nothing with a notice rather than failing the preview, since a
large preview is better than none.

The deployed branch is fetched with no file contents (`--filter=blob:none`):
on lds it holds about 5.8 GB. Only the published pages whose bytes differ from
the rendered ones are then fetched, in one request.

Environment variables
---------------------
SITE_DIR           : the staged site to prune. Required.
REPO_DIR           : the git repository to fetch into (default: `.`).
DEPLOYED_REMOTE    : remote holding the published site (default: `origin`).
DEPLOYED_BRANCH    : branch on that remote (default: `gh-pages`).
DEPLOYED_SUBDIR    : path prefix of the site root on that branch (default: '').
NORMALIZE_PATTERNS : newline-separated extra regexes blanked before comparing.
KEEP               : space-separated site-relative pages never dropped
                     (default: `index.html`).
DROPPED_LIST       : a file to write the dropped pages and siblings to, one
                     site-relative path a line, sorted. It is written on
                     every run, empty when nothing was dropped, so a later
                     check can tell a page left out on purpose from one that
                     was never rendered. Empty (the default) writes no list.
GITHUB_OUTPUT      : receives `pruned-pages` and `kept-pages` (counts) and
                     `status` (`pruned` or `skipped`).
"""

import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from _preview_substrate import GitError, compile_patterns, normalize, run_git
from _workflow_annotations import annotate

STYLE_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.S | re.I)
LOCAL_REF = "refs/gha-preview-prune/deployed"


def sort_style_blocks(text):
    """Sort the lines inside each `<style>` block, so rule order does not count."""

    def sort_block(match):
        lines = sorted(match.group(2).split("\n"))
        return match.group(1) + "\n".join(lines) + match.group(3)

    return STYLE_RE.sub(sort_block, text)


def comparable(raw, patterns):
    """The text two pages are compared by, or None when it is not UTF-8."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return normalize(sort_style_blocks(text), patterns)


def hash_object(repo_dir, path):
    # `--no-filters`: the caller's `.gitattributes` must not convert the bytes,
    # since the deployed blob holds them as written.
    return run_git(["hash-object", "--no-filters", "--", str(path)], repo_dir).decode().strip()


def fetch_deployed_tree(repo_dir, remote, branch):
    """Fetch the deployed branch's tree without file contents; None if absent."""
    listing = run_git(["ls-remote", "--heads", remote, f"refs/heads/{branch}"], repo_dir)
    if not listing.strip():
        return None
    run_git(
        [
            "fetch",
            "--no-tags",
            "--depth=1",
            "--filter=blob:none",
            remote,
            f"+refs/heads/{branch}:{LOCAL_REF}",
        ],
        repo_dir,
    )
    return LOCAL_REF


def deployed_blobs(repo_dir, ref, prefix):
    """Map each site-relative path on the deployed branch to its blob id."""
    args = ["ls-tree", "-r", "-z", ref]
    if prefix:
        args += ["--", f"{prefix}/"]
    blobs = {}
    for entry in run_git(args, repo_dir).decode("utf-8", "replace").split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        kind, oid = meta.split()[1:3]
        if kind != "blob":
            continue
        if prefix:
            path = path[len(prefix) + 1:]
        if path.startswith("pr-preview/"):
            continue
        blobs[path] = oid
    return blobs


def missing_objects(repo_dir, oids):
    """The ids among `oids` that are not in the local object store.

    `--missing=print` lists an absent object instead of fetching it, which a
    plain `cat-file` in a partial clone would do one object at a time.
    """
    if not oids:
        return set()
    result = subprocess.run(
        ["git", "rev-list", "--objects", "--no-walk", "--missing=print", "--stdin"],
        cwd=repo_dir,
        input="\n".join(sorted(oids)).encode(),
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        # An object that is absent can also stop rev-list outright on an old git;
        # then fetch them all, which is correct and only slower.
        return set(oids)
    absent = set()
    for line in result.stdout.decode().splitlines():
        if line.startswith("?"):
            absent.add(line[1:].strip())
    return absent


def fetch_blobs(repo_dir, remote, oids):
    """Fetch the blobs a partial clone lacks, in one request."""
    absent = sorted(missing_objects(repo_dir, oids))
    if not absent:
        return
    result = subprocess.run(
        [
            "git",
            "-c",
            "fetch.negotiationAlgorithm=noop",
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--recurse-submodules=no",
            "--filter=blob:none",
            "--stdin",
            remote,
        ],
        cwd=repo_dir,
        input="\n".join(absent).encode(),
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"fetching {len(absent)} published page(s) failed: {stderr}")


def read_blob(repo_dir, oid):
    return run_git(["cat-file", "blob", oid], repo_dir)


def unchanged_pages(repo_dir, remote, site_dir, published, keep, patterns):
    """Site-relative paths of the rendered pages that match the published site."""
    pages = sorted(
        path.relative_to(site_dir).as_posix()
        for path in site_dir.rglob("*.html")
        if path.is_file()
    )
    same = []
    to_read = {}
    for page in pages:
        oid = published.get(page)
        if page in keep or oid is None:
            continue
        if hash_object(repo_dir, site_dir / page) == oid:
            same.append(page)
        else:
            to_read[page] = oid
    fetch_blobs(repo_dir, remote, set(to_read.values()))
    for page, oid in to_read.items():
        rendered = comparable((site_dir / page).read_bytes(), patterns)
        if rendered is not None and rendered == comparable(read_blob(repo_dir, oid), patterns):
            same.append(page)
    return sorted(same), len(pages)


def matching_siblings(repo_dir, site_dir, page, published):
    """Same-stem files beside `page` whose bytes match the published copy."""
    path = site_dir / page
    siblings = []
    for sibling in path.parent.glob(f"{path.stem}.*"):
        relative = sibling.relative_to(site_dir).as_posix()
        if relative == page or not sibling.is_file() or relative not in published:
            continue
        if hash_object(repo_dir, sibling) == published[relative]:
            siblings.append(sibling)
    return siblings


def remove_pages(repo_dir, site_dir, pages, published):
    """Delete the pages, their matching siblings and their unreferenced `_files/`.

    Returns the site-relative paths of the deleted pages and siblings.
    """
    dropped = list(pages)
    for page in pages:
        for sibling in matching_siblings(repo_dir, site_dir, page, published):
            sibling.unlink()
            dropped.append(sibling.relative_to(site_dir).as_posix())
        (site_dir / page).unlink()

    kept_text = "\n".join(
        path.read_text(encoding="utf-8", errors="replace")
        for path in site_dir.rglob("*.html")
        if path.is_file()
    )
    for page in pages:
        path = site_dir / page
        files_dir = path.parent / f"{path.stem}_files"
        if files_dir.is_dir() and f"{files_dir.name}/" not in kept_text:
            shutil.rmtree(files_dir)
    return sorted(dropped)


def write_dropped_list(dropped):
    """Write the dropped paths to the DROPPED_LIST file, when one is named."""
    name = os.getenv("DROPPED_LIST", "").strip()
    if name:
        Path(name).write_text("".join(f"{path}\n" for path in dropped), encoding="utf-8")


def write_outputs(values):
    """Append the step outputs in the delimiter form, as the sibling scripts do."""
    output_file = os.getenv("GITHUB_OUTPUT")
    if not output_file:
        return
    delimiter = f"gha-eof-{uuid.uuid4().hex}"
    with open(output_file, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")


def prune(site_dir, repo_dir, remote, branch, subdir, keep, patterns):
    """Return (status, pruned count, kept count, dropped paths)."""
    ref = fetch_deployed_tree(repo_dir, remote, branch)
    if ref is None:
        print(f"Branch {branch!r} is not on {remote!r}; nothing published to compare with, so every page stays.")
        return "skipped", 0, 0, []
    published = deployed_blobs(repo_dir, ref, subdir.strip("/"))
    same, total = unchanged_pages(repo_dir, remote, site_dir, published, keep, patterns)
    for page in sorted(keep):
        if not (site_dir / page).is_file():
            print(f"  listed to keep, but not in the site: {page}")
    for page in same:
        print(f"  unchanged, dropped: {page}")
    dropped = remove_pages(repo_dir, site_dir, same, published)
    print(f"Dropped {len(same)} of {total} page(s) that match {branch!r}; {total - len(same)} kept.")
    return "pruned", len(same), total - len(same), dropped


def main():
    site_raw = os.getenv("SITE_DIR", "").strip()
    if not site_raw or not Path(site_raw).is_dir():
        print(annotate("error", f"SITE_DIR {site_raw!r} is not a directory"), file=sys.stderr)
        return 1
    extra = [line.strip() for line in os.getenv("NORMALIZE_PATTERNS", "").splitlines() if line.strip()]
    try:
        status, pruned, kept, dropped = prune(
            site_dir=Path(site_raw).resolve(),
            repo_dir=os.getenv("REPO_DIR", ".") or ".",
            remote=os.getenv("DEPLOYED_REMOTE", "").strip() or "origin",
            branch=os.getenv("DEPLOYED_BRANCH", "").strip() or "gh-pages",
            subdir=os.getenv("DEPLOYED_SUBDIR", ""),
            keep=set((os.getenv("KEEP") or "index.html").split()),
            patterns=compile_patterns(extra),
        )
    except GitError as error:
        print(annotate("notice", f"Kept every page in the preview: {error}"))
        status, pruned, kept, dropped = "skipped", 0, 0, []
    write_dropped_list(dropped)
    write_outputs({"status": status, "pruned-pages": pruned, "kept-pages": kept})
    return 0


if __name__ == "__main__":
    sys.exit(main())
