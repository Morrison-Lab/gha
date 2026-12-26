#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an example written inline in a definition, result or remark div.

The lab's rule (Ezra, 2026-12-11, on the Relations page of Morrison-Lab/dsc):
an example is a unit of its own, so it goes in a ``#exm-`` div, with a title
a reader and the slides can find, rather than as a "For example, ..."
paragraph at the end of a definition, theorem or remark. The case was
``rem-relation-on-set``, which ended with "For example, the relation $<$ on
$\reals$ ... is the set of points $(x, y)$ of the plane with $x < y$".
No check caught it: ``check-def-commentary`` reads sentences only in ``#def-``
divs and looks for commentary openers, not example markers.

What is flagged: an example marker ("for example", "for instance", "as an
example", "e.g.") anywhere in a line of prose inside a div whose kind is in
``CIE_PREFIXES`` (default ``def thm lem cor prp cnj rem``). A div's kind is the
prefix of its ``#id``. A div with no id, such as a callout or a ``.sol``
div, takes the kind of the div around it, so an example in a callout inside
a definition still counts. An ``#exm-``, ``#exr-`` or ``#fig-`` div nested
inside a definition has its own kind, and is not read.

What is not counted: code fences, code spans, display math (``$$``), HTML
comments, headings, and a line carrying
``<!-- check-inline-examples: allow: <reason> -->`` (or the same comment on
the line before it), for an aside that really belongs in the div, such as a
definition's own instance list ("for example $\mathbb{R}^n$") that a reader
needs to parse the definition.

Design notes, in the model of ``check-def-commentary``:

- **Diff-scoped by default.** Only an added line is reported. The whole file
  is parsed, since a div opens far above the line that changed. An added
  line whose exact text was also deleted in the diff counts as moved.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CIE_WHOLE_TREE=true`` scans
  the whole tree, which measures how many inline examples a corpus carries.
- **Warn-only by default** (``CIE_FAIL`` defaults to false): whether a short
  aside is an example worth its own div is the writer's judgment.

Configuration (environment variables, set by the composite action):
  CIE_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CIE_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CIE_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CIE_PREFIXES      Space-separated div id prefixes to read (default:
                    'def thm lem cor prp cnj rem').
  CIE_FAIL          "true" => error annotations and a failing exit;
                    default "false" (warnings only).
  CIE_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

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

DEFAULT_GLOBS = "*.qmd"
DEFAULT_PREFIXES = "def thm lem cor prp cnj rem"
_DEFAULT_FAIL = False
ALLOW_MARKER = "check-inline-examples: allow"

ADVICE = (
    "move the example to its own #exm- div, with a title, right after this "
    "div (one div per subfile), and link it from here if the text needs it; "
    "or add <!-- check-inline-examples: allow: <reason> --> if the aside "
    "belongs in this div"
)

# An example marker, as a whole phrase ("for examples" is not one).
# "e.g." may be written "e. g."; a path or file name holding it is not prose.
MARKER_RE = re.compile(
    r"(?<![\w./\\=#@:-])"
    r"((?:for example|for instance|as an example)\b|e\.\s?g\.)",
    re.IGNORECASE,
)
# Spans that are not prose: display math written on one line,
# link targets, autolinks, and bare URLs.
DISPLAY_MATH_RE = re.compile(r"\$\$.*?\$\$")
URL_RE = re.compile(r"\]\([^)]*\)|<[a-z][a-z0-9+.-]*:[^>]*>|\b[a-z][a-z0-9+.-]*://\S+",
                    re.IGNORECASE)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ID_PREFIX_RE = re.compile(r"#([A-Za-z]+)-")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s")
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?!\$)(?:\\.|[^$\\])+?\$")


class Finding(NamedTuple):
    line: int
    phrase: str
    kind: str


def div_kind(attrs: str, parent: Optional[str]) -> Optional[str]:
    """The kind of a div opening with ``attrs``: its id prefix, else its parent's."""
    m = ID_PREFIX_RE.search(attrs)
    if m:
        return m.group(1).lower()
    return parent


def scan(lines: List[str], prefixes: Iterable[str]) -> List[Finding]:
    """Example markers in prose that sits inside a div of a kind in ``prefixes``."""
    wanted = {p.lower() for p in prefixes}
    findings: List[Finding] = []
    stack: List[Optional[str]] = []
    fence: Optional[Tuple[str, int]] = None
    in_math = in_comment = False
    for idx, original in enumerate(lines):
        raw = original
        if fence is None:
            # Blank comments (carried across lines) and code spans.
            raw, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if raw.count("$$") % 2 == 1:
            in_math = not in_math
            continue
        if in_math:
            continue
        dm = DIV_RE.match(raw)
        if dm:
            if dm.group(2):
                stack.append(div_kind(dm.group(2), stack[-1] if stack else None))
            elif stack:
                stack.pop()
            continue
        kind = stack[-1] if stack else None
        if kind not in wanted or HEADING_RE.match(raw):
            continue
        if ALLOW_MARKER in original or (idx > 0 and ALLOW_MARKER in lines[idx - 1]):
            continue
        prose = raw
        for pattern in (DISPLAY_MATH_RE, URL_RE, INLINE_MATH_RE):
            prose = pattern.sub(lambda s: " " * len(s.group(0)), prose)
        hit = MARKER_RE.search(prose)
        if hit:
            findings.append(Finding(idx + 1, hit.group(1), kind))
    return findings


def format_message(found: Finding) -> str:
    return (f"Example inside a #{found.kind}- div (\"{found.phrase}\"); "
            f"an example is a unit of its own. Fix: {ADVICE}")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores
parse_diff = diffscope.parse_diff


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, prefixes: Iterable[str]) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    prefixes = list(prefixes)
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
    files = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        for found in scan(content, prefixes):
            if keep is None or found.line in keep:
                findings.append((rel, found))
    return Report(findings, files, False)


def main() -> int:
    base_ref = os.environ.get("CIE_BASE_REF", "").strip()
    globs = os.environ.get("CIE_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("CIE_PATHS_IGNORE", "")))
    prefixes = (os.environ.get("CIE_PREFIXES", "").split()
                or DEFAULT_PREFIXES.split())
    fail = diffscope.env_flag("CIE_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CIE_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, prefixes)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the inline-examples check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every inline example the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}; "
          f"div kinds: {' '.join(prefixes)}).")
    severity = "error" if fail else "warning"
    for rel, found in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.line}::{format_message(found)}")
    if not report.findings:
        print("No examined div holds an inline example.")
        return 0
    print(f"\n{len(report.findings)} inline example(s) inside larger divs.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
