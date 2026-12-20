#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Decide whether a preview can render only the pages a PR changed.

Why this exists
---------------
A preview normally runs one full `quarto render`, which costs 10-60 s for
every page even when the page is frozen. With a cached `_site` and `.quarto`
restored from an earlier build, only the pages the PR can affect need to run
again. The restored cache's key names the commit it was rendered from, so this
script diffs that commit against `HEAD` (as `prune-stale-freeze.py` does) and
lists the pages to re-render: each page that changed, plus each page that
includes a changed file or names a changed non-page file, plus each page that
`PAGE_DEPENDENCIES` declares for a changed path. That covers a page that loads
files the include walker cannot see, such as subfiles read with
`knitr::knit_child()` from a path built at render time (lds#3825).

Every doubt degrades toward the full render. The script chooses `full` when:

- the key names no commit, that commit cannot be fetched, or the cached
  `_site` or `.quarto` is missing;
- a changed path matches `FULL_PATTERNS` (configuration, extensions, filters,
  themes, the bibliography, shared macros, tooling);
- a changed path is neither ignored nor reachable from any rendered page, so
  the script cannot say what it affects;
- a rendered page was deleted, since its output would stay in `_site`;
- more than `MAX_PAGES` pages are stale.

The planned pages' frozen results are removed, so none from before the change
can outlive the render.

Tradeoff: a page that is not re-rendered keeps its old navigation, search
entry and cross-reference numbers, so those can be stale in the preview.

Environment variables
---------------------
PROJECT_DIR   : the Quarto project directory (default: `.`).
MATCHED_KEY   : the key `actions/cache/restore` restored; empty means none.
INSPECT_JSON  : path to the output of `quarto inspect`, whose
                `files.input` lists the project's rendered pages. When it is
                missing or empty (`quarto inspect` can fail on an include
                nested in a subfile, gha#1608), the pages come from the
                `project.render` list of `_quarto.yml` and the profile file.
RENDER_PROFILE : the Quarto profile whose `_quarto-<profile>.yml` adds to the
                `project.render` list (default: none).
FULL_PATTERNS : newline-separated globs (fnmatch, against the repo-relative
                path) that force a full render.
IGNORE_PATTERNS : newline-separated globs for paths that affect no page.
MAX_PAGES     : stale-page count above which the full render is cheaper.
PAGE_DEPENDENCIES : newline-separated `<glob> <page>` pairs: a changed path
                matching the glob (as in FULL_PATTERNS) makes the page, a
                project-relative path, stale. A page the project does not
                render is skipped.
PAGES_FILE    : where to write the page list, one project-relative path per
                line (default: `<PROJECT_DIR>/_incremental_pages.txt`).
GITHUB_OUTPUT : receives `mode` (`full` or `incremental`) and `reason`.
"""

import fnmatch
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_pruner():
    """Import the freeze pruner, whose hyphenated file name is not importable."""
    spec = importlib.util.spec_from_file_location(
        "prune_stale_freeze", HERE / "prune-stale-freeze.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patterns(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def matches(path, globs):
    """Whether `path` matches a glob; a trailing `/` matches a directory prefix."""
    for glob in globs:
        if glob.endswith("/"):
            if path.startswith(glob) or f"/{glob}" in f"/{path}":
                return True
        elif fnmatch.fnmatch(path, glob) or fnmatch.fnmatch(Path(path).name, glob):
            return True
    return False


def render_list_pages(project_dir, profile):
    """List the pages named by `project.render`, or None when it names none.

    The fallback for a failed `quarto inspect`. Entries of the base config and
    the profile config are joined, a `!` entry removes the files it matches,
    and every other entry is a glob relative to the project directory.
    """
    try:
        import yaml
    except ImportError:
        return None
    names = ["_quarto.yml"] + ([f"_quarto-{profile}.yml"] if profile else [])
    entries = []
    for name in names:
        try:
            config = yaml.safe_load((project_dir / name).read_text(encoding="utf-8"))
            listed = config["project"]["render"]
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            continue
        if isinstance(listed, list):
            entries += [entry for entry in listed if isinstance(entry, str)]

    def expand(glob):
        return {p.resolve() for p in project_dir.glob(glob) if p.is_file()}

    included = set().union(*[expand(e) for e in entries if not e.startswith("!")])
    excluded = set().union(*[expand(e[1:]) for e in entries if e.startswith("!")])
    return sorted(included - excluded) or None


def page_dependencies(value):
    """Parse `<glob> <page>` lines into (glob, page) pairs; a malformed line fails."""
    pairs = []
    for line in patterns(value):
        fields = line.split()
        if len(fields) != 2:
            raise ValueError(f"PAGE_DEPENDENCIES line is not '<glob> <page>': {line!r}")
        pairs.append((fields[0], fields[1]))
    return pairs


def decide(project_dir, matched_key, inspect_json, full_globs, ignore_globs,
           max_pages, pruner, profile=None, page_deps=()):
    """Return (mode, reason, pages), pages being project-relative paths."""
    if not matched_key:
        return "full", "no incremental cache was restored", []
    for cached in ("_site", ".quarto"):
        if not (project_dir / cached).is_dir():
            return "full", f"the restored cache has no {cached}", []
    match = pruner.KEY_SHA_RE.search(matched_key)
    if match is None:
        return "full", f"cache key '{matched_key}' names no commit", []
    repo_root = pruner.git("rev-parse", "--show-toplevel", cwd=project_dir)
    if repo_root is None:
        return "full", f"{project_dir} is not in a git work tree", []
    repo_root = Path(repo_root).resolve()
    changed = pruner.changed_paths(match.group(1), repo_root)
    if changed is None:
        return "full", f"commit {match.group(1)} could not be fetched", []

    try:
        inspected = json.loads(Path(inspect_json).read_text(encoding="utf-8"))
        inputs = [Path(p).resolve() for p in inspected["files"]["input"]]
    except (OSError, ValueError, KeyError, TypeError):
        inputs = render_list_pages(project_dir, profile)
        if inputs is None:
            return "full", "`quarto inspect` did not list the project's pages", []

    deps = {page: pruner.dependencies(page, project_dir) for page in inputs}
    reachable = set().union(*deps.values()) if deps else set()
    texts = []
    for dep in reachable:
        try:
            texts.append(dep.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue

    changed_abs = {(repo_root / path).resolve() for path in changed}
    changed_names = {Path(path).name for path in changed
                     if Path(path).suffix.lower() not in pruner.PAGE_SUFFIXES}

    declared = set()
    for path in sorted(changed):
        absolute = (repo_root / path).resolve()
        if matches(path, full_globs):
            return "full", f"{path} can affect every page", []
        if matches(path, ignore_globs):
            continue
        dependents = {(project_dir / page).resolve()
                      for glob, page in page_deps if matches(path, [glob])}
        dependents &= set(inputs)
        if dependents:
            declared |= dependents
            if absolute not in reachable:
                continue
        if absolute in reachable:
            continue
        if Path(path).suffix.lower() in pruner.PAGE_SUFFIXES:
            # A page-type file no rendered page reaches affects nothing,
            # unless it was a page: `inputs` comes from HEAD, where a deleted
            # page is already gone, so its output would stay in `_site`.
            if not absolute.exists() and not path.startswith("_") and "/_" not in path:
                return "full", f"page {path} was deleted", []
            # A `_`-prefixed file is never rendered on its own, so it only
            # matters through an include. One that no page reaches is either
            # unused or included in a way the walker cannot follow, and only
            # the full render is right in the second case (gha#2002).
            if absolute.exists() and (path.startswith("_") or "/_" in path):
                return "full", f"subfile {path} is not reachable from any rendered page", []
            continue
        if any(Path(path).name in text for text in texts):
            continue
        return "full", f"{path} is not reachable from any rendered page", []

    stale = [page for page in inputs
             if page in declared
             or pruner.is_stale(deps[page], changed_abs, changed_names)]
    if len(stale) > max_pages:
        return "full", f"{len(stale)} pages are stale (more than {max_pages})", []
    pages = sorted(str(page.relative_to(project_dir)) for page in stale)
    return "incremental", f"{len(pages)} stale page(s) of {len(inputs)}", pages


def drop_frozen(project_dir, pages):
    """Remove the planned pages' frozen results before the render.

    `render-site.sh` removes them after it renders each page (gha#2539), but a
    cluster render does that in its own copy of the checkout, and its output
    comes back on top of this one without deleting anything. A page that only
    `PAGE_DEPENDENCIES` marks stale still has its old result here, because the
    pruner does not read those pairs, so the next full render would reuse it.
    """
    for page in pages:
        frozen = (project_dir / "_freeze" / page).with_suffix("")
        if frozen.is_dir():
            shutil.rmtree(frozen)


def main():
    project_dir = Path(os.getenv("PROJECT_DIR") or ".").resolve()
    pruner = _load_pruner()
    mode, reason, pages = decide(
        project_dir,
        os.getenv("MATCHED_KEY", "").strip(),
        os.getenv("INSPECT_JSON", ""),
        patterns(os.getenv("FULL_PATTERNS")),
        patterns(os.getenv("IGNORE_PATTERNS")),
        int(os.getenv("MAX_PAGES") or 15),
        pruner,
        os.getenv("RENDER_PROFILE", "").strip(),
        page_dependencies(os.getenv("PAGE_DEPENDENCIES")),
    )
    pages_file = Path(os.getenv("PAGES_FILE") or project_dir / "_incremental_pages.txt")
    pages_file.write_text("".join(f"{page}\n" for page in pages), encoding="utf-8")
    drop_frozen(project_dir, pages)
    print(f"Incremental render plan: {mode} ({reason}).")
    for page in pages:
        print(f"  {page}")
    output = os.getenv("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"mode={mode}\nreason={reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
