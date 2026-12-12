#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag notation on a line a PR adds when nothing in the repository introduces it.

Every other definition check reads words: check-term-links blanks math before
it scans, and check-informal-definitions looks for a concept defined in prose.
So a symbol used with no definition anywhere, such as ``\Pr(X \in dx)`` in
Morrison-Lab/pds's definition of expectation, passed every check and every
review (Ezra, 2026-12-11, in the lds project: "how did the checks and reviews
miss this?").

This check knows a list of notation forms, one regular expression per form, in
``forms.csv`` beside it (and in a caller's ``forms-file``). A use of a form in
math on an added line is reported unless some file the globs match introduces
the form. A line introduces a form when one of these holds:

* the form sits left of a defining relation (``\eqdef``, ``\coloneqq``,
  ``\defeq``, ``\triangleq``, ``:=``) in the same math span, so
  ``\E{X} \eqdef \int x \Pr(X \in dx)`` defines ``\E{X}``, not ``dx``;
* the line is inside a ``.notation`` div, or in a file whose name matches
  ``notation-files`` (default ``*notation*``);
* the line's prose says it is giving notation (``denote``, ``stands for``,
  ``shorthand``, ``notation``). "We write" does not count: psw names
  notation with "denote" (psw#671);
* the line is in a ``$$`` display whose announcing line, the last prose line
  before it, ends with a colon and says it is giving notation, as in
  "the probability of a small interval is denoted by:".

What is not flagged: code fences and spans, HTML comments, YAML front matter,
a line that defines a macro, and a line carrying, or following,
``<!-- check-undefined-notation: allow: <reason> -->``.

The list of forms is a ratchet: when a review finds another piece of notation
used without a definition, add its form to ``forms.csv`` so the next use is
caught by the check rather than by a person.

Design notes, in the model of ``check-bare-mid``: diff-scoped by default (added
lines only, moved lines exempt), skip rather than fall back to a whole-tree
scan, the search space reported, and blocking by default (``CUN_FAIL``). The
introductions are read from the whole tree, since a definition far from the
changed line still defines it.

Configuration (environment variables, set by the composite action):
  CUN_BASE_REF       Git ref/SHA to diff against. Empty and not whole-tree =>
                     skip the check.
  CUN_GLOBS          Space-separated git pathspecs.
  CUN_PATHS_IGNORE   Comma/newline-separated glob patterns to skip.
  CUN_FAIL           "false" => warn only.
  CUN_WHOLE_TREE     "true" => scan every tracked matching file in full.
  CUN_FORMS_FILE     Extra forms, a CSV with the columns id, pattern, name.
  CUN_NOTATION_FILES Space-separated base-name globs of notation pages.
"""

import csv
import fnmatch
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
DEFAULT_NOTATION_FILES = "*notation*"
_DEFAULT_FAIL = True
BUNDLED_FORMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms.csv")

ALLOW_RE = re.compile(r"<!--\s*check-undefined-notation:\s*allow:\s*\S.*?-->")

# A line that defines a macro is the macro library's business, not a use.
MACRO_DEFINITION_RE = re.compile(
    r"\\(?:def|newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")

# A defining relation: what sits left of it in the same span is being defined.
DEFINES_RE = re.compile(r"\\(?:eqdef|coloneqq|defeq|triangleq)(?![A-Za-z])|:=")

# Prose that announces notation.
NOTATION_PROSE_RE = re.compile(
    r"\b(?:denot(?:e|es|ed|ing)|"
    r"stands? for|shorthand for|notation for)\b", re.I)

DIV_FENCE_RE = re.compile(r"^\s*(:{3,})\s*(.*?)\s*$")
NOTATION_CLASS_RE = re.compile(r"(?:^|[\s{])\.?notation(?:[\s}]|$)")


class Form(NamedTuple):
    id: str
    pattern: "re.Pattern[str]"
    name: str


class Use(NamedTuple):
    line: int
    form: str
    introduces: bool


def load_forms(paths: List[str]) -> List[Form]:
    """The forms in each CSV file, in order; a later id replaces an earlier one."""
    forms: Dict[str, Form] = {}
    for path in paths:
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                ident = (row.get("id") or "").strip()
                pattern = (row.get("pattern") or "").strip()
                if not ident or not pattern:
                    continue
                forms[ident] = Form(ident, re.compile(pattern),
                                    (row.get("name") or ident).strip())
    return list(forms.values())


def _is_notation_div(header: str) -> bool:
    return bool(NOTATION_CLASS_RE.search(header))


def _announces_display(prose: str) -> bool:
    """Whether a prose line announces notation for the display after it ("is denoted by:")."""
    return prose.rstrip().endswith(":") and bool(NOTATION_PROSE_RE.search(prose))


def scan_file(lines: List[str], forms: List[Form],
              notation_file: bool = False) -> Tuple[List[Use], int]:
    """``([Use, ...], lines examined)``: every use of a form, and whether it introduces it."""
    uses: List[Use] = []
    examined = 0
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_display = False
    announcing = False
    divs: List[bool] = []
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
        div = DIV_FENCE_RE.match(raw)
        if div and not in_comment and not in_display:
            if div.group(2):
                divs.append(_is_notation_div(div.group(2)))
            elif divs:
                divs.pop()
            continue
        started_in_display = in_display
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        spans, in_display = mdmask.math_spans(masked, in_display)
        display_line = started_in_display or masked.lstrip().startswith("$$")
        prose = masked
        for start, end in spans:
            prose = prose[:start] + " " * (end - start) + prose[end:]
        announced = display_line and announcing
        if display_line:
            if not in_display:
                announcing = False
        elif masked.strip():
            announcing = _announces_display(prose)
        if not spans:
            continue
        if MACRO_DEFINITION_RE.search(masked):
            continue
        allowed = ALLOW_RE.search(raw) or (number > 1 and ALLOW_RE.search(lines[number - 2]))
        context = (notation_file or any(divs) or announced
                   or bool(NOTATION_PROSE_RE.search(prose)))
        for start, end in spans:
            math = masked[start:end]
            relation = DEFINES_RE.search(math)
            for form in forms:
                for hit in form.pattern.finditer(math):
                    introduces = context or bool(relation and hit.start() < relation.start())
                    if allowed and not introduces:
                        continue
                    uses.append(Use(number, form.id, introduces))
    return uses, examined


def format_message(form: Form) -> str:
    return (f"Notation used but never introduced: {form.name} (form '{form.id}'). "
            "Define it before its first use: in a #def- div whose defining relation "
            "(\\eqdef) has it on the left, in a .notation div, or in a sentence that "
            "says it is notation ('let ... denote ...'). A symbol on the right of a "
            "definition is used, not defined. If a sibling site defines it, link that "
            "definition and add <!-- check-undefined-notation: allow: <where> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Use]]
    files: int
    lines: int
    skipped: bool


def _notation_file(rel: str, patterns: List[str]) -> bool:
    base = os.path.basename(rel)
    return any(fnmatch.fnmatch(base, pat) for pat in patterns)


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, forms: List[Form],
              notation_files: List[str]) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    tree = diffscope.git_paths(["ls-files", "--", *globs])
    if tree is None:
        return Report([], 0, 0, True)
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        for rel in tree:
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

    introduced: Set[str] = set()
    by_file: Dict[str, List[Use]] = {}
    for rel in sorted(set(tree) | set(wanted)):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        uses = scan_file(content, forms, _notation_file(rel, notation_files))[0]
        introduced.update(use.form for use in uses if use.introduces)
        if rel in wanted:
            by_file[rel] = uses

    findings: List[Tuple[str, Use]] = []
    files = lines = 0
    for rel in sorted(wanted):
        if rel not in by_file:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(diffscope.read_lines(rel) or []) if keep is None else len(keep)
        for use in by_file[rel]:
            if use.form in introduced:
                continue
            if keep is None or use.line in keep:
                findings.append((rel, use))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CUN_BASE_REF", "").strip()
    globs = os.environ.get("CUN_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CUN_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CUN_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CUN_WHOLE_TREE", False)
    notation_files = (os.environ.get("CUN_NOTATION_FILES", "").split()
                      or DEFAULT_NOTATION_FILES.split())
    form_files = [BUNDLED_FORMS]
    extra = os.environ.get("CUN_FORMS_FILE", "").strip()
    if extra:
        if not os.path.isfile(extra):
            print(f"::error::forms-file '{extra}' does not exist.")
            return 2
        form_files.append(extra)
    forms = load_forms(form_files)
    by_id = {form.id: form for form in forms}

    report = run_check(base_ref, globs, ignores, whole_tree, forms, notation_files)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the undefined-notation check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every undefined form the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for {len(forms)} notation form(s) used with no introduction (scope: {scope}).")
    if not report.findings:
        print("No undefined notation.")
        return 0

    severity = "error" if fail else "warning"
    for rel, use in report.findings:
        print(f"::{severity} file={rel},line={use.line}::{format_message(by_id[use.form])}")
    print(f"\n{len(report.findings)} use(s) of undefined notation.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
