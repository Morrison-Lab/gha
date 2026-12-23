#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a definition div that shows more than its defining equation.

The lab's rule (Ezra, 2026-10-29; psw ``chapters/defining-terms.qmd``): a
definition div holds only the equation that links the symbol of the defined term
to its definitional expression. An equality between expressions, or an
equivalence between concepts, is stated as a result (``#thm-``, ``#lem-``,
``#cor-`` or ``#prp-``) after the definition.

The check reads every ``#def-`` div and flags it when

- a display equation chains equalities: it has a defining operator (``:=``,
  ``\eqdef``, ``\coloneqq``, ``\triangleq``) followed by another top-level ``=``,
  or, with no defining operator, two or more top-level ``=``;
- the div displays more than one equation; or
- the prose says the defined concept is equivalent to something else
  ("equivalently", "in other words", "is equivalent to", "is the same as",
  "also written", "which equals"); or
- a display has no left-hand side: no relation symbol (``=``, a defining
  operator, an order relation, ``\in``, ``\sim``, ``\to``, ``:`` and the rest
  of ``RELATION_RE``) appears anywhere in its math, so it shows the definitional
  expression without the symbol it defines (Ezra, 2026-12-19, gha#2535).
  A relation inside brackets counts here, so ``\Prf{X = x}`` alone passes:
  the test errs toward passing.
  ``<!-- def-lhs-ok: reason -->`` in the div exempts this reason alone.

It cannot tell which side of a single ``a = b`` is the defined symbol, so a
definition that displays one equation between two expressions is not flagged.
A display with cases (``\begin{cases}``), or several defining equations that each
carry their own defining operator, is not flagged for its number of equations.
Equations separated by ``\quad`` or ``\qquad`` are read one at a time,
so a display that lists two defining equations, or an index range such as
``i = 1, \ldots, n``, is not a chain.
The check fails by default (gha#1479):
a whole-tree sample over lds, mds, pds, sds and psw found every sampled hit a real violation.
``<!-- def-equiv-ok: reason -->`` in the div exempts it.

A div is checked when the diff adds a line inside it, or always with
``DE_WHOLE_TREE=true``. A div that the diff moves whole is not checked.
No base-ref means the run is skipped.

Configuration (environment variables, set by the composite action):
  DE_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  DE_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  DE_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  DE_FAIL          "false" => warning annotations only; default "true".
  DE_WHOLE_TREE    "true" => check every definition div in the tree.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Callable, Container, Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True

ADVICE = (
    "write the defined symbol on the left of a bare expression "
    "(\\obsloss{i} = H(\\vp_i, \\vq_i), not H(\\vp_i, \\vq_i)), or add "
    "<!-- def-lhs-ok: reason --> when the display is not the defining equation; "
    "keep only the equation linking the defined symbol to its definitional "
    "expression in the definition, state the equality or equivalence as a "
    "#thm-, #lem-, #cor- or #prp- div after it, or add "
    "<!-- def-equiv-ok: reason --> to the definition"
)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ID_RE = re.compile(r"#(def-[A-Za-z0-9_-]+)")
ALLOW_RE = re.compile(r"<!--\s*def-equiv-ok\b", re.IGNORECASE)
LHS_ALLOW_RE = re.compile(r"<!--\s*def-lhs-ok\b", re.IGNORECASE)
# Any one of these in a display's math gives it a left-hand side. ``:`` covers
# a label such as ``H_0: ...``; ``\:`` is spacing, not a colon.
RELATION_RE = re.compile(
    r"=|<|>|(?<!\\):|\\(?:"
    r"eqdef|defeq|coloneqq|eqqcolon|triangleq|doteq|equiv|approx|simeq|cong|asymp|propto|"
    r"le|ge|leq|geq|lt|gt|leqslant|geqslant|ll|gg|ne|neq|prec|succ|preceq|succeq|"
    r"in|notin|ni|subset|subseteq|supset|supseteq|subsetneq|supsetneq|"
    r"sim|dsim|iid|siid|simiid|sciid|simind|distiid|perp|indep|models|vdash|mid|"
    r"to|mapsto|colon|iff|implies|Leftrightarrow|Rightarrow|Longrightarrow|"
    r"rightarrow|longrightarrow|leftarrow|xrightarrow|downarrow|uparrow|nearrow|searrow"
    r")(?![A-Za-z])")
DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
ALIGN_RE = re.compile(r"\\begin\{(align\*?|aligned|eqnarray\*?)\}(.+?)\\end\{\1\}",
                      re.DOTALL)
BA_RE = re.compile(r"\\ba\b(.+?)\\ea\b", re.DOTALL)
CASES_RE = re.compile(r"\\begin\{cases\}.*?\\end\{cases\}", re.DOTALL)
QQUAD_RE = re.compile(r"\\q?quad")
TEXT_RE = re.compile(r"\\(?:text|textrm|mathrm|operatorname)\{[^{}]*\}")
LABEL_RE = re.compile(r"\{#eq-[^}]*\}")
DEFINER_RE = re.compile(r":=|\\eqdef\b|\\coloneqq\b|\\triangleq\b|\\doteq\b")
EQUIV_RE = re.compile(
    r"\b(?:equivalently|in\s+other\s+words|is\s+equivalent\s+to|is\s+the\s+same\s+as|"
    r"also\s+written|which\s+(?:equals|is\s+equal\s+to))\b", re.IGNORECASE)
OPEN, CLOSE = "([{", ")]}"


class Div(NamedTuple):
    ident: str
    start: int  # index into the file's lines
    end: int
    body: Tuple[str, ...]


class Finding(NamedTuple):
    path: str
    line: int
    message: str


def find_divs(lines: List[str]) -> List[Div]:
    """Outermost divs with a ``def-`` id, outside code fences."""
    fence: Optional[Tuple[str, int]] = None
    depth = 0
    cur: Optional[Tuple[int, str, int]] = None
    found: List[Div] = []
    for idx, raw in enumerate(lines):
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = DIV_RE.match(raw)
        if not dm:
            continue
        if dm.group(2):
            im = ID_RE.search(dm.group(2))
            if cur is None and im:
                cur = (idx, im.group(1), depth)
            depth += 1
        elif depth > 0:
            depth -= 1
            if cur is not None and depth == cur[2]:
                found.append(Div(cur[1], cur[0], idx, tuple(lines[cur[0] + 1:idx])))
                cur = None
    return found


def strip_fences(body: Tuple[str, ...]) -> str:
    out: List[str] = []
    fence = False
    for raw in body:
        if FENCE_RE.match(raw):
            fence = not fence
            continue
        if not fence:
            out.append(raw)
    return mdmask.replace_comments("\n".join(out), bang=True)


def displays(text: str) -> List[str]:
    """The math of each display equation: ``$$...$$``, ``align`` and ``\\ba...\\ea``."""
    found = [m.group(1) for m in DISPLAY_RE.finditer(text)]
    rest = DISPLAY_RE.sub(" ", text)
    found += [m.group(2) for m in ALIGN_RE.finditer(rest)]
    found += [m.group(1) for m in BA_RE.finditer(rest)]
    return [LABEL_RE.sub("", d) for d in found]


def top_level_equals(math: str) -> List[int]:
    """Indices of ``=`` signs outside brackets, ``\\text`` and cases."""
    math = CASES_RE.sub(" ", math)
    math = TEXT_RE.sub(lambda m: " " * len(m.group(0)), math)
    depth = 0
    hits: List[int] = []
    for i, c in enumerate(math):
        if i and math[i - 1] == "\\":
            # an escaped brace is a literal set or indicator brace: it still groups
            if c == "{":
                depth += 1
            elif c == "}":
                depth = max(0, depth - 1)
            continue
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth = max(0, depth - 1)
        elif c == "=" and depth == 0:
            prev = math[i - 1] if i else ""
            # ``<=``, ``>=``, ``!=`` and ``==`` are not equalities, and ``:=`` is a
            # definer handled by the caller.
            if prev in "<>!:" or math[i + 1:i + 2] == "=":
                continue
            hits.append(i)
    return hits


def chained(math: str) -> bool:
    """True when the display chains equalities after, or without, a definer."""
    scrubbed = CASES_RE.sub(" ", math)
    return any(_chained_part(part) for part in QQUAD_RE.split(scrubbed))


def _chained_part(part: str) -> bool:
    """One equation of a display, after splitting on ``\\qquad``."""
    definer = DEFINER_RE.search(part)
    if definer:
        return bool(top_level_equals(part[definer.end():]))
    return len(top_level_equals(part)) >= 2


def has_lhs(math: str) -> bool:
    """True when the display's math holds a relation anywhere outside ``\\text``."""
    return bool(RELATION_RE.search(TEXT_RE.sub(" ", math)))


def reasons(div: Div) -> List[str]:
    out: List[str] = []
    text = strip_fences(div.body)
    shown = displays(text)
    if not any(LHS_ALLOW_RE.search(line) for line in div.body):
        bare = sum(1 for d in shown if not has_lhs(d))
        if bare:
            out.append(f"{bare} display equation{'s' if bare > 1 else ''} "
                       f"{'have' if bare > 1 else 'has'} no left-hand side "
                       f"(no relation symbol names the defined term)")
    if any(ALLOW_RE.search(line) for line in div.body):
        return out
    if any(chained(d) for d in shown):
        out.append("a display equation chains equalities after the defining one")
    carries_definer = [d for d in shown if DEFINER_RE.search(CASES_RE.sub(" ", d))]
    if len(shown) > 1 and len(carries_definer) < len(shown):
        out.append(f"the definition displays {len(shown)} equations")
    prose_only = ALIGN_RE.sub(" ", BA_RE.sub(" ", DISPLAY_RE.sub(" ", text)))
    if EQUIV_RE.search(prose_only):
        out.append("the prose states an equivalence")
    return out


def new_faults(faults: Iterable[Tuple[int, int, Finding]], lines: List[str],
               touched: Optional[Set[int]],
               carried: Container[str] = ()) -> List[Finding]:
    """The findings of ``faults`` whose block the diff adds a line to.

    Each fault comes with the indices of its block's first and last lines.
    A block in ``carried`` moved here as it was, so it is not a new fault.
    """
    return [f for start, last, f in faults
            if touched is None
            or (any(n + 1 in touched for n in range(start, last + 1))
                and diffscope.block_text(lines[start:last + 1]) not in carried)]


def carried_over(base: str, globs: List[str], ignores: List["re.Pattern[str]"],
                 faults: Callable[[str, List[str]], Iterable[Tuple[int, int, Finding]]]
                 ) -> diffscope.CarriedOver:
    """The texts of the faulty blocks that the diff from ``base`` only moves."""
    return diffscope.CarriedOver(base, globs, ignores, lambda path, lines: [
        diffscope.block_text(lines[start:last + 1]) for start, last, _ in faults(path, lines)])


def faults(path: str, lines: List[str]) -> Iterator[Tuple[int, int, Finding]]:
    """Each faulty definition of the file, as ``new_faults`` takes it."""
    for d in find_divs(lines):
        why = reasons(d)
        if why:
            yield d.start, d.end, Finding(path, d.start + 1,
                f"#{d.ident}: {'; '.join(why)} (heuristic). A definition holds only "
                f"the equation linking the defined symbol to its definitional "
                f"expression; equalities and equivalences are results. Fix: {ADVICE}")


def check_file(path: str, lines: List[str], touched: Optional[Set[int]],
               carried: Container[str] = ()) -> List[Finding]:
    return new_faults(faults(path, lines), lines, touched, carried)


# -- Git plumbing ------------------------------------------------------------

def parse_diff(diff: str) -> Dict[str, Set[int]]:
    """Added, non-blank line numbers per path.

    A line whose only change is British to American spelling is not added
    (gha#2095); a moved line still is, since a line moved into another div can
    bring in the fault. ``carried_over`` passes over a div that moved whole.
    """
    added, _deleted = diffscope.parse_diff(diff)
    spelling = diffscope.spelling_only_lines(diff)
    return {path: {n for n, text in numbered.items()
                   if text.strip() and n not in spelling.get(path, set())}
            for path, numbered in added.items()}


compile_ignores = diffscope.compile_ignores

# Old names kept for the checks that load this script as their base
# (check-definition-expectation, check-results-in-remarks, and
# check-result-definition-links), until each moves onto diffscope directly.
_run_git = diffscope.run_git
_read_lines = diffscope.read_lines
_split_list = diffscope.split_list
_env_flag = diffscope.env_flag


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], True)
    names = [r for r in paths if not diffscope.ignored(r, ignores)]
    touched: Optional[Dict[str, Set[int]]] = None
    carried: Container[str] = ()
    if not whole_tree:
        if not base_ref:
            return Report([], True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], True)
        diff = diffscope.run_git([*engine.GIT_DIFF_ARGS, base.strip(), "--", *globs])
        if diff is None:
            return Report([], True)
        touched = parse_diff(diff)
        carried = carried_over(base.strip(), globs, ignores, faults)
    findings: List[Finding] = []
    for rel in names:
        if touched is not None and not touched.get(rel):
            continue
        content = diffscope.read_lines(rel)
        if content is not None:
            findings.extend(check_file(rel, content,
                                       None if touched is None else touched[rel], carried))
    return Report(sorted(findings), False)


def main() -> int:
    base_ref = os.environ.get("DE_BASE_REF", "").strip()
    globs = os.environ.get("DE_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(diffscope.split_list(os.environ.get("DE_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("DE_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("DE_WHOLE_TREE", False)
    report = run_check(base_ref, globs, ignores, whole_tree)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the definition-equations "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    for f in report.findings:
        print(f"::{'error' if fail else 'warning'} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("Every touched definition holds only its defining equation.")
        return 0
    print(f"\n{len(report.findings)} definition(s) with more than the defining equation.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
