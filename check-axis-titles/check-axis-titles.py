#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an axis title that is only a symbol or an expression.

The lab's rule (Ezra, 2026-10-26; Morrison-Lab/gha#1235): an axis title names
the quantity in plain words, and the symbol is optional. Write "Probability, p"
and "Log-odds, η", not "p", "z", "x1" or "f(x)". A reader should not have to
look up a symbol to know what an axis shows.

What counts as an axis title, in a line a diff adds:

- ggplot2 ``labs(x = "...", y = "...")``, including a call that spans lines,
  and ``xlab("...")`` / ``ylab("...")``;
- matplotlib ``set_xlabel("...")`` / ``set_ylabel("...")`` (and ``set_zlabel``);
- ggplot2 titles given as ``expression(...)`` or ``bquote(...)``: only the quoted strings in
  them count as words, so ``expression(f(x))`` is flagged and
  ``expression("Density, " * f(x))`` is not;
- plotly ``xaxis_title="..."`` (and ``yaxis``, ``zaxis``), and ``title="..."``
  inside a ``list(...)`` or ``dict(...)`` given to a name that holds "axis",
  as an argument (``xaxis = list(...)``) or a variable
  (``ld3_xaxis <- list(...)``), including a call that spans lines.

A title is flagged when it holds no plain word. After math spans (``$...$``)
are dropped, a word is a run of three or more letters, so "x", "x1", "f(x)",
"y h(x)" and "$\hat{y}$" are flagged, and "mpg", "Log-odds, η" and "Weight (lb)"
are not. ``NULL``, a string with no letter or digit (empty, or a ``"..."``
placeholder), and a title built from a variable or call
(not a quoted literal) are not examined.

A second finding (gha#2337) is a plotly axis title given as a bare string in an
R ``list(...)``, such as ``xaxis = list(title = "Horsepower")``. plotly.js 3.0.0
dropped support for a string there, so on a page that also loads plotly.js 3 or
later (for a Python or Observable figure) the browser shows no title. On lds#3752
the axes read "x", "y" and "z". Write ``title = list(text = "Horsepower")``.
A Python ``dict(title="...")`` is not flagged.

A third finding (gha#2337) is a matplotlib figure in a page's ``{python}`` chunk
whose code gives an axis no label at all; ``missing_labels.py`` has the rule. It
is reported on a drawing call the diff touches, and ``axis-title-ok: reason`` counts
on any of the figure's drawing calls or in a comment line right before one.

A title made only of a unit or a two-letter name ("pH", "Hz", "1/s") is
flagged too; give it a word ("Acidity, pH") or exempt it.
A call is read up to its closing parenthesis (at most 25 lines), commented-out
lines are skipped, and a title passed as an expression (``expression(x)``) is
not examined.

A justified exception puts ``axis-title-ok: reason`` anywhere on the line
(for example in a ``# axis-title-ok: ...`` comment). A comment with no reason
does not exempt it. Whole paths are exempt through ``paths-ignore``.

Design notes, in the model of ``check-one-div-per-subfile``, whose parsing and git
helpers this script imports rather than copies:

- **Diff-scoped by default.** A title is reported only when its line is one the
  diff adds; an added line whose exact text was also deleted is moved, not new.
  A ``labs()`` call is read across lines, so ``x = "x"`` on a continuation line
  is attributed to the line it is on.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``AXT_WHOLE_TREE=true`` scans every
  tracked file, which measures how many titles the corpus already carries.
- **Blocking by default.**
- **The search space is reported**: files, lines and titles examined.

Configuration (environment variables, set by the composite action):
  AXT_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  AXT_GLOBS         Space-separated git pathspecs
                    (default: '*.qmd *.Rmd *.R *.py').
  AXT_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  AXT_FAIL          "false" => warn only; default "true".
  AXT_WHOLE_TREE    "true" => scan every tracked matching file in full.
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
pychunks = _load_sibling("check-nested-python-calls")

# The git and file helpers come from check-common (gha#1856);
# the div and fence parsing still comes from check-one-div-per-subfile.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import missing_labels  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.Rmd *.R *.py"
_DEFAULT_FAIL = True

ADVICE = (
    "name the quantity in plain words, with the symbol optional "
    '(for example "Probability, p" rather than "p"), or add '
    "axis-title-ok: reason on the line"
)

BARE_ADVICE = (
    "plotly.js 3 and later ignore a bare string here, so the browser can show no title. "
    'Fix: write title = list(text = "..."), or add axis-title-ok: reason on the line'
)

STR = r"""[rRfFuU]{0,2}(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')"""
# Calls whose title is a literal on the same line.
CALL_RES = [
    re.compile(r"\b(?:xlab|ylab)\(\s*" + STR),
    re.compile(r"\b(?:set_)?[xyz]label\(\s*" + STR),
    re.compile(r"\b[xyz]label\s*=\s*" + STR),
    re.compile(r"\b[xyz]axis\d*_title\s*=\s*" + STR),
    re.compile(r"\bscale_[xy]_\w+\(\s*(?:name\s*=\s*)?" + STR),
]
# Calls read across lines up to their closing parenthesis, with the pattern
# for the title argument inside them.
LABS_ARG_RE = re.compile(r"(?<![\w.])(?:x|y)\s*=\s*" + STR)
TITLE_ARG_RE = re.compile(
    r"(?<![\w.])title(?:_text)?\s*=\s*(?:(?:list|dict)\(\s*text\s*=\s*)?" + STR
)
# A title given directly as a string, not inside list(text = ...).
BARE_TITLE_RE = re.compile(r"(?<![\w.])title\s*=\s*" + STR)
# The name such a list is given to: xaxis, yaxis2, ld3_zaxis, xaxis_ly, or axis_x,
# but not axis_theme.
R_AXIS_LIST_RE = re.compile(r"(?:[xyz]axis\w*|axis\d*(?:_[xyz])?)\s*(?:=|<<?-)\s*list\($")
SPAN_STARTS = [
    (re.compile(r"\blabs\("), LABS_ARG_RE),
    # An argument, or a variable passed to layout() later (gha#2237).
    # "axis" starts the name or follows "_", so "taxis" is no axis.
    (re.compile(r"\b(?:\w*_)?[xyz]?axis\w*\s*(?:=|<<?-)\s*(?:list|dict)\("), TITLE_ARG_RE),
    (re.compile(r"\bupdate_[xy]axes\("), TITLE_ARG_RE),
]
# A plotmath title: only the quoted strings in it count as words.
EXPR_START_RE = re.compile(
    r"(?:(?<![\w.])[xy]\s*=\s*|\b[xy]lab\(\s*)(?:expression|bquote)\("
)
SPAN_LINES = 25  # a call that does not close within this many lines is ignored
MATH_RE = re.compile(r"\$(?!\d)[^$]*\$")
MATH_WORD_RE = re.compile(r"\\(?:text|textrm|mathrm|mbox)\{([^}]*)\}")
WORD_RE = re.compile(r"[^\W\d_]{3,}")
EXEMPT_RE = re.compile(r"axis-title-ok:\s*\S")


class Title(NamedTuple):
    line: int  # 1-based line holding the string
    text: str
    expr: bool = False  # the body of an expression()/bquote() title
    bare: bool = False  # a plain string in an R plotly axis list()
    missing: str = ""  # axes with no label at all, such as "xy"


def has_plain_word(title: str) -> bool:
    """A run of three or more letters outside math, or inside \\text{}."""
    spoken = " ".join(MATH_WORD_RE.findall(title))
    return bool(WORD_RE.search(MATH_RE.sub(" ", title) + " " + spoken))


def _literal(m: "re.Match[str]") -> str:
    return m.group(1) if m.group(1) is not None else m.group(2)


def _span(lines: List[str], idx: int, col: int) -> List[Tuple[int, str]]:
    """Text from ``lines[idx][col:]`` to the matching close parenthesis.

    Parentheses inside strings and after ``#`` do not count. Returns
    ``(line index, text)`` pieces, or nothing when the call does not close
    within ``SPAN_LINES`` lines, so an unclosed ``labs(`` in prose or a
    comment never swallows the rest of the file.
    """
    depth = 1
    pieces: List[Tuple[int, str]] = []
    for k in range(idx, min(len(lines), idx + SPAN_LINES)):
        text = lines[k]
        i = col if k == idx else 0
        start, end, closed, quote = i, len(text), False, None
        while i < len(text):
            c = text[i]
            if quote:
                if c == "\\":
                    i += 1
                elif c == quote:
                    quote = None
            elif c in "\"'":
                quote = c
            elif c == "#":
                end = i
                break
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    end, closed = i, True
                    break
            i += 1
        pieces.append((k, text[start:end]))
        if closed:
            return pieces
    return []


def scan_titles(lines: List[str]) -> List[Title]:
    """Every quoted axis-title literal, with the line it is on."""
    found: List[Title] = []
    for idx, raw in enumerate(lines):
        if raw.lstrip().startswith("#"):
            continue
        for rx in CALL_RES:
            for m in rx.finditer(raw):
                found.append(Title(idx + 1, _literal(m)))
        for start_rx, arg_rx in SPAN_STARTS:
            for sm in start_rx.finditer(raw):
                in_list = bool(R_AXIS_LIST_RE.search(sm.group(0)))
                for k, piece in _span(lines, idx, sm.end()):
                    for m in arg_rx.finditer(piece):
                        bare = in_list and bool(BARE_TITLE_RE.match(piece, m.start()))
                        found.append(Title(k + 1, _literal(m), bare=bare))
        for sm in EXPR_START_RE.finditer(raw):
            body = " ".join(piece for _, piece in _span(lines, idx, sm.end()))
            if body.strip():
                found.append(Title(idx + 1, body.strip(), True))
    return sorted(set(found))


def scan_file(lines: List[str], keep: Optional[Set[int]]) -> Tuple[List[Title], int]:
    """Titles on a kept line with no plain word or in a bare string, and titles seen."""
    bad: List[Title] = []
    titles = scan_titles(lines)
    for t in titles:
        if keep is not None and t.line not in keep:
            continue
        if t.expr:
            quoted = " ".join(_literal(m) for m in re.finditer(STR, t.text))
            if has_plain_word(quoted):
                continue
        elif not re.search(r"\w", t.text):
            continue
        elif has_plain_word(t.text):
            if not t.bare:
                continue
        else:
            t = t._replace(bare=False)  # report the missing word alone
        if EXEMPT_RE.search(lines[t.line - 1]):
            continue
        bad.append(t)
    return bad, len(titles)


def scan_missing(lines: List[str], keep: Optional[Set[int]]) -> Tuple[List[Title], int]:
    """(figures with an unlabeled axis, figures examined).

    A figure is examined when ``keep`` holds a line of one of its drawing calls,
    and reported on the first such line.
    """
    bad: List[Title] = []
    seen = 0
    for figure in missing_labels.figures_in(lines, pychunks):
        line = next((n for n in figure.lines if keep is None or n in keep), 0)
        seen += bool(line)
        exempt = any(EXEMPT_RE.search(lines[n - 1]) for n in figure.marks)
        if line and figure.axes and not exempt:
            bad.append(Title(line, "", missing=figure.axes))
    return bad, seen


def format_message(title: Title) -> str:
    if title.missing:
        axes = " or ".join(title.missing)
        calls = " and ".join(f'ax.set_{axis}label("...")' for axis in title.missing)
        return (f"This figure's code sets no label for its {axes} axis. Fix: call {calls}, "
                "or add axis-title-ok: reason on a drawing call or in a comment line before it")
    if title.bare:
        return f'Axis title "{title.text}" is a bare string in a plotly list(): {BARE_ADVICE}'
    return f'Axis title "{title.text}" has no plain word. Fix: {ADVICE}'


class Report(NamedTuple):
    findings: List[Tuple[str, Title]]
    files: int
    lines: int
    titles: int
    figures: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, 0, 0, True)
        # Pair moved lines within one file only: a line deleted from a.R must
        # not exempt the same text newly added to b.R.
        for section in re.split(r"(?m)^(?=diff --git )", diff):
            added, deleted = diffscope.parse_diff(section)
            for rel, numbered in added.items():
                if diffscope.ignored(rel, ignores):
                    continue
                wanted[rel] = {n for n, text in numbered.items()
                               if text.strip() and text not in deleted}

    findings: List[Tuple[str, Title]] = []
    files = lines = titles = figures = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        bad, seen = scan_file(content, keep)
        titles += seen
        if rel.endswith((".qmd", ".Rmd")):
            unlabeled, drawn = scan_missing(content, keep)
            bad = bad + unlabeled
            figures += drawn
        findings.extend((rel, t) for t in bad)
    return Report(findings, files, lines, titles, figures, False)


def main() -> int:
    base_ref = os.environ.get("AXT_BASE_REF", "").strip()
    globs = os.environ.get("AXT_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("AXT_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("AXT_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("AXT_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the axis-title check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every title the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s), "
        f"{report.titles} axis title(s), {report.figures} matplotlib figure(s) "
        f"(scope: {scope})."
    )
    severity = "error" if fail else "warning"
    for rel, t in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={t.line}::{format_message(t)}")
    if not report.findings:
        print("No axis title or missing axis label needs a fix.")
        return 0
    print(f"\n{len(report.findings)} axis title(s) or figure(s) need a fix.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
