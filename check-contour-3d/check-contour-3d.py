#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a contour or level-curve plot that has no matching 3D surface plot, and
a plotly 3D scene that leaves its aspect ratio to plotly.

The lab's rule (Ezra, 2026-11-03; Morrison-Lab/gha#1443): every contour plot
of a function of two variables gets a matching 3D surface plot of the same
function, so a reader sees the surface the level curves slice.

A contour call is one of ``geom_contour``, ``geom_contour_filled``,
``stat_contour``, ``add_contour``, ``contour(`` (base R, matplotlib's
``.contour(`` and ``.contourf(``), ``Plot.contour`` or a plotly
``type = "contour"``, inside a code fence.

A file has a 3D plot when any of these holds:

- it holds a 3D call in a code fence (``add_surface``, ``plot_surface``,
  ``plot_trisurf``, ``persp``, ``persp3d``, ``type = "surface"``);
- it includes a 3D figure subfile (``{{< include ..._3d.qmd >}}`` or
  ``...-3d.qmd``);
- a sibling subfile named ``<stem>-3d.qmd`` sits beside it;
- it holds an HTML comment ``<!-- no-3d: reason -->`` with a non-empty
  reason, for a contour plot that is not of a function of two variables, such
  as a density estimated from data.

The second rule (gha#1993, from Ezra's question of 2026-11-12 about a 3D figure
on lds) reads each executable chunk that draws a plotly 3D trace
(``add_surface``, ``add_mesh``, ``type = "surface"``, ``"scatter3d"``, or
another 3D type, ``go.Surface``, ``go.Scatter3d``, or another 3D class,
``px.scatter_3d``, ``px.line_3d``). A trace that names no type, as in
``plot_ly(x = ~a, y = ~b, z = ~c)``, is not seen. The chunk must set
``aspectmode`` or ``aspectratio``. Plotly's default,
``"auto"``, scales each axis to its data unless one range is more than four
times the others, so the box can draw tall and thin. The comment
``<!-- aspectmode-ok: reason -->`` anywhere in the file exempts the file.

Whole paths are exempt through ``paths-ignore``.

The two plots are one figure with two subfigures (Ezra, 2026-11-12;
Morrison-Lab/psw#626; gha#1999), so a contour figure that has a 3D plot is also
reported when the two do not share a ``#fig-`` div. They share one when a
``#fig-`` div, in this file or in a file that includes it (through other
includes too), holds both, each written there or included, or when one chunk
draws both. Every tracked ``.qmd``, ``.Rmd`` and ``.md`` file is read for the
div, whatever the globs and the ignored paths say. The ``no-3d``
comment exempts this too, and ``C3D_REQUIRE_PAIRED=false`` turns the rule off.

Design notes, in the model of ``check-exm-figures``, whose parsing and git
helpers this script imports through ``check-one-div-per-subfile``:

- **File-level existence.** Whether a 3D plot exists is tested per file, so a
  file with two contour figures and one 3D plot has one. Whether the two are
  paired is tested per figure.
- **Diff-scoped by default.** A contour call is reported only when its code
  fence holds a line the diff adds, so existing figures are never reflagged.
  An added line whose exact text was also deleted in the same diff is moved,
  not new, and a blank added line is not content.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``C3D_WHOLE_TREE=true`` scans
  every tracked file, which measures how many contour figures lack a 3D plot.
- **Warn-only by default** (``C3D_FAIL`` defaults to false) while the corpus
  catches up; set it to true to block.
- **The search space is reported**: files, lines and contour figures.

Configuration (environment variables, set by the composite action):
  C3D_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  C3D_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  C3D_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  C3D_FAIL          "true" => fail on a contour plot with no 3D plot; default
                    "false".
  C3D_ASPECT_FAIL   "true" => fail on a 3D scene with no aspectmode; default
                    "true".
  C3D_WHOLE_TREE    "true" => scan every tracked matching file in full.
  C3D_REQUIRE_PAIRED  "false" => accept a 3D plot outside the contour's figure.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ods = _load_sibling("check-one-div-per-subfile")

# The git and file helpers come from check-common (gha#1856);
# the div and fence parsing still comes from check-one-div-per-subfile.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
from includes import resolve_include  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
PAGE_GLOBS = ("*.qmd", "*.Rmd", "*.md")
_DEFAULT_FAIL = False
_DEFAULT_ASPECT_FAIL = True

ADVICE = (
    "add a 3D surface plot of the same function as a second subfigure, in one "
    "#fig- div with this plot (a <name>-3d.qmd subfile, for example), or add "
    "<!-- no-3d: reason --> to the file"
)

PAIR_ADVICE = (
    "put both plots, as two subfigures, in one #fig- div, "
    "or add <!-- no-3d: reason --> to the file"
)

CONTOUR_RES = [re.compile(p) for p in (
    r"\b(?:geom|stat)_contour(?:_filled)?\s*\(",
    r"\badd_contour\s*\(",
    r"(?<![\w.])contour\s*\(",
    r"(?<![\w.])filled\.contour\s*\(",
    r"\.contourf?\s*\(",
    r"\bPlot\.contour\b",
    r"\btype\s*=\s*[\"']contour[\"']",
)]
SURFACE_RES = [re.compile(p) for p in (
    r"\badd_surface\s*\(",
    r"\bplot_surface\s*\(",
    r"\bplot_trisurf\s*\(",
    r"\bpersp3?d?\s*\(",
    r"\btype\s*=\s*[\"']surface[\"']",
)]
INCLUDE_3D_RE = re.compile(r"\{\{<\s*include\s+\S*[-_]3d\.qmd")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+[\"']?([^\s\"'>]+)")
FIG_ID_RE = re.compile(r"(?:^|[\s{])#fig-")
EXEMPT_RE = re.compile(r"<!--\s*no-3d:\s*(?!-->)\S")

SCENE_RE = re.compile(
    r"\badd_(?:surface|mesh)\s*\("
    r"|\btype[\"']?\s*[=:]\s*[\"'](?:surface|scatter3d|mesh3d|cone|streamtube|isosurface|volume)[\"']"
    r"|\bgo\.(?:Surface|Scatter3d|Mesh3d|Cone|Streamtube|Isosurface|Volume)\b"
    r"|\bpx\.(?:scatter|line)_3d\b")
# An aspectratio puts the scene in "manual" mode, so it is a stated choice too.
ASPECT_RE = re.compile(r"\b(?:scene\d*_)?aspect(?:mode|ratio)\b")
CODE_COMMENT_RE = re.compile(r"(?:^|\s)#.*")
ASPECT_OK_RE = re.compile(r"<!--\s*aspectmode-ok:\s*(?!-->)\S")
EXECUTABLE_RE = re.compile(r"\s*\{(?:r|python|julia)\b", re.IGNORECASE)
ASPECT_ADVICE = (
    "set the scene's aspectmode (or an aspectratio), usually to \"cube\", or to \"data\" when the axes "
    "share a unit (R: layout(scene = list(aspectmode = \"cube\")); Python: "
    "fig.update_scenes(aspectmode=\"cube\")), or add <!-- aspectmode-ok: reason --> "
    "to the file (gha#1993)"
)


class Figure(NamedTuple):
    start: int  # 1-based line of the opening code fence
    end: int    # 1-based line of the closing code fence
    first_call: int  # 1-based line of the first contour call


class Page(NamedTuple):
    figures: List[Figure]            # code fences with a contour call
    surfaces: List[int]              # lines of 3D calls inside code fences
    includes: List[Tuple[int, str]]  # (line, path) of each include shortcode
    fig_divs: List[Tuple[int, int]]  # first and last line of each #fig- div


def scan_page(lines: List[str]) -> Page:
    """The contour figures, 3D calls, includes and #fig- divs of one file."""
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    start = 0
    call = 0
    page = Page([], [], [], [])
    divs: List[Tuple[int, bool]] = []
    for idx, raw in enumerate(lines):
        if fence is None:
            raw, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(raw)
        if fence is None:
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                fence = (m.group(1)[0], len(m.group(1)))
                start = idx + 1
                call = 0
                continue
            page.includes.extend((idx + 1, i.group(1)) for i in INCLUDE_RE.finditer(raw))
            dm = ods.DIV_RE.match(raw)
            if dm and dm.group(2):
                divs.append((idx + 1, bool(FIG_ID_RE.search(ods.QUOTED_RE.sub("", dm.group(2))))))
            elif dm and divs:
                opened, is_fig = divs.pop()
                if is_fig:
                    page.fig_divs.append((opened, idx + 1))
            continue
        if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                and not m.group(2).strip()):
            if call:
                page.figures.append(Figure(start, idx + 1, call))
            fence = None
            continue
        if any(r.search(raw) for r in SURFACE_RES):
            page.surfaces.append(idx + 1)
        if not call and any(r.search(raw) for r in CONTOUR_RES):
            call = idx + 1
    return page


class Corpus:
    """Every page of the repository, to follow a figure through its includes."""

    def __init__(self, pages: Dict[str, Page]):
        self.pages = pages
        self.targets: Dict[str, List[Tuple[int, str, str]]] = {}
        self.includers: Dict[str, List[Tuple[str, int]]] = {}
        for rel, page in pages.items():
            self.targets[rel] = [(n, path, resolve_include(rel, path))
                                 for n, path in page.includes]
            for n, _, target in self.targets[rel]:
                self.includers.setdefault(target, []).append((rel, n))

    def has_surface(self, rel: str, seen: frozenset = frozenset()) -> bool:
        """Whether a file, or a file it includes, draws a 3D plot."""
        if rel not in self.pages or rel in seen:
            return False
        return bool(self.pages[rel].surfaces) or any(
            self.has_surface(target, seen | {rel}) for _, _, target in self.targets[rel])

    def shares_figure(self, rel: str, line: int) -> bool:
        """Whether a #fig- div around the line also holds a 3D plot."""
        page = self.pages[rel]
        for first, last in page.fig_divs:
            if not first <= line <= last:
                continue
            if any(first <= n <= last for n in page.surfaces):
                return True
            for n, path, target in self.targets[rel]:
                if first <= n <= last and (INCLUDE_3D_RE.search("{{< include " + path)
                                           or self.has_surface(target)):
                    return True
        return False

    def is_paired(self, rel: str, figure: Figure) -> bool:
        if any(figure.start <= n <= figure.end for n in self.pages[rel].surfaces):
            return True
        queue = [(rel, figure.start)]
        seen = set()
        while queue:
            here = queue.pop()
            if here in seen:
                continue
            seen.add(here)
            if self.shares_figure(*here):
                return True
            queue.extend(self.includers.get(here[0], []))
        return False


def has_3d_sibling(rel: str) -> bool:
    stem, _ = os.path.splitext(rel)
    return os.path.isfile(stem + "-3d.qmd") or os.path.isfile(stem + "_3d.qmd")


def is_satisfied(lines: List[str], has_surface: bool, rel: Optional[str]) -> bool:
    if has_surface:
        return True
    if any(INCLUDE_3D_RE.search(line) or EXEMPT_RE.search(line) for line in lines):
        return True
    return bool(rel) and has_3d_sibling(rel)


def scan_file(lines: List[str], keep: Optional[Set[int]],
              rel: Optional[str] = None) -> Tuple[List[Figure], int]:
    """Contour figures with no 3D plot that hold a kept line, and figures seen."""
    page = scan_page(lines)
    figures = page.figures
    if is_satisfied(lines, bool(page.surfaces), rel):
        return [], len(figures)
    missing = [f for f in figures
               if keep is None or any(f.start <= n <= f.end for n in keep)]
    return missing, len(figures)


def unpaired(lines: List[str], keep: Optional[Set[int]], rel: str,
             corpus: Corpus) -> List[Figure]:
    """Kept contour figures whose 3D plot is not in the same #fig- div."""
    if any(EXEMPT_RE.search(line) for line in lines):
        return []
    return [f for f in corpus.pages[rel].figures
            if (keep is None or any(f.start <= n <= f.end for n in keep))
            and not corpus.is_paired(rel, f)]


def load_corpus(globs: List[str]) -> Corpus:
    """Every page, ignored paths included, since any of them can hold the #fig- div."""
    pages: Dict[str, Page] = {}
    for rel in diffscope.git_paths(["ls-files", "--", *globs, *PAGE_GLOBS]) or []:
        content = diffscope.read_lines(rel)
        if content is not None:
            pages[rel] = scan_page(content)
    return Corpus(pages)


def scan_scenes(lines: List[str], keep: Optional[Set[int]]) -> List[int]:
    """Lines of the first 3D call in each kept chunk with no ``aspectmode``."""
    if any(ASPECT_OK_RE.search(line) for line in lines):
        return []
    found: List[int] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = executable = has_aspect = False
    start = call = 0
    for number, raw in enumerate(lines, 1):
        if fence is None:
            raw, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(raw)
        if fence is None:
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                fence = (m.group(1)[0], len(m.group(1)))
                executable = bool(EXECUTABLE_RE.match(m.group(2)))
                start, call, has_aspect = number, 0, False
            continue
        if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                and not m.group(2).strip()):
            fence = None
            if (executable and call and not has_aspect
                    and (keep is None or any(start <= n <= number for n in keep))):
                found.append(call)
            continue
        raw = CODE_COMMENT_RE.sub("", raw)
        has_aspect = has_aspect or bool(ASPECT_RE.search(raw))
        if not call and SCENE_RE.search(raw):
            call = number
    return found


class Report(NamedTuple):
    findings: List[Tuple[str, int, str]]  # (path, line of the first contour call, message)
    files: int
    lines: int
    figures: int
    skipped: bool
    scenes: Tuple[Tuple[str, int], ...] = ()  # (path, line of the first 3D call)


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool, require_paired: bool = True) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, int, str]] = []
    corpus: Optional[Corpus] = None
    scenes: List[Tuple[str, int]] = []
    files = lines = figures = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        missing, seen = scan_file(content, keep, rel)
        figures += seen
        scenes.extend((rel, line) for line in scan_scenes(content, keep))
        if seen and (missing or require_paired):
            corpus = corpus or load_corpus(globs)
        if missing and corpus and rel in corpus.pages:
            missing = [f for f in missing if not corpus.is_paired(rel, f)]
        findings.extend((rel, f.first_call, "Contour plot has no 3D surface plot. "
                         f"Fix: {ADVICE}") for f in missing)
        if missing or not seen or not require_paired:
            continue
        if corpus is None or rel not in corpus.pages:
            continue
        findings.extend((rel, f.first_call, "Contour plot and its 3D surface plot are "
                         f"separate figures. Fix: {PAIR_ADVICE}")
                        for f in unpaired(content, keep, rel, corpus))
    return Report(findings, files, lines, figures, False, tuple(scenes))


def main() -> int:
    base_ref = os.environ.get("C3D_BASE_REF", "").strip()
    globs = os.environ.get("C3D_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("C3D_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("C3D_FAIL", _DEFAULT_FAIL)
    aspect_fail = diffscope.env_flag("C3D_ASPECT_FAIL", _DEFAULT_ASPECT_FAIL)
    whole_tree = diffscope.env_flag("C3D_WHOLE_TREE", False)

    require_paired = diffscope.env_flag("C3D_REQUIRE_PAIRED", True)
    report = run_check(base_ref, globs, ignores, whole_tree, require_paired)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the contour-3D check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every contour figure the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s), "
        f"{report.figures} contour figure(s) (scope: {scope})."
    )
    severity = "error" if fail else "warning"
    for rel, line, message in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={line}::{message}")
    aspect_severity = "error" if aspect_fail else "warning"
    for rel, line in report.scenes:
        print(f"::{aspect_severity} file={diffscope.escape_property(rel)},line={line}::3D scene leaves its aspect "
              f"ratio to plotly. Fix: {ASPECT_ADVICE}")
    if not report.findings:
        print("Every examined contour figure has a 3D plot or a stated exemption.")
    else:
        print(f"\n{len(report.findings)} contour figure(s) need a paired 3D plot.")
    if report.scenes:
        print(f"{len(report.scenes)} 3D scene(s) set no aspectmode or aspectratio.")
    return 1 if (report.findings and fail) or (report.scenes and aspect_fail) else 0


if __name__ == "__main__":
    sys.exit(main())
