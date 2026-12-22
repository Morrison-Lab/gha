#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a transpose applied to an expression that already ends in a transpose.

The case that motivated it is Morrison-Lab/lds's design-matrix definition,
which wrote each row as ``\tp{\vdesign\pt{\vx_1}}``.  ``\pt{x}`` is the shared
macro for ``(x)^\top``, so the row rendered with two transpose marks in a row,
``D(x_1)^{\top\top}`` (Ezra, 2026-12-09: "why does ... have double
transpose? should we check for that").  The source reads as one transpose,
because ``\pt`` looks like "parentheses"; only the expansion shows the second.

How a span is read: every macro in the macros file (``CDT_MACROS_FILE``,
default ``latex-macros/macros.qmd``) whose expansion holds a transpose mark is
expanded, with its arguments, using ``check-tautological-equations``'
expander; other macros stay as written, so the message quotes readable
source.  A transpose mark is a superscript holding only ``\top``,
``\intercal``, ``\mathsf{T}`` or ``\mathrm{T}``.

What is flagged, in ``$...$`` and ``$$...$$`` math:

- a transpose superscript on a group that itself ends in a transpose
  superscript, at any depth of trailing groups:
  ``\tp{\tp{x}}``, ``\tp{f\pt{x}}``, ``{x^\top}^\top``;
- two transpose superscripts in a row: ``x^\top^\top``;
- a superscript holding two transpose marks: ``x^{\top\top}``.

What is not flagged: a transpose of a parenthesized transpose,
``\tp{\paren{\tp{x}}}``, which shows its parentheses and says
``(x^\top)^\top`` on purpose; text outside math; code fences and spans;
HTML comments; YAML front matter; math that defines a macro; and an equation
carrying, or following, ``<!-- check-double-transposes: allow: <reason> -->``.

Design notes, in the model of ``check-tautological-equations``: diff-scoped
by default (an equation is reported when a line of it was added, moved
lines exempt), skip rather than fall back to a whole-tree scan, a missing
macros file skips with a warning, the search space reported, and blocking by
default (``CDT_FAIL``).

Configuration (environment variables, set by the composite action):
  CDT_BASE_REF     Git ref/SHA to diff against.  Empty and not whole-tree =>
                   skip the check.
  CDT_MACROS_FILE  Whitespace-separated paths of macros files.
  CDT_GLOBS        Space-separated git pathspecs.
  CDT_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CDT_FAIL         "false" => warn only.
  CDT_WHOLE_TREE   "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

_TE_PATH = (Path(__file__).resolve().parent.parent / "check-tautological-equations"
            / "check-tautological-equations.py")
_spec = importlib.util.spec_from_file_location("check_tautological_equations", _TE_PATH)
assert _spec is not None and _spec.loader is not None
te = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(te)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.Rmd *.md"
DEFAULT_MACROS_FILE = "latex-macros/macros.qmd"
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-double-transposes:\s*allow:\s*\S.*?-->")

# The contents of a superscript that marks a transpose, spaces removed.
TRANSPOSE_MARKS = {
    ("\\top",), ("\\intercal",),
    ("\\mathsf", "{", "T", "}"), ("\\mathrm", "{", "T", "}"),
    ("\\mathsf", "T"), ("\\mathrm", "T"),
}
MARK_WORDS = {"\\top", "\\intercal"}

Macro = te.Macro


class Finding(NamedTuple):
    line: int
    snippet: str


class Context(NamedTuple):
    expand: Dict[str, "Macro"]   # the macros to expand: those that transpose
    known: Dict[str, "Macro"]    # every macro the macros file defines
    wrappers: Set[str]           # one-argument macros that print nothing after it


def _strip(toks: List[str]) -> List[str]:
    return [t for t in toks if t != " "]


def transpose_macros(macros: Dict[str, "Macro"]) -> Dict[str, "Macro"]:
    """The macros whose full expansion holds a transpose mark."""
    out: Dict[str, Macro] = {}
    for name, mac in macros.items():
        expanded = te.expand(list(mac.body), macros)
        if expanded is None:
            continue
        if any(t in MARK_WORDS for t in expanded) or any(
                "".join(expanded[i:i + 4]).replace(" ", "") in ("\\mathsf{T}", "\\mathrm{T}")
                for i in range(len(expanded))):
            out[name] = mac
    # ``\def\'{^{\top}}`` has a symbol name, which the definition parser skips.
    out.setdefault("\\'", Macro(0, None, ["^", "{", "\\top", "}"]))
    return out


def _superscript_at(toks: List[str], i: int) -> Tuple[Optional[List[str]], int]:
    """The superscript content and end index when ``toks[i]`` is ``^``."""
    if i >= len(toks) or toks[i] != "^":
        return None, i
    arg, end = te.read_group(toks, i + 1)
    return arg, end


def _is_mark(content: Optional[List[str]]) -> bool:
    return content is not None and tuple(_strip(content)) in TRANSPOSE_MARKS


def _marks_in(content: Optional[List[str]]) -> int:
    """How many transpose marks a superscript's content holds."""
    if content is None:
        return 0
    return sum(1 for t in content if t in MARK_WORDS)


def _group_start(toks: List[str], close: int) -> int:
    """Index of the ``{`` matching the ``}`` at ``close``, or -1."""
    depth = 0
    for j in range(close, -1, -1):
        if toks[j] == "}":
            depth += 1
        elif toks[j] == "{":
            depth -= 1
            if depth == 0:
                return j
    return -1


def transparent_wrappers(macros: Dict[str, "Macro"]) -> Set[str]:
    """One-argument macros that print nothing after their argument.

    ``\\matr{#1}`` (``\\mathbf{#1}``) is one, so ``\\matr{\\tp{A}}^\\top`` shows
    two marks in a row; ``\\paren{#1}`` closes with a parenthesis, so it is not.
    """
    out: Set[str] = set()
    for name, mac in macros.items():
        if mac.nargs != 1 or mac.default is not None:
            continue
        body = te.expand([("@ARG@" if t == "#1" else t) for t in mac.body], macros)
        if body is None:
            continue
        tail = [t for t in body if t not in (" ", "}")]
        if tail and tail[-1] == "@ARG@":
            out.add(name)
    return out


# Commands whose output after an argument separates it from a superscript.
VISIBLE_WORDS = {"\\sqrt", "\\frac", "\\dfrac", "\\tfrac", "\\cfrac", "\\binom",
                 "\\dbinom", "\\tbinom", "\\overbrace", "\\underbrace", "\\text",
                 "\\textrm", "\\mbox", "\\operatorname"}


def _enterable(toks: List[str], start: int, macros: Dict[str, "Macro"],
               wrappers: Set[str]) -> bool:
    """Whether the group opening at ``toks[start]`` shows nothing after its content."""
    k = start - 1
    while k >= 0 and toks[k] == " ":
        k -= 1
    if k < 0:
        return True
    prev = toks[k]
    if prev == "}":  # a later argument of a command such as \frac
        return False
    if re.fullmatch(r"\\[A-Za-z]+\*?", prev):
        if prev in macros:
            return prev in wrappers
        return prev not in VISIBLE_WORDS
    return True


def _ends_in_transpose(toks: List[str], end: int,
                       all_macros: Optional[Dict[str, "Macro"]] = None,
                       wrappers: Optional[Set[str]] = None) -> bool:
    """Whether ``toks[:end]`` ends (spaces aside) in a transpose superscript.

    A trailing braced group is entered when nothing visible closes it, so
    ``{f {x}^{\\top}}`` counts and ``\\paren{x^\\top}`` does not.
    """
    all_macros = all_macros or {}
    wrappers = wrappers or set()
    while True:
        j = end - 1
        while j >= 0 and toks[j] == " ":
            j -= 1
        if j < 0:
            return False
        # Find a superscript whose argument ends at j.
        if toks[j] == "}":
            start = _group_start(toks, j)
            if start < 0:
                return False
            k = start - 1
            while k >= 0 and toks[k] == " ":
                k -= 1
            if k >= 0 and toks[k] == "^":
                return _is_mark(toks[start + 1:j])
            # Not a superscript: a group, so look inside it if nothing closes it.
            if not _enterable(toks, start, all_macros, wrappers):
                return False
            end = j
            continue
        if toks[j] in MARK_WORDS:
            k = j - 1
            while k >= 0 and toks[k] == " ":
                k -= 1
            return k >= 0 and toks[k] == "^"
        return False


def build_context(all_macros: Dict[str, "Macro"]) -> Context:
    return Context(transpose_macros(all_macros), all_macros,
                   transparent_wrappers(all_macros))


def double_transposes(math: str, ctx: Context) -> List[str]:
    """A short excerpt for each double transpose in one math span."""
    toks = te.expand(te.tokenize(math), ctx.expand)
    if toks is None:
        return []
    found: List[str] = []
    for i, tok in enumerate(toks):
        if tok != "^":
            continue
        content, end = _superscript_at(toks, i)
        if _marks_in(content) >= 2:
            found.append(_excerpt(toks, i, end))
            continue
        if not _is_mark(content):
            continue
        if _ends_in_transpose(toks, i, ctx.known, ctx.wrappers):
            found.append(_excerpt(toks, i, end))
    return found


def _excerpt(toks: List[str], caret: int, end: int) -> str:
    """The base and superscript around ``toks[caret]``, at most about 80 characters."""
    j = caret - 1
    while j >= 0 and toks[j] == " ":
        j -= 1
    start = _group_start(toks, j) if j >= 0 and toks[j] == "}" else max(j, 0)
    if start < 0:
        start = max(j, 0)
    text = " ".join("".join(toks[start:end]).split())
    if len(text) > 80:
        text = "..." + text[-77:]
    return text


def scan_file(lines: List[str], ctx: Context
              ) -> Tuple[List[Tuple[int, int, Finding]], int]:
    """``([(first, last, Finding), ...], equations examined)``."""
    found = []
    eqs = te.equations(lines)
    for first, last, math in eqs:
        if te.DEFINES_MACRO_RE.search(math):
            continue
        window = lines[max(first - 2, 0):last]
        if any(ALLOW_RE.search(w) for w in window):
            continue
        for snippet in double_transposes(math, ctx):
            found.append((first, last, Finding(first, snippet)))
    return found, len(eqs)


def format_message(finding: Finding) -> str:
    return (f"'{finding.snippet}' (macros expanded) puts a transpose on something "
            f"that already ends in a transpose, so the reader sees two transpose "
            f"marks in a row. \\pt{{x}} is (x)^\\top and \\tp{{x}} is x^\\top, so "
            f"\\tp{{f\\pt{{x}}}} transposes twice: write \\tp{{f(x)}}, or f\\pt{{x}} "
            f"alone. For a deliberate case, add "
            f"<!-- check-double-transposes: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    equations: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              ctx: Context, whole_tree: bool) -> Report:
    """Scan equations touched since ``base_ref``, or all when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, 0, 0, True)
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, True)
        diff = diffscope.run_git([*te.engine.GIT_DIFF_ARGS, base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}

    findings: List[Tuple[str, Finding]] = []
    files = lines = eq_count = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        hits, examined = scan_file(content, ctx)
        eq_count += examined
        for first, last, finding in hits:
            if keep is None or any(first <= k <= last for k in keep):
                findings.append((rel, finding))
    return Report(findings, files, lines, eq_count, False)


def main() -> int:
    base_ref = os.environ.get("CDT_BASE_REF", "").strip()
    macros_files = (os.environ.get("CDT_MACROS_FILE", "").split()
                    or [DEFAULT_MACROS_FILE])
    globs = os.environ.get("CDT_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CDT_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CDT_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CDT_WHOLE_TREE", False)

    all_macros = te.load_macros(macros_files)
    if all_macros is None:
        print(
            f"::warning::Skipping the double-transpose check: no macros file "
            f"found among {' '.join(macros_files)}. Check out the latex-macros "
            f"submodule (submodules: true) or set 'macros-file'."
        )
        return 0
    ctx = build_context(all_macros)

    report = run_check(base_ref, globs, ignores, ctx, whole_tree)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the double-transpose check for this run "
              f"({reason}; not falling back to a whole-tree scan).")
        return 0

    scope = "whole tree" if whole_tree else f"equations touched since {base_ref}"
    print(
        f"Examined {report.lines} line(s) and {report.equations} equation(s) "
        f"across {report.files} file(s), expanding the {len(ctx.expand)} transposing "
        f"macro(s) of {' '.join(macros_files)} (scope: {scope})."
    )
    if not report.findings:
        print("No double transposes.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} double transpose(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
