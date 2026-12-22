#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an observation index written in parentheses, such as ``y_{(i)}`` or ``y(i)``.

The lab's rule (macros ``notation-choices.qmd#sec-subscripts-parentheses``,
psw ``chapters/notation/delimiters-and-scripts.qmd``): a subscript holds an
index, as in ``y_i`` (``\outvari``), and parentheses hold the input a function
is evaluated at, as in ``\hat{y}(x_i)``. Ezra asked on 2026-11-29 why a page
wrote ``y(i)`` and ``\hat{y}(i)`` instead of ``y_i`` and ``\hat{y}_i``, after
Morrison-Lab/lds#3405 wrote ``\prederr_{(i)} = \eoutvar_{(i)} - \outvar_{(i)}``.

What is flagged, in math on lines a PR adds to ``.qmd``, ``.md`` and ``.Rmd``
files, where an *index* is one of ``CIP_INDICES`` (default ``i j \iobs``):

- **a parenthesized subscript**, ``x_{(i)}``, ``x_(i)`` or ``x_{\paren{i}}``,
  which prints x with a subscript "(i)": the order-statistic notation, or x
  read as a function of i;
- **a data symbol applied to an index**, ``y(i)``, ``\hat{y}(i)``,
  ``\err_{\text{pred}}(i)``, ``\outvar\paren{i}`` or ``y\left(i\right)``: a
  symbol from ``CIP_SYMBOLS`` (an outcome, predictor, prediction or error),
  with any decoration, arguments and sub- or superscript, followed by the
  index alone in parentheses;
- **an f form applied to an index**, such as ``\modmemf{i}``: a one-argument
  macro whose body puts its argument in parentheses, read from the macros file
  (``CIP_MACROS_FILE``, default ``latex-macros/macros.qmd``).

What is not flagged:

- a parenthesized *superscript*, ``x^{(i)}`` or ``\hat{f}^{(-i)}``, the
  notation for a leave-one-out fit, an iterate, or a layer;
- a function of an argument that is not a bare index, such as
  ``\hat{y}(x_i)`` or ``f(i + 1)``;
- an index not in ``CIP_INDICES``: ``k`` and ``n`` are left out by default,
  because ``p_{(k)}`` and ``x_{(n)}`` are order statistics and ``T(n)`` is a
  running time;
- an operator or relation before the parentheses (``\sum``, ``\in``, ``\Pr``,
  ``\left``, ...), text inside ``\text{...}``, code fences and code spans, HTML
  comments, and YAML front matter;
- a line carrying, or following,
  ``<!-- check-index-parens: allow: <reason> -->``, for a genuine order
  statistic or a function of an integer such as a fold assignment.

Design notes, in the model of ``check-ball-neighborhoods``: diff-scoped by
default (added lines only, moved lines exempt), skip rather than fall back to a
whole-tree scan, the search space reported, and blocking by default
(``CIP_FAIL``). Measured 2026-11-29 with ``CIP_WHOLE_TREE=true``; see the
reference page for the counts.

Configuration (environment variables, set by the composite action):
  CIP_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CIP_INDICES      Space/comma-separated index letters or macros.
  CIP_SYMBOLS      Data symbols (letters or macros) the applied rule checks,
                   such as ``y`` and ``\outvar``; a function name such as
                   ``f`` or ``p`` is left out, because ``f(i)`` is often right.
  CIP_FUNCTIONS    f forms that are functions of an integer (default
                   ``\foldof``, the fold of observation i), exempt.
  CIP_MACROS_FILE  Macros file whose f forms count; a missing file turns that
                   rule off.
  CIP_GLOBS        Space-separated git pathspecs.
  CIP_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CIP_FAIL         "false" => warn only.
  CIP_WHOLE_TREE   "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.Rmd *.md"
DEFAULT_INDICES = r"i j \iobs"
DEFAULT_MACROS_FILE = "latex-macros/macros.qmd"
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-index-parens:\s*allow:\s*\S.*?-->")

# Text arguments are prose, not math: blank them before scanning.
TEXT_ARG_RE = re.compile(r"\\(?:text|textrm|textit|textbf|textsf|texttt|mbox)\s*\{[^{}]*\}")

# Macros that are operators, relations, delimiters or spacing, never a symbol
# a parenthesized index could be the argument of.
NOT_SYMBOLS = frozenset("""
    in ni notin le leq ge geq lt gt ne neq approx sim simeq equiv propto
    to mapsto gets implies impliedby iff Rightarrow Leftarrow Leftrightarrow
    land lor lnot neg wedge vee cap cup setminus subset subseteq supset supseteq
    cdot times div pm mp ast star circ bullet oplus otimes
    sum prod int bigcup bigcap coprod max min sup inf lim liminf limsup
    arg argmin argmax det exp log ln sin cos tan Pr deg dim gcd ker
    left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr
    quad qquad colon mid vert Vert eqdef coloneqq defeq forall exists
    frac dfrac tfrac binom sqrt over choose and text mbox label tag
    displaystyle textstyle scriptstyle limits nolimits
    """.split())

# Font wrappers whose names happen to end in ``f``.
NOT_FFORMS = frozenset({"mathbf", "textbf", "mathsf", "textsf", "bf", "sf",
                        "iff", "inf", "if", "ref", "eqref", "pdf"})

# A one-argument macro definition and its body, on one line.
FFORM_DEF_RE = re.compile(
    r"(?<!\\)\\(?:providecommand|newcommand|renewcommand)\*?\s*\{\s*\\([A-Za-z]+)\s*\}"
    r"\s*\[1\]\s*(.*)"
)
# The body evaluates its argument: it puts ``#1`` in parentheses.
EVALUATES_RE = re.compile(r"\\(?:paren|sparen)\s*\{\s*#1\s*\}|\(\s*#1\s*\)|\\left\s*\(\s*#1")

# Symbols that name data (an outcome, a predictor, a prediction, an error),
# which take an observation index, never an argument. Configurable.
DEFAULT_SYMBOLS = (r"x y z e \outvar \predvar \eoutvar \prederr \err \resid "
                   r"\epsilon \varepsilon \fitval")
# Functions of an integer, exempt from the f-form rule. Configurable.
DEFAULT_FUNCTIONS = r"\foldof"


class Finding(NamedTuple):
    line: int
    text: str
    kind: str  # "subscript", "applied" or "fform"


def split_words(value: str) -> List[str]:
    return [word for word in re.split(r"[\s,]+", value.strip()) if word]


def index_alternation(indices: List[str]) -> str:
    """Regex alternation matching one index, not running into a following letter."""
    parts = []
    for index in sorted(indices, key=len, reverse=True):
        parts.append(re.escape(index) + r"(?![A-Za-z])")
    return "(?:" + "|".join(parts) + ")"


def build_patterns(indices: List[str]) -> Tuple["re.Pattern[str]", "re.Pattern[str]"]:
    """``(subscript, parenthesized)`` patterns for the configured indices."""
    idx = index_alternation(indices)
    paren = (rf"\(\s*{idx}\s*\)"
             rf"|\\(?:paren|sparen)\s*\{{\s*{idx}\s*\}}"
             rf"|\\left\s*\(\s*{idx}\s*\\right\s*\)")
    subscript = re.compile(rf"_\s*(?:\{{\s*(?:{paren})\s*\}}|\(\s*{idx}\s*\))")
    return subscript, re.compile(paren)


def bare_names(words: List[str]) -> Set[str]:
    """``words`` without their leading backslashes."""
    return {word.lstrip("\\") for word in words}


def fform_names(path: str) -> Set[str]:
    """Names (no backslash) of the one-argument macros that evaluate their argument.

    ``\\modmemf`` (``\\modmem\\paren{#1}``) counts; ``\\coef`` (``\\regcoef_{#1}``)
    does not, since it puts its argument in a subscript.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return set()
    names = {m.group(1) for m in FFORM_DEF_RE.finditer(text)
             if EVALUATES_RE.search(m.group(2))}
    return names - NOT_FFORMS


TOKEN_RE = re.compile(r"\\[A-Za-z]+|[A-Za-z]+")


def head_names(symbol: str) -> Set[str]:
    """Macro names and letters of ``symbol`` before its first sub- or superscript."""
    head = re.split(r"[_^]", symbol, maxsplit=1)[0]
    return {token.lstrip("\\") for token in TOKEN_RE.findall(head)}


def _match_open(text: str, close: int) -> Optional[int]:
    """Index of the ``{`` matching the ``}`` at ``close``, or None."""
    depth = 0
    for i in range(close, -1, -1):
        ch = text[i]
        if i > 0 and text[i - 1] == "\\" and ch in "{}":
            continue
        if ch == "}":
            depth += 1
        elif ch == "{":
            depth -= 1
            if depth == 0:
                return i
    return None


SCRIPT_TAIL_RE = re.compile(r"[_^]\s*(?:\\[A-Za-z]+|[A-Za-z0-9*])\s*$|'+\s*$|\^\s*\\prime\s*$")


def symbol_before(math: str, end: int) -> Optional[int]:
    """Start of the symbol that ends at ``end``, or None if none does.

    A symbol is a standalone letter, or a macro not in ``NOT_SYMBOLS`` with its
    brace arguments, followed by any sub- and superscripts.
    """
    while True:
        while end > 0 and math[end - 1].isspace():
            end -= 1
        if end == 0:
            return None
        if math[end - 1] == "}":
            start = _match_open(math, end - 1)
            if start is None:
                return None
            before = start
            while before > 0 and math[before - 1].isspace():
                before -= 1
            if before > 0 and math[before - 1] in "_^":
                end = before - 1
                continue
            # A brace argument: keep stepping left to the macro that takes it.
            end = before
            m = re.search(r"\\([A-Za-z]+)\*?\s*$", math[:end])
            if m:
                return None if m.group(1) in NOT_SYMBOLS else m.start()
            if end > 0 and math[end - 1] == "}":
                continue  # a second argument of the same macro
            return None
        tail = SCRIPT_TAIL_RE.search(math[:end])
        if tail and tail.start() > 0:
            end = tail.start()
            continue
        m = re.search(r"\\([A-Za-z]+)$", math[:end])
        if m:
            return None if m.group(1) in NOT_SYMBOLS else m.start()
        ch = math[end - 1]
        if ch.isalpha() and not (end > 1 and (math[end - 2].isalpha() or math[end - 2] == "\\")):
            return end - 1
        return None


class Rules(NamedTuple):
    subscript: "re.Pattern[str]"
    paren: "re.Pattern[str]"
    symbols: Set[str]
    fforms: Set[str]
    fform_idx: "re.Pattern[str]"


def build_rules(indices: List[str], symbols: List[str], functions: List[str],
                macros_file: str) -> Rules:
    subscript, paren = build_patterns(indices)
    fform_idx = re.compile(
        rf"(?<!\\)\\([A-Za-z]+)\s*\{{\s*{index_alternation(indices)}\s*\}}")
    fforms = fform_names(macros_file) - bare_names(functions)
    return Rules(subscript, paren, bare_names(symbols), fforms, fform_idx)


def index_uses(math: str, rules: Rules) -> List[Tuple[str, str]]:
    """``(text, kind)`` for each parenthesized index in one math span."""
    subscript, paren = rules.subscript, rules.paren
    # Not a space, so a blanked argument cannot leave ``{ i }`` looking bare.
    math = TEXT_ARG_RE.sub(lambda m: "\x01" * len(m.group(0)), math)
    found: List[Tuple[str, str]] = []
    covered: Set[int] = set()
    for m in subscript.finditer(math):
        start = symbol_before(math, m.start()) if m.start() else None
        lead = start if start is not None else m.start()
        found.append((" ".join(math[lead:m.end()].split()), "subscript"))
        covered.update(range(m.start(), m.end()))
    for m in paren.finditer(math):
        if m.start() in covered:
            continue
        start = symbol_before(math, m.start())
        if start is None or not head_names(math[start:m.start()]) & rules.symbols:
            continue
        found.append((" ".join(math[start:m.end()].split()), "applied"))
    for m in rules.fform_idx.finditer(math):
        if m.group(1) in rules.fforms:
            found.append((m.group(0), "fform"))
    return found


def scan_file(lines: List[str], rules: Rules) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    found: List[Finding] = []
    examined = 0
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_display = False
    in_front = bool(lines) and lines[0].strip() == "---"
    for number, raw in enumerate(lines, 1):
        examined += 1
        if in_front:
            if number > 1 and raw.strip() in ("---", "..."):
                in_front = False
            continue
        m = mdmask.FENCE_RE.match(raw)
        if fence is None and m and not in_comment:
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and not m.group(2):
                fence = None
            continue
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        spans, in_display = mdmask.math_spans(masked, in_display)
        if ALLOW_RE.search(raw) or (number > 1 and ALLOW_RE.search(lines[number - 2])):
            continue
        for start, end in spans:
            found.extend(Finding(number, text, kind) for text, kind
                         in index_uses(masked[start:end], rules))
    return found, examined


ADVICE = {
    "subscript": "a parenthesized subscript prints the order-statistic notation",
    "applied": "parentheses after a symbol read as a function evaluated at the index",
    "fform": "an f form evaluates a function at its argument",
}


def format_message(finding: Finding) -> str:
    return (f"'{finding.text}': {ADVICE[finding.kind]}. Write an observation "
            f"index as a plain subscript (y_i, \\outvari, \\hat{{y}}_i), and keep "
            f"parentheses for a function's input, as in \\hat{{y}}(x_i) "
            f"(macros notation-choices, 'Subscripts and parentheses'). For a "
            f"genuine order statistic or function of an integer, add "
            f"<!-- check-index-parens: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              rules: Rules, whole_tree: bool) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, 0, True)
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for finding in scan_file(content, rules)[0]:
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CIP_BASE_REF", "").strip()
    indices = split_words(os.environ.get("CIP_INDICES", "")) or DEFAULT_INDICES.split()
    macros_file = os.environ.get("CIP_MACROS_FILE", "").strip() or DEFAULT_MACROS_FILE
    globs = os.environ.get("CIP_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CIP_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CIP_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CIP_WHOLE_TREE", False)

    symbols = split_words(os.environ.get("CIP_SYMBOLS", "")) or DEFAULT_SYMBOLS.split()
    functions = split_words(os.environ.get("CIP_FUNCTIONS", DEFAULT_FUNCTIONS))
    rules = build_rules(indices, symbols, functions, macros_file)
    if not rules.fforms:
        print(f"No f forms read from '{macros_file}'; the f-form rule is off.")

    report = run_check(base_ref, globs, ignores, rules, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the parenthesized-index check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every parenthesized index the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for indices written in parentheses (scope: {scope}).")
    if not report.findings:
        print("No indices written in parentheses.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} index(es) written in parentheses.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
