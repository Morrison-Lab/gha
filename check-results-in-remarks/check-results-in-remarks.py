#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a remark div that states a result, or that may make more than one point.

The lab's rule (Ezra, 2026-11-07; psw ``chapters/teaching.qmd``, psw#512): a
remark (``#rem-``) holds commentary. A statement of what is true, such as an
equation with its conditions, belongs in a theorem-type div (``#thm-``,
``#lem-``, ``#cor-`` or ``#prp-``) with its proof. Split the result from the
commentary.

The check reads every ``#rem-`` div and flags it when it gives a hypothesis and
then a conclusion ("Let $g$ be integrable. ... Then $G$ is ..."), the form of a
theorem statement, with or without a display. "We assume", "now let" and "and
suppose" open a hypothesis too (Ezra, mds#1052, 2026-12-25). It also flags a
remark that both

- displays an equation (``$$...$$``, ``align`` or ``\ba ... \ea``), and
- states a claim in its prose: "equals", "is at least", "is at most", "never",
  "exactly when", "if and only if", "for every", "for all", "holds",
  "satisfies".

It is a heuristic and warn-only by default: commentary can mention a display
without asserting it, and the check cannot tell. ``<!-- check-results-in-remarks:
allow -->`` in the div exempts it. The check promotes to failing (``fail:
true``) after several pull requests show no false positive (gha#1571).

A second rule warns about a remark with two or more paragraphs of prose
(gha#2020), since a remark makes one point (psw#614, from Ezra's question on
sds#606: "are these two separate remarks or one atomic remark?"). A count of
paragraphs cannot tell two points from one, so this rule only ever warns, also
with ``fail: true``, and ``<!-- one-point-remark-ok: reason -->`` in the remark
exempts it. ``paragraphs`` says what counts. A ``#rem-source-`` remark, which
credits a source, is not counted.

A div is checked when the diff adds a line inside it, or always with
``RIR_WHOLE_TREE=true``. No base-ref means the run is skipped.

Configuration (environment variables, set by the composite action):
  RIR_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  RIR_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  RIR_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  RIR_FAIL          "true" => a result in a remark blocks; default "false".
  RIR_WHOLE_TREE    "true" => check every remark in the tree.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Container, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

# The div reader and the git plumbing are check-definition-equations', so the
# two checks cannot drift apart on fences, nested divs or the diff model.
_DE_PATH = Path(__file__).resolve().parent.parent / "check-definition-equations" / "check-definition-equations.py"
_de_spec = importlib.util.spec_from_file_location("check_definition_equations_base", _DE_PATH)
assert _de_spec is not None and _de_spec.loader is not None
base = importlib.util.module_from_spec(_de_spec)
_de_spec.loader.exec_module(base)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False

ADVICE = (
    "state the result in its own #thm-, #lem-, #cor- or #prp- div with its "
    "proof, keep only the commentary in the remark, or add "
    "<!-- check-results-in-remarks: allow --> to the remark"
)

ONE_POINT_OK_RE = re.compile(r"<!--\s*one-point-remark-ok:\s*(?!-->)\S.*?-->", re.IGNORECASE)
# The openings of blocks that are not prose: a heading, list item, quotation,
# table row, caption, footnote, include or other shortcode, image, or HTML tag.
# Pandoc wants two spaces after a capital and a period, so "A. Smith" is prose.
LIST_ITEM_RE = re.compile(r"[-*+]\s|\(?(?:\d+|[a-z])[.)]\s|\(?[A-Z](?:\)\s|\.\s\s)|\(@")
NOT_PROSE_RE = re.compile(
    r"\#|@|>|\||\+[-=]|:\s|\[\^[^]]+\]:|\{\{<|!\[|<|[-*_ ]{3,}$")
BLOCK_MATH_RE = re.compile(r"\$\$.+?\$\$(?:[ \t]*\{[^{}\n]*\})?|\\begin\{(\w+\*?)\}.+?\\end\{\1\}|\\ba\b.+?\\ea\b",
                           re.DOTALL)

ID_RE = re.compile(r"#(rem-[A-Za-z0-9_-]+)")
ALLOW_RE = re.compile(r"<!--\s*check-results-in-remarks:\s*allow(?:\s*:.*?)?\s*-->", re.IGNORECASE)
CLAIM_RE = re.compile(
    r"\b(?:equals?|is\s+at\s+least|is\s+at\s+most|never|exactly\s+when|"
    r"if\s+and\s+only\s+if|iff|for\s+(?:every|all)|holds?|satisf(?:y|ies))\b",
    re.IGNORECASE)
# "Let ... be ..." or "Suppose ..." opening a clause, then a later sentence that
# opens with "Then": the form of a theorem statement.
# "Let us", "let me" and "let alone" give no hypothesis, and "Then again" no conclusion.
HYPOTHESIS_RE = re.compile(
    r"(?:^|[.:;,(]\s*|\b(?:and|now|we)\s+)(?:let|suppose|assume)\b(?!['\u2019-]|\s+(?:us|me|alone)\b)",
    re.IGNORECASE)
CONCLUSION_RE = re.compile(r"(?:^|[.:?!)\]$\"\u201d]\s+)Then\b(?!-|\s+again\b)")
# A blank line or a list marker starts a new unit of prose; any other line break does not.
UNIT_BREAK_RE = re.compile(r"\n[ \t]*\n|(?:^|\n)[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
EMPHASIS_RE = re.compile(r"(?<![\\\w*_])[*_]{1,3}(?=\w)|(?<=[\w.,:])[*_]{1,3}(?![\w*_])")


class Finding(NamedTuple):
    path: str
    line: int
    message: str
    warn_only: bool = False


def find_divs(lines: List[str]):
    """Outermost divs with a ``rem-`` id, outside code fences."""
    saved = base.ID_RE
    base.ID_RE = ID_RE
    try:
        return base.find_divs(lines)
    finally:
        base.ID_RE = saved


def states_a_theorem(prose: str) -> bool:
    """Whether a hypothesis opens a clause and a later sentence opens with "Then"."""
    given = False
    for unit in UNIT_BREAK_RE.split(prose):
        text = " ".join(EMPHASIS_RE.sub("", unit).split())
        start = 0
        if not given:
            hypothesis = HYPOTHESIS_RE.search(text)
            if not hypothesis:
                continue
            given = True
            start = hypothesis.end()
        if CONCLUSION_RE.search(text[start:]):
            return True
    return False


def reasons(div) -> List[str]:
    """Why a remark states a result; empty when it is commentary or exempt."""
    if any(ALLOW_RE.search(line) for line in div.body):
        return []
    text = base.strip_fences(div.body)
    prose = base.ALIGN_RE.sub(" ", base.BA_RE.sub(" ", base.DISPLAY_RE.sub(" ", text)))
    why = []
    if states_a_theorem(prose):
        why.append('it states a hypothesis and then a conclusion ("Let ... Then ...")')
    claim = CLAIM_RE.search(prose)
    if claim and base.displays(text):
        why.append(f'it displays an equation and says "{claim.group(0).lower()}"')
    return why


def paragraphs(div) -> int:
    """How many paragraphs of prose stand directly in a remark.

    Fenced code, comments, nested divs, and the blocks of ``NOT_PROSE_RE`` do
    not count, nor does a block indented as a list item's next paragraph or as
    code. A block after a display or a list that goes on in lowercase ("where
    $x$ is ...") continues the paragraph before it.
    """
    depth = 0
    kept: List[str] = []
    for line in base.strip_fences(div.body).split("\n"):
        mark = base.DIV_RE.match(line)
        if mark:
            depth = depth + 1 if mark.group(2) else max(0, depth - 1)
        kept.append("" if mark or depth else line)
    # A display can hold blank lines, so make each one a single mark.
    text = BLOCK_MATH_RE.sub("\0", "\n".join(kept))
    count = 0
    in_list = False
    for block in re.split(r"\n[ \t]*\n", text.expandtabs(4)):
        block = block.strip("\n")
        indent = len(block) - len(block.lstrip())
        block = block.strip()
        if not block or indent >= (2 if in_list else 4):
            continue
        in_list = bool(LIST_ITEM_RE.match(block))
        if in_list or NOT_PROSE_RE.match(block):
            continue
        if block.startswith("\0"):
            block = block.strip("\0 \n")
            if not re.match(r"\W*[A-Z]", block):
                continue
        if count and re.match(r"[a-z]", block):
            continue
        count += 1
    return count


def makes_one_point(div) -> bool:
    """Whether a remark has at most one paragraph, or is exempt from the count."""
    return (div.ident.startswith("rem-source-")
            or any(ONE_POINT_OK_RE.search(line) for line in div.body)
            or paragraphs(div) <= 1)


def faults(path: str, lines: List[str]) -> Iterator[Tuple[int, int, Finding]]:
    """Each faulty div of the file, as ``base.new_faults`` takes it."""
    for d in find_divs(lines):
        why = reasons(d)
        if why:
            yield d.start, d.end, Finding(path, d.start + 1,
                f"#{d.ident}: {'; '.join(why)} (heuristic). A remark holds "
                f"commentary; a statement of what is true belongs in a "
                f"theorem-type div. Fix: {ADVICE}")
        if not makes_one_point(d):
            yield d.start, d.end, Finding(path, d.start + 1,
                f"#{d.ident}: {paragraphs(d)} paragraphs (heuristic). A remark makes "
                f"one point; if this one makes two, split it into two remarks. If its "
                f"paragraphs make one point, add <!-- one-point-remark-ok: reason --> "
                f"to the remark", True)


def check_file(path: str, lines: List[str], touched: Optional[Set[int]],
               carried: Container[str] = ()) -> List[Finding]:
    return base.new_faults(faults(path, lines), lines, touched, carried)


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    tracked = diffscope.git_paths(["ls-files", "--", *globs])
    if tracked is None:
        return Report([], True)
    names = [r for r in tracked if not any(g.match(r) for g in ignores)]
    touched: Optional[Dict[str, Set[int]]] = None
    carried: Container[str] = ()
    if not whole_tree:
        if not base_ref:
            return Report([], True)
        merge_base = base._run_git(["merge-base", base_ref, "HEAD"])
        if merge_base is None or not merge_base.strip():
            return Report([], True)
        diff = base._run_git([*engine.GIT_DIFF_ARGS, merge_base.strip(), "--", *globs])
        if diff is None:
            return Report([], True)
        touched = base.parse_diff(diff)
        carried = base.carried_over(merge_base.strip(), globs, ignores, faults)
    findings: List[Finding] = []
    for rel in names:
        if touched is not None and not touched.get(rel):
            continue
        content = base._read_lines(rel)
        if content is not None:
            findings.extend(check_file(rel, content,
                                       None if touched is None else touched[rel], carried))
    return Report(sorted(findings), False)


def main() -> int:
    base_ref = os.environ.get("RIR_BASE_REF", "").strip()
    globs = os.environ.get("RIR_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = base.compile_ignores(base._split_list(os.environ.get("RIR_PATHS_IGNORE", "")))
    fail = base._env_flag("RIR_FAIL", _DEFAULT_FAIL)
    whole_tree = base._env_flag("RIR_WHOLE_TREE", False)
    report = run_check(base_ref, globs, ignores, whole_tree)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the results-in-remarks "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    for f in report.findings:
        level = "error" if fail and not f.warn_only else "warning"
        print(f"::{level} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("No touched remark states a result or has more than one paragraph.")
        return 0
    results = sum(not f.warn_only for f in report.findings)
    print(f"\n{results} remark(s) that state a result, "
          f"{len(report.findings) - results} with more than one paragraph.")
    return 1 if fail and results else 0


if __name__ == "__main__":
    sys.exit(main())
