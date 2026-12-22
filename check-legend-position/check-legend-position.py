#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a figure whose legend is placed beside or above its plotting area.

The lab's rule (Ezra, 2026-12-07; Morrison-Lab/pdv's "Placing Legends" page) is
that a legend goes below the plotting area by default, because many readers open
a page on a phone, and a legend at the side makes everything in the figure
smaller (gha#2342). The exceptions the page names are direct labels, a figure
with no groups to name, and an inset legend that covers no data. Any other
exception says why in a comment.

What is flagged, in the code chunks of a page and in ``.R`` and ``.py`` files:

- ggplot2 and plotnine: ``legend.position``, or a guide's ``position``, set to
  ``"right"``, ``"left"``, or ``"top"``;
- matplotlib: a legend ``loc`` that starts with ``"outside"`` and is not
  ``"outside lower ..."``, or a ``legend()`` call whose ``bbox_to_anchor`` has an
  x over 1, or of 1 with a ``loc`` that is not a right one, unless its y is negative;
- plotly: a ``legend`` with ``orientation`` ``"v"``, or with an ``x`` over 1 and
  no ``orientation`` ``"h"``;
- Observable Plot: ``legend: true``, ``"swatches"``, or ``"ramp"`` on a scale,
  which draws it above the plot.

What is not flagged: a legend inside the plotting area, since the check cannot
see whether it covers data; one put above the plot by a coordinate, such as a y
over 1; a place that is computed, not written as a string; a legend left to the library's default place, unless
``CLP_IMPLICIT`` is true; a commented-out line; and code that carries
``check-legend-position: allow: <reason>`` in a comment on the line or on the
line before it. The reason is required.

With ``CLP_IMPLICIT=true`` it also flags code that draws a legend and says
nothing about its place, since ggplot2 and plotly put it at the right:

- a ggplot2 chunk that maps ``color``, ``fill``, ``shape``, or ``linetype``
  inside ``aes()``, with no ``legend.position``, no ``show.legend = FALSE``, no
  guide turned off, and no identity scale;
- a plotly chunk that sets ``showlegend`` to true with no horizontal legend.

A theme set for the whole project, as in ``.Rprofile``, is not read, so the
input is for a repository without one.

A finding is in scope when a pull request adds a line of the setting, or for an implicit
legend any line of the chunk. The rest of the diff model (moved lines exempt,
skip-not-fall-back) comes from ``check-write-idiom``, whose engine this script
reuses. Blocks by default (``CLP_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CLP_BASE_REF, CLP_GLOBS, CLP_PATHS_IGNORE, CLP_FAIL, CLP_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring), and
  CLP_IMPLICIT  "true" => also flag a legend left to its default place.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = "*.qmd *.Rmd *.R *.py"
_DEFAULT_FAIL = True
_DEFAULT_IMPLICIT = False
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"check-legend-position:\s*allow:\s*(?!-->|\*/)\S")

SCRIPT_SUFFIXES = (".R", ".r", ".py")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
CHUNK_RE = re.compile(r"^\s*\{([A-Za-z][\w-]*)[\s,}]")
SLASH_ENGINES = {"ojs", "js", "d3"}  # comments open with "//" here, and with "#" elsewhere
SPAN_LIMIT = 2000  # the most characters read inside one call

GGPLOT_FIX = 'theme(legend.position = "bottom")'
MATPLOTLIB_FIX = 'fig.legend(loc="outside lower center")'
PLOTLY_FIX = 'a legend with orientation "h" and a y below 0'
PLOT_FIX = 'plot.legend("color") after the plot'
SIDE = r"[\"'](right|left|top)[\"']"
GGPLOT_SIDE_RE = re.compile(rf"\blegend[._]position\s*=\s*{SIDE}")
GUIDE_RE = re.compile(r"\bguide_(?:legend|bins|custom|colou?r(?:bar|steps))\(")
GUIDE_SIDE_RE = re.compile(rf"(?<![\w.])position\s*=\s*{SIDE}")
OUTSIDE_RE = re.compile(r"\bloc\s*=\s*[\"']outside ([^\"'\n]{1,40})[\"']")
PLOT_LEGEND_RE = re.compile(r"\blegend\s*:\s*(true\b|[\"'](?:swatches|ramp)[\"'])")
MATPLOTLIB_LEGEND_RE = re.compile(r"\blegend\(")
ANCHOR_RE = re.compile(r"\bbbox_to_anchor\s*=\s*[(\[]\s*(-?[\d.]+)\s*(?:,\s*(-?[\d.]+))?")
RIGHT_LOC_RE = re.compile(r"\bloc\s*=\s*[\"'][^\"'\n]{0,40}right")
PLOTLY_LEGEND_RE = re.compile(r"\blegend[\"']?\s*[=:]\s*(?:(?:list|dict|go\.layout\.Legend)\(|\{)")
VERTICAL_RE = re.compile(r"\borientation[\"']?\s*[=:]\s*[\"']v[\"']")
HORIZONTAL_RE = re.compile(r"\borientation[\"']?\s*[=:]\s*[\"']h[\"']")
X_RE = re.compile(r"(?<![\w.])[\"']?x[\"']?\s*[=:]\s*(\d[\d.]*)")
PLOTLY_ARG_H_RE = re.compile(r"\blegend_orientation\s*=\s*[\"']h[\"']")
PLOTLY_ARG_RE = re.compile(r"\blegend_(?:orientation\s*=\s*[\"'](v)[\"']|x\s*=\s*(\d[\d.]*))")
AES_RE = re.compile(r"\baes\(")
MAPPED_RE = re.compile(r"\b(?:colou?r|fill|shape|linetype)\s*=(?!=)")
GGPLOT_RE = re.compile(r"\bggplot\(")
GGPLOT_PLACED_RE = re.compile(
    r"\blegend[._]position\b|\bshow[._]legend\s*=\s*(?:FALSE|False|F)\b"
    r"|\b(?:guide|colou?r|fill|shape|linetype)\s*=\s*(?:[\"']none[\"']|FALSE\b|guide_none\()"
    r"|\bscale_\w+_identity\(")
SHOWLEGEND_RE = re.compile(r"\bshowlegend\s*[=:]\s*(?:TRUE|True|true)\b")

MESSAGE = ("This code places {what}. Put a legend below the plotting area, as with {fix}, so the figure "
           "keeps its width on a phone (https://morrison-lab.github.io/pdv/chapters/legends.html). "
           "For an exception, say why in a 'check-legend-position: allow: <reason>' comment.")


class Finding(NamedTuple):
    line: int
    what: str
    fix: str
    first: int  # the lines that put the finding in scope
    last: int


def uncommented(line: str, mark: str) -> str:
    """A code line up to the comment that ``mark`` opens outside a string."""
    quote = ""
    skip = False
    for i, char in enumerate(line):
        if skip:
            skip = False
        elif quote:
            skip = char == "\\"
            quote = "" if char == quote else quote
        elif line.startswith(mark, i):
            return line[:i]
        elif char in "\"'":
            quote = char
    return line


def blocks(lines: List[str], path: str) -> Iterator[Tuple[int, List[str]]]:
    """``(first line number, uncommented code lines)`` of each chunk, or of a script."""
    if path.endswith(SCRIPT_SUFFIXES):
        yield 1, [uncommented(line, "#") for line in lines]
        return
    fence = ""
    start = 0
    chunk = None
    in_comment = False
    for number, line in enumerate(lines, 1):
        if not fence:
            line, in_comment = engine.mdmask.mask_markdown_line(
                line if in_comment else engine.mdmask.mask_code_spans(line), in_comment)
        mark = FENCE_RE.match(line)
        if not fence:
            if mark and "`" not in mark.group(2):
                fence, start = mark.group(1), number + 1
                chunk = CHUNK_RE.match(mark.group(2))
        elif mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            if chunk:
                comment = "//" if chunk.group(1).lower() in SLASH_ENGINES else "#"
                yield start, [uncommented(code, comment) for code in lines[start - 1:number - 1]]
            fence = ""


def inside(code: str, start: int) -> str:
    """The text from just after an opening bracket to the bracket that closes it."""
    depth = 1
    for i in range(start, min(len(code), start + SPAN_LIMIT)):
        depth += (code[i] in "([{") - (code[i] in ")]}")
        if depth == 0:
            return code[start:i]
    return ""


def over_one(number: str) -> bool:
    """Whether a number written in code is more than 1."""
    try:
        return float(number) > 1
    except ValueError:
        return False


class Hit(NamedTuple):
    start: int  # offsets of the setting in the code
    end: int
    what: str
    fix: str


def matplotlib_beside(code: str) -> Iterator[Hit]:
    """Legends anchored at the right edge or past it, and not hung inside it or below."""
    for m in MATPLOTLIB_LEGEND_RE.finditer(code):
        span = inside(code, m.end())
        anchor = ANCHOR_RE.search(span)
        if not anchor or (anchor.group(2) or "").startswith("-"):
            continue
        at_edge = anchor.group(1) in ("1", "1.0", "1.") and not RIGHT_LOC_RE.search(span)
        if at_edge or over_one(anchor.group(1)):
            yield Hit(m.end() + anchor.start(), m.end() + anchor.end(),
                      f"a matplotlib legend anchored at x = {anchor.group(1)}, beside the plot",
                      MATPLOTLIB_FIX)


def plotly_beside(code: str) -> Iterator[Hit]:
    """Vertical legends, and legends past the right edge that are not horizontal."""
    for m in PLOTLY_LEGEND_RE.finditer(code):
        span = inside(code, m.end())
        if HORIZONTAL_RE.search(span):
            continue
        side = VERTICAL_RE.search(span)
        x = X_RE.search(span)
        if side or (x and over_one(x.group(1))):
            at = side or x
            where = "that is vertical" if side else f"at x = {x.group(1)}"
            yield Hit(m.end() + at.start(), m.end() + at.end(),
                      f"a plotly legend {where}, beside the plot", PLOTLY_FIX)
    for m in () if PLOTLY_ARG_H_RE.search(code) else PLOTLY_ARG_RE.finditer(code):
        if m.group(1) or over_one(m.group(2)):
            where = "that is vertical" if m.group(1) else f"at x = {m.group(2)}"
            yield Hit(m.start(), m.end(), f"a plotly legend {where}, beside the plot", PLOTLY_FIX)


def placed_beside(code: str) -> Iterator[Hit]:
    """Each legend given a place beside or above its plot."""
    for m in GGPLOT_SIDE_RE.finditer(code):
        yield Hit(m.start(), m.end(), f"a ggplot2 legend at the {m.group(1)}", GGPLOT_FIX)
    for guide in GUIDE_RE.finditer(code):
        m = GUIDE_SIDE_RE.search(inside(code, guide.end()))
        if m:
            yield Hit(guide.end() + m.start(), guide.end() + m.end(),
                      f"a ggplot2 legend at the {m.group(1)}", GGPLOT_FIX)
    for m in OUTSIDE_RE.finditer(code):
        if not m.group(1).lstrip().startswith("lower"):
            yield Hit(m.start(), m.end(),
                      f"a matplotlib legend outside the plot, at the {m.group(1).strip()}",
                      MATPLOTLIB_FIX)
    for m in PLOT_LEGEND_RE.finditer(code):
        yield Hit(m.start(), m.end(),
                  f"an Observable Plot legend above the plot (legend: {m.group(1)})", PLOT_FIX)
    yield from matplotlib_beside(code)
    yield from plotly_beside(code)


def left_to_default(code: str) -> Iterator[Hit]:
    """Each legend the code draws and gives no place."""
    plot = GGPLOT_RE.search(code)
    if plot and not GGPLOT_PLACED_RE.search(code) and any(
            MAPPED_RE.search(inside(code, m.end())) for m in AES_RE.finditer(code)):
        yield Hit(plot.start(), plot.end(), "a ggplot2 legend at its default place, the right", GGPLOT_FIX)
    shown = SHOWLEGEND_RE.search(code)
    if shown and not HORIZONTAL_RE.search(code) and not VERTICAL_RE.search(code):
        yield Hit(shown.start(), shown.end(), "a plotly legend at its default place, the right", PLOTLY_FIX)


def find_all(lines: List[str], path: str, implicit: bool = False) -> List[Finding]:
    """Every legend placed beside or above its plot."""
    found: List[Finding] = []
    for first, block in blocks(lines, path):
        code = "\n".join(block)
        hits = [(hit, False) for hit in placed_beside(code)]
        if implicit:
            hits += [(hit, True) for hit in left_to_default(code)]
        for hit, whole in hits:
            line = first + code.count("\n", 0, hit.start)
            last = first + code.count("\n", 0, hit.end)
            if any(ALLOW_RE.search(text) for text in lines[max(0, line - 2):last]):
                continue
            scope = (first, first + len(block) - 1) if whole else (line, last)
            found.append(Finding(line, hit.what, hit.fix, *scope))
    return sorted(set(found))


def scan_file(lines: List[str], keep: Optional[Set[int]], path: str) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    implicit = os.environ.get("CLP_IMPLICIT", str(_DEFAULT_IMPLICIT)).strip().lower() == "true"
    found = [f for f in find_all(lines, path, implicit)
             if keep is None or keep.intersection(range(f.first, f.last + 1))]
    return found, len(lines)


scan_file.wants_scope = scan_file.wants_path = True


def format_message(finding: Finding) -> str:
    return MESSAGE.format(what=finding.what, fix=finding.fix)


def main() -> int:
    os.environ.setdefault("CLP_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CLP_", name="legend-position",
        clean="No legend is placed beside or above its plot.",
        summary="place a legend beside or above its plot.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
