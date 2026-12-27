#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Warn when a lab section's exercises never use the method its heading names.

The lab's rule (Ezra, 2026-11-12, psw "Write labs for both languages and any
computer"): a lab section's exercises apply the method in its heading.
A lab section on discriminant analysis has the reader fit and interpret a
discriminant analysis model, after any data loading and exploration.

A lab page is a tracked file matched by ``CLM_PAGES`` (default
``*-lab.qmd``).
Its content is the page plus every file it pulls in through
``{{< include >}}``, followed transitively and expanded in place, so a
section split across subfiles reads as one.
An include target resolves against the top-level page's directory, then
against the including file's directory.
An escaped include (``{{</* include ... */>}}``) is not followed.

A section runs from an ATX heading to the next heading of the same or a
higher level, so a heading's section holds its subsections.
Its exercises are the divs whose id has one of the ``CLM_PREFIXES``
(default ``exr``), code chunks and all.

The heading names a method through its content words: the words left after
dropping the stop words (lab, data, model, fit, plot, and the like).
A heading with no content word, such as "Load and explore the data", names
no method and is skipped.
A section is flagged when it holds an exercise and none of the exercises
contains a word that starts like one of the heading's content words.
"Starts like" strips up to three trailing letters from a long word, so
"clustering" matches "cluster" and "regression" matches "regress".
Code counts: ``lda(`` and ``fit_lda`` both match a heading about LDA.

The heuristic misses what it cannot see: a function whose name shares no
word with the heading (``prcomp`` for "Principal components") and a
heading word that is common enough to appear anywhere.
Prefer a miss to a wrong warning.
``CLM_TERMS`` adds terms for a heading: one ``phrase: term, term`` per line,
read when the heading contains the phrase, so ``principal component: prcomp,
pca`` makes ``prcomp`` count under "Principal components".

A section is exempt when its heading line, or one of the three lines after
it, holds ``<!-- lab-method-ok: reason -->`` with a non-empty reason.
The search stops at the next heading or div opener.

Design notes, in the model of ``check-lab-exposition``:

- **Diff-scoped by default.** A section is reported only when its heading
  line, or a line of one of its exercises, is a line the diff adds.
  An added line whose exact text was also deleted in the same diff is moved.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CLM_WHOLE_TREE=true`` scans
  every lab page in full.
- **Warn-only by default** (``CLM_FAIL`` defaults to false), because the
  mapping from heading to method is a heuristic that has not been measured
  over the notes repositories (gha#2687).
- **The search space is reported**: lab pages, files, sections examined.

Configuration (environment variables, set by the composite action):
  CLM_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CLM_PAGES         Space-separated git pathspecs of lab pages
                    (default: '*-lab.qmd').
  CLM_PREFIXES      Space-separated div-id prefixes that count as exercises
                    (default: 'exr').
  CLM_STOPWORDS     Space-separated words to add to the stop words.
  CLM_TERMS         Newline-separated 'phrase: term, term' lines.
  CLM_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CLM_FAIL          "true" => fail on a finding; default "false".
  CLM_WHOLE_TREE    "true" => scan every lab page in full.
"""

import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_PAGES = "*-lab.qmd"
DEFAULT_PREFIXES = "exr"
_DEFAULT_FAIL = False

# Words that do not name a method: the lab's own vocabulary, the steps that
# come before a method, and the verbs of working with any model.
STOPWORDS = frozenset("""
the and for with from into onto over under about using use used via vs per
lab labs exercise exercises practice review recap setup set up intro introduction
overview basics basic getting started summary summaries wrap
data dataset datasets load loading read reading import importing explore
exploring exploration inspect inspecting clean cleaning prepare preparing
preparation example examples case study
model models modeling modelling method methods analysis analyses approach
fit fits fitting fitted estimate estimating estimation interpret interpreting
interpretation plot plots plotting visualize visualizing visualization
compute computing calculate calculating check checking evaluate evaluating
evaluation result results output outputs compare comparing comparison
apply applying application create creating build building run running
python code coding
""".split())

INCLUDE_RE = re.compile(r"^\s*\{\{<\s*include\s+(\S+?)\s*>\}\}\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
ATTRS_RE = re.compile(r"\s*\{[^{}]*\}\s*$")
OPENER_RE = re.compile(r"^\s*:{3,}\s*(\{|[A-Za-z])")
CLOSER_RE = re.compile(r"^\s*:{3,}\s*$")
EXEMPT_RE = re.compile(r"<!--\s*lab-method-ok:\s*(?!-->)\S")
EXEMPT_REACH = 3
WORD_RE = re.compile(r"[a-z][a-z0-9]*")


class Line(NamedTuple):
    path: str
    n: int
    text: str


class Exercise(NamedTuple):
    start: int                 # index into the flat line list
    lines: List[int]           # indices of every line the exercise holds


class Section(NamedTuple):
    index: int                 # index of the heading in the flat line list
    heading: str
    exercises: List[Exercise]


class Finding(NamedTuple):
    path: str
    line: int
    page: str
    heading: str
    words: List[str]
    exercises: int


class Report(NamedTuple):
    findings: List[Finding]
    pages: int
    files: int
    sections: int
    skipped: bool


def resolve(target: str, page: str, including: str) -> Optional[str]:
    """The repository path an include target names, or None."""
    for base in (os.path.dirname(page), os.path.dirname(including)):
        cand = os.path.normpath(os.path.join(base, target))
        if os.path.isfile(cand):
            return cand
    return None


def flatten(path: str, page: str, ignores: list, stack: Tuple[str, ...] = ()
            ) -> Iterator[Line]:
    """The lines of a file with each include expanded in place."""
    lines = diffscope.read_lines(path)
    if lines is None or diffscope.ignored(path, ignores):
        return
    fence: Optional[str] = None
    for n, text in enumerate(lines, 1):
        m = FENCE_RE.match(text)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not text.strip()[len(m.group(1)):].strip():
                fence = None
            yield Line(path, n, text)
            continue
        if m:
            fence = m.group(1)
            yield Line(path, n, text)
            continue
        inc = INCLUDE_RE.match(text)
        child = resolve(inc.group(1), page, path) if inc else None
        if child is not None and child not in stack and child != path:
            yield from flatten(child, page, ignores, stack + (path,))
        else:
            yield Line(path, n, text)


def exercise_re(prefixes: List[str]) -> "re.Pattern[str]":
    alt = "|".join(re.escape(p) for p in prefixes)
    return re.compile(r"^\s*:{3,}\s*\{[^}]*#(?:" + alt + r")-[\w.:-]+")


def heading_text(raw: str) -> str:
    """A heading's words: no attribute block, link target, or inline markup."""
    text = ATTRS_RE.sub("", raw)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[`*_$\\]", " ", text).strip()


def content_words(heading: str, stop: Set[str]) -> List[str]:
    """The words of a heading that could name a method, in order, once each."""
    seen: List[str] = []
    for word in WORD_RE.findall(heading.lower()):
        if len(word) >= 3 and word not in stop and word not in seen:
            seen.append(word)
    return seen


def stem(word: str) -> str:
    """The prefix a word is matched by: up to three trailing letters dropped."""
    return word[:max(4, len(word) - 3)] if len(word) >= 5 else word


def uses_any(text: str, terms: List[str]) -> bool:
    """Whether the text holds a word that starts like one of the terms."""
    low = text.lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(stem(t)), low) for t in terms)


def parse_terms(raw: str) -> List[Tuple[str, List[str]]]:
    """The 'phrase: term, term' lines of CLM_TERMS."""
    out: List[Tuple[str, List[str]]] = []
    for line in raw.splitlines():
        phrase, sep, rest = line.partition(":")
        terms = [t.strip().lower() for t in rest.split(",") if t.strip()]
        if sep and phrase.strip() and terms:
            out.append((phrase.strip().lower(), terms))
    return out


def sections_of(flat: List[Line], pattern: "re.Pattern[str]") -> List[Section]:
    """Every heading of the flat page with the exercises inside its section."""
    heads: List[Tuple[int, int, str]] = []   # (index, level, text)
    exercises: List[Exercise] = []
    fence: Optional[str] = None
    stack: List[Optional[Exercise]] = []     # open divs; an Exercise for exr
    for i, line in enumerate(flat):
        m = FENCE_RE.match(line.text)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.text.strip()[len(m.group(1)):].strip():
                fence = None
            _record(stack, i)
            continue
        if m:
            fence = m.group(1)
            _record(stack, i)
            continue
        h = HEADING_RE.match(line.text)
        if h:
            heads.append((i, len(h.group(1)), heading_text(h.group(2))))
            continue
        if CLOSER_RE.match(line.text) and stack:
            _record(stack, i)
            done = stack.pop()
            if done is not None:
                exercises.append(done)
            continue
        if OPENER_RE.match(line.text):
            ex = Exercise(i, []) if pattern.match(line.text) else None
            stack.append(ex)
            _record(stack, i)
            continue
        _record(stack, i)
    out: List[Section] = []
    for k, (i, level, text) in enumerate(heads):
        end = next((j for j, lv, _ in heads[k + 1:] if lv <= level), len(flat))
        inside = [e for e in exercises if i < e.start < end]
        out.append(Section(i, text, inside))
    return out


def _record(stack: List[Optional[Exercise]], index: int) -> None:
    for ex in stack:
        if ex is not None:
            ex.lines.append(index)


def exempt(flat: List[Line], index: int) -> bool:
    """Whether the heading line or one of the next few lines exempts it."""
    for k, line in enumerate(flat[index: index + EXEMPT_REACH + 1]):
        if k and (HEADING_RE.match(line.text) or OPENER_RE.match(line.text)):
            return False
        if EXEMPT_RE.search(line.text):
            return True
    return False


def extra_terms(heading: str, table: List[Tuple[str, List[str]]]) -> List[str]:
    low = heading.lower()
    return [t for phrase, terms in table if phrase in low for t in terms]


def check_page(flat: List[Line], pattern: "re.Pattern[str]", stop: Set[str],
               table: List[Tuple[str, List[str]]], page: str,
               keep: Optional[Dict[str, Set[int]]]
               ) -> Tuple[List[Finding], int]:
    """The findings of one flattened page, and how many sections it examined."""
    findings: List[Finding] = []
    examined = 0
    for sec in sections_of(flat, pattern):
        words = content_words(sec.heading, stop)
        if not words or not sec.exercises or exempt(flat, sec.index):
            continue
        examined += 1
        terms = words + extra_terms(sec.heading, table)
        body = "\n".join(flat[i].text for e in sec.exercises for i in e.lines)
        if uses_any(body, terms):
            continue
        head = flat[sec.index]
        if keep is not None:
            touched = {sec.index} | {i for e in sec.exercises for i in e.lines}
            if not any(flat[i].n in keep.get(flat[i].path, ()) for i in touched):
                continue
        findings.append(Finding(head.path, head.n, page, sec.heading, words,
                                len(sec.exercises)))
    return findings, examined


def added_lines(base_ref: str) -> Optional[Dict[str, Set[int]]]:
    """The added line numbers by file, or None when the diff cannot be read."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip()])
    if diff is None:
        return None
    new, deleted = diffscope.parse_diff(diff)
    return {rel: {n for n, text in numbered.items()
                  if text.strip() and text not in deleted}
            for rel, numbered in new.items()}


def run_check(base_ref: str, pages_globs: List[str], prefixes: List[str],
              stop: Set[str], table: List[Tuple[str, List[str]]],
              ignores: list, whole_tree: bool) -> Report:
    listed = diffscope.git_paths(["ls-files", "--", *pages_globs])
    if listed is None:
        return Report([], 0, 0, 0, True)
    pages = sorted(p for p in listed if p and not diffscope.ignored(p, ignores))
    keep: Optional[Dict[str, Set[int]]] = None
    if not whole_tree:
        if not base_ref:
            return Report([], 0, 0, 0, True)
        keep = added_lines(base_ref)
        if keep is None:
            return Report([], 0, 0, 0, True)
    pattern = exercise_re(prefixes)
    findings: Dict[Tuple[str, int], Finding] = {}
    files: Set[str] = set()
    sections = 0
    for page in pages:
        flat = list(flatten(page, page, ignores))
        files.update(line.path for line in flat)
        found, examined = check_page(flat, pattern, stop, table, page, keep)
        sections += examined
        for f in found:
            findings.setdefault((f.path, f.line), f)
    ordered = sorted(findings.values(), key=lambda f: (f.path, f.line))
    return Report(ordered, len(pages), len(files), sections, False)


def format_message(f: Finding) -> str:
    words = ", ".join(f"'{w}'" for w in f.words)
    count = "its exercise does" if f.exercises == 1 else f"none of its {f.exercises} exercises does"
    return (
        f"Lab section '{f.heading}' in {f.page}: {count} not use the method "
        f"its heading names (no word that starts like {words}). A lab "
        "section's exercises apply the method in its heading, so add an "
        "exercise that fits the method, retitle the section, list the "
        "method's other names in the `terms` input, or add "
        "<!-- lab-method-ok: reason --> "
        "(psw: Write labs for both languages and any computer)."
    )


def main() -> int:
    base_ref = os.environ.get("CLM_BASE_REF", "").strip()
    pages = os.environ.get("CLM_PAGES", DEFAULT_PAGES).split() or DEFAULT_PAGES.split()
    prefixes = (os.environ.get("CLM_PREFIXES", DEFAULT_PREFIXES).split()
                or DEFAULT_PREFIXES.split())
    stop = set(STOPWORDS) | {w.lower() for w in os.environ.get("CLM_STOPWORDS", "").split()}
    table = parse_terms(os.environ.get("CLM_TERMS", ""))
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CLM_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CLM_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CLM_WHOLE_TREE", False)

    report = run_check(base_ref, pages, prefixes, stop, table, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the lab-method check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every lab section that already misses its method)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"sections touched since {base_ref}"
    print(
        f"Examined {report.pages} lab page(s), reaching {report.files} file(s) "
        f"and {report.sections} section(s) that name a method and hold an "
        f"exercise (scope: {scope})."
    )
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{format_message(f)}")
    if not report.findings:
        print("No lab section's exercises miss the method in its heading.")
        return 0
    print(f"\n{len(report.findings)} lab section(s) whose exercises miss their method.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
