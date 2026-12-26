#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a bare ``\mid`` in math on a line a PR adds.

The lab writes conditioning with macros from Morrison-Lab/macros, so the page
says what is conditioned on what and the bar is styled in one place: ``\condE``,
``\condVar``, ``\condCov``, ``\condPr``, ``\condpmf``, ``\condpdf`` and
``\condcdf`` for a conditional expectation, variance, covariance, probability,
mass function, density and distribution function, ``\given`` (which expands to
``\mid``) for any other conditioning bar, ``\setbuild`` for set-builder
notation, and ``\divides`` for divisibility.
Ezra raised it on Morrison-Lab/pds#555 and the sweep is
Morrison-Lab/pds#556; the agent rule is ai-config's ``use-math-macros`` skill,
"Conditioning has macros".

What is flagged, on lines a PR adds to ``.qmd``, ``.md`` and ``.Rmd`` files: the
command ``\mid`` inside a math span, whatever follows it (``\midpoint`` is a
different command and passes).

What is not flagged: a line that defines a macro (``\def``, ``\newcommand``,
``\providecommand``, ``\renewcommand``, ``\DeclareMathOperator``), code fences
and code spans, HTML comments, YAML front matter, and a line carrying, or
following, ``<!-- check-bare-mid: allow: <reason> -->``, for a passage that
discusses the notation itself, such as a symbol table.

Design notes, in the model of ``check-number-sets``: diff-scoped by default
(added lines only, moved lines exempt), skip rather than fall back to a
whole-tree scan, the search space reported, and blocking by default
(``CBM_FAIL``).

Configuration (environment variables, set by the composite action):
  CBM_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CBM_GLOBS        Space-separated git pathspecs.
  CBM_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CBM_FAIL         "false" => warn only.
  CBM_WHOLE_TREE   "true" => scan every tracked matching file in full.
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

ALLOW_RE = re.compile(r"<!--\s*check-bare-mid:\s*allow:\s*\S.*?-->")

# A line that defines a macro, such as the library's own ``\def\given{\mid}``.
DEFINITION_RE = re.compile(
    r"\\(?:def|newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")

# The command ``\mid``, not a longer name such as ``\midpoint``.
MID_RE = re.compile(r"\\mid(?![A-Za-z])")


class Finding(NamedTuple):
    line: int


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
        if DEFINITION_RE.search(masked):
            continue
        for start, end in spans:
            found.extend(Finding(number) for _ in MID_RE.finditer(masked[start:end]))
    return found, examined


def format_message() -> str:
    return ("Bare '\\mid' in math. Write \\condE{A}{B}, \\condVar{A}{B}, "
            "\\condCov{A}{B}{C}, \\condPr{A}{B}, \\condpmf{A}{B}, \\condpdf{A}{B} or "
            "\\condcdf{A}{B} for a conditional expectation, variance, covariance, "
            "probability, mass function, density or distribution function, "
            "\\given for any other conditioning bar, \\setbuild{element}{condition} "
            "for set-builder notation, and \\divides for divisibility, such as "
            "3 \\divides 12 (ai-config use-math-macros, 'Conditioning has "
            "macros'). For a passage that discusses the notation itself, add "
            "<!-- check-bare-mid: allow: <reason> -->.")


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
    base_ref = os.environ.get("CBM_BASE_REF", "").strip()
    globs = os.environ.get("CBM_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CBM_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CBM_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CBM_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the bare-mid check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every bare \\mid the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for a bare \\mid in math (scope: {scope}).")
    if not report.findings:
        print("No bare \\mid.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message()}")
    print(f"\n{len(report.findings)} bare \\mid.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
