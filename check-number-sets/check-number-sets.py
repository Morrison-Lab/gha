#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag the natural numbers, or the integers with a ``+`` script, in math.

Sources disagree about whether the natural numbers include 0: ISO 80000-2
includes it, and many analysis and number-theory texts start at 1. ``\mathbb{Z}^+``
and ``\mathbb{Z}_+`` are ambiguous in the same way. Ezra approved the lab rule on
2026-12-01: write ``\nonnegints`` (prints ``\mathbb{Z}_{\geq 0}``) or ``\posints``
(prints ``\mathbb{Z}_{> 0}``), from the Morrison-Lab/macros library, instead.
The convention is the macros ``notation-choices.qmd`` section "The nonnegative
and positive integers"; the agent rule is ai-config
``shared/writing/math-derivation-steps.md``.

What is flagged, on lines a PR adds to ``.qmd``, ``.md`` and ``.Rmd`` files:

- the natural numbers in math, in any spelling: ``\mathbb{N}``, ``\mathbb N``,
  ``\Nat``, ``\bbN``, ``\N`` or ``\naturals``, with or without a script, so
  ``\mathbb{N}_0``, ``\mathbb{N}_1``, ``\mathbb{N}^*`` and ``\mathbb{N}^+`` too;
- the integers with a ``+`` subscript or superscript in math:
  ``\mathbb{Z}^+``, ``\mathbb{Z}_{+}``, ``\bbZ^{+}``, ``\Z^+``, ``\integers^+``;
- the character double-struck N (U+2115), and double-struck Z (U+2124)
  followed by a superscript or subscript plus, anywhere outside code.

What is not flagged: ``\bbZ`` or ``\mathbb{Z}`` alone, ``\mathbb{Z}_{\geq 0}``
(left to check-macro-expansions, which names the macro), longer macro names that
share a prefix (``\Nu``, ``\Nabla``), code fences and code spans, HTML comments,
YAML front matter, and a line carrying, or following,
``<!-- check-number-sets: allow: <reason> -->``, for a passage that compares
notations or quotes another source.

Design notes, in the model of ``check-index-parens``: diff-scoped by default
(added lines only, moved lines exempt), skip rather than fall back to a
whole-tree scan, the search space reported, and blocking by default
(``CNS_FAIL``).

Configuration (environment variables, set by the composite action):
  CNS_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CNS_GLOBS        Space-separated git pathspecs.
  CNS_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CNS_FAIL         "false" => warn only.
  CNS_WHOLE_TREE   "true" => scan every tracked matching file in full.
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
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-number-sets:\s*allow:\s*\S.*?-->")

# A script after a symbol: ``_0``, ``^*``, ``_{1}``, ``^{+}``.
_SCRIPT = r"(?:\s*[_^]\s*(?:\{[^{}]*\}|\\[A-Za-z]+|[^\s{}\\]))?"

# The natural numbers, with any script attached.
NATURALS_RE = re.compile(
    r"\\(?:mathbb\s*\{\s*N\s*\}|mathbb\s*N(?![A-Za-z])|Nat(?![A-Za-z])"
    r"|bbN(?![A-Za-z])|N(?![A-Za-z])|naturals(?![A-Za-z]))" + _SCRIPT)

# The integers with a ``+`` subscript or superscript.
INTEGERS_PLUS_RE = re.compile(
    r"\\(?:mathbb\s*\{\s*Z\s*\}|mathbb\s*Z(?![A-Za-z])|bbZ(?![A-Za-z])"
    r"|Z(?![A-Za-z])|integers(?![A-Za-z]))"
    r"\s*[_^]\s*(?:\+|\{\s*\+\s*\})")

# Unicode forms, flagged anywhere outside code.
#   U+2115 double-struck N, U+2124 double-struck Z, U+2080 and U+2081
#   subscript 0 and 1, U+207A superscript plus, U+208A subscript plus.
UNICODE_RE = re.compile("ℕ(?:\\s*[₀₁⁺₊*])?|ℤ\\s*[⁺₊]")


class Finding(NamedTuple):
    line: int
    text: str


def number_sets(math: str) -> List[str]:
    """The flagged spellings in one math span, in order."""
    hits = [(m.start(), m.group(0)) for m in NATURALS_RE.finditer(math)]
    hits += [(m.start(), m.group(0)) for m in INTEGERS_PLUS_RE.finditer(math)]
    return [" ".join(text.split()) for _, text in sorted(hits)]


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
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
            found.extend(Finding(number, text) for text in number_sets(masked[start:end]))
        found.extend(Finding(number, m.group(0)) for m in UNICODE_RE.finditer(masked))
    return found, examined


def format_message(finding: Finding) -> str:
    return (f"'{finding.text}': sources disagree about whether the natural numbers, "
            f"or the integers with a + script, include 0. Write \\nonnegints "
            f"(prints Z_{{>=0}}, the set {{0, 1, 2, ...}}) or \\posints (prints "
            f"Z_{{>0}}, the set {{1, 2, 3, ...}}) from the macros library "
            f"(macros notation-choices, 'The nonnegative and positive integers'). "
            f"For a passage that compares notations, add "
            f"<!-- check-number-sets: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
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
        for finding in scan_file(content)[0]:
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CNS_BASE_REF", "").strip()
    globs = os.environ.get("CNS_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CNS_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CNS_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CNS_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the number-set check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every natural-number set the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for the natural numbers and the integers with a + script (scope: {scope}).")
    if not report.findings:
        print("No natural numbers or integers with a + script.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={rel},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} ambiguous number set(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
