#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a numbered coefficient of a covariate that is named with a letter.

The lab's rule (Ezra, 2026-12-03; psw
``chapters/notation/covariate-symbols.qmd``; gha#2322): when covariates are
named with distinct letters, each coefficient takes its covariate's letter as
its subscript, as in ``\hcoef{w} w + \hcoef{a} a + \hcoef{wa} w a``, not
``\hcoef{1} w + \hcoef{2} a + \hcoef{3} w a``. The reader then need not
remember which number goes with which covariate.

What is flagged, in math on lines a PR adds to ``.qmd``, ``.Rmd`` and ``.md``
files: a macro from ``CNC_MACROS`` (default ``\coef \hcoef \Coef``) with a
number other than 0 as its argument, when the whole rest of the term is one or
more covariate names: single letters, or words in ``\text{...}``.

What is not flagged:

- the intercept, ``\coef{0}``;
- a term whose factor is indexed (``x_1``, ``\predvar_j``), raised to a power
  (``w^2``), a function's value (``f(w)``), or another macro;
- a coefficient with no factor, as in ``\coef{1} = 0``;
- ``\coef{1} x`` where ``x`` is the only covariate named beside a numbered
  coefficient in the same math, as in a regression on one generic predictor;
- code fences and code spans, HTML comments, and YAML front matter;
- a line carrying, or following,
  ``<!-- check-coef-subscripts: allow: <reason> -->``. Before a display
  equation, the comment covers the whole equation, which can hold no comment.

The diff model (added lines only, moved lines exempt, skip-not-fall-back) and
the Markdown reading come from ``check-write-idiom``, and the math spans from
``check-common/mdmask.py``, so keep both directories beside this one.

Configuration (environment variables, set by the composite action):
  CNC_MACROS  Space/comma-separated coefficient macros.
  CNC_BASE_REF, CNC_GLOBS, CNC_PATHS_IGNORE, CNC_FAIL, CNC_WHOLE_TREE
as for ``check-write-idiom``, but CNC_FAIL defaults to false (warn only).
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
diffscope, mdmask = engine.diffscope, engine.mdmask

DEFAULT_GLOBS = "*.qmd *.Rmd *.md"
DEFAULT_MACROS = r"\coef \hcoef \Coef"
_DEFAULT_FAIL = False

ALLOW_RE = re.compile(r"<!--\s*check-coef-subscripts:\s*allow:\s*(?!-->)\S.*?-->")
NEVER_RE = re.compile(r"(?!x)x")

# One covariate name: a letter of its own, or a word in a text command. Upright
# ``\mathrm{log}`` is an operator.
NAME = (r"(?:(?<!\\)[A-Za-z](?!\s*(?:[_^'(]|\\(?:left|paren|prime)\b))"
        r"|\\(?:text|textit|textrm|mathit)\{[A-Za-z][\w.-]*\}(?!\s*(?:[_^'(]|\\(?:left|paren|prime)\b)))")
TIMES = r"(?:\s|\\[,;: ]|\\(?:cdot|times)(?![A-Za-z]))*"
# What may follow the term: the end of the math, an operator, a relation, a
# closing delimiter, or the next cell or row.
TERM_END = (r"(?=\s*(?:$|[-+=&),.;:|\]}<>]|\\\\|\\[}]|\\(?:right|mid|q?quad|approx|sim|eqdef|coloneqq|"
            r"pm|mp|le|leq|ge|geq|lt|gt|ne|neq|rangle|rvert)(?![A-Za-z])))")


class Finding(NamedTuple):
    line: int
    text: str     # the term as written
    better: str   # the coefficient with its covariates as the subscript


def term_pattern(macros: List[str]) -> "re.Pattern[str]":
    """Matches a numbered coefficient and the covariate names it multiplies."""
    names = "|".join(re.escape(m.lstrip("\\")) for m in macros)
    return re.compile(rf"\\(?P<macro>{names})\s*\{{\s*[1-9]\d*\s*\}}{TIMES}"
                      rf"(?P<factor>{NAME}(?:{TIMES}{NAME})*){TERM_END}")


def numbered_terms(math: str, pattern: "re.Pattern[str]") -> List[Tuple[str, str]]:
    r"""``(term, coefficient to write)`` for each flagged term of one math span."""
    terms = [(m, re.findall(NAME, re.sub(r"\\(?:cdot|times)", " ", m.group("factor"))))
             for m in pattern.finditer(math)]
    for _, names in terms:
        if len(names) > 2 and names[-2] == "d":
            del names[-2:]  # the differential of an integral, as in ``w\, dw``
    if {name.lower() for _, names in terms for name in names} == {"x"}:
        return []
    return [(" ".join(m.group(0).split()), f"\\{m.group('macro')}{{{''.join(names)}}}")
            for m, names in terms]


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    macros = re.split(r"[\s,]+", os.environ.get("CNC_MACROS", "").strip() or DEFAULT_MACROS)
    pattern = term_pattern(macros)
    prose, examined = engine.scan_markdown(lines, lambda masked: [masked], NEVER_RE)
    found: List[Finding] = []
    in_display = False
    opened = 0  # the line the current display equation opens on
    for number, masked in prose:
        was_open = in_display
        spans, in_display = mdmask.math_spans(masked, in_display)
        starts = [opened if was_open and start == 0 else number for start, _ in spans]
        if in_display and not (was_open and len(spans) == 1 and spans[0] == (0, len(masked))):
            opened = number
        for (start, end), first in zip(spans, starts):
            if any(ALLOW_RE.search(lines[n - 1]) for n in {number, number - 1, first, first - 1} if n > 0):
                continue
            found.extend(Finding(number, *hit) for hit in numbered_terms(masked[start:end], pattern))
    return found, examined


def format_message(finding: Finding) -> str:
    return (f"'{finding.text}': the covariate has a letter for a name, so its coefficient takes that letter, "
            f"not a number, as its subscript. Write '{finding.better}' (psw, covariate symbols). Numbers stay "
            f"with numbered covariates, as in \\coef{{1}} x_1. To keep the number, add "
            f"<!-- check-coef-subscripts: allow: <reason> -->.")


def main() -> int:
    engine.DEFAULT_GLOBS = DEFAULT_GLOBS
    return engine.main(
        scan=scan_file, prefix="CNC_", name="coefficient-subscript",
        clean="No numbered coefficient of a letter-named covariate.",
        summary="number the coefficient of a letter-named covariate.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
