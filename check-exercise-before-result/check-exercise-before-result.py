#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a result div that no exercise-and-solution pair precedes, and an
exercise that asks for the proof of a result stated above it.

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

An exercise fails when it comes after the result it asks for, since the
student then reads the answer first (gha#1996). Two signs show it: its prompt
gives a proving verb and the result ("Prove @thm-x"), or its id is the result's
name with "proof" or "prove" ("exr-x-proof" after "thm-x"). Hints, comments, and
a solution inside the exercise are not read. An exercise that uses or checks an earlier result ("Use @thm-x",
"Verify @thm-x for this matrix") is practice, and passes.

What is checked: only a result or an exercise a diff adds a line to. For an include that is
any line of the included file, and for an inline div any line from its opening
to its closing fence, so an edit elsewhere in a chapter leaves its older results
alone. A line whose only change is to its spelling or its links does not count,
and a moved line does, since a move can part a result from its exercise.
The escape hatch is ``<!-- check-exercise-before-result: allow -->`` on
the first line of the result's file or div, for a result that no exercise can
precede (a restated textbook theorem, say). It works on an exercise too.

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

EXERCISE_ADVICE = (
    "move the exercise and its solution to just before the result, and ask "
    "there for what the result will state, without citing it, or add <!-- "
    "check-exercise-before-result: allow --> to the first line of the exercise"
)

INCLUDE_RE = re.compile(r"\{\{<\s*include\s+['\"]?([^\s>'\"]+)['\"]?\s*>\}\}")
SLIDEBREAK_RE = re.compile(r"\{\{<\s*slidebreak\s*>\}\}")
KIND_FILE_RE = re.compile(r"^_([a-z]+)[-_]")
DIV_ID_RE = re.compile(r"(?:^|[\s{])#([a-z]+)-[A-Za-z0-9_-]+")
QUOTED_RE = re.compile(r'"[^"]*"|\'[^\']*\'')
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s")
RESULT_ID = r"(?P<id>(?:" + "|".join(RESULT_KINDS) + r")-[A-Za-z0-9_-]*[A-Za-z0-9])"
# "@thm-x", "[@thm-x]", or a link to "#thm-x", on this page or a named one.
RESULT_REF = (r"(?:\[?-?@" + RESULT_ID + r"\]?|\[[^\]]*\]\([^)\s#]*#"
              + RESULT_ID.replace("<id>", "<link>") + r"\))")
# Words that may stand between the verb and the result: "Prove part 2 of @thm-x",
# but not "Prove the converse of @thm-x", which asks for another statement.
OBJECT_WORDS = (r"(?:(?:the|part|parts|claim|claims|statement|result|theorem|lemma|corollary|"
                r"proposition|formula|identity|equation|rule|property|inequality|first|second|"
                r"third|last|each|both|and|of|in|from|\(?[a-e0-9]\)?)\s+)*")
# What may follow the result. Anything else changes the request: "Prove @thm-x
# when n = 2" is one case, "Show @thm-x fails without ..." is another claim, and
# a question ("What did we use to prove @thm-x?") asks for no proof.
REQUEST_END = (r"(?=\s*(?:[.;!]|$)|,?\s+(?:in\s+general\b|for\s+(?:all|any|every|each|general|arbitrary)\b"
               r"|by\s+(?:induction|contradiction|contraposition|cases|definition|expanding|writing|"
               r"applying|using)\b|(?:by|using|from)\s+(?:the\s+)?(?:definition\b|\[|@)))")
# "Verify" is left out: "Verify @thm-x for this matrix" is practice.
PROOF_REQUEST_RE = re.compile(
    r"(?<!\bwe\s)\b(?:prove|show|derive|justify)\s+(?:that\s+)?" + OBJECT_WORDS + RESULT_REF
    + r"(?:\s+(?:holds?|(?:is|are)\s+(?:true|correct|valid))\b)?" + REQUEST_END, re.I)
PROOF_ID_RE = re.compile(r"^(?:(?:proof|prove)-(?:of-)?(?P<after>.+)|(?P<before>.+)-(?:proof|prove))$")
# A div inside an exercise that is not part of its question.
ASIDE_DIV_RE = re.compile(r"callout|hint|\bsol(?:ution)?s?\b|proof|answer", re.I)
HINT_LINE_RE = re.compile(r"^[\s>*_#]*hints?\b", re.I)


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
    result: str = ""  # for an exercise: the id of the result stated above it


class LateExercise(NamedTuple):
    block: Block
    result: str  # id of the result it asks for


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


def block_lines(blk: Block, lines_of) -> List[str]:
    """The source lines of a block: its div, or the whole included file."""
    lines = lines_of(blk.path) or []
    return lines[blk.line - 1:blk.end] if blk.end else lines


def id_of(blk: Block, lines_of) -> str:
    """The id of a block's own div, such as ``thm-x``; empty when it has none."""
    for text in block_lines(blk, lines_of):
        dm = DIV_RE.match(text)
        idm = DIV_ID_RE.search(QUOTED_RE.sub("", dm.group(2))) if dm and dm.group(2) else None
        if idm and idm.group(1) == blk.kind:
            return idm.group(0).lstrip(" \t{#")
    return ""


def prompt_of(lines: List[str]) -> str:
    """An exercise's prompt, one paragraph per line, with no hint, solution, comment, or code."""
    out: List[str] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = hint_paragraph = False
    depth = hint_depth = 0  # hint_depth: where a hint or solution div opened, or 0
    for text in lines:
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
                depth += 1
                if depth > 1 and not hint_depth and ASIDE_DIV_RE.search(dm.group(2)):
                    hint_depth = depth
            else:
                if depth == hint_depth:
                    hint_depth = 0
                depth = max(depth - 1, 0)
            text = ""
        if not text.strip():
            hint_paragraph = False
            out.append("\n")
        elif not hint_depth and not hint_paragraph:
            hint_paragraph = bool(HINT_LINE_RE.match(text))
            if not hint_paragraph:
                out.append(text.strip() + ("\n" if HEADING_RE.match(text) else " "))
    return "".join(out)


def late_exercises(blocks: List[Block], lines_of) -> List[LateExercise]:
    """Exercises that ask for a result stated earlier in the chapter."""
    found: List[LateExercise] = []
    stated: Dict[str, str] = {}  # id, and id without its prefix, of each result so far
    for blk in blocks:
        if blk.kind in RESULT_KINDS:
            result = id_of(blk, lines_of)
            if result:
                stated[result] = stated[result.split("-", 1)[1]] = result
            continue
        if blk.kind != "exr" or not stated:
            continue
        lines = block_lines(blk, lines_of)
        if ALLOW_MARKER in "\n".join(lines[:2]):
            continue
        cited = [name for paragraph in prompt_of(lines).split("\n")
                 for m in PROOF_REQUEST_RE.finditer(paragraph)
                 for name in m.groupdict().values() if name]
        asked = next((name for name in cited if name in stated), "")
        idm = PROOF_ID_RE.match(id_of(blk, lines_of).partition("-")[2])
        if not asked and idm:
            asked = stated.get(idm.group("after") or idm.group("before"), "")
        if asked:
            found.append(LateExercise(blk, asked))
    return found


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
        late = late_exercises(blocks, _lines_of)
        for blk, result in [(b, "") for b in unpaired_results(blocks, _lines_of)] + late:
            key = (os.path.normpath(blk.path), blk.line)
            if key in seen:
                continue
            if touched is not None and not is_touched(blk, touched):
                continue
            seen.add(key)
            findings.append(Finding(os.path.normpath(blk.path), blk.line, blk.kind, result))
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

    scope = "whole tree" if whole_tree else f"results and exercises with a line added since {base_ref}"
    print(f"Examined {report.files} chapter(s) (scope: {scope}).")
    severity = "error" if fail else "warning"
    for finding in report.findings:
        problem = (f"This exercise asks for #{finding.result}, which is stated above it, so the "
                   f"student reads the answer first. Fix: {EXERCISE_ADVICE}" if finding.result else
                   f"A result div (#{finding.kind}-) is not preceded by an exercise and its "
                   f"solution. Fix: {ADVICE}")
        print(f"::{severity} file={diffscope.escape_property(finding.path)},line={finding.line}::{problem}")
    if not report.findings:
        print("Every changed result div follows an exercise and its solution.")
        return 0
    late = sum(1 for finding in report.findings if finding.result)
    print(f"\n{len(report.findings) - late} result div(s) without a preceding exercise-solution "
          f"pair, and {late} exercise(s) after the result they ask for.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
