#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag commentary written inside a ``#def-`` div, and callouts nested in results.

The lab's rule (Ezra, 2026-10-23, sds#444 review; Morrison-Lab/gha#1180): a
definition div holds the definition, its notation and its display equation
only. Commentary, contrasts ("it is not X"), motivation and history go in a
``#rem-`` div right after it, one div per subfile. The same mistake had been
corrected before and was written again.

What is flagged: a sentence inside a ``::: {#def-...}`` div that opens with a
commentary phrase: "It is not", "This is not", "That is not", "Note that",
"Notice that", "Unlike", "Do not confuse", "Be careful", "Beware", "In
contrast", "By contrast", "Intuitively", "Informally", "Historically", "Extends" and "Generalizes"
(also after "This" or "It"), "Just as", "Similarly", "Equivalently", "In
other words", and a special-case opener such as "For $p = 1$". The
finding sits on the line that holds the sentence.

Also flagged (Ezra, 2026-12-25, "should we unnest notes like the one in ...",
Morrison-Lab/ai-config#7482): a ``.callout-note``, ``.callout-warning``,
``.callout-caution`` or ``.callout-important`` nested inside a definition,
theorem, lemma, corollary, proposition, conjecture or example div. The finding
sits on the line that opens the callout. A callout in an exercise, a solution
or a proof belongs to that block, so it is not flagged, and neither is a
``.callout-tip``. The callout titled "Source" that ai-config's
``shared/writing/visible-attributions.md`` puts at the end of an item is a
credit, not commentary, so it passes too.

Also flagged, always as a warning (Morrison-Lab/gha#3329): an aside between the
first bold term of a definition and its verb, as in "The **estimated accuracy**
of a classifier, an estimate of its accuracy, is ...". psw's "Do not interrupt a
clause with an aside" asks for a sentence of its own. The aside starts with "a",
"an", "the", "which", "who" or "whose", and the word after it is "is", "are",
"has" or "have". A phrase that gives another name (it holds bold text, or a word
such as "called") is not an aside; a bare "the true positive rate" is flagged,
since only a reader can tell that it is a name. The finding sits on the line where the aside
starts.

What is not counted: lines inside code fences, display math (``$$``), HTML
comments, or the sentences of a div nested inside the definition (a ``#def-``
div's own lines are the only ones read); a line carrying
``<!-- check-def-commentary: allow -->``, for a sentence that really is part of
the definition. For a callout, put the marker on the line just above it, because
Pandoc does not read a div fence with a comment after it. The heuristic is noisy
by design, and the marker is its escape hatch.

Design notes, in the model of ``check-one-div-per-subfile``:

- **Diff-scoped by default.** Only an added line is reported. The whole file
  is parsed, since the div opens far above the line that changed. An added
  line whose exact text was also deleted in the diff counts as moved.
  A nested callout is compared with the base commit instead, because a diff can
  nest one without adding its line: it is reported unless the changed files
  already held that class of callout inside the div with that id.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``DCM_WHOLE_TREE=true`` scans the
  whole tree, which measures how many existing definitions carry commentary.
- **Blocking by default** (``DCM_FAIL`` defaults to true): it is diff-scoped,
  so it reflags nothing the corpus already carries.

Configuration (environment variables, set by the composite action):
  DCM_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  DCM_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  DCM_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  DCM_FAIL          "false" => warning annotations only; default "true".
                    An aside is a warning either way.
  DCM_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from collections import Counter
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

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
ALLOW_MARKER = "check-def-commentary: allow"

ADVICE = (
    "move it to a #rem- div right after the definition (one div per "
    "subfile), or add <!-- check-def-commentary: allow --> if the sentence "
    "is part of the definition"
)

STARTERS = (
    r"It is not|It isn't|This is not|That is not|Note that|Notice that|"
    r"Unlike|Do not confuse|Don't confuse|Be careful|Beware|In contrast|"
    r"By contrast|Intuitively|Informally|Historically|"
    r"(?:This |It )?[Ee]xtends|(?:This |It )?[Gg]eneralizes|Just as|"
    r"Similarly|Equivalently|In other words|"
    r"For \$?[A-Za-z] ?= ?\d+\$?"
)
# A starter at the start of a line, or after a sentence end on the line.
COMMENTARY_RE = re.compile(r"(?:^\s*|(?<=[.!?])\s+)(" + STARTERS + r")\b")

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
SOURCE_TITLE_RE = re.compile(r"^\s*#+\s+Source\s*(?::|\{|$)|\btitle=[\"']Source\s*[:\"']")
CALLOUT_RE = re.compile(r"(?:\.|^)(callout-(?:note|warning|caution|important))\b")
# Divs that hold one statement or example, so commentary goes after them.
HOLDER_RE = re.compile(r"#((def|thm|lem|cor|prp|cnj|exm)-[\w-]*)")
# Divs that own the callouts inside them, even when nested in a holder.
OWNER_RE = re.compile(r"#(?:exr|sol|rem)-|(?:\.|^)(?:exercise|solution|proof|remark)\b")
HOLDER_NAMES = {
    "def": "a definition", "thm": "a theorem", "lem": "a lemma",
    "cor": "a corollary", "prp": "a proposition", "cnj": "a conjecture",
    "exm": "an example",
}

CALLOUT_ADVICE = (
    "move it to a #rem- div right after that div (one div per subfile), or, "
    "if it really is part of the statement, add "
    "<!-- check-def-commentary: allow --> on the line above it"
)


ASIDE = "aside"
ASIDE_ADVICE = (
    "give the aside a sentence of its own, mark a second name as one "
    "(also called the **...**), or add "
    "<!-- check-def-commentary: allow --> on one of the sentence's lines"
)
BOLD_RE = re.compile(r"\*\*(?=\S).+?(?<=\S)\*\*", re.S)
# Text whose commas and stops do not belong to the sentence around it:
# inline math, a citation, parentheses (which also hold a link's target), a
# decimal, and "e.g." or "i.e.".
INSET_RE = re.compile(
    r"\$[^$]+\$|\[-?@[^\]]*\]|\([^()]*\)|\d\.\d|\b(?:e\.g|i\.e)\.")
# From the end of the bold term to its verb. The text before the aside holds no
# form of "be" or "have" and no "if", so the term is the subject of that verb.
# In "which, if kept, has", the verb belongs to "which", so that is no aside.
ASIDE_RE = re.compile(
    r"(?:(?!\b(?:is|are|was|were|has|have|if|when)\b)[^.;:!?])*?"
    r",\s+(?P<aside>\[?(?:an?|the|which|who|whose)\b(?!,)[^.;:!?]*?)"
    r",\s+(?:is|are|has|have)\b")
# A phrase that gives the term another name or its symbol.
NAMING_RE = re.compile(
    r"\*\*|\b(?:calls?|called|known|names?d|denoted?|writes?|written|abbreviated)\b")


class Finding(NamedTuple):
    line: int
    phrase: str
    holder: str = ""  # the div type around a nested callout, else empty
    holder_id: str = ""


class Div(NamedTuple):
    is_def: bool = False
    holder: str = ""
    holder_id: str = ""
    start: int = 0  # the index of the line that opens a definition


def blank_inset(match: "re.Match[str]") -> str:
    """The same number of characters and lines, with nothing to read in them."""
    return re.sub(r"[^\n]", "~", match.group(0))


def term_paragraph(rows: List[Tuple[int, str]]) -> List[Tuple[int, str]]:
    """The lines of the first paragraph that holds a bold term."""
    paragraph: List[Tuple[int, str]] = []
    for idx, text in [*rows, (-1, "")]:
        is_text = bool(text.strip()) and not text.lstrip().startswith("#")
        if is_text and (not paragraph or idx == paragraph[-1][0] + 1):
            paragraph.append((idx, text))
            continue
        if BOLD_RE.search("\n".join(row for _, row in paragraph)):
            return paragraph
        paragraph = [(idx, text)] if is_text else []
    return []


def find_aside(rows: List[Tuple[int, str]], lines: List[str]) -> Optional[Finding]:
    """The aside between a definition's first bold term and its verb."""
    paragraph = term_paragraph(rows)
    text = INSET_RE.sub(blank_inset, "\n".join(row for _, row in paragraph))
    term = BOLD_RE.search(text)
    match = ASIDE_RE.match(text, term.end()) if term else None
    if not term or not match or NAMING_RE.search(match["aside"]):
        return None
    first, last, start = (paragraph[text.count("\n", 0, at)][0]
                          for at in (term.start(), match.end(), match.start("aside")))
    if any(ALLOW_MARKER in lines[idx] for idx in range(first, last + 1)):
        return None
    return Finding(start + 1, ASIDE)


def open_div(attrs: str, parent: Div, start: int = 0) -> Div:
    """The div these attributes open, and the statement div it sits in."""
    match = HOLDER_RE.search(attrs)
    if match:
        return Div(match.group(2) == "def", match.group(2), match.group(1), start)
    if OWNER_RE.search(attrs):
        return Div()
    return Div(False, parent.holder, parent.holder_id)


def is_source_credit(attrs: str, following: List[str]) -> bool:
    """True for the note titled "Source" that credits adapted material."""
    if "callout-note" not in attrs:
        return False
    first = next((text for text in following if text.strip()), "")
    return bool(SOURCE_TITLE_RE.search(attrs) or SOURCE_TITLE_RE.match(first))


def scan_definitions(lines: List[str]) -> List[Finding]:
    """Commentary sentences in ``#def-`` divs, and callouts nested in results."""
    findings: List[Finding] = []
    stack: List[Div] = []
    own_rows: Dict[int, List[Tuple[int, str]]] = {}
    fence: Optional[Tuple[str, int]] = None
    in_math = in_comment = False
    for idx, original in enumerate(lines):
        raw = original
        if fence is None:
            raw, in_comment = mdmask.strip_comments(raw, in_comment)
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
            attrs = dm.group(2)
            if attrs:
                parent = stack[-1] if stack else Div()
                callout = CALLOUT_RE.search(attrs)
                allowed = (idx > 0 and ALLOW_MARKER in lines[idx - 1]
                           or is_source_credit(attrs, lines[idx + 1:idx + 4]))
                if callout and parent.holder and not allowed:
                    findings.append(Finding(idx + 1, callout.group(1),
                                            parent.holder, parent.holder_id))
                stack.append(open_div(attrs, parent, idx))
            elif stack:
                stack.pop()
            continue
        if not stack or not stack[-1].is_def:
            continue
        prose = mdmask.CODE_SPAN_RE.sub(" ", raw)
        own_rows.setdefault(stack[-1].start, []).append((idx, prose))
        if ALLOW_MARKER in original:
            continue
        hit = COMMENTARY_RE.search(prose)
        if hit:
            findings.append(Finding(idx + 1, hit.group(1)))
    asides = (find_aside(rows, lines) for rows in own_rows.values())
    return sorted([*findings, *(found for found in asides if found)],
                  key=lambda found: found.line)


def format_message(phrase: str, holder: str = "") -> str:
    if phrase == ASIDE:
        return ("An aside between the defined term and its verb; the reader "
                f"holds the clause open until it ends. Fix: {ASIDE_ADVICE}")
    if holder:
        return (f"A .{phrase} nested inside {HOLDER_NAMES[holder]} div; that "
                f"div holds only its own content. Fix: {CALLOUT_ADVICE}")
    return (f"Commentary inside a definition div (a sentence opening "
            f"\"{phrase}\"); a definition holds the definition, its "
            f"notation and its display equation only. Fix: {ADVICE}")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores
parse_diff = diffscope.parse_diff


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def nested_callouts(findings: List[Finding]) -> List[Tuple[str, str]]:
    """The ``(id of the div, callout class)`` pair of each nested callout."""
    return [(f.holder_id, f.phrase) for f in findings if f.holder]


def base_callouts(base: str, globs: List[str],
                  ignores: List["re.Pattern[str]"]) -> Optional["Counter[Tuple[str, str]]"]:
    """The nested callouts the changed files already held at ``base``."""
    paths = diffscope.git_paths(["diff", "--name-only", "--no-renames",
                                 "--diff-filter=MD", base, "--", *globs])
    if paths is None:
        return None
    known: "Counter[Tuple[str, str]]" = Counter()
    for rel in paths:
        if diffscope.ignored(rel, ignores):
            continue
        text = diffscope.run_git(["show", f"{base}:{rel}"])
        if text is not None:
            known.update(nested_callouts(scan_definitions(text.splitlines())))
    return known


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    known: "Counter[Tuple[str, str]]" = Counter()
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
        before = base_callouts(base.strip(), globs, ignores)
        if before is None:
            return Report([], 0, True)
        known = before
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
        for found in scan_definitions(content):
            if keep is not None and found.holder:
                pair = (found.holder_id, found.phrase)
                if known[pair] > 0:
                    known[pair] -= 1
                    continue
            elif keep is not None and found.line not in keep:
                continue
            findings.append((rel, found))
    return Report(findings, files, False)


def main() -> int:
    base_ref = os.environ.get("DCM_BASE_REF", "").strip()
    globs = os.environ.get("DCM_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("DCM_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("DCM_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("DCM_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the definition-commentary check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every definition the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}).")
    blocking = [found for _, found in report.findings if found.phrase != ASIDE]
    for rel, found in report.findings:
        severity = "error" if fail and found.phrase != ASIDE else "warning"
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.line}::{format_message(found.phrase, found.holder)}")
    if not report.findings:
        print("No definition div carries commentary or an aside before its verb, "
              "and no callout is nested in a "
              "definition, result or example div.")
        return 0
    print(f"\n{len(report.findings)} finding(s): commentary in a definition div, "
          f"an aside before a definition's verb, "
          f"or a callout nested in a definition, result or example div.")
    return 1 if fail and blocking else 0


if __name__ == "__main__":
    sys.exit(main())
