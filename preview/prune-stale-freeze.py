#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Drop the frozen results a restored `_freeze` cache holds for changed pages.

Why this exists
---------------
`freeze: auto` decides whether a page's frozen results are stale by hashing
the page's own source file only. A page that pulls in a subfile through
`{{< include >}}`, or reads a data file or sourced script, keeps serving its
old results when only that dependency changes. Repositories worked around it
with the `clear freezer` label, which throws away the whole cache and
re-executes every page, so a one-line edit to a subfile cost a full render.

This script makes the cache safe to keep. The restored cache's key names the
commit it was rendered from (`quarto-freezer-<os>-<lock>-<sha>-<attempt>`), so
the script diffs that commit's tree against `HEAD` and removes the frozen
results of each page that changed, along with every page that:

- includes a changed file, directly or through another include; or
- mentions the name of a changed file that is not itself a page, anywhere in
  its own source or its includes, which catches `read.csv("data/x.csv")`,
  `source("R/f.R")` and the like. A script that mentions a changed file
  counts as changed too, however long the chain: a page that names
  `use-torch.R` is stale when only the `import_torch.py` that script runs
  has changed (Morrison-Lab/dds#76). `SCRIPT_SUFFIXES` in `_named_files.py`
  lists what counts as a script; or
- embeds a changed page or notebook, or reads one in code, as
  `readLines("NEWS.md")` does, itself or through a script it names or a module
  it imports (gha#2629);
  a link to it or its name in prose doesn't count, since that shows none of
  its content; or
- is declared in `PAGE_DEPENDENCIES` as reading a changed file, for a file
  no other rule can see, such as one read with `knitr::knit_child()` from a
  path built at render time (gha#2541).

A mention needs the file name, except that `import helper` counts as naming
`helper.py`. A module named only in a string or a command, such as
`runpy.run_module("helper")` or `python -m helper`, is not followed.

Matching names over-matches on purpose: an unneeded re-execution costs
seconds, and a missed one publishes stale output.

Every failure degrades toward re-executing more, never less. When the key
names no commit, or that commit cannot be fetched, the whole `_freeze`
directory is removed and the render starts clean, as it would with no cache.
The same happens when the script itself fails: a later step may save
`_freeze` under the new commit's key even though the run failed, and an unpruned
copy saved that way would look up to date from then on (gha#2331).

Environment variables
---------------------
PROJECT_DIR : the Quarto project directory (default: `.`).
FREEZE_DIR  : the freezer to prune (default: `<PROJECT_DIR>/_freeze`).
MATCHED_KEY : the key `actions/cache/restore` actually restored
              (its `cache-matched-key` output). Empty means nothing was
              restored, and the script does nothing.
PAGE_DEPENDENCIES : newline-separated `<glob> <page>` pairs, as
              `plan-incremental-render.py` reads them: the glob is matched
              against the repo-relative path, and the page is relative to
              PROJECT_DIR. A malformed line fails the script, which then
              removes the whole freeze.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from _named_files import SCRIPT_SUFFIXES, list_named_candidates, with_named_files
from _page_dependencies import declared_pages, page_dependencies

KEY_SHA_RE = re.compile(r"-([0-9a-f]{40})-\d+$")

# {{< include path >}}, with the path bare or in either kind of quotes.
INCLUDE_RE = re.compile(
    r"""\{\{<\s*include\s+(?:"([^"]+)"|'([^']+)'|([^"'>\s]+))\s*>\}\}"""
)

PAGE_SUFFIXES = {".qmd", ".rmd", ".ipynb", ".md"}
SKIP_DIRS = {"renv", "node_modules"}


def git(*args, cwd):
    """Run git, returning stdout, or None when the command fails."""
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True,
        errors="surrogateescape",  # a file name need not be UTF-8
        check=False,
    )
    if result.returncode != 0:
        return None
    # Only the newline: a file name in a listing can start with a space or a tab.
    return result.stdout.rstrip("\n")


def changed_paths(source_sha, repo_root):
    """Repo-relative paths that differ between `source_sha` and `HEAD`.

    A plain two-tree diff: it needs both commits' trees and no history in
    between, so one shallow fetch of `source_sha` is enough. Returns None
    when the commit cannot be reached.
    """
    if git("cat-file", "-e", f"{source_sha}^{{commit}}", cwd=repo_root) is None:
        git("fetch", "--quiet", "--no-tags", "--depth=1", "origin", source_sha,
            cwd=repo_root)
    diff = git("diff", "-z", "--name-only", "--no-renames", source_sha, "HEAD",
               cwd=repo_root)
    if diff is None:
        return None
    return {name for name in diff.split("\0") if name}


def tracked_files(repo_root):
    """The repository's tracked files, relative to its root."""
    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=repo_root, capture_output=True, check=True
    ).stdout
    return [name for name in os.fsdecode(listing).split("\0") if name]


def script_texts(repo_root):
    """Map each tracked script's path to its text.

    A script that is not UTF-8 is still read, with the odd bytes replaced:
    skipping it would drop the names it mentions, and keep a stale page.
    """
    texts = {}
    for name in tracked_files(repo_root):
        path = Path(name)
        if path.suffix.lower() not in SCRIPT_SUFFIXES or SKIP_DIRS & set(path.parts):
            continue
        try:
            texts[path] = (repo_root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue  # A dangling symlink: there is nothing to read.
    return texts


def stale_names(changed, repo_root):
    """Names whose mention makes a page stale.

    These are the names of the changed files, and of every script that
    mentions one of them, directly or through another script.

    Pages link to each other by file name, so matching a changed page's name
    would invalidate every page that links to it. Pages and subfiles are
    caught through the include graph and `_named_files.py` instead.
    """
    names = {Path(path).name for path in changed
             if Path(path).suffix.lower() not in PAGE_SUFFIXES}
    unreached = script_texts(repo_root)
    new = names
    while new:
        reached = [path for path, text in unreached.items()
                   if any(name in text for name in new)]
        for path in reached:
            del unreached[path]
        new = {path.name for path in reached} - names
        names = names | new
    return names


def dependencies(page, project_dir, _seen=None, _top_dir=None):
    """The page plus every file it includes, recursively, as resolved paths.

    An include that resolves to nothing is still recorded, so deleting a
    subfile invalidates the page that included it.

    `quarto render` resolves a relative include from the directory of the
    top-level page being rendered, even when the include sits in a subfile
    that page includes; `quarto inspect` resolves it from the including file
    (gha#1608). A nested include resolved only the second way named a file
    that does not exist, so an edit to the real file reached no page and the
    preview planned "0 stale pages" (gha#2002). Both candidates are recorded,
    since recording a path that does not exist costs nothing and missing the
    real one publishes stale output.
    """
    seen = set() if _seen is None else _seen
    page = page.resolve()
    top_dir = page.parent if _top_dir is None else _top_dir
    if page in seen:
        return seen
    seen.add(page)
    try:
        text = page.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return seen
    for match in INCLUDE_RE.finditer(text):
        target = next(group for group in match.groups() if group)
        # Quarto resolves a leading `/` against the project root.
        if target.startswith("/"):
            bases = [project_dir]
        else:
            bases = [top_dir, page.parent]
        for base in dict.fromkeys(bases):
            dependencies(base / target.lstrip("/"), project_dir, seen, top_dir)
    return seen


def frozen_pages(freeze_dir, project_dir):
    """Map each frozen page's source file to its `_freeze` directory.

    Quarto mirrors the source path without its extension:
    `chapters/intro.qmd` freezes to `_freeze/chapters/intro/`.
    """
    pages = {}
    for root, dirs, files in os.walk(project_dir):
        # Quarto renders nothing under `_` or `.` directories, and a package
        # library (renv, node_modules) can hold many thousands of files.
        dirs[:] = [d for d in dirs
                   if not d.startswith(("_", ".")) and d not in SKIP_DIRS]
        for name in files:
            path = Path(root) / name
            if path.suffix.lower() not in PAGE_SUFFIXES:
                continue
            frozen = freeze_dir / path.relative_to(project_dir).with_suffix("")
            if frozen.is_dir():
                pages[path.resolve()] = frozen
    return pages


def is_stale(deps, changed, changed_names):
    """Whether any dependency changed, or mentions one of `changed_names`."""
    if deps & changed:
        return True
    for dep in deps:
        try:
            text = dep.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if any(name in text for name in changed_names):
            return True
    return False


def drop_unparsable(freeze_dir):
    """Remove each frozen result JSON that does not parse.

    Quarto warns "it may be corrupt" on every render that restores such a
    file, and the annotation gate turns that warning into a failure. A
    publish run that merged its freeze parts in parallel could save one
    truncated (gha#2360, gha#2444), so caches made before that fix still
    carry them. Dropping the file makes that page execute again.

    The message is a plain log line, not a ``::notice::``: a caller whose
    annotation gate counts notices (vcods) would otherwise fail on the
    recovery itself, as Morrison-Lab/vcods#33's gate did (gha#2577).
    """
    dropped = []
    for path in sorted(freeze_dir.glob("**/execute-results/*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            print(f"Dropping unparsable frozen result {path}")
            path.unlink(missing_ok=True)
            dropped.append(path)
    return dropped


def wipe(freeze_dir, reason):
    # A plain log line, like drop_unparsable's: a full re-render is a
    # recovery, not a finding for a gate that counts notices (gha#2577).
    print(f"Discarding the restored Quarto freeze: {reason}")
    shutil.rmtree(freeze_dir)


def main():
    """Prune, and leave no half-pruned freeze behind when that fails."""
    project_dir = Path(os.getenv("PROJECT_DIR") or ".").resolve()
    freeze_dir = Path(os.getenv("FREEZE_DIR") or project_dir / "_freeze").resolve()
    try:
        return prune(project_dir, freeze_dir)
    except BaseException:
        if freeze_dir.is_dir():
            wipe(freeze_dir, "it could not be pruned.")
        raise


def prune(project_dir, freeze_dir):
    matched_key = os.getenv("MATCHED_KEY", "").strip()
    page_deps = page_dependencies(os.getenv("PAGE_DEPENDENCIES"))

    if not matched_key or not freeze_dir.is_dir():
        print("No Quarto freeze was restored; nothing to prune.")
        return 0

    drop_unparsable(freeze_dir)

    repo_root = git("rev-parse", "--show-toplevel", cwd=project_dir)
    if repo_root is None:
        wipe(freeze_dir, f"{project_dir} is not in a git work tree.")
        return 0
    repo_root = Path(repo_root).resolve()

    match = KEY_SHA_RE.search(matched_key)
    if match is None:
        wipe(freeze_dir, f"its key '{matched_key}' names no commit.")
        return 0
    source_sha = match.group(1)

    changed = changed_paths(source_sha, repo_root)
    if changed is None:
        wipe(freeze_dir, f"commit {source_sha} could not be fetched to diff against.")
        return 0
    print(f"Restored freeze was rendered from {source_sha}; "
          f"{len(changed)} file(s) differ from it.")
    if not changed:
        return 0

    changed_abs = {(repo_root / path).resolve() for path in changed}
    changed_names = stale_names(changed, repo_root)

    declared = set()
    for path in changed:
        declared |= declared_pages(path, page_deps, project_dir)

    # `_named_files.py` takes the helpers it needs from this script, whose
    # hyphenated file name it could not import.
    helpers = SimpleNamespace(tracked_files=tracked_files, dependencies=dependencies,
                              PAGE_SUFFIXES=PAGE_SUFFIXES)
    candidates = list_named_candidates(repo_root, helpers, changed)

    stale = []
    for page, frozen in sorted(frozen_pages(freeze_dir, project_dir).items()):
        files = with_named_files(page, dependencies(page, project_dir), candidates,
                                 project_dir, repo_root, helpers)
        if page in declared or is_stale(files, changed_abs, changed_names):
            shutil.rmtree(frozen)
            stale.append(page.relative_to(project_dir))

    if stale:
        print(f"Removed frozen results for {len(stale)} page(s), "
              "which will re-execute:")
        for page in stale:
            print(f"  {page}")
    else:
        print("No frozen page depends on a changed file; keeping the whole freeze.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
