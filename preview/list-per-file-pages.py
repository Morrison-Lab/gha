#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""List the pages whose per-file formats a labelled preview builds.

Why this exists
---------------
Morrison-Lab/lds publishes no PDF, so its pages declare none, and its
`preview:pdf` label built nothing (lds#4155). Building every page's PDF would
take longer than the preview's time limit. This script lists the pages the PR
changes, so `render-site.sh` can build those alone, plus the caller's sample
pages, which show the effect of a changed filter or style that no page names.

A page counts as changed when it, a file it includes, or a file it names
differs between the PR's base and `HEAD`. The base is the first parent of the
merge commit GitHub checks out, or `BASE_SHA` when `HEAD` is not a merge.

Environment variables
---------------------
PROJECT_DIR    : the Quarto project directory (default: `.`).
SAMPLE_PAGES   : whitespace-separated project-relative pages always listed.
BASE_SHA       : the PR's base commit, for a checkout that is not a merge.
INSPECT_JSON   : see `plan-incremental-render.py`.
RENDER_PROFILE : see `plan-incremental-render.py`.
PAGE_DEPENDENCIES : see `plan-incremental-render.py`.
MAX_PAGES      : list at most this many changed pages (default 15).
PAGES_FILE     : where to write the list, one page per line
                 (default: `<PROJECT_DIR>/_per_file_pages.txt`).
"""

import importlib.util
import os
import sys
from pathlib import Path

from _named_files import list_named_candidates, with_named_files
from _page_dependencies import declared_pages, page_dependencies

HERE = Path(__file__).resolve().parent


def _load_planner():
    """Import the incremental planner, whose hyphenated name is not importable."""
    spec = importlib.util.spec_from_file_location(
        "plan_incremental_render", HERE / "plan-incremental-render.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def base_commit(git, repo_root, fallback):
    """The first parent of a merge `HEAD`, else `fallback`.

    `cat-file` reads the parents a shallow clone hides from `rev-parse HEAD^1`.
    """
    header = (git("cat-file", "-p", "HEAD", cwd=repo_root) or "").split("\n\n")[0]
    parents = [line.split()[1] for line in header.splitlines()
               if line.startswith("parent ")]
    return parents[0] if len(parents) > 1 else fallback


def changed_pages(project_dir, inputs, changed, repo_root, pruner, page_deps=()):
    """The rendered pages that a changed path reaches."""
    changed_abs = {(repo_root / path).resolve() for path in changed}
    changed_names = pruner.stale_names(changed, repo_root)
    candidates = list_named_candidates(repo_root, pruner, changed)
    declared = set()
    for path in changed:
        declared |= declared_pages(path, page_deps, project_dir)
    pages = []
    for page in inputs:
        files = with_named_files(
            page, pruner.dependencies(page, project_dir), candidates, project_dir, repo_root, pruner
        )
        if page in declared or pruner.is_stale(files, changed_abs, changed_names):
            pages.append(page)
    return pages


def main():
    project_dir = Path(os.getenv("PROJECT_DIR") or ".").resolve()
    planner = _load_planner()
    pruner = planner.load_pruner()
    inputs = planner.rendered_pages(
        project_dir,
        planner.read_inspected(os.getenv("INSPECT_JSON", "")),
        os.getenv("RENDER_PROFILE", "").strip(),
    ) or []
    if not inputs:
        print("::warning::the project's pages could not be listed, "
              "so the per-file formats build only the sample pages")
    repo_root = Path(pruner.git("rev-parse", "--show-toplevel", cwd=project_dir) or project_dir).resolve()
    base = base_commit(pruner.git, repo_root, os.getenv("BASE_SHA", "").strip())
    changed = pruner.changed_paths(base, repo_root) if base else None
    if changed is None:
        print(f"The base commit {base or '(none)'} could not be read, so only the sample pages are listed.")
        changed = set()
    pages = [
        page.relative_to(project_dir).as_posix()
        for page in changed_pages(
            project_dir, inputs, changed, repo_root, pruner,
            page_dependencies(os.getenv("PAGE_DEPENDENCIES")),
        )
    ]
    limit = int(os.getenv("MAX_PAGES") or 15)
    if len(pages) > limit:
        print(f"This PR changes {len(pages)} pages; only the first {limit} are listed.")
    rendered = {page.relative_to(project_dir).as_posix() for page in inputs}
    samples = os.getenv("SAMPLE_PAGES", "").split()
    for page in samples:
        if inputs and page not in rendered:
            print(f"::error::sample page {page} is not a page this project renders")
            return 1
    # The pages whose own file changed come first, so the cap drops the others.
    pages.sort(key=lambda page: (not (project_dir / page).relative_to(repo_root).as_posix() in changed, page))
    listed = sorted({*pages[:limit], *samples})
    pages_file = Path(os.getenv("PAGES_FILE") or project_dir / "_per_file_pages.txt")
    pages_file.write_text("".join(f"{page}\n" for page in listed), encoding="utf-8")
    print(f"Pages for the per-file formats ({len(listed)}):")
    for page in listed:
        print(f"  {page}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
