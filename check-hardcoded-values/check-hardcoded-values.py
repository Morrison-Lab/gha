#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag numbers typed into the prose of a page whose code could compute them.

The lab's rule (gha#2334): a value that code computes, such as an estimate,
a p-value or a sample size, belongs in the prose as inline code
(`` `r est` ``), so the text follows the code when the data or the model
changes. A number typed by hand goes stale without any warning.

Two rules, each reported on a line a PR adds:

- ``typed-result``: a decimal with at least ``CHV_MIN_SIGNIFICANT_DIGITS``
  significant digits (default 3, so ``0.523`` and ``12.5`` but not ``0.05``)
  in the prose of a page that runs code. A page runs code when it, or a file
  it includes, holds an executable chunk (```` ```{r} ````, ```` ```{python} ````
  or ```` ```{julia} ````). A page with no code has nothing to compute the
  number with, so it is not read.
- ``assigned-literal``: a number in the prose equal to a numeric literal
  that the code assigns at the start of a statement (``n_boot <- 500``),
  where the prose could name the variable instead. The code read is the
  chunks of the file, of the files it includes, and of the files that
  include it (not of its siblings), the files those chunks ``source()``,
  and the files named by ``#| file:``. A value with one significant digit
  (``0.5``, ``100``) is not compared, since it is as likely a coincidence as
  a repeat, and nor is an integer below ``CHV_MIN_INTEGER`` (default 10).

A page is a file and the files it includes, nested includes too.

What is not read: front matter, code fences, code spans, HTML comments,
headings, div fences, URLs, link targets, attribute blocks, citations,
HTML tags, shortcodes, version strings, dates, and a number after a word
that names a part of a document ("Section 2.10", "Table 12", "p. 331").
Values in ``CHV_ALLOW_VALUES`` (by default well-known constants such as
1.96 and 3.14159) are never reported.

What is exempt: a line holding, or following a line that holds,
``<!-- check-hardcoded-values: allow: <reason> -->``.

Design notes, in the model of ``check-equation-runs``:

- **Diff-scoped by default.** A number is reported when a PR adds its line.
  An added line whose exact text was also deleted in the diff counts as
  moved. The assigned values are read from the whole page, whatever the
  diff, since a PR that adds prose may not touch the code.
- **Warn-only by default.** Whether a number is a computed result or a
  fact the writer means to state (a year, a dose, a value quoted from a
  paper) is the writer's judgment, so ``CHV_FAIL`` defaults to false.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CHV_WHOLE_TREE=true`` scans
  the whole tree, which measures how many typed numbers a corpus carries.

Configuration (environment variables, set by the composite action):
  CHV_BASE_REF                Git ref/SHA to diff against. Empty and not
                              whole-tree => skip the check.
  CHV_GLOBS                   Space-separated git pathspecs (default '*.qmd').
  CHV_PATHS_IGNORE            Comma/newline-separated glob patterns to skip.
  CHV_RULES                   Rules to run (default
                              'typed-result assigned-literal').
  CHV_MIN_SIGNIFICANT_DIGITS  Fewest significant digits of a reported decimal
                              (default 3).
  CHV_MIN_INTEGER             Smallest assigned integer compared (default 10).
  CHV_ALLOW_VALUES            Space-separated values never reported.
  CHV_FAIL                    "true" => error annotations and a failing exit;
                              "false" (the default) => warnings only.
  CHV_WHOLE_TREE              "true" => scan every tracked matching file.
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

DEFAULT_GLOBS = "*.qmd"
RULES = ("typed-result", "assigned-literal")
DEFAULT_RULES = " ".join(RULES)
DEFAULT_MIN_DIGITS = 3
DEFAULT_MIN_INTEGER = 10
DEFAULT_ALLOW_VALUES = "1.96 1.645 2.576 3.14 3.142 3.1416 3.14159 2.718 2.7183 2.71828"
_DEFAULT_FAIL = False
ALLOW_RE = re.compile(r"check-hardcoded-values:\s*allow:\s*[^\s-]")

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
EXEC_INFO_RE = re.compile(r"^\s*\{\s*(r|python|julia)\b", re.IGNORECASE)
DIV_RE = re.compile(r"^ {0,3}:{3,}")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}(\s|$)")
FILE_OPTION_RE = re.compile(r"^\s*#\|\s*file:\s*[\"']?([^\"'\s]+)")
SOURCE_RE = re.compile(
    r"\bsource\(\s*(here::here\(|here\()?\s*"
    r"((?:[\"'][^\"']+[\"']\s*,?\s*)+)")
STRING_PART_RE = re.compile(r"[\"']([^\"']+)[\"']")
ASSIGN_RE = re.compile(
    r"^\s*(?:[A-Za-z_.][\w.]*\s*(?:<<?-|=(?!=)))\s*"
    r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)L?\s*;?\s*$")
ASSIGN_NAME_RE = re.compile(r"^\s*([A-Za-z_.][\w.]*)")

NUMBER_RE = re.compile(
    r"(?<![\w.\\])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d*\.\d+|\d+)(?![\w]|\.\d)")
MASK_PATTERNS = [
    re.compile(r"https?://\S+"),
    re.compile(r"\]\([^)]*\)"),
    re.compile(r"\{\{<.*?>\}\}"),
    re.compile(r"\{[#.][^}]*\}"),
    re.compile(r"\{[^}]*=[^}]*\}"),
    re.compile(r"\[[^\]]*@[^\]]*\]"),
    re.compile(r"@[\w:.#$%&\-+?<>~/]+"),
    re.compile(r"</?[A-Za-z][^>]*>"),
    re.compile(r"\bv?\d+(?:\.\d+){2,}\b"),
    re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b"),
    re.compile(r"\b\d+(?::\d{2}){1,2}\b"),
    re.compile(
        r"\b(?:Sections?|Tables?|Figures?|Figs?\.|Chapters?|Ch\.|Eqs?\.|"
        r"Equations?|Examples?|Exercises?|Appendix|Appendices|Steps?|Pages?|"
        r"pp?\.|Lemmas?|Theorems?|Definitions?|Parts?|Problems?|Questions?|"
        r"Lectures?|Weeks?|Units?|Modules?|Versions?|version|Item|Rule|"
        r"ISO|RFC|Python|R)\s+[\d.]+(?:\s*(?:-|--|–|and|,)\s*[\d.]+)*",
        re.IGNORECASE),
]


class Finding(NamedTuple):
    line: int
    rule: str
    number: str
    source: str


class PageFile(NamedTuple):
    """What one file holds: its prose lines, its code, and its references."""
    prose: List[Tuple[int, str, str]]
    code: List[Tuple[int, str]]
    executable: bool
    includes: List[str]
    code_files: List[str]


def _mask_prose(text: str) -> str:
    for pattern in MASK_PATTERNS:
        text = pattern.sub(lambda m: " " * len(m.group(0)), text)
    return text


def parse_file(lines: List[str]) -> PageFile:
    """Split a Quarto file into prose (masked), executable code, and references."""
    prose: List[Tuple[int, str, str]] = []
    code: List[Tuple[int, str]] = []
    includes: List[str] = []
    code_files: List[str] = []
    fence: Optional[Tuple[str, int, bool]] = None
    in_front = in_comment = in_display = executable = False
    for idx, text in enumerate(lines):
        for m in diffscope._INCLUDE_RE.finditer(text):
            includes.append(m.group(1).strip("\"'"))
        if idx == 0 and text.strip() == "---":
            in_front = True
            continue
        if in_front:
            if text.strip() in ("---", "..."):
                in_front = False
            continue
        m = FENCE_RE.match(text)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            elif fence[2]:
                code.append((idx, text))
                opt = FILE_OPTION_RE.match(text)
                if opt:
                    code_files.append(opt.group(1))
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            is_exec = bool(EXEC_INFO_RE.match(m.group(2)))
            executable = executable or is_exec
            fence = (m.group(1)[0], len(m.group(1)), is_exec)
            continue
        masked, in_comment = mdmask.mask_markdown_line(text, in_comment, "\x00")
        spans, in_display = mdmask.math_spans(masked, in_display)
        if not masked.strip() or DIV_RE.match(masked) or HEADING_RE.match(masked):
            continue
        plain = _mask_prose(masked.replace("\x00", " "))
        outside = list(plain)
        for start, end in spans:
            outside[start:end] = " " * (end - start)
        prose.append((idx, plain, "".join(outside)))
    for _, line in code:
        for m in SOURCE_RE.finditer(line):
            parts = STRING_PART_RE.findall(m.group(2))
            if parts:
                prefix = "/" if m.group(1) else ""
                code_files.append(prefix + "/".join(parts))
    return PageFile(prose, code, executable, includes, code_files)


def strip_code(line: str) -> str:
    """Blank string literals and drop a trailing ``#`` comment from a code line."""
    out: List[str] = []
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                out.append("  ")
                i += 2
                continue
            if ch == quote:
                quote = ""
            out.append(" ")
        elif ch in "\"'":
            quote = ch
            out.append(" ")
        elif ch == "#":
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def canonical(number: str) -> Optional[float]:
    """A number's value, rounded so equal values typed two ways compare equal."""
    try:
        value = abs(float(number.replace(",", "")))
    except ValueError:
        return None
    return float(f"{value:.12g}")


def significant_digits(number: str) -> int:
    """Significant digits of a decimal; zero for a number with no decimal point."""
    if "." not in number:
        return 0
    digits = number.replace(",", "").replace(".", "").lstrip("0")
    return len(digits)


def is_compared(number: str, min_integer: int) -> bool:
    """Whether an assigned literal is worth comparing against the prose."""
    value = canonical(number)
    if value is None or value == 0:
        return False
    if len(_digits(value)) < 2:
        return False  # 1.0, 0.5, 100: as likely a coincidence as a repeat
    if "." in number or "e" in number.lower():
        return True
    return value >= min_integer


def _digits(value: float) -> str:
    """A value's significant digits, leading and trailing zeros dropped."""
    mantissa = f"{value:.12e}".split("e")[0]
    return mantissa.replace(".", "").lstrip("0").rstrip("0")


def assigned_values(code: List[Tuple[str, int, str]], min_integer: int
                    ) -> Dict[float, str]:
    """Map each compared literal to where it is assigned, as ``name <- value (file:line)``."""
    found: Dict[float, str] = {}
    for rel, idx, line in code:
        stripped = strip_code(line)
        for statement in stripped.split(";"):
            m = ASSIGN_RE.match(statement + " ") if statement.strip() else None
            if not m or not is_compared(m.group(1), min_integer):
                continue
            value = canonical(m.group(1))
            name = ASSIGN_NAME_RE.match(statement)
            if value is not None and value not in found:
                found[value] = f"{name.group(1) if name else '?'} ({rel}:{idx + 1})"
    return found


def scan_prose(prose: List[Tuple[int, str, str]], lines: List[str],
               rules: Set[str], executable: bool, assigned: Dict[float, str],
               min_digits: int, allow: Set[float]) -> List[Finding]:
    """Findings for one file's prose."""
    findings: List[Finding] = []
    for idx, text, outside_math in prose:
        if ALLOW_RE.search(lines[idx]) or (idx > 0 and ALLOW_RE.search(lines[idx - 1])):
            continue
        seen: Set[Tuple[str, float]] = set()
        for m in NUMBER_RE.finditer(text):
            number = m.group(1)
            value = canonical(number)
            if value is None or value in allow:
                continue
            if ("assigned-literal" in rules and value in assigned
                    and ("assigned-literal", value) not in seen):
                seen.add(("assigned-literal", value))
                findings.append(Finding(idx + 1, "assigned-literal", number, assigned[value]))
            elif ("typed-result" in rules and executable
                  and outside_math[m.start(1)] != " "
                  and significant_digits(number) >= min_digits
                  and ("typed-result", value) not in seen):
                seen.add(("typed-result", value))
                findings.append(Finding(idx + 1, "typed-result", number, ""))
    return findings


def format_message(found: Finding) -> str:
    if found.rule == "typed-result":
        return (f"typed-result: \"{found.number}\" is typed into a page that runs code. "
                "If code computes it, write it as inline code (`r ...`) so it "
                "updates with the data; if it is a fact you mean to state, add "
                "<!-- check-hardcoded-values: allow: <reason> -->.")
    return (f"assigned-literal: \"{found.number}\" repeats a value the page's code "
            f"assigns, {found.source}. Write the variable as inline code "
            "(`r name`) so the prose follows the code, or add "
            "<!-- check-hardcoded-values: allow: <reason> -->.")


def _resolve(target: str, base_dirs: List[str], known: Optional[Set[str]] = None
             ) -> Optional[str]:
    """Resolve a referenced path against each base directory in turn."""
    if target.startswith("/"):
        candidates = [target.lstrip("/")]
    else:
        candidates = [os.path.normpath(os.path.join(d, target)) for d in base_dirs]
        candidates.append(os.path.normpath(target))
    for cand in candidates:
        if cand.startswith(".."):
            continue
        if known is not None:
            if cand in known:
                return cand
        elif os.path.isfile(cand):
            return cand
    return None


class Corpus(NamedTuple):
    files: Dict[str, PageFile]
    lines: Dict[str, List[str]]
    trees: Dict[str, List[str]]
    children: Dict[str, Set[str]]
    parents: Dict[str, Set[str]]


def build_corpus(paths: List[str]) -> Corpus:
    """Parse every matching file, and the include tree of every root page."""
    files: Dict[str, PageFile] = {}
    lines: Dict[str, List[str]] = {}
    for rel in paths:
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        lines[rel] = content
        files[rel] = parse_file(content)
    known = set(files)
    included: Set[str] = set()
    for rel, page in files.items():
        here = os.path.dirname(rel)
        for target in page.includes:
            child = _resolve(target, [here], known)
            if child and child != rel:
                included.add(child)
    trees: Dict[str, List[str]] = {}
    children: Dict[str, Set[str]] = {rel: set() for rel in known}
    parents: Dict[str, Set[str]] = {rel: set() for rel in known}
    for root in sorted(known - included) or sorted(known):
        order: List[str] = []
        stack = [root]
        while stack:
            rel = stack.pop()
            if rel in order:
                continue
            order.append(rel)
            for target in files[rel].includes:
                child = _resolve(target, [os.path.dirname(root), os.path.dirname(rel)],
                                 known)
                if child and child != rel:
                    children[rel].add(child)
                    parents[child].add(rel)
                    if child not in order:
                        stack.append(child)
        trees[root] = order
    return Corpus(files, lines, trees, children, parents)


def _reach(start: str, graph: Dict[str, Set[str]]) -> List[str]:
    """``start`` and every file reachable from it in ``graph``, in visit order."""
    order: List[str] = []
    stack = [start]
    while stack:
        rel = stack.pop()
        if rel in order:
            continue
        order.append(rel)
        stack.extend(sorted(graph.get(rel, ()), reverse=True))
    return order


def scope_code(corpus: Corpus, rel: str, root_dirs: List[str]
               ) -> List[Tuple[str, int, str]]:
    """The code a file's prose can name: its own and its includes', and its includers'.

    A sibling's code is left out: a page that includes many examples assigns
    many values, and a number in one example matching a value in another is
    a coincidence, not a repeat.
    """
    scope = _reach(rel, corpus.children)
    scope += [p for p in _reach(rel, corpus.parents)[1:] if p not in scope]
    code: List[Tuple[str, int, str]] = []
    read: Set[str] = set()
    for member in scope:
        page = corpus.files[member]
        code.extend((member, idx, text) for idx, text in page.code)
        for target in page.code_files:
            path = _resolve(target, root_dirs + [os.path.dirname(member)])
            if path is None or path in read:
                continue
            read.add(path)
            content = diffscope.read_lines(path) or []
            code.extend((path, idx, text) for idx, text in enumerate(content))
    return code


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, rules: Set[str], min_digits: int,
              min_integer: int, allow: Set[float]) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], 0, True)
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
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
            keep = {n for n, text in numbered.items()
                    if text.strip() and text not in deleted}
            if keep:
                wanted[rel] = keep
    if not wanted:
        return Report([], 0, False)

    corpus = build_corpus(paths)
    roots_of: Dict[str, List[str]] = {}
    for root, tree in corpus.trees.items():
        for rel in tree:
            roots_of.setdefault(rel, []).append(root)
    runs_code = {root: any(corpus.files[rel].executable for rel in tree)
                 for root, tree in corpus.trees.items()}

    findings: List[Tuple[str, Finding]] = []
    files = 0
    for rel in sorted(wanted):
        if rel not in corpus.files:
            continue
        files += 1
        keep = wanted[rel]
        roots = roots_of.get(rel, [rel])
        executable = any(runs_code.get(root, False) for root in roots)
        assigned: Dict[float, str] = {}
        if "assigned-literal" in rules:
            code = scope_code(corpus, rel, [os.path.dirname(r) for r in roots])
            assigned = assigned_values(code, min_integer)
        for found in scan_prose(corpus.files[rel].prose, corpus.lines[rel], rules,
                                executable, assigned, min_digits, allow):
            if keep is None or found.line in keep:
                findings.append((rel, found))
    return Report(findings, files, False)


def _whole_number(name: str, default: int, minimum: int) -> Optional[int]:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        print(f"::error::{name} must be a whole number, got '{raw}'.")
        return None
    if value < minimum:
        print(f"::error::{name} must be at least {minimum}, got {value}.")
        return None
    return value


def main() -> int:
    base_ref = os.environ.get("CHV_BASE_REF", "").strip()
    globs = os.environ.get("CHV_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CHV_PATHS_IGNORE", "")))
    rules = set(os.environ.get("CHV_RULES", DEFAULT_RULES).split() or RULES)
    unknown = sorted(rules - set(RULES))
    if unknown:
        print(f"::error::CHV_RULES names unknown rule(s): {' '.join(unknown)} "
              f"(known: {DEFAULT_RULES}).")
        return 2
    min_digits = _whole_number("CHV_MIN_SIGNIFICANT_DIGITS", DEFAULT_MIN_DIGITS, 1)
    min_integer = _whole_number("CHV_MIN_INTEGER", DEFAULT_MIN_INTEGER, 3)
    if min_digits is None or min_integer is None:
        return 2
    allow: Set[float] = set()
    for raw in os.environ.get("CHV_ALLOW_VALUES", DEFAULT_ALLOW_VALUES).split():
        value = canonical(raw)
        if value is None:
            print(f"::error::CHV_ALLOW_VALUES holds '{raw}', which is not a number.")
            return 2
        allow.add(value)
    fail = diffscope.env_flag("CHV_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CHV_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, rules, min_digits,
                       min_integer, allow)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the hardcoded-values check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every typed number the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}; rules: "
          f"{' '.join(r for r in RULES if r in rules)}).")
    severity = "error" if fail else "warning"
    for rel, found in report.findings:
        print(f"::{severity} file={rel},line={found.line}::{format_message(found)}")
    if not report.findings:
        print("No examined line holds a hand-typed number.")
        return 0
    print(f"\n{len(report.findings)} hand-typed number(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
