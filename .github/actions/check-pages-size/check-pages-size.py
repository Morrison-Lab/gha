#!/usr/bin/env python3
"""Fail when the gh-pages tree is too large for GitHub Pages to build.

GitHub's own "pages build and deployment" run uploads the whole branch as one
artifact, and stops with "No space left on device" when the branch is too big
for its machine. The deploy that pushed the branch still reports success, so
the only sign is a site that returns 404 (gha#2240).

The size comes from GitHub's git trees endpoint, which lists every file with
its size, so nothing is downloaded.

Settings (environment variables):

- ``CPZ_MAX_MB``: the budget in megabytes (1 MB = 1,000,000 bytes). 0 is off.
- ``CPZ_REPLACE_PATH``: a directory of the branch that is about to be replaced,
  such as ``pr-preview/pr-12``. Its present size is not counted.
- ``CPZ_WITH_DIR``: the local directory that will replace it. Its size is.
- ``GITHUB_REPOSITORY``, and ``GH_TOKEN`` for the ``gh`` command.

Exit status: 0 within the budget, or when the size could not be read (with a
warning, since a failed read says nothing about the site), 1 over the budget,
and 2 for a setting that makes no sense.
"""

import collections
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Counter, Optional

MB = 1_000_000


class ReadError(Exception):
    """GitHub's answer could not be used."""


class NotFound(ReadError):
    """There is no such branch or tree."""


def get_tree(repo: str, ref: str, recursive: bool) -> dict:
    """GitHub's listing of one tree. Raises ReadError when there is none."""
    path = f"repos/{repo}/git/trees/{ref}" + ("?recursive=1" if recursive else "")
    run = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if run.returncode != 0:
        reason = run.stderr.strip() or f"gh api {path} failed"
        raise (NotFound if "HTTP 404" in reason else ReadError)(reason)
    try:
        answer = json.loads(run.stdout)
        answer["tree"], answer["truncated"]
    except (ValueError, KeyError, TypeError) as error:
        raise ReadError(f"unexpected answer for {path}: {error!r}") from error
    return answer


def file_sizes(repo: str, ref: str, prefix: str = "") -> Counter[str]:
    """The size in bytes of every file under a tree, by path.

    GitHub cuts a recursive listing short past a limit. Such a tree is listed
    one level at a time instead.
    """
    sizes: Counter[str] = collections.Counter()
    listing = get_tree(repo, ref, recursive=True)
    truncated = listing["truncated"]
    if truncated:
        listing = get_tree(repo, ref, recursive=False)
        if listing["truncated"]:
            raise ReadError(f"GitHub cannot list {prefix or 'the branch'} in full")
    for entry in listing["tree"]:
        path = prefix + entry["path"]
        if entry["type"] == "blob":
            sizes[path] = entry["size"]
        elif entry["type"] == "tree" and truncated:
            sizes.update(file_sizes(repo, entry["sha"], path + "/"))
    return sizes


def area(path: str) -> str:
    """The part of the branch a file counts toward: one preview, or the site."""
    parts = path.split("/")
    if parts[0] == "pr-preview" and len(parts) > 2:
        return "/".join(parts[:2])
    return "the main site"


def local_size(directory: str) -> int:
    """The size in bytes of the files under a local directory."""
    return sum(p.stat().st_size for p in Path(directory).rglob("*")
               if p.is_file() and not p.is_symlink())


def areas_after(sizes: Counter[str], replace: str, with_dir: str) -> Counter[str]:
    """Bytes per area once ``with_dir`` has taken the place of ``replace``."""
    areas: Counter[str] = collections.Counter()
    for path, size in sizes.items():
        if not (replace and path.startswith(replace + "/")):
            areas[area(path)] += size
    if with_dir:
        areas[replace or "the main site"] += local_size(with_dir)
    return areas


def report(areas: Counter[str], limit: int, verb: str) -> Optional[str]:
    """The error message when the areas are over the budget, else None."""
    total = sum(areas.values())
    if total <= limit * MB:
        return None
    largest = ", ".join(f"{name} ({size // MB} MB)"
                        for name, size in areas.most_common(5))
    return (f"gh-pages {verb} {total // MB} MB, over the {limit} MB budget. "
            "Past about 7,400 MB GitHub's own Pages build has failed with 'No "
            "space left on device', and then no page of the site updates. "
            f"Largest parts: {largest}. Fix: run cleanup-pr-previews.yml to "
            "remove the previews of closed pull requests, then re-run this "
            "job, or raise max-site-mb.")


def main() -> int:
    raw = os.environ.get("CPZ_MAX_MB", "").strip()
    if not raw.isdigit():
        print(f"::error::max-site-mb must be a whole number of megabytes, not '{raw}'.")
        return 2
    limit = int(raw)
    if limit == 0:
        print("The gh-pages size budget is off.")
        return 0
    replace = os.environ.get("CPZ_REPLACE_PATH", "").strip("/ ")
    with_dir = os.environ.get("CPZ_WITH_DIR", "").strip()
    if with_dir and not os.path.isdir(with_dir):
        print(f"::error::There is no directory '{with_dir}' to measure.")
        return 2
    try:
        sizes = file_sizes(os.environ["GITHUB_REPOSITORY"], "gh-pages")
    except NotFound:
        sizes = collections.Counter()  # the first deploy creates the branch
    except ReadError as error:
        reason = " ".join(str(error).split())
        print(f"::warning::The size of gh-pages was not checked: {reason}")
        return 0
    areas = areas_after(sizes, replace, with_dir)
    message = report(areas, limit, "would hold" if with_dir else "holds")
    if message:
        print(f"::error::{message}")
        return 1
    print(f"gh-pages holds {sum(areas.values()) // MB} MB in {len(areas)} "
          f"part(s), within the {limit} MB budget.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
