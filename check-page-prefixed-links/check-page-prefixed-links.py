#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Flag an added link that names a page of the site in front of an id.

``[risk](big-ideas.qmd#def-risk)`` goes stale when the definition moves to
another page.  A site whose filters find the page that holds an id needs only
``[risk](#def-risk)`` or ``@def-risk`` (ai-config#7498).

The check runs only on a site with such a filter: ``Morrison-Lab/qwx`` or its
``cross-page-refs.lua``, or lds's ``site-xrefs.lua``.  On any other site a bare
link to another page is dead, so the check skips.  It skips too where only
another format, such as ``pdf``, lists the filter: the web pages do not run it
(gha#3188).

A link is reported when the filter can find its id and exactly one page holds
that id.  An id that two pages hold keeps its page name, which picks the target,
and so does a heading's automatic id, which several pages can share.
qwx indexes the ids of fenced divs and the ``sec-`` ids of headings.
``site-xrefs.lua`` also indexes equations, chunk labels and the rest, of which
this check reads the ids with a cross-reference prefix.

What is not counted:

- a link in a code fence, a code span, or an HTML comment
- a link the diff also deletes, as when its line was reflowed or moved
- a link in a file the site does not render, where no filter would find the id
- a link to a file that is not one of the site's own pages, such as one in a
  submodule or a folder of its own
- a line with ``<!-- check-page-prefixed-links: allow: <reason> -->`` on it or
  on the line before it

Diff-scoped.  With no base ref, or a diff that cannot be read, the check skips.
Blocking by default.

Configuration (environment variables, set by the composite action):
  CPP_BASE_REF      Git ref/SHA to diff against; empty => skip.
  CPP_GLOBS         Space-separated git pathspecs of the files to check.
  CPP_PATHS_IGNORE  Comma/newline-separated glob patterns (relative paths) to skip.
  CPP_WHOLE_TREE    "true" => check every line, to count what a site holds.
  CPP_FAIL          "true" => exit 1 on a finding.
"""

import os
import re
import sys
from collections import Counter
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402
import includes  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
# Where, and from which config files, cross-page-refs.lua finds the site's pages.
PAGE_DIRS = ("", "chapters")
CONFIGS = ("_quarto.yml", "_quarto-website.yml")

_ENTRY = r"""^\s*-\s+(?:path:\s*)?["']?"""
QWX_RE = re.compile(_ENTRY + r"""(?:Morrison-Lab/qwx["']?\s*(?:#.*)?$|\S*\bcross-page-refs\.lua\b)""", re.M)
SITE_XREFS_RE = re.compile(_ENTRY + r"(?:\S*/)?site-xrefs\.lua\b", re.M)
# A list item, or a key, of a config file.
YAML_LINE_RE = re.compile(r"^(?P<indent>\s*)(?:-\s|(?P<key>[^\s:#-][^:]*):(?:\s|$))")
# The keys that hold the filters the website's pages run.
WEB_FILTERS = (["filters"], ["format", "html", "filters"])
EXCLUDED_RE = re.compile(r"""["']!([^"']+\.qmd)["']""")

# An inline link, or the target line of a reference link.
LINK_RE = re.compile(
    r"(?:\]\(|^\s*\[[^\]]+\]:\s*)(?![A-Za-z][A-Za-z0-9+.-]*:)(?P<page>[^)\s#]+\.(?:qmd|html))"
    r"#(?P<id>[a-z]+-[\w:.-]*\w)(?:\s+\"[^\"]*\")?(?:\)|\s*$)")
ALLOW_RE = re.compile(r"<!--\s*check-page-prefixed-links:\s*allow:\s*(?!-->)\S")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+[\"']?([^\s\"'>]+)[\"']?\s*>\}\}")
QUOTED_RE = re.compile(r"\"[^\"]*\"")
DIV_ID_RE = re.compile(r"^\s*:::+\s*\{[^}#]*#([a-z]+-[\w-]+)")
HEADING_ID_RE = re.compile(r"^#+\s.*\{[^}#]*#(sec-[\w-]+)")
KINDS = "def|thm|lem|cor|prp|cnj|exm|exr|sol|rem|alg|fig|tbl|lst|eq|vid|dat|sec"
# `[]{#def-x}` marks where a moved element was, so the page it is on does not hold def-x.
ANY_ID_RE = re.compile(rf"(?<!\[\])\{{[^}}#]*#((?:{KINDS})-[\w-]+)")
CHUNK_LABEL_RE = re.compile(rf"^\s*#\|\s*(?:lst-)?label:\s*[\"']?((?:{KINDS})-[\w-]+)")


class Finding(NamedTuple):
    rel: str
    line: int
    link: str    # the page and id, as written
    holder: str  # the page that holds the id


def site_config() -> str:
    """The text of the site's Quarto config files."""
    return "\n".join("\n".join(diffscope.read_lines(path) or []) for path in CONFIGS)


def web_filters(config: str) -> str:
    """The lines of ``config`` that list a filter the website's pages run.

    A filter under another format, such as ``pdf``, does not change them.
    """
    path: List[Tuple[int, str]] = []  # the indent and name of each open key
    kept = []
    for line in config.split("\n"):
        match = YAML_LINE_RE.match(line)
        if not match:
            continue
        indent, key = len(match["indent"]), match["key"]
        if key:
            path = [entry for entry in path if entry[0] < indent] + [(indent, key.strip("\"' "))]
            continue
        # A list item may sit at the same indent as the key that holds it.
        path = [entry for entry in path if entry[0] <= indent]
        if [name for _, name in path] in WEB_FILTERS:
            kept.append(line)
    return "\n".join(kept)


def prose_lines(lines: List[str]) -> Iterator[Tuple[int, str, bool]]:
    """(index, text, in a chunk) for each line outside a plain code fence, comments and code spans blanked."""
    fence, chunk, in_comment = "", False, False
    for i, line in enumerate(lines):
        mark = None if in_comment else FENCE_RE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
            elif chunk:
                yield i, line, True
        elif mark:
            fence, chunk = mark[1], bool(re.match(r"\s*\{[a-z]", mark[2]))
        else:
            text, in_comment = mdmask.mask_markdown_line(line, in_comment)
            yield i, text, False


def ids_of(rel: str, wide: bool, seen: Set[str]) -> Set[str]:
    """The ids the site's filter finds in a file and in what it includes."""
    if rel in seen:
        return set()
    seen.add(rel)
    found: Set[str] = set()
    for _, text, chunk in prose_lines(diffscope.read_lines(rel) or []):
        if chunk:
            found.update(CHUNK_LABEL_RE.findall(text) if wide else ())
            continue
        text = QUOTED_RE.sub('""', text) if "{{<" not in text else text
        for target in INCLUDE_RE.findall(text):
            if "latex-macros/" not in target:
                found |= ids_of(includes.resolve_include(rel, target), wide, seen)
        found.update(DIV_ID_RE.findall(text) + HEADING_ID_RE.findall(text))
        found.update(ANY_ID_RE.findall(text) if wide else ())
    return found


def holders(config: str, wide: bool) -> Dict[str, Set[str]]:
    """The pages that hold each id.

    The index behind site-xrefs.lua (``wide``) covers only the pages that the
    config names; cross-page-refs.lua takes every page the config does not exclude.
    """
    excluded = set(EXCLUDED_RE.findall(config))
    held: Dict[str, Set[str]] = {}
    for page in diffscope.git_paths(["ls-files", "--", "*.qmd"]) or []:
        folder, name = os.path.split(page)
        if folder not in PAGE_DIRS or name.startswith("_") or page in excluded:
            continue
        if not wide or page in config:
            for found in ids_of(page, wide, set()):
                held.setdefault(found, set()).add(page)
    return held


def names_a_page(rel: str, page: str) -> bool:
    """Whether the path a link in ``rel`` names is, or was, one of the site's own pages."""
    source = re.sub(r"\.html$", ".qmd", page)
    path = includes.resolve_include(rel, source)
    if not os.path.isfile(path):
        path = re.sub(r"^(?:\.\.?/)+", "", source)
    folder, name = os.path.split(path)
    return folder in PAGE_DIRS and not name.startswith("_")


def is_filtered(rel: str, config: str, wide: bool) -> bool:
    """Whether the site's filter reads this file: a subfile, or a page the site renders."""
    if rel.startswith("_") or "/_" in rel:
        return True
    if wide:
        return rel in config
    return rel not in EXCLUDED_RE.findall(config) and os.path.basename(rel) != "README.qmd"


def link_of(match: "re.Match[str]") -> str:
    return match["page"] + "#" + match["id"]


def wanted_lines(base_ref: str, globs: List[str]) -> Optional[Tuple[Dict[str, Set[int]], "Counter[str]"]]:
    """Each file's added line numbers, and the links the diff deletes; None with no readable diff."""
    base = (diffscope.run_git(["merge-base", base_ref, "HEAD"]) or "").strip()
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", base, "--", *globs]) if base else None
    if diff is None:
        return None
    added, deleted = diffscope.parse_diff(diff)
    old = Counter(link_of(match) for text in deleted for match in LINK_RE.finditer(text))
    return {rel: set(lines) for rel, lines in added.items()}, old


def scan(rel: str, keep: Optional[Set[int]], old: "Counter[str]", held: Dict[str, Set[str]]) -> List[Finding]:
    """The findings in one file; ``keep`` None checks every line.

    Each deleted link in ``old`` excuses one added copy, and is used up by it.
    """
    lines = diffscope.read_lines(rel) or []
    found = []
    for i, text, chunk in prose_lines(lines):
        if chunk or (keep is not None and i + 1 not in keep):
            continue
        if any(ALLOW_RE.search(line) for line in lines[max(i - 1, 0):i + 1]):
            continue
        for match in LINK_RE.finditer(text):
            link, pages = link_of(match), held.get(match["id"], set())
            if len(pages) != 1 or not names_a_page(rel, match["page"]):
                continue
            if old[link]:
                old[link] -= 1
                continue
            found.append(Finding(rel, i + 1, link, next(iter(pages))))
    return found


def format_message(f: Finding) -> str:
    bare = f.link.split("#", 1)[1]
    return (f"This link names the page, ({f.link}), and would go stale if #{bare} moved. "
            f"Link by the id alone: [text](#{bare}) or @{bare}. This site's filter finds the page, "
            f"which is {f.holder}.")


def main() -> int:
    base_ref = os.environ.get("CPP_BASE_REF", "").strip()
    globs = os.environ.get("CPP_GLOBS", "").split() or DEFAULT_GLOBS.split()
    fail = diffscope.env_flag("CPP_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CPP_WHOLE_TREE", False)
    config = site_config()
    filters = web_filters(config)
    wide = bool(SITE_XREFS_RE.search(filters))
    if not wide and not QWX_RE.search(filters):
        print("check-page-prefixed-links: this site's web pages run no filter that finds an id's page "
              "(Morrison-Lab/qwx adds one), so its links need the page name. Skipped.")
        return 0
    wanted: Dict[str, Optional[Set[int]]]
    if whole_tree:
        wanted, old = {rel: None for rel in diffscope.git_paths(["ls-files", "--", *globs]) or []}, Counter()
    elif not base_ref:
        print("check-page-prefixed-links: no base ref, so there is no diff to check. Skipped.")
        return 0
    else:
        read = wanted_lines(base_ref, globs)
        if read is None:
            print(f"::warning::check-page-prefixed-links: could not diff against '{base_ref}'. Skipped.")
            return 0
        wanted, old = dict(read[0]), read[1]
    wanted = {rel: lines for rel, lines in (diffscope.drop_ignored(wanted, "CPP_PATHS_IGNORE") or {}).items()
              if is_filtered(rel, config, wide)}
    held = holders(config, wide) if wanted else {}
    found = [f for rel in sorted(wanted) for f in scan(rel, wanted[rel], old, held)]
    level = "error" if fail else "warning"
    for f in found:
        print(f"::{level} file={diffscope.escape_property(f.rel)},line={f.line}::{format_message(f)}")
    print(f"check-page-prefixed-links: {len(found)} link(s) name a page in {len(wanted)} file(s) examined.")
    return 1 if found and fail else 0


if __name__ == "__main__":
    sys.exit(main())
