# check-one-function-per-file: allow-multiple
"""
The repository as it was at the merge base, for a check that reads whole pages.

A check whose finding can appear on a line no diff touches (an example left
behind when the theorem before it moves to another page) reads the site twice,
at HEAD and at the merge base, and reports what only HEAD has.
``check-forward-crossrefs`` and ``check-example-placement`` do.
"""

import os
import subprocess
from pathlib import Path
from typing import List, Optional

import diffscope


def base_paths(base_ref: str) -> Optional[List[str]]:
    """The files at the merge base of `base_ref` and HEAD, relative to the current directory."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    return diffscope.git_paths(["ls-tree", "-r", "--name-only", base.strip()])


def base_snapshot(base_ref: str, dest: Path) -> Optional[Path]:
    """Write the tree at the merge base of `base_ref` and HEAD into `dest`.

    Returns the directory in `dest` that matches the current directory, or
    None when the merge base or its tree cannot be read.

    The tree is read with ``git ls-tree`` and ``git cat-file`` rather than
    ``git archive``, which leaves out paths marked ``export-ignore`` while the
    HEAD side reads every file. A symlink that points inside the tree is
    written as it is, and an absolute one into the tree is rewritten to the
    same path in `dest`. One that points outside the tree is linked to its
    own target, resolved from the checkout, so each end reads the content its
    own link names; when that target is missing or inside the checkout, the
    base link is left out rather than reading HEAD's content.
    A submodule is a gitlink with no files, so each one is linked to the
    current checkout's copy, which is what an include into it reads at HEAD,
    while the checkout still has a submodule there; a submodule the PR
    replaced with ordinary files is left out.
    """
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    top = diffscope.run_git(["rev-parse", "--show-toplevel"])
    if not base or not base.strip() or not top:
        return None
    listing = subprocess.run(["git", "ls-tree", "-r", "-z", "--full-tree", base.strip()],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if listing.returncode != 0:
        return None
    entries = []
    for entry in listing.stdout.split(b"\0"):
        if not entry:
            continue
        meta, _, raw = entry.partition(b"\t")
        mode, kind, sha = meta.decode().split()
        entries.append((mode, kind, sha, os.fsdecode(raw)))
    blobs = [e for e in entries if e[1] == "blob"]
    batch = subprocess.run(["git", "cat-file", "--batch"],
                           input="".join(f"{e[2]}\n" for e in blobs).encode(),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if batch.returncode != 0:
        return None
    out, pos = batch.stdout, 0
    root = dest.resolve()
    checkout = Path(top.strip()).resolve()
    for mode, _, _, path in blobs:
        end = out.index(b"\n", pos)
        size = int(out[pos:end].split()[2])
        data = out[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            link = os.fsdecode(data)
            if not os.path.isabs(link):
                if (target.parent / link).resolve().is_relative_to(root):
                    target.symlink_to(link)
                    continue
                own = ((checkout / path).parent / link).resolve()
            else:
                own = Path(link).resolve()
                if own.is_relative_to(checkout):
                    inside = dest / own.relative_to(checkout)
                    target.symlink_to(os.path.relpath(inside, target.parent))
                    continue
            if own.exists() and not own.is_relative_to(checkout):
                target.symlink_to(own)
        else:
            target.write_bytes(data)
    for mode, _, _, path in entries:
        here = Path(top.strip()) / path
        if mode == "160000" and (here / ".git").exists():
            there = dest / path
            there.parent.mkdir(parents=True, exist_ok=True)
            there.symlink_to(here, target_is_directory=True)
    prefix = diffscope.run_git(["rev-parse", "--show-prefix"]) or ""
    return dest / prefix.strip()
