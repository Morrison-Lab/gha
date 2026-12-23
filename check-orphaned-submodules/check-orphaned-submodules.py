#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail when a tracked submodule has no entry in .gitmodules (gha#2671).

Git records a submodule as a tree entry of mode 160000 (a gitlink).  Its URL is
in `.gitmodules`.  When the entry there is missing, the submodule is orphaned:
`git submodule update` and a checkout with `submodules: true` stop with "No url
found for submodule path", and a clone holds an empty folder.  That is what
`git add` leaves after it adds a folder that is itself a clone.

It reads the index, not the diff, since an old orphan breaks a checkout as much
as a new one.

Env vars: ORPHSUB_TARGET (the repository) and ORPHSUB_FAIL (only an explicit
`false` warns instead of failing).
"""

import os
import subprocess
import sys

GITLINK_MODE = "160000"


def git(target, *args):
    """Return the finished git command, run in `target`."""
    return subprocess.run(["git", "-C", target, *args], capture_output=True, check=False)


def gitlinks(target):
    """Return the path of every submodule the index records."""
    listed = git(target, "ls-files", "-s", "-z")
    if listed.returncode:
        sys.exit(f"::error::check-orphaned-submodules: {listed.stderr.decode(errors='replace')}")
    paths = set()
    for entry in listed.stdout.split(b"\0"):
        info, _, path = entry.partition(b"\t")
        if info.startswith(GITLINK_MODE.encode()):
            paths.add(os.fsdecode(path))
    return sorted(paths)


def configured_urls(target):
    """Return {submodule path: whether it has a URL} from the index's .gitmodules."""
    if not git(target, "ls-files", "--", ".gitmodules").stdout:
        return {}
    read = git(target, "config", "--blob", ":.gitmodules", "-z", "--list")
    if read.returncode:
        reason = read.stderr.decode(errors="replace").strip()
        sys.exit(f"::error file=.gitmodules::check-orphaned-submodules: cannot read it: {reason}")
    paths, urls = {}, set()
    for entry in read.stdout.split(b"\0"):
        # `submodule.<name>.path`, and the name can hold dots of its own.
        key, _, value = entry.partition(b"\n")
        name, _, field = key.rpartition(b".")
        if name.startswith(b"submodule.") and field == b"path":
            # As written: git does not match "lib/" with the submodule at "lib".
            paths[name] = os.fsdecode(value)
        elif name.startswith(b"submodule.") and field == b"url" and value:
            urls.add(name)
    return {path: name in urls for name, path in paths.items()}


def escape(text):
    """Escape `text` for a property of a workflow command (gha#1931)."""
    for char, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A"), (":", "%3A"), (",", "%2C")):
        text = text.replace(char, code)
    return text


def main():
    target = os.environ.get("ORPHSUB_TARGET") or "."
    fail = os.environ.get("ORPHSUB_FAIL", "true").strip().lower() != "false"
    level = "error" if fail else "warning"
    links = gitlinks(target)
    urls = configured_urls(target)
    found = 0
    for path in links:
        if urls.get(path):
            continue
        found += 1
        lack = "has no url" if path in urls else "is not listed"
        print(
            f"::{level} file={escape(path)}::Submodule {escape(path)} {lack} in .gitmodules, "
            "so a checkout with submodules stops there. Add its path and url to .gitmodules, "
            "or, if it should not be a submodule, take it out with git rm --cached."
        )
    print(f"Examined {len(links)} submodule(s); {found} orphaned.")
    return 1 if found and fail else 0


if __name__ == "__main__":
    sys.exit(main())
