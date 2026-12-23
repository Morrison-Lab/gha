#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a notes page of definitions and examples that shows no figure.

psw's "Show each idea applied and in a figure" says to give every topic at
least one figure, and that a page of definitions with no figure and no data is
incomplete (Ezra, 2026-12-15: "we should be trying harder to add figures"). The
other figure checks read one div or one claim, so a page whose examples each
carry a ``no-figure`` comment passes them all (gha#2477).

A page is a file the globs match whose name does not start with ``_``. It is
read with its ``include`` shortcodes expanded, so a figure or a definition in a
subfile counts. A page is reported when it holds at least ``CPF_MIN_DIVS``
definition and example divs (``#def-``, ``#exm-``; default 3) and none of:

- a Markdown image, an ``<img>``, or an ``<svg>`` tag;
- a ``#fig-`` div;
- a chunk with a ``fig-`` label, a ``fig-cap``, or a ``fig-alt``, as an option
  line or in the chunk header;
- a ``{mermaid}`` or ``{dot}`` chunk.

A figure in an HTML comment or in a plain code fence draws nothing, so it does
not count, and neither does a reference to a figure on another page. A page is
exempt when it, or a file it includes, holds
``<!-- check-page-figures: allow: <reason> -->``. The reason is required.

A page is in scope when a pull request adds a line to it or to a file it
includes. An added line whose exact text was also deleted in the same diff is
moved, not new. With no base ref, or when the diff cannot be computed, the check
skips rather than reading the whole tree.

The check cannot tell whether a figure shows the page's ideas, so a reviewer
still reads for that. It warns by default (``CPF_FAIL`` defaults to false).

Configuration (environment variables, set by the composite action):
  CPF_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree => skip.
  CPF_GLOBS         Space-separated patterns of the pages to read (default '*.qmd').
  CPF_PATHS_IGNORE  Comma/newline-separated glob patterns of pages to skip.
  CPF_MIN_DIVS      Fewest definition and example divs of a judged page (default 3).
  CPF_FAIL          "true" => exit 1 on a finding; default "false" => warnings.
  CPF_WHOLE_TREE    "true" => read every page the globs match.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "build_dependency_graph", HERE.parent / "build-dependency-graph" / "build_dependency_graph.py")
assert _spec is not None and _spec.loader is not None
bdg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bdg)

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
_DEFAULT_MIN_DIVS = 3

# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-page-figures:\s*allow:\s*(?!-->)\S")
DIV_RE = re.compile(r"^\s*:{3,}.*#(def|exm)-")
# An image's alt text can run on to the next line, and its target can be a reference.
MARKUP_FIGURE_RE = re.compile(
    r"!\[(?:.*\]\(|[^\]]*\]\[|[^\]]*$)|<(?:img|svg)\b|^\s*:{3,}.*#fig-")
CHUNK_RE = re.compile(r"^\s*(?:`{3,}|~{3,})\s*\{([A-Za-z][\w-]*)(.*)$")
DIAGRAM_ENGINES = {"mermaid", "dot"}
HEADER_FIGURE_RE = re.compile(
    r"^\s+fig-[\w-]+\s*[,}]|\blabel\s*=\s*[\"']?fig-|\bfig[.-](?:cap|alt)\s*=")
OPTION_FIGURE_RE = re.compile(r"^\s*(?:#|//|%%)\|\s*(?:label:\s*[\"']?fig-|fig-cap\b|fig-alt\b)")

ADVICE = ("Add a figure that shows one of its ideas, or data the examples use. For a page that "
          "nothing can illustrate, say why in <!-- check-page-figures: allow: <reason> -->.")


class PageReport(NamedTuple):
    divs: int
    has_figure: bool
    allowed: bool
    sources: Dict[str, Set[int]]  # the lines the page shows, by file


def read_page(page: Path, root: Path) -> PageReport:
    """What one page holds, with its includes expanded."""
    divs = 0
    figure = allowed = in_comment = False
    fence = ""
    is_chunk = False
    sources: Dict[str, Set[int]] = {}
    for raw, source, number, via in bdg.expand_traced(page, (page,)):
        for path, line in ((source, number), *via):
            sources.setdefault(os.path.relpath(path, root), set()).add(line)
        mark = None if in_comment else mdmask.FENCE_RE.match(raw)
        if fence:
            figure = figure or (is_chunk and OPTION_FIGURE_RE.match(raw) is not None)
            if mark and mark.group(1).startswith(fence) and not raw.strip().strip(fence[0]):
                fence = ""
            continue
        if mark and not (mark.group(1)[0] == "`" and "`" in raw.strip().lstrip("`")):
            fence = mark.group(1)
            chunk = CHUNK_RE.match(raw)
            is_chunk = chunk is not None
            figure = figure or bool(chunk and (chunk.group(1) in DIAGRAM_ENGINES
                                               or HEADER_FIGURE_RE.search(chunk.group(2))))
            continue
        text = raw if in_comment else mdmask.mask_code_spans(raw)
        allowed = allowed or ALLOW_RE.search(text) is not None
        text, in_comment = mdmask.mask_markdown_line(text, in_comment)
        divs += DIV_RE.match(text) is not None
        figure = figure or MARKUP_FIGURE_RE.search(text) is not None
    return PageReport(divs, figure, allowed, sources)


def added_lines(base_ref: str) -> Optional[Dict[str, Set[int]]]:
    """The lines the diff adds, by file, without moved and blank ones."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", "--relative",
                              base.strip()])
    if diff is None:
        return None
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in numbered.items() if text.strip() and text not in deleted}
            for path, numbered in added.items()}


def touches(report: PageReport, added: Dict[str, Set[int]]) -> bool:
    """Whether the diff adds a line the page shows."""
    return any(added.get(path, set()) & lines for path, lines in report.sources.items())


def main() -> int:
    base_ref = os.environ.get("CPF_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CPF_WHOLE_TREE", False)
    fail = diffscope.env_flag("CPF_FAIL", _DEFAULT_FAIL)
    globs = os.environ.get("CPF_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CPF_PATHS_IGNORE", "")))
    try:
        min_divs = int(os.environ.get("CPF_MIN_DIVS", "").strip() or _DEFAULT_MIN_DIVS)
    except ValueError:
        print("::error::min-divs is not a whole number.")
        return 2

    added = None if whole_tree or not base_ref else added_lines(base_ref)
    if added is None and not whole_tree:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the page-figures check for this run "
              f"({reason}; not falling back to a whole-tree scan).")
        return 0

    root = Path.cwd().resolve()
    names = [n for n in diffscope.git_paths(["ls-files", "--", *globs]) or []
             if not Path(n).name.startswith("_") and Path(n).is_file()
             and not diffscope.ignored(n, ignores)]
    severity = "error" if fail else "warning"
    read = findings = 0
    for name in names:
        report = read_page((root / name).resolve(), root)
        if added is not None and not touches(report, added):
            continue
        read += 1
        if report.divs < min_divs or report.has_figure or report.allowed:
            continue
        findings += 1
        print(f"::{severity} file={diffscope.escape_property(name)},line=1::This page holds {report.divs} definitions and "
              f"examples, and no figure. {ADVICE}")
    scope = "whole tree" if whole_tree else f"pages that show a line added since {base_ref}"
    print(f"Read {read} page(s) (scope: {scope}); {findings} with no figure.")
    return 1 if findings and fail else 0


if __name__ == "__main__":
    sys.exit(main())
