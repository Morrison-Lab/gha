#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a result div that no exercise-and-solution pair precedes.

The lab's rule (Ezra, 2026-10-26; Morrison-Lab/gha#1242): every result div
(``#thm-``, ``#lem-``, ``#cor-`` or ``#prp-``) that is added or edited has an
exercise and its solution just before it. The exercise asks the student to
prove the result, and the result div then states what the solution showed (see
``check-solution-citations`` for the matching citation rule).

How it reads a chapter: it flattens a ``.qmd`` file into a sequence of blocks,
following ``{{< include ... >}}`` calls into their files. A block is an include
or a top-level ``::: {#xxx-...}`` div; its kind is the prefix of the file name
(``_exr-name.qmd``) or of the div id. Blank lines, slide breaks and HTML
comments are skipped. A result block passes when the two blocks before it are an
exercise and then a solution. Several ``_exr-``/``_sol-`` pairs in a row are
fine: only the last pair is looked at.

What is checked: only a result a diff adds a line to. For an include that is
any line of the included file, and for an inline div any line from its opening
to its closing fence, so an edit elsewhere in a chapter leaves its older results
alone. A line whose only change is to its spelling or its links does not count,
and a moved line does, since a move can part a result from its exercise.
The escape hatch is ``<!-- check-exercise-before-result: allow -->`` on
the first line of the result's file or div, for a result that no exercise can
precede (a restated textbook theorem, say).

Design notes, in the model of ``check-solution-citations``:

- **Diff-scoped by default**, skip rather than fall back without a base ref,
  blocking by default, and ``CEB_WHOLE_TREE=true`` to measure a corpus.
- **Headings break adjacency.** A heading between the solution and the result
  means the pair is not just before the result.

Configuration (environment variables, set by the composite action):
  CEB_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CEB_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CEB_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CEB_FAIL          "false" => warning annotations only; default "true".
  CEB_WHOLE_TREE    "true" => check every result div, not only changed ones.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
ALLOW_MARKER = "check-exercise-before-result: allow"
RESULT_KINDS = ("thm", "lem", "cor", "prp")

ADVICE = (
    "put an exercise that asks for the result, then its solution, just "
    "before the result div, or add <!-- check-exercise-before-result: allow "
    "--> to the first line of the result if no exercise can precede it"
)

INCLUDE_RE = re.compile(r"\{\{<\s*include\s+['\"]?([^\s>'\"]+)['\"]?\s*>\}\}")
SLIDEBREAK_RE = re.compile(r"\{\{<\s*slidebreak\s*>\}\}")
KIND_FILE_RE = re.compile(r"^_([a-z]+)[-_]")
DIV_ID_RE = re.compile(r"(?:^|[\s{])#([a-z]+)-[A-Za-z0-9_-]+")
QUOTED_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s")


class Block(NamedTuple):
    kind: str
    path: str     # file holding the block's source
    line: int     # 1-based line of the block's first line in that file
    end: int      # 1-based line of its last line; 0 for a whole included file
    inline: bool  # True when the block is a div written in the chapter itself


class Finding(NamedTuple):
    path: str
    line: int
    kind: str


def _strip_line_comment(line: str, in_comment: bool) -> Tuple[str, bool]:
    """Drop HTML comment text from one line; say whether a comment stays open."""
    out, i = [], 0
    while i < len(line):
        if in_comment:
            end = line.find("-->", i)
            if end < 0:
                return "".join(out), True
            i, in_comment = end + 3, False
        else:
            start = line.find("<!--", i)
            if start < 0:
                out.append(line[i:])
                break
            out.append(line[i:start])
            i, in_comment = start + 4, True
    return "".join(out), in_comment


def blocks_of(path: str, root_dir: str, depth: int = 0) -> List[Block]:
    """Flatten ``path`` into blocks, expanding includes (depth-limited)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            raw = handle.read()
    except OSError:
        return []
    lines = raw.split("\n")
    out: List[Block] = []
    fence: Optional[Tuple[str, int]] = None
    nest = 0
    open_div = -1  # index in ``out`` of the top-level div not yet closed
    in_comment = False
    for idx, text in enumerate(lines):
        # A "<!--" inside a code fence is code, not a comment.
        if fence is None:
            text, in_comment = _strip_line_comment(text, in_comment)
        m = FENCE_RE.match(text)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = DIV_RE.match(text)
        if dm:
            if dm.group(2):
                if nest == 0:
                    idm = DIV_ID_RE.search(QUOTED_RE.sub("", dm.group(2)))
                    open_div = len(out)
                    # An unclosed div runs to the end of the file.
                    out.append(Block(idm.group(1) if idm else "other", path, idx + 1,
                                     len(lines), True))
                nest += 1
            elif nest:
                nest -= 1
                if nest == 0:
                    out[open_div] = out[open_div]._replace(end=idx + 1)
            continue
        if nest:
            continue
        if HEADING_RE.match(text):
            out.append(Block("heading", path, idx + 1, idx + 1, True))
            continue
        for inc in INCLUDE_RE.finditer(text):
            target = inc.group(1)
            base = os.path.basename(target)
            km = KIND_FILE_RE.match(base)
            kind = km.group(1) if km else "other"
            target_path = os.path.normpath(os.path.join(os.path.dirname(path), target))
            if not os.path.exists(target_path):
                target_path = os.path.normpath(os.path.join(root_dir, target))
            if kind in RESULT_KINDS + ("exr", "sol") or not os.path.exists(target_path) or depth >= 3:
                out.append(Block(kind, target_path, 1, 0, False))
            else:
                out.extend(blocks_of(target_path, root_dir, depth + 1))
    return out


def unpaired_results(blocks: List[Block], lines_of) -> List[Block]:
    """Result blocks not directly preceded by an exercise and then a solution."""
    bad = []
    for i, blk in enumerate(blocks):
        if blk.kind not in RESULT_KINDS:
            continue
        first = lines_of(blk.path)
        if first is not None and ALLOW_MARKER in "\n".join(first[blk.line - 1:blk.line + 1]):
            continue
        if i >= 2 and blocks[i - 1].kind == "sol" and blocks[i - 2].kind == "exr":
            continue
        bad.append(blk)
    return bad


def is_touched(blk: Block, added: Dict[str, Set[int]]) -> bool:
    """Whether a diff adds a line to the block itself, not just to its file."""
    numbers = added.get(os.path.normpath(blk.path), set())
    if not blk.end:
        return bool(numbers)
    return any(blk.line <= number <= blk.end for number in numbers)


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    skipped: bool


_CACHE: Dict[str, Optional[List[str]]] = {}


def _lines_of(path: str) -> Optional[List[str]]:
    if path not in _CACHE:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                _CACHE[path] = handle.read().split("\n")
        except OSError:
            _CACHE[path] = None
    return _CACHE[path]


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    """Check results with a line added since ``base_ref``, or all when whole-tree."""
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], 0, True)
    tracked = [r for r in paths if not diffscope.ignored(r, ignores)]
    touched: Optional[Dict[str, Set[int]]] = None
    if not whole_tree:
        if not base_ref:
            return Report([], 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, True)
        # A moved result counts: the move can part it from its exercise.
        touched = {os.path.normpath(p): nums for p, nums in diffscope.placed_lines(diff).items()}

    findings: List[Finding] = []
    seen: Set[Tuple[str, int]] = set()
    chapters = [p for p in tracked if not os.path.basename(p).startswith("_")]
    for chapter in chapters:
        blocks = blocks_of(chapter, os.path.dirname(chapter) or ".")
        for blk in unpaired_results(blocks, _lines_of):
            key = (os.path.normpath(blk.path), blk.line)
            if key in seen:
                continue
            if touched is not None and not is_touched(blk, touched):
                continue
            seen.add(key)
            findings.append(Finding(os.path.normpath(blk.path), blk.line, blk.kind))
    return Report(findings, len(chapters), False)


def main() -> int:
    base_ref = os.environ.get("CEB_BASE_REF", "").strip()
    globs = os.environ.get("CEB_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(diffscope.split_list(os.environ.get("CEB_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CEB_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CEB_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the exercise-before-result check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every result the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"results with a line added since {base_ref}"
    print(f"Examined {report.files} chapter(s) (scope: {scope}).")
    severity = "error" if fail else "warning"
    for finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(finding.path)},line={finding.line}::A result div "
              f"(#{finding.kind}-) is not preceded by an exercise and its solution. "
              f"Fix: {ADVICE}")
    if not report.findings:
        print("Every changed result div follows an exercise and its solution.")
        return 0
    print(f"\n{len(report.findings)} result div(s) without a preceding exercise-solution pair.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
