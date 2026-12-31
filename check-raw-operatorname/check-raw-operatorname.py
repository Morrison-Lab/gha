#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an operator name typed by hand in math.

A raw ``\operatorname{len}`` names a function only on the line it is written
on: the next page may write ``\mathrm{len}``, ``\text{len}`` or ``\lvert x
\rvert`` for the same thing, and no reader of the source can tell that the
uses mean one concept. The lab keeps each such name as a semantic macro in
Morrison-Lab/macros (``\len`` and ``\lenf{x}`` for the length of a list, from
macros#542), so a change to how it prints happens once. Ezra asked for this
check on 2026-12-21, after dsc#82 wrote ``\operatorname{len}`` by hand.

What is flagged, on lines a PR adds to ``.qmd``, ``.md`` and ``.Rmd`` files:
``\operatorname{name}`` and ``\operatorname*{name}`` inside inline or display
math, with any spacing before the brace.

Also flagged, when the macros file (``CRO_MACROS_FILE``) names the operator:

- its name in an upright or italic text font, as in ``\text{Var}(Y)``, ``\mathrm{RSS}`` or
  ``\text{log}(y)``. A name in lower case is a common word too, so it counts
  only when an argument follows it, and a name that is a whole subscript or
  superscript is a label and passes;
- its letter in blackboard bold, as in ``\mathbb{E}[Y]`` or ``\mathbb{R}``,
  with or without an argument, since such a letter is never a common word.
  ``\mathbb{N}`` is left to ``check-number-sets``;
- a transpose typed as ``^\top`` or ``^{\top}``, which ``\tp{...}`` prints. A
  ``^T`` passes, since it can also be a last time step or an exponent;
- a hat typed on a symbol that has its own estimate macro, as in
  ``\hat{\rate}``, which ``\erate`` prints. Only a macro named ``\e`` plus the
  symbol's name counts, since another macro can print the same marks and mean
  something else (``\decfn``, the decision function, prints ``\hat{\logodds}``).

Ezra asked on 2026-12-25 whether raw math that has a macro is checked (rme#1800);
these forms passed every check until then (gha#1159). A name the file does not
define passes, since no macro can replace it. With no macros file, only
``\operatorname`` is checked.

What is not flagged: a line that defines a macro (``\def``, ``\newcommand``,
``\providecommand``, ``\DeclareMathOperator``), which is where the library
itself writes ``\operatorname``; a longer command that shares the prefix;
prose, code fences and code spans, HTML comments, YAML front matter; and a
line carrying, or following, ``<!-- check-raw-operatorname: allow: <reason>
-->``, for a passage that shows the raw form on purpose.

Design notes, in the model of ``check-number-sets``: diff-scoped by default
(added lines only, moved lines exempt), skip rather than fall back to a
whole-tree scan, the search space reported, and blocking by default
(``CRO_FAIL``).

Configuration (environment variables, set by the composite action):
  CRO_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CRO_GLOBS        Space-separated git pathspecs.
  CRO_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CRO_MACROS_FILE  Path of the macros file that names the operators.
  CRO_FAIL         "false" => warn only.
  CRO_WHOLE_TREE   "true" => scan every tracked matching file in full.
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
DEFAULT_MACROS_FILE = "latex-macros/macros.qmd"
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-raw-operatorname:\s*allow:\s*\S.*?-->")

# A line that defines a macro, such as the library's own
# ``\def\len{\operatorname{len}}``.
DEFINITION_RE = re.compile(
    r"\\(?:def|newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")

# ``\operatorname`` or ``\operatorname*``, then its argument: a braced group
# (one level of nested braces allowed) or a single token.
OPERATORNAME_RE = re.compile(
    r"\\operatorname(?![A-Za-z])(\*?)\s*"
    r"(\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}|\\[A-Za-z]+|[^\s{}\\])?")

# A single-line macro definition: its name, its argument count, and its body.
MACRO_DEF_RE = re.compile(
    r"^\s*(?:\\def\s*\\([A-Za-z]+)"
    r"|\\(?:provide|new|renew)command\*?\s*\{?\\([A-Za-z]+)\}?(?:\[(\d)\])?)\s*\{(.*)\}\s*$")
# A body that prints a name in one font: the font, the name, and what follows.
NAMED_BODY_RE = re.compile(
    r"^[{\s]*\\(operatorname\*?|mathrm|text|mathbb)\s*\{([A-Za-z0-9-]+)\}(.*)$")
OPEN_BRACKET = (r"\s*(?:\\(?:[bB]igg?l?|left)\s*)?"
                r"(?:[(\[]|\\\{|\\(?:paren|sb|cb|pt)(?![A-Za-z]))")
OPEN_BRACKET_RE = re.compile(OPEN_BRACKET)
# A name typed in a text font, or a letter in blackboard bold.
UPRIGHT_RE = re.compile(r"\\(?:text|textrm|textup|mathrm|mathit)\s*\{\s*([A-Za-z0-9-]+)\s*\}")
BLACKBOARD_RE = re.compile(r"\\mathbb\s*(?:\{\s*([A-Z0-9])\s*\}|([A-Z0-9])(?![A-Za-z]))")
SCRIPTS = r"(?:[_^](?:\{[^{}]*\}|\\[A-Za-z]+|\w))*"
APPLIED_RE = re.compile(SCRIPTS + OPEN_BRACKET)
TRANSPOSE_RE = re.compile(r"\^\s*(?:\{\s*\\top\s*\}|\\top(?![A-Za-z]))")
# A one-argument macro whose body ends in a transpose mark.
TRANSPOSE_BODY_RE = re.compile(TRANSPOSE_RE.pattern + r"[\s}]*$")
# The accent each command prints. A library body can hold the accent itself or
# the wrapper the library keeps for its estimator mark (``\est``, ``\Est``).
HATS = {"hat": "hat", "est": "hat", "widehat": "widehat", "Est": "widehat"}
ESTIMATE_BODY_RE = re.compile(
    r"^[{\s]*\\(hat|widehat|est|Est)\s*\{\s*\\([A-Za-z]+)\s*\}[\s}]*$")
HAT_RE = re.compile(
    r"\\(hat|widehat)\s*(?:\{\s*\\([A-Za-z]+)\s*\}|\\([A-Za-z]+))")
LABEL_BEFORE_RE = re.compile(r"[_^]\s*\{?\s*$")
OTHER_CHECKS_LETTERS = frozenset("N")  # check-number-sets flags it


class Operators(NamedTuple):
    """The macros that print each operator name, by the font of the name."""
    upright: Dict[str, List[str]]
    blackboard: Dict[str, List[str]]
    transpose: List[str]
    # The estimate macro for each hat and symbol: ("hat", "rate") gives \erate.
    estimates: Dict[Tuple[str, str], str]


NO_OPERATORS = Operators({}, {}, [], {})


class Finding(NamedTuple):
    line: int
    text: str
    name: str
    macros: Tuple[str, ...] = ()


def load_operators(path: str) -> Optional[Operators]:
    """The operator names that a macros file defines, or None without the file."""
    lines = diffscope.read_lines(path)
    if lines is None:
        return None
    operators = Operators({}, {}, [], {})
    for line in lines:
        definition = MACRO_DEF_RE.match(line)
        if not definition:
            continue
        count = int(definition.group(3) or 0)
        defined = definition.group(1) or definition.group(2)
        macro = "\\" + defined + "{...}" * count
        estimate = ESTIMATE_BODY_RE.match(definition.group(4))
        if estimate and count == 0 and defined == "e" + estimate.group(2):
            operators.estimates[HATS[estimate.group(1)], estimate.group(2)] = macro
        if count == 1 and TRANSPOSE_BODY_RE.search(definition.group(4)):
            operators.transpose.append(macro)
        body = NAMED_BODY_RE.match(definition.group(4))
        if not body:
            continue
        font, name, rest = body.groups()
        # The macro prints the name alone, or the name and its bracketed argument.
        if not (OPEN_BRACKET_RE.match(rest) if count else not rest.strip("} ")):
            continue
        table = operators.blackboard if font == "mathbb" else operators.upright
        table.setdefault(name, []).append(macro)
    return operators


def font_hits(math: str, operators: Operators) -> List[Tuple[str, str, Tuple[str, ...]]]:
    """``(text, name, macros)`` for each font name, transpose, or hat typed by hand."""
    hits = []
    for m in UPRIGHT_RE.finditer(math):
        name = m.group(1)
        is_word = name == name.lower() and not APPLIED_RE.match(math, m.end())
        if len(name) < 2 or name not in operators.upright or is_word \
                or LABEL_BEFORE_RE.search(math, 0, m.start()):
            continue
        hits.append((m.start(), m.group(0), name, tuple(operators.upright[name])))
    for m in BLACKBOARD_RE.finditer(math):
        name = m.group(1) or m.group(2)
        if name in operators.blackboard and name not in OTHER_CHECKS_LETTERS:
            hits.append((m.start(), m.group(0), name, tuple(operators.blackboard[name])))
    if operators.transpose:
        hits.extend((m.start(), m.group(0), r"\top", tuple(operators.transpose))
                    for m in TRANSPOSE_RE.finditer(math))
    for m in HAT_RE.finditer(math):
        macro = operators.estimates.get((m.group(1), m.group(2) or m.group(3)))
        if macro:
            hits.append((m.start(), m.group(0), "\\" + m.group(1), (macro,)))
    return [(" ".join(text.split()), name, macros) for _, text, name, macros in sorted(hits)]


def operatorname_hits(math: str) -> List[Tuple[str, str]]:
    """``(text, name)`` for each raw ``\\operatorname`` in one math span."""
    hits = []
    for m in OPERATORNAME_RE.finditer(math):
        arg = m.group(2) or ""
        name = arg[1:-1].strip() if arg.startswith("{") else arg
        hits.append((" ".join(m.group(0).split()), name))
    return hits


def scan_file(lines: List[str],
              operators: Operators = NO_OPERATORS) -> Tuple[List[Finding], int]:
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
        if DEFINITION_RE.search(masked):
            continue
        for start, end in spans:
            found.extend(Finding(number, text, name)
                         for text, name in operatorname_hits(masked[start:end]))
            found.extend(Finding(number, *hit)
                         for hit in font_hits(masked[start:end], operators))
    return found, examined


def format_message(finding: Finding) -> str:
    allow = ("For a passage that shows the raw form on purpose, add "
             "<!-- check-raw-operatorname: allow: <reason> -->.")
    if finding.macros:
        return (f"'{finding.text}' types '{finding.name}' by hand. Use a macro "
                f"from Morrison-Lab/macros that prints it: "
                f"{', '.join(finding.macros)}. {allow}")
    name = finding.name or "this operator"
    return (f"'{finding.text}' writes the operator name '{name}' by hand. "
            f"Use the semantic macro for it from Morrison-Lab/macros (for "
            f"example \\len and \\lenf{{x}} for the length of a list), or add "
            f"one there first if none exists, so every page writes this "
            f"concept the same way. Notes repositories never define the macro "
            f"locally. {allow}")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, operators: Operators = NO_OPERATORS) -> Report:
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
        for finding in scan_file(content, operators)[0]:
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CRO_BASE_REF", "").strip()
    globs = os.environ.get("CRO_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CRO_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CRO_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CRO_WHOLE_TREE", False)

    macros_file = os.environ.get("CRO_MACROS_FILE", "").strip() or DEFAULT_MACROS_FILE
    operators = load_operators(macros_file)
    if operators is None:
        level = "" if macros_file == DEFAULT_MACROS_FILE else "::warning::"
        print(f"{level}No macros file at '{macros_file}', so only \\operatorname is checked.")

    report = run_check(base_ref, globs, ignores, whole_tree, operators or NO_OPERATORS)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the raw operatorname check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every raw operator name the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for raw operator names in math (scope: {scope}).")
    if not report.findings:
        print("No raw operator names in math.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} raw operator name(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
