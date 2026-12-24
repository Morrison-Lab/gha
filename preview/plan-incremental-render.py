#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Decide whether a preview or publish can render only the changed pages.

Why this exists
---------------
A preview normally runs one full `quarto render`, which costs 10-60 s for
every page even when the page is frozen. With a cached `_site` and `.quarto`
restored from an earlier build, only the pages the PR can affect need to run
again. The restored cache's key names the commit it was rendered from, so this
script diffs that commit against `HEAD` (as `prune-stale-freeze.py` does) and
lists the pages to re-render: each page that changed, plus each page that
includes a changed file or names a changed non-page file (itself or through a
script, see `stale_names` in the pruner), plus each page that
embeds or reads in code a changed page or notebook, itself or through a script
it names (`_named_files.py`, gha#2629), plus each page that
`PAGE_DEPENDENCIES` declares for a changed path. That covers a page that loads
files the include walker cannot see, such as subfiles read with
`knitr::knit_child()` from a path built at render time (lds#3825).

A site can also link across pages through an index of where each id lives
(`.quarto/site-xrefs.json` in lds). Its pages then depend on that index: when
an id moves from one page to another, every page that refers to it needs a new
link, though its own source did not change (gha#2143). With `XREF_INDEX_COMMAND`
set, the script builds a fresh index, compares it with the cached one, and adds
the pages that refer to an id that moved. An incremental plan then stores the
fresh index over the cached one, because the cache saved after this render must
describe the pages it rendered, even when the render writes no index itself.

Every doubt degrades toward the full render. The script chooses `full` when:

- the key names no commit, that commit cannot be fetched, or the cached
  `_site` or `.quarto` is missing;
- a changed path matches `FULL_PATTERNS` (configuration, extensions, filters,
  themes, the bibliography, shared macros, tooling);
- a changed path is neither ignored nor reachable from any rendered page, so
  the script cannot say what it affects;
- a rendered page was deleted, since its output would stay in `_site`;
- `XREF_INDEX_COMMAND` is set and either index is missing or unreadable;
- more than `MAX_PAGES` pages are stale.

A publish sets `WHOLE_SITE` (gha#1989). Its readers see every page, so what a
preview may leave old on an unchanged page must be right there. The script then
also chooses `full` when the project is a book, whose numbering runs across
pages, when the caller's own workflow file changed, when a page is new, and when a page's front matter or title changed,
since other pages' navigation and listings show those. It renders each page
with a `listing:` too when any page changed, after the pages it lists. A changed
page-type file that no page is known to read chooses `full`. So does a changed
script, and a file other than a page that is named by a script no page is known to
use, because a page can load a script without its file name (`library(pkg)`). A
pair in `PAGE_DEPENDENCIES` answers for its files instead.

The planned pages' frozen results are removed, so none from before the change
can outlive the render.

Tradeoff: a page that is not re-rendered keeps its old navigation, search
entry and cross-reference numbers, so those can be stale in the preview. In a
publish only the number inside a link to another page can be, until the next
full render.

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
XREF_INDEX_COMMAND : a shell command, run in PROJECT_DIR by
                `bash -e -o pipefail`, that writes a fresh index of the site's ids to the path in `$XREF_INDEX_OUT`
                (default: none, which leaves ids alone). The format is
                `{"ids": {"<id>": [{"page": "<page>"}, ...]}}`, with the page
                that links go to first.
XREF_INDEX    : the cached index to compare with, relative to PROJECT_DIR
                (default: `.quarto/site-xrefs.json`).
OUTPUT_DIR    : the output directory the cache holds, relative to PROJECT_DIR
                (default: `_site`).
WHOLE_SITE    : `true` for a publish, as above (default: false).
CALLER_WORKFLOW : `github.workflow_ref` of a publish; a change to that file
                forces the full render.
PAGES_FILE    : where to write the page list, one project-relative path per
                line (default: `<PROJECT_DIR>/_incremental_pages.txt`).
GITHUB_OUTPUT : receives `mode` (`full` or `incremental`) and `reason`.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _named_files import (
    SCRIPT_SUFFIXES,
    list_named_candidates,
    unused_script_naming,
    with_named_files,
)
from _page_dependencies import declared_pages, matches, page_dependencies, patterns

HERE = Path(__file__).resolve().parent

DEFAULT_XREF_INDEX = ".quarto/site-xrefs.json"

# `@id`, `@{id}`, or `#id`, with the file name a link gives before the `#`, if any.
REFERENCE_RE = re.compile(r"(?:([\w.-]+)\.(?:qmd|html))?(?:@\{?|#)(\w[\w.:-]*)")


# A page's front matter, and a level-one heading, which titles a page without one.
FRONT_MATTER_RE = re.compile(r"\A\s*---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*$", re.DOTALL | re.MULTILINE)
TITLE_RE = re.compile(r"^#[ \t].*$", re.MULTILINE)
LISTING_RE = re.compile(r"^listing[ \t]*:", re.MULTILINE)


def load_pruner():
    """Import the freeze pruner, whose hyphenated file name is not importable."""
    spec = importlib.util.spec_from_file_location(
        "prune_stale_freeze", HERE / "prune-stale-freeze.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def rendered_pages(project_dir, inspected, profile):
    """The project's pages from `quarto inspect`'s output, or from its `render` list."""
    try:
        return [Path(p).resolve() for p in inspected["files"]["input"]]
    except (KeyError, TypeError):
        return render_list_pages(project_dir, profile)


def read_inspected(inspect_json):
    """`quarto inspect`'s output, or None when it is missing or not JSON."""
    try:
        return json.loads(Path(inspect_json).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_text(path):
    """A file's text, or None when it is missing or not UTF-8."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def parse_xref_index(text):
    """Map each id of an index to the pages that hold it, the linked one first.

    None when there is no text or it is not in the index's format.
    """
    try:
        ids = json.loads(text)["ids"]
        pages = {name: [entry["page"] for entry in entries] for name, entries in ids.items()}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if all(isinstance(page, str) for held in pages.values() for page in held):
        return pages
    return None


def fresh_xref_index(command, project_dir):
    """Run the site's index command; the text it wrote, or None when it failed."""
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(scratch) / "site-xrefs.json"
        result = subprocess.run(
            ["bash", "-e", "-o", "pipefail", "-c", command], cwd=project_dir, check=False,
            env={**os.environ, "XREF_INDEX_OUT": str(out)},
        )
        return read_text(out) if result.returncode == 0 else None


def moved_ids(old, new):
    """The ids whose links change between two indexes: (moved, left_or_joined).

    `moved` holds the ids that links now reach on another page, including the
    new ones and those that are gone. `left_or_joined` holds a (page stem, id)
    pair for each page that gained or lost an id: a link naming that page
    changes even when the id's first page stays the same.
    """
    moved, left_or_joined = set(), set()
    for name in old.keys() | new.keys():
        before, after = old.get(name, []), new.get(name, [])
        if before[:1] != after[:1]:
            moved.add(name)
        for page in set(before) ^ set(after):
            left_or_joined.add((Path(page).stem, name))
    return moved, left_or_joined


def refers_to_moved(text, moved, left_or_joined):
    """Whether a page's source refers to one of the ids `moved_ids` found."""
    for match in REFERENCE_RE.finditer(text):
        page, name = match.group(1), match.group(2)
        # A reference can end a sentence, and `@Def-x` is `@def-x` capitalized.
        for candidate in (name, name.rstrip(".:-")):
            if candidate in moved or candidate[:1].lower() + candidate[1:] in moved:
                return True
            if (page, candidate) in left_or_joined:
                return True
    return False


def with_declared_files(deps, page_deps, repo_root, project_dir, pruner):
    """Add to each page's files the ones PAGE_DEPENDENCIES says it reads.

    The include walker cannot see those files, so a reference in one of them
    would otherwise belong to no page.
    """
    listed = pruner.git("ls-files", "-z", cwd=repo_root) if page_deps else None
    files = {page: set(found) for page, found in deps.items()}
    for path in filter(None, (listed or "").split("\0")):
        for page in declared_pages(path, page_deps, project_dir) & files.keys():
            pruner.dependencies(repo_root / path, project_dir, files[page], page.parent)
    return files


def pages_with_moved_links(deps, moved, left_or_joined):
    """The pages with a file in `deps` that refers to a moved id."""
    if not moved and not left_or_joined:
        return set()
    hits = {}
    for path in set().union(*deps.values()):
        text = read_text(path)
        if text is not None:
            hits[path] = refers_to_moved(text, moved, left_or_joined)
    return {page for page, files in deps.items() if any(hits.get(f) for f in files)}


def front_matter(text):
    """The page's YAML front matter, or an empty string."""
    match = FRONT_MATTER_RE.match(text)
    return match.group(1) if match else ""


def shown_elsewhere(path, text):
    """What other pages can show of a page: its front matter and its title.

    A notebook keeps both in JSON, so all of it counts. A page with no title in
    its front matter takes it from a heading, so there every level-one heading
    counts.
    """
    if Path(path).suffix.lower() == ".ipynb":
        return text.strip()
    yaml = front_matter(text)
    headings = [] if re.search(r"^title[ \t]*:", yaml, re.MULTILINE) else TITLE_RE.findall(text)
    return yaml, headings


def whole_site_reason(changed, inputs, source_sha, repo_root, pruner):
    """Why a changed page also changes other pages, or None."""
    for path in sorted(changed):
        page = (repo_root / path).resolve()
        if page not in inputs:
            continue
        before = pruner.git("show", f"{source_sha}:{path}", cwd=repo_root)
        if before is None:
            return f"page {path} is new"
        after = read_text(page)
        if after is None or shown_elsewhere(path, before) != shown_elsewhere(path, after):
            return f"the front matter or title of {path} changed"
    return None


def project_type(inspected, project_dir):
    """The project's `type`, from `quarto inspect` or else `_quarto.yml`."""
    try:
        return inspected["config"]["project"]["type"]
    except (KeyError, TypeError):
        text = read_text(project_dir / "_quarto.yml") or ""
        match = re.search(r"^[ \t]+type:[ \t]*[\"']?([\w-]+)", text, re.MULTILINE)
        return match.group(1) if match else None


def decide(project_dir, matched_key, inspect_json, full_globs, ignore_globs,
           max_pages, pruner, profile=None, page_deps=(), xref_command="",
           xref_index=DEFAULT_XREF_INDEX, output_dir="_site", whole_site=False):
    """Return (mode, reason, pages), pages being project-relative paths."""
    if not matched_key:
        return "full", "no incremental cache was restored", []
    for cached in (output_dir, ".quarto"):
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

    inspected = read_inspected(inspect_json)
    inputs = rendered_pages(project_dir, inspected, profile)
    if inputs is None:
        return "full", "`quarto inspect` did not list the project's pages", []

    if whole_site:
        if project_type(inspected, project_dir) == "book":
            return "full", "a book's numbering runs across its pages", []
        reason = whole_site_reason(changed, set(inputs), match.group(1), repo_root, pruner)
        if reason is not None:
            return "full", reason, []

    candidates = list_named_candidates(repo_root, pruner)
    deps = {page: with_named_files(page, pruner.dependencies(page, project_dir), candidates,
                                   project_dir, repo_root, pruner)
            for page in inputs}
    reachable = set().union(*deps.values()) if deps else set()
    texts = []
    for dep in reachable:
        try:
            texts.append(dep.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue

    changed_abs = {(repo_root / path).resolve() for path in changed}
    changed_names = pruner.stale_names(changed, repo_root)

    declared = set()
    for path in sorted(changed):
        absolute = (repo_root / path).resolve()
        if matches(path, full_globs):
            return "full", f"{path} can affect every page", []
        if matches(path, ignore_globs):
            continue
        dependents = declared_pages(path, page_deps, project_dir) & set(inputs)
        if dependents:
            declared |= dependents
            if absolute not in reachable:
                continue
        elif whole_site and absolute not in inputs:
            if Path(path).suffix.lower() in SCRIPT_SUFFIXES:
                return "full", f"a page can load the script {path} without naming it", []
            script = unused_script_naming(Path(path).name, candidates, reachable, repo_root)
            if script is not None:
                return "full", f"{path} is named by {script}, which no page is known to use", []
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
            # Code can read it by a path built at render time.
            if whole_site:
                return "full", f"{path} is not reachable from any rendered page", []
            continue
        if any(Path(path).name in text for text in texts):
            continue
        return "full", f"{path} is not reachable from any rendered page", []

    stale = [page for page in inputs
             if page in declared
             or pruner.is_stale(deps[page], changed_abs, changed_names)]
    fresh = None
    # Only a page that changed can gain or lose an id, so with none stale the
    # index is the cached one.
    if xref_command and stale and len(stale) <= max_pages:
        old = parse_xref_index(read_text(project_dir / xref_index))
        if old is None:
            return "full", f"the restored cache has no readable {xref_index}", []
        fresh = fresh_xref_index(xref_command, project_dir)
        new = parse_xref_index(fresh)
        if new is None:
            return "full", "the site's id index could not be built", []
        files = with_declared_files(deps, page_deps, repo_root, project_dir, pruner)
        linked = pages_with_moved_links(files, *moved_ids(old, new)) - set(stale)
        if linked:
            print(f"{len(linked)} more page(s) refer to an id that moved.")
        stale += linked
    listings = []
    if stale:
        listings = [page for page in inputs
                    if (whole_site or page in stale)
                    and LISTING_RE.search(front_matter(read_text(page) or ""))]
    stale = [page for page in stale if page not in listings]
    if len(stale) + len(listings) > max_pages:
        return "full", f"{len(stale) + len(listings)} pages are stale (more than {max_pages})", []
    if fresh is not None:
        (project_dir / xref_index).write_text(fresh, encoding="utf-8")
    # A listing reads the pages it lists, so it renders after them.
    pages = [str(page.relative_to(project_dir))
             for page in sorted(stale) + sorted(listings)]
    return "incremental", f"{len(pages)} stale page(s) of {len(inputs)}", pages


def drop_frozen(project_dir, pages):
    """Remove the planned pages' frozen results before the render.

    `render-site.sh` removes them after it renders each page (gha#2539), but a
    cluster render does that in its own copy of the checkout, and its output
    comes back on top of this one without deleting anything. The pruner has
    already dropped the pages whose files changed, but not the pages planned
    because they refer to a moved id.
    """
    for page in pages:
        frozen = (project_dir / "_freeze" / page).with_suffix("")
        if frozen.is_dir():
            shutil.rmtree(frozen)


def caller_workflow_path(workflow_ref):
    """The file named by `owner/repo/PATH@REF`, or an empty string."""
    parts = workflow_ref.split("@", 1)[0].split("/", 2)
    return parts[2] if len(parts) == 3 else ""


def start_over(project_dir, output_dir):
    """Remove the restored site and project state before a full render.

    Quarto cleans the output directory only in a whole-project render without
    `--no-clean`, which a publish whose formats all render per file never runs,
    so a deleted page would stay published.
    """
    for name in (output_dir, ".quarto"):
        path = (project_dir / name).resolve()
        if project_dir in path.parents and path.is_dir():
            shutil.rmtree(path)


def main():
    project_dir = Path(os.getenv("PROJECT_DIR") or ".").resolve()
    matched_key = os.getenv("MATCHED_KEY", "").strip()
    output_dir = os.getenv("OUTPUT_DIR", "").strip() or "_site"
    whole_site = os.getenv("WHOLE_SITE", "").strip().lower() == "true"
    caller = caller_workflow_path(os.getenv("CALLER_WORKFLOW", "").strip())
    pruner = load_pruner()
    mode, reason, pages = decide(
        project_dir,
        matched_key,
        os.getenv("INSPECT_JSON", ""),
        patterns(os.getenv("FULL_PATTERNS")) + ([caller] if caller else []),
        patterns(os.getenv("IGNORE_PATTERNS")),
        int(os.getenv("MAX_PAGES") or 15),
        pruner,
        os.getenv("RENDER_PROFILE", "").strip(),
        page_dependencies(os.getenv("PAGE_DEPENDENCIES")),
        os.getenv("XREF_INDEX_COMMAND", "").strip(),
        os.getenv("XREF_INDEX", "").strip() or DEFAULT_XREF_INDEX,
        output_dir,
        whole_site,
    )
    if whole_site and mode == "full" and matched_key:
        start_over(project_dir, output_dir)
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
