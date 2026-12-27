#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag three or more inline equations listed one after another in a sentence,
and a row of math that chains two or more equals signs.

The lab's rule (psw's "One equals sign per line", Ezra's question of
2026-12-17 about the prerequisite self-test of Morrison-Lab/csci201): a run
of equations in one sentence, such as

    p(3, 4) = 3 * p(3, 3), p(3, 3) = 3 * p(3, 2), ..., and p(3, 0) = 1

makes the reader parse each equation out of the prose, and hides how the
equations connect. Three or more go in a display, one equation on each row:
one aligned chain when each equation rewrites the one before, or a bullet
list when each needs words of its own, such as a case label.

What is counted: an inline math span (``$...$``) holding an equals sign, and
a code span holding `` = `` with spaces around it (an assignment or an
equation written as code). ``==``, ``<=``, ``>=``, ``!=`` and ``:=`` are not
equals signs. A span holding a whole chain (``$a = b = c$``) counts once.

Chains (gha#1037) are found apart, by ``equation_chains.py``: one row of inline
or display math with two or more equals signs, such as ``$a = b = c$`` or an
aligned row ``&= b = c``. The same rule asks for one equals sign on each row.

What is a run: equations in one sentence joined only by a comma, a
semicolon, "and" or "or", as in ``$f(0) = 0$, $f(1) = 1$, and $f(2) = 4$``.
Equations with other words between them (``$a = 1$ gives $b = 2$, so
$c = 3$``) are an argument, not a list, and are not a run. A sentence is
prose between sentence ends, inside one paragraph or one list item. Table
rows, headings, div fences, code fences, display math (``$$``), HTML
comments and front matter end a paragraph and are not read. A run is
reported when it holds at least ``CER_MIN_EQUATIONS`` equations (default 3).

What is exempt: a sentence with ``<!-- check-equation-runs: allow: <reason> -->``
on one of its lines or on the line before its paragraph, such as a ❌
counter-example that shows the run on purpose.

Design notes, in the model of ``check-inline-examples``:

- **Diff-scoped by default.** A sentence is reported when a PR adds one of
  its lines. An added line whose exact text was also deleted in the diff
  counts as moved.
- **Blocking by default.** It reads only the lines a PR adds, so a finding
  is always one the PR introduced, and a run that reads well in a sentence
  takes an allow comment with its reason. Before the default changed, the
  whole-tree measurements were mostly real runs.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CER_WHOLE_TREE=true`` scans
  the whole tree, which measures how many runs a corpus carries.

Configuration (environment variables, set by the composite action):
  CER_BASE_REF        Git ref/SHA to diff against. Empty and not whole-tree
                      => skip the check.
  CER_GLOBS           Space-separated git pathspecs (default: '*.qmd').
  CER_PATHS_IGNORE    Comma/newline-separated glob patterns to skip.
  CER_MIN_EQUATIONS   Fewest equations listed one after another that is
                      reported (default: 3).
  CER_CHAINS          "warn" (the default) => warn about a chain; "fail" =>
                      report it as CER_FAIL says; "off" => do not look.
  CER_FAIL            "true" (the default) => error annotations and a
                      failing exit; "false" => warnings only.
  CER_WHOLE_TREE      "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
from equation_chains import Chain, scan_chains  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
DEFAULT_MIN_EQUATIONS = 3
DEFAULT_CHAINS = "warn"
_DEFAULT_FAIL = True
ALLOW_RE = re.compile(r"check-equation-runs:\s*allow:\s*[^\s-]")

ADVICE = (
    "set the equations as a display, one equation on each row: one aligned "
    "chain when each rewrites the one before, or a bullet list when each needs "
    "words of its own; or add <!-- check-equation-runs: allow: <reason> --> "
    "if the run is shown on purpose"
)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}:{3,}")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}(\s|$)")
TABLE_RE = re.compile(r"^\s*\|")
LIST_ITEM_RE = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)]|\(?[a-z]\))\s+")
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?!\$)((?:\\.|[^$\\])+?)\$(?!\d)")
MATH_EQUALS_RE = re.compile(r"(?<![<>!:=\\])=(?!=)")
CODE_EQUALS_RE = re.compile(r"(?<![<>!:=+\-*/%])\s=\s(?!=)")
# A sentence ends at . ! or ? followed by space and an opener: a capital, a
# placeholder for math or code, or an opening bracket or emphasis mark.
SENTENCE_END_RE = re.compile(r"[.!?](?=\s+[A-Z\u0001(\[*_])")
LIST_GAP_RE = re.compile(r"[\s>]*(?:[,;]?[\s>]*(?:and|or)|[,;])?[\s>]*", re.IGNORECASE)


class Finding(NamedTuple):
    line: int
    lines: Tuple[int, ...]
    count: int
    sentence: str


def _units(lines: List[str]) -> List[List[Tuple[int, str]]]:
    """Paragraphs and list items, as (line index, text with comments blanked)."""
    units: List[List[Tuple[int, str]]] = []
    current: List[Tuple[int, str]] = []
    fence: Optional[Tuple[str, int]] = None
    in_display = in_comment = in_front = False

    def flush() -> None:
        nonlocal current
        if current:
            units.append(current)
        current = []

    for idx, original in enumerate(lines):
        text = original.rstrip("\n")
        if idx == 0 and text.strip() == "---":
            in_front = True
            continue
        if in_front:
            if text.strip() in ("---", "..."):
                in_front = False
            continue
        m = FENCE_RE.match(text)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            flush()
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if in_comment:
            end = text.find("-->")
            if end < 0:
                continue
            text, in_comment = " " * (end + 3) + text[end + 3:], False
        text = mdmask.blank_closed_comments(text)
        start = text.find("<!--")
        if start >= 0:
            text, in_comment = text[:start], True
        if text.count("$$") % 2 == 1:
            in_display = not in_display
            flush()
            continue
        if in_display or "$$" in text:
            flush()
            continue
        if (not text.strip() or DIV_RE.match(text) or HEADING_RE.match(text)
                or TABLE_RE.match(text)):
            flush()
            continue
        if LIST_ITEM_RE.match(text):
            flush()
        current.append((idx, text))
    flush()
    return units


def _is_equation(token: str) -> bool:
    if token.startswith("$"):
        return bool(MATH_EQUALS_RE.search(token[1:-1]))
    return bool(CODE_EQUALS_RE.search(token.strip("`")))


def _longest_run(text: str, tokens: List[Tuple[int, int, bool]]) -> int:
    """Length of the longest list of equations joined only by separators.

    Two equations belong to one run when the text between them is a comma,
    a semicolon, "and" or "or" (with an optional comma), or bare whitespace,
    so "$a = 1$, $b = 2$, and $c = 3$" is a run of three while
    "$a = 1$ gives $b = 2$, so $c = 3$" is not a run at all.
    """
    best = run = 0
    prev_end = None
    for start, end, is_eq in tokens:
        if not is_eq:
            run = 0
            prev_end = None
            continue
        if prev_end is not None and LIST_GAP_RE.fullmatch(text[prev_end:start]):
            run += 1
        else:
            run = 1
        best = max(best, run)
        prev_end = end
    return best


def scan(lines: List[str], min_equations: int = DEFAULT_MIN_EQUATIONS) -> List[Finding]:
    """Sentences holding at least ``min_equations`` inline equations."""
    findings: List[Finding] = []
    for unit in _units(lines):
        joined = "\n".join(text for _, text in unit)
        starts = []
        pos = 0
        for idx, text in unit:
            starts.append((pos, idx))
            pos += len(text) + 1
        tokens: List[Tuple[int, int, bool]] = []
        masked = list(joined)
        for m in mdmask.PARAGRAPH_CODE_SPAN_RE.finditer(joined):
            tokens.append((m.start(), m.end(), _is_equation(m.group(0))))
        code_free = mdmask.PARAGRAPH_CODE_SPAN_RE.sub(
            lambda m: "\u0001" * len(m.group(0)), joined)
        for m in INLINE_MATH_RE.finditer(code_free):
            tokens.append((m.start(), m.end(), _is_equation(m.group(0))))
        for start, end, _ in tokens:
            masked[start:end] = ["\u0001"] * (end - start)
        masked_text = "".join(masked)
        bounds = [0] + [m.end() for m in SENTENCE_END_RE.finditer(masked_text)]
        bounds.append(len(joined))
        tokens.sort()
        for left, right in zip(bounds, bounds[1:]):
            inside = [t for t in tokens if t[0] >= left and t[1] <= right]
            count = _longest_run(joined, inside)
            if count < min_equations:
                continue
            spanned = tuple(idx for off, idx in starts
                            if off < right and off + len(lines[idx]) > left)
            if not spanned:
                continue
            before = spanned[0] - 1
            if any(ALLOW_RE.search(lines[i]) for i in spanned) or (
                    unit[0][0] == spanned[0] and before >= 0
                    and ALLOW_RE.search(lines[before])):
                continue
            findings.append(Finding(spanned[0] + 1,
                                    tuple(i + 1 for i in spanned), count,
                                    " ".join(joined[left:right].split())))
    return findings


def format_message(found: Finding) -> str:
    snippet = found.sentence if len(found.sentence) <= 90 else found.sentence[:87] + "..."
    return (f"{found.count} inline equations listed one after another (\"{snippet}\"). "
            f"Fix: {ADVICE}")


def format_chain(found: Chain) -> str:
    snippet = found.row if len(found.row) <= 90 else found.row[:87] + "..."
    return (f"{found.count} equals signs on one row of math ({snippet}). "
            "Fix: write an aligned display with one equality on each row, each row "
            "starting with &=, or split the chain into separate statements; or add "
            "<!-- check-equation-runs: allow: <reason> --> if the chain is shown on purpose")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores
parse_diff = diffscope.parse_diff


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool
    chains: Tuple[Tuple[str, Chain], ...] = ()


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, min_equations: int, chains: bool = False) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, True)
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, Finding]] = []
    chained: List[Tuple[str, Chain]] = []
    files = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        for found in scan(content, min_equations):
            if keep is None or keep.intersection(found.lines):
                findings.append((rel, found))
        for chain in scan_chains(content) if chains else []:
            if keep is None or keep.intersection(chain.lines):
                chained.append((rel, chain))
    return Report(findings, files, False, tuple(chained))


def main() -> int:
    base_ref = os.environ.get("CER_BASE_REF", "").strip()
    globs = os.environ.get("CER_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("CER_PATHS_IGNORE", "")))
    raw_min = os.environ.get("CER_MIN_EQUATIONS", "").strip()
    try:
        min_equations = int(raw_min) if raw_min else DEFAULT_MIN_EQUATIONS
    except ValueError:
        print(f"::error::CER_MIN_EQUATIONS must be a whole number, got '{raw_min}'.")
        return 2
    if min_equations < 2:
        print(f"::error::CER_MIN_EQUATIONS must be at least 2, got {min_equations}.")
        return 2
    chains = os.environ.get("CER_CHAINS", "").strip().lower() or DEFAULT_CHAINS
    if chains not in ("warn", "fail", "off"):
        print(f"::error::CER_CHAINS must be warn, fail or off, got '{chains}'.")
        return 2
    fail = diffscope.env_flag("CER_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CER_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, min_equations,
                       chains != "off")

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the equation-runs check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every run of equations the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}; "
          f"runs of at least {min_equations} equations).")
    severity = "error" if fail else "warning"
    for rel, found in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.line}::{format_message(found)}")
    chain_fails = fail and chains == "fail"
    for rel, chain in report.chains:
        print(f"::{'error' if chain_fails else 'warning'} file={diffscope.escape_property(rel)},"
              f"line={chain.line}::{format_chain(chain)}")
    if not report.findings and not report.chains:
        print("No examined sentence holds a run of inline equations, and no row a chain.")
        return 0
    print(f"\n{len(report.findings)} sentence(s) with a run of inline equations, "
          f"{len(report.chains)} row(s) of math with a chain.")
    return 1 if (fail and report.findings) or (chain_fails and report.chains) else 0


if __name__ == "__main__":
    sys.exit(main())
