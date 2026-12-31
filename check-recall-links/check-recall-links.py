#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Fail a recall div that links to no definition.

A recall div (``::: {.recall}``) restates, in a page's own notation, a
definition that another page or site makes (psw's recall-div rule, Ezra's
pick of 2026-12-14 in the lds project, gha#2451). The div exists so a reader
can tell a reminder from a new definition and follow it to the original, so a
recall div with no link to a ``#def-`` anchor is an unsourced definition in a
coloured box.

What counts as a link to a definition, outside code and HTML comments:

- a cross-reference ``@def-x``, or a cross-site one ``@mds:def-x``;
- a Markdown link whose target holds ``#def-``, such as
  ``[hyperplane](https://.../linear-algebra-matrices.html#def-hyperplane)``,
  ``[hyperplane](#def-hyperplane)`` or ``[hyperplane](@mds:def-hyperplane)``.

What is flagged: a recall div, with any nested content, that holds none of
these, when a PR adds any line from its opening fence to its closing fence. An
unclosed recall div is flagged too. A div is a recall div when its attribute
block holds the class ``.recall``, or its fence names ``recall`` alone.

What is not flagged: fences inside code blocks and HTML comments, and a div
carrying ``<!-- check-recall-links: allow: <reason> -->`` inside it or on the
line before its opening fence.

Design notes, in the model of ``check-bare-mid``: diff-scoped by default
(added lines only, moved lines exempt), skip rather than fall back to a
whole-tree scan, the search space reported, and blocking by default
(``CRL_FAIL``).

Configuration (environment variables, set by the composite action):
  CRL_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CRL_GLOBS        Space-separated git pathspecs.
  CRL_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CRL_FAIL         "false" => warn only.
  CRL_WHOLE_TREE   "true" => scan every tracked matching file in full.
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

ALLOW_RE = re.compile(r"<!--\s*check-recall-links:\s*allow:\s*\S.*?-->")

# ``@def-x`` or ``@site:def-x``, not part of an email address.
CROSSREF_RE = re.compile(r"(?<![\w.])@(?:[A-Za-z][\w-]*:)?def-[\w-]")
# A Markdown link (or image) target holding ``#def-`` or ``@...def-``.
LINK_RE = re.compile(r"\]\([^)\s]*(?:#|@(?:[A-Za-z][\w-]*:)?)def-[\w-]")


class Finding(NamedTuple):
    line: int
    unclosed: bool


def _links_definition(text: str) -> bool:
    return bool(CROSSREF_RE.search(text) or LINK_RE.search(text))


def scan_file(lines: List[str]) -> Tuple[List[Tuple[Finding, int, int]], int]:
    """``([(Finding, first line, last line), ...], lines examined)``.

    Each recall div that links to no definition, with the span of lines it
    covers, so the caller can test the span against the added lines.
    """
    found: List[Tuple[Finding, int, int]] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    # One entry per open div: [opening line, is recall, linked, allowed].
    stack: List[List] = []
    # Lines left of an attribute block that goes on from an opening line.
    attr_lines = 0
    for number, raw in enumerate(lines, 1):
        if attr_lines:
            attr_lines -= 1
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
        was_in_comment = in_comment
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        if not was_in_comment and not in_comment \
                and mdmask.WRAPPED_DIV_OPEN_RE.match(masked):
            joined, used = mdmask.join_div_attrs(lines, number - 1)
            if used > 1:
                masked, _ = mdmask.mask_markdown_line(joined, False)
                attr_lines = used - 1
        if not was_in_comment and mdmask.DIV_OPEN_RE.match(masked):
            allowed = number > 1 and bool(ALLOW_RE.search(lines[number - 2]))
            is_recall = mdmask.RECALL_DIV_RE.match(masked.strip()) is not None
            stack.append([number, is_recall, False, allowed])
            continue
        if not was_in_comment and mdmask.DIV_CLOSE_RE.match(masked):
            if stack:
                start, recall, linked, allowed = stack.pop()
                if recall and not linked and not allowed:
                    found.append((Finding(start, False), start, number))
                if stack and linked:
                    stack[-1][2] = True
            continue
        if not stack:
            continue
        top = stack[-1]
        if ALLOW_RE.search(raw):
            top[3] = True
        if _links_definition(masked):
            top[2] = True
    for start, recall, linked, allowed in stack:
        if recall and not linked and not allowed:
            found.append((Finding(start, True), start, len(lines)))
    found.sort(key=lambda item: item[1])
    return found, len(lines)


def format_message(finding: Finding) -> str:
    if finding.unclosed:
        return ("Unclosed recall div. Close it with a colon fence, and link the "
                "definition it restates.")
    return ("Recall div with no link to a definition. A recall div restates a "
            "definition made elsewhere, so link the original: @def-x, "
            "@site:def-x, or [term](page.html#def-x) (psw's recall-div rule). "
            "If it restates no definition, it is not a recall div. To keep it, "
            "add <!-- check-recall-links: allow: <reason> --> inside the div.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    """Scan the recall divs touched since ``base_ref``, or every one when whole-tree."""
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
        for finding, first, last in scan_file(content)[0]:
            if keep is None or any(first <= n <= last for n in keep):
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CRL_BASE_REF", "").strip()
    globs = os.environ.get("CRL_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CRL_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CRL_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CRL_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the recall-links check for this run "
              f"({reason}; not falling back to a whole-tree scan).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for recall divs with no definition link (scope: {scope}).")
    if not report.findings:
        print("Every recall div in scope links a definition.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} recall div(s) with no definition link.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
