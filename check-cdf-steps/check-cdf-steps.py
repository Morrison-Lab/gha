#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a discrete CDF or quantile function drawn with vertical connectors.

The lab's rule (Ezra, 2026-12-14; ai-config
``shared/writing/graph-and-equation-defaults.md``; ai-config#6734): the CDF of
a discrete distribution, and its quantile function, are drawn as separate flat
pieces, with a closed dot at the end that holds the value and an open dot at
the end that skips it. ``geom_step()`` and its relatives join the pieces with
vertical lines, so a reader cannot tell which value the function takes at a
jump.

What is flagged, on lines a PR adds, in the code chunks of ``.qmd`` and
``.Rmd`` files and in ``.R`` and ``.py`` files:

- ``stat_ecdf()``, ``plot(ecdf(...))``, matplotlib's ``.ecdf()``, and seaborn's
  ``ecdfplot()``, which always draw a CDF;
- ``geom_step()``, matplotlib's ``.step()`` and ``drawstyle="steps"``, and
  plotly's ``shape = "hv"`` (or ``"vh"``), when the same chunk, or the same
  script, names a CDF or a quantile function, or calls ``pbinom()``,
  ``qpois()``, or another discrete distribution's function.

A step plot of anything else passes: a survival curve, a cumulative hazard, an
ROC curve, a learning-rate schedule. So do a commented-out line, and a line
carrying, or following, ``check-cdf-steps: allow: <reason>`` in a comment. The
comment may also sit right before a chunk, where readers of the page do not
see it, and then it covers the whole chunk.

The diff model (added lines only, moved lines exempt, skip-not-fall-back)
comes from ``check-write-idiom``, so keep that directory and ``check-common``
beside this one.

Configuration (environment variables, set by the composite action):
  CDS_BASE_REF, CDS_GLOBS, CDS_PATHS_IGNORE, CDS_FAIL, CDS_WHOLE_TREE
as for ``check-write-idiom``, but CDS_FAIL defaults to false (warn only).
"""

import importlib.util
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
mdmask = engine.mdmask

DEFAULT_GLOBS = "*.qmd *.Rmd *.R *.py"
_DEFAULT_FAIL = False

ALLOW_RE = re.compile(r"check-cdf-steps:\s*allow:\s*(?!-->)\S")
COMMENT_RE = re.compile(r"\s*(?:#(?!\|)|//(?!\|))")
# Calls that draw a CDF whatever the chunk says.
CDF_CALL_RE = re.compile(r"\bstat_ecdf\(|\becdfplot\(|\.ecdf\(|\bplot\(\s*(?:stats::)?ecdf\(")
# Calls that draw any step function.
STEP_CALL_RE = re.compile(
    r"\bgeom_step\(|\.step\(|\bdrawstyle\s*=\s*[\"']steps[\w-]*[\"']"
    r"|\b(?:line_)?shape[\"']?\s*[:=]\s*[\"'](?:hv|vh)[\"']")
# Words that say the step function is a CDF or a quantile function. "CDF" may
# be part of a name (`cdf_x`, `inverse_cdf`), but not of another word.
DISTRIBUTION_RE = re.compile(
    r"(?<![a-z])e?cdfs?(?![a-z])|cumulative distribution|(?<!sample )quantile[ _-]function"
    r"|\b[pq](?:binom|geom|hyper|nbinom|pois)\(", re.IGNORECASE)


class Finding(NamedTuple):
    line: int
    call: str  # the call as written


def code_blocks(lines: List[str], path: str) -> List[Tuple[int, int]]:
    """``(first, last)`` line numbers of each executable chunk, or of a script."""
    if not path.lower().endswith((".qmd", ".rmd")):
        return [(1, len(lines))]
    blocks: List[Tuple[int, int]] = []
    fence, start, runs = "", 0, False
    for number, line in enumerate(lines, 1):
        match = mdmask.FENCE_RE.match(line)
        if not match:
            continue
        marks, info = match.groups()
        if not fence:
            fence, start, runs = marks, number + 1, info.startswith("{")
        elif marks[0] == fence[0] and len(marks) >= len(fence) and not info:
            if runs:
                blocks.append((start, number - 1))
            fence = ""
    return blocks


def scan_file(lines: List[str], keep: Optional[Set[int]], path: str) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    found: List[Finding] = []
    for first, last in code_blocks(lines, path):
        # The line before the opening fence covers the chunk.
        if first > 2 and ALLOW_RE.search(lines[first - 3]):
            continue
        about_cdf = DISTRIBUTION_RE.search("\n".join(lines[first - 1:last]))
        for number in range(first, last + 1):
            line = lines[number - 1]
            if (keep is not None and number not in keep) or COMMENT_RE.match(line):
                continue
            call = CDF_CALL_RE.search(line) or (about_cdf and STEP_CALL_RE.search(line))
            if call and not any(ALLOW_RE.search(text) for text in lines[max(number - 2, 0):number]):
                found.append(Finding(number, call.group(0).lstrip(".").rstrip("( ")))
    return found, len(lines)


# The engine passes the added lines and the path to a scanner that asks.
scan_file.wants_scope = True  # type: ignore[attr-defined]
scan_file.wants_path = True  # type: ignore[attr-defined]


def format_message(finding: Finding) -> str:
    return (f"'{finding.call}' joins the flat pieces of a CDF or quantile function with vertical lines, so a "
            f"reader cannot tell which value it takes at a jump. For a discrete distribution, draw one "
            f"horizontal segment per piece, with a closed dot at the end that holds the value and an open dot "
            f"at the end that skips it. If this figure is not a discrete CDF or quantile function, add a "
            f"comment 'check-cdf-steps: allow: <reason>' on the line before the call or the chunk.")


def main() -> int:
    engine.DEFAULT_GLOBS = DEFAULT_GLOBS
    return engine.main(
        scan=scan_file, prefix="CDS_", name="CDF-steps",
        clean="No CDF or quantile function drawn with vertical connectors.",
        summary="draw a CDF or quantile function with vertical connectors.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
