#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a div or passage that writes one quantity in two forms.

Some quantities have two notations in Morrison-Lab/macros, such as the average
fit, written ``\avgfitf{x}`` (the population mean with the prediction as
subscript) or ``\Epredvalf{x}`` (the expectation of the prediction over
training sets). A reader who meets both in one div has to check that they name
one quantity. Ezra chose to build this check on 2026-12-03, for new content
only. The forms live in the macros repository's ``data/equivalent-forms.csv``,
one row per form, with the macros that write it.

A unit is a top-level fenced div (``:::``), or, outside divs, the lines
between one heading or div fence and the next. A unit is flagged when its
math uses macros of two forms of one quantity and a line the PR adds uses one
of them. A line that uses both forms states the identity, so it is exempt, as
is a line carrying, or following,
``<!-- check-mixed-macro-forms: allow: <reason> -->``.
Code fences and spans, HTML comments, and front matter are skipped.

Configuration (environment variables, set by the composite action):
  CMMF_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CMMF_FORMS_FILE   The forms table (default
                    latex-macros/data/equivalent-forms.csv). Missing => skip
                    with a warning, since no form is then known.
  CMMF_GLOBS        Space-separated git pathspecs.
  CMMF_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CMMF_FAIL         "false" => warn only.
  CMMF_WHOLE_TREE   "true" => scan every tracked matching file in full.
"""

import csv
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
DEFAULT_FORMS_FILE = "latex-macros/data/equivalent-forms.csv"
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-mixed-macro-forms:\s*allow:\s*\S.*?-->")
DIV_RE = re.compile(r"^\s*(:{3,})\s*(\S.*)?$")
HEADING_RE = re.compile(r"^#{1,6}\s")


class Form(NamedTuple):
    quantity: str
    name: str
    macros: Tuple[str, ...]


class Finding(NamedTuple):
    line: int
    quantity: str
    uses: Tuple[Tuple[str, Tuple[int, ...]], ...]  # (form name, its lines)


def load_forms(path: str) -> Optional[List[Form]]:
    """The forms table, or ``None`` when the file is missing."""
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except FileNotFoundError:
        return None
    forms = []
    for row in rows:
        macros = tuple((row.get("macros") or "").split())
        quantity = (row.get("quantity") or "").strip()
        if quantity and macros:
            forms.append(Form(quantity, (row.get("form") or "").strip(), macros))
    return forms


def macro_pattern(forms: List[Form]) -> "re.Pattern[str]":
    """One pattern for every macro in the table, longest names first."""
    names = sorted({m for f in forms for m in f.macros}, key=len, reverse=True)
    alternatives = "|".join(re.escape(n) for n in names)
    return re.compile("(" + alternatives + r")(?![A-Za-z])")


class _Scan:
    """Line-by-line state: front matter, code fences, comments, math, divs."""

    def __init__(self, lines: List[str]):
        self.in_front = bool(lines) and lines[0].strip() == "---"
        self.fence: Optional[Tuple[str, int]] = None
        self.in_comment = False
        self.in_display = False
        self.depth = 0

    def skip(self, number: int, raw: str) -> bool:
        """True for a front-matter or code-fence line."""
        if self.in_front:
            if number > 1 and raw.strip() in ("---", "..."):
                self.in_front = False
            return True
        fence = mdmask.FENCE_RE.match(raw)
        if self.fence is None and fence and not self.in_comment:
            self.fence = (fence.group(1)[0], len(fence.group(1)))
            return True
        if self.fence is None:
            return False
        closes = fence and fence.group(1)[0] == self.fence[0] \
            and len(fence.group(1)) >= self.fence[1] and not fence.group(2)
        if closes:
            self.fence = None
        return True

    def boundary(self, raw: str) -> Optional[bool]:
        """For a div fence or a heading, whether it starts a new unit; else None."""
        if self.in_comment or self.in_display:
            return None
        div = DIV_RE.match(raw)
        if div and div.group(2):
            self.depth += 1
            return self.depth == 1
        if div:
            if self.depth == 0:
                return False
            self.depth -= 1
            return self.depth == 0
        if self.depth == 0 and HEADING_RE.match(raw):
            return True
        return None


class Statement(NamedTuple):
    """A line, or a whole display equation, and the table macros its math uses."""
    lines: Tuple[int, ...]
    used: Set[str]


def units_and_uses(lines: List[str], pattern: "re.Pattern[str]"
                   ) -> List[List[Statement]]:
    """Split a file into units, each a list of statements that use table macros.

    A display equation is one statement, whatever lines it spans, so a
    derivation step that applies the definition linking two forms states the
    identity, as a line holding both forms does.
    """
    units: List[List[Statement]] = [[]]
    scan = _Scan(lines)
    display: Optional[Statement] = None
    for number, raw in enumerate(lines, 1):
        if scan.skip(number, raw):
            continue
        starts = scan.boundary(raw)
        if starts is not None:
            if starts:
                units.append([])
            continue
        masked, scan.in_comment = mdmask.mask_markdown_line(raw, scan.in_comment)
        was_display = scan.in_display
        spans, scan.in_display = mdmask.math_spans(masked, scan.in_display)
        previous = lines[number - 2] if number > 1 else ""
        allowed = ALLOW_RE.search(raw) or ALLOW_RE.search(previous)
        used = set() if allowed else {hit.group(1) for start, end in spans
                                      for hit in pattern.finditer(masked[start:end])}
        if was_display or scan.in_display:
            if display is None:
                display = Statement((), set())
            display = Statement(display.lines + (number,), display.used | used)
            if scan.in_display:
                continue
            statement, display = display, None
        else:
            statement = Statement((number,), used)
        if statement.used:
            units[-1].append(statement)
    return [unit for unit in units if unit]


def mixed_finding(unit: List[Statement], forms: List[Form],
                  keep: Optional[Set[int]]) -> Optional[Finding]:
    """The finding for one quantity's forms in one unit, if they are mixed."""
    form_of: List[Tuple[Statement, str]] = []
    for statement in unit:
        names = {f.name for f in forms if statement.used & set(f.macros)}
        # A statement using two forms states the identity between them.
        if len(names) == 1:
            form_of.append((statement, names.pop()))
    if len({name for _, name in form_of}) < 2:
        return None
    touched = sorted(n for statement, _ in form_of for n in statement.lines
                     if keep is None or n in keep)
    if not touched:
        return None
    uses = tuple((f.name, tuple(sorted(s.lines[0] for s, name in form_of if name == f.name)))
                 for f in forms if any(name == f.name for _, name in form_of))
    return Finding(touched[0], forms[0].quantity, uses)


def scan_file(lines: List[str], forms: List[Form],
              keep: Optional[Set[int]] = None) -> List[Finding]:
    """Findings for a file; with ``keep``, only units that a kept line touches."""
    if not forms:
        return []
    by_quantity: Dict[str, List[Form]] = {}
    for form in forms:
        by_quantity.setdefault(form.quantity, []).append(form)
    findings: List[Finding] = []
    for unit in units_and_uses(lines, macro_pattern(forms)):
        for qforms in by_quantity.values():
            finding = mixed_finding(unit, qforms, keep) if len(qforms) > 1 else None
            if finding:
                findings.append(finding)
    return findings


def format_message(finding: Finding, forms: List[Form]) -> str:
    macros = {f.name: f.macros for f in forms if f.quantity == finding.quantity}
    parts = []
    for name, numbers in finding.uses:
        label = "line" if len(numbers) == 1 else "lines"
        listed = ", ".join(str(n) for n in numbers)
        parts.append(f"{' or '.join(macros[name])} ({name}; {label} {listed})")
    return (f"This div or passage writes the {finding.quantity} in two forms: "
            f"{'; and '.join(parts)}. Write it in one form throughout. A line that "
            "uses both forms states the identity and is exempt "
            "(Morrison-Lab/macros data/equivalent-forms.csv). For a passage that "
            "discusses the notation itself, add "
            "<!-- check-mixed-macro-forms: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def wanted_lines(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
                 whole_tree: bool) -> Optional[Dict[str, Optional[Set[int]]]]:
    """Map each file to scan to its added lines (``None``: every line)."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return None
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
        return wanted
    if not base_ref:
        return None
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    if diff is None:
        return None
    added, deleted = diffscope.parse_diff(diff)
    for rel, numbered in added.items():
        if not diffscope.ignored(rel, ignores):
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}
    return wanted


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, forms: List[Form]) -> Report:
    """Scan the units that the added lines since ``base_ref`` touch, or every unit."""
    wanted = wanted_lines(base_ref, globs, ignores, whole_tree)
    if wanted is None:
        return Report([], 0, 0, True)
    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        findings.extend((rel, f) for f in scan_file(content, forms, keep))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CMMF_BASE_REF", "").strip()
    forms_file = os.environ.get("CMMF_FORMS_FILE", "").strip() or DEFAULT_FORMS_FILE
    globs = os.environ.get("CMMF_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignore_list = diffscope.split_list(os.environ.get("CMMF_PATHS_IGNORE", ""))
    ignores = diffscope.compile_ignores(ignore_list)
    fail = diffscope.env_flag("CMMF_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CMMF_WHOLE_TREE", False)

    forms = load_forms(forms_file)
    if forms is None:
        print(f"::warning::Skipping the mixed-macro-forms check: '{forms_file}' was "
              "not found, so no forms are known. Check out the latex-macros "
              "submodule, or set forms-file.")
        return 0

    report = run_check(base_ref, globs, ignores, whole_tree, forms)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the mixed-macro-forms check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every mixed div the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    count = len({f.quantity for f in forms})
    noun = "quantity" if count == 1 else "quantities"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for {count} {noun} written in two forms (scope: {scope}).")
    if not report.findings:
        print("No div or passage mixes two forms of one quantity.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        message = format_message(finding, forms)
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{message}")
    print(f"\n{len(report.findings)} div(s) or passage(s) mixing forms.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
