#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag numbers typed into the prose of a page whose code could compute them (gha#2334).

Rules, each reported on a line a PR adds: ``typed-result`` (a decimal with
``CHV_MIN_SIGNIFICANT_DIGITS``+ significant digits outside math, on a page
whose include tree runs code, in a sentence with no citation) and
``assigned-literal`` (a number equal to a literal the page's own code assigns
at statement start). Diff-scoped with the moved-line exemption,
skip-not-fall-back, warn-only by default.
``website/reference/check-hardcoded-values.qmd`` holds the full rules, the
skips, the inputs, and the writer and reviewer instructions.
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
_LEVEL = r"\$?0?\.\d+\$?"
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
    re.compile(r"\barXiv:\s*\d{4}\.\d{4,5}", re.IGNORECASE),
    re.compile(r"§+\s*[\d.]+"),
    # A quantile's level: \quantilef{0.975}, or "the 0.025 and 0.975 quantiles".
    re.compile(r"\\quantilef\{\s*[\d.]+\s*\}"),
    re.compile(
        rf"(?<![\w.]){_LEVEL}"
        rf"(?:(?:\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or|to)\s+){_LEVEL})*"
        r"(?:\s+|-)\[?(?:(?:sample|empirical|population|theoretical)\s+)?quantiles?\b",
        re.IGNORECASE),
    re.compile(
        r"\b(?:Sections?|Tables?|Figures?|Figs?\.|Chapters?|Ch\.|Eqs?\.|"
        r"Equations?|Examples?|Exercises?|Appendix|Appendices|Steps?|Pages?|"
        r"pp?\.|Lemmas?|Theorems?|Definitions?|Parts?|Problems?|Questions?|"
        r"Lectures?|Weeks?|Units?|Modules?|Versions?|version|Item|Rule|"
        r"Algorithms?|"
        r"ISO|RFC|Python|R)\s+[\d.]+(?:\s*(?:-|--|–|and|,)\s*[\d.]+)*",
        re.IGNORECASE),
]

# A citation key. A cross-reference (@fig-a) and a label on another lab site
# (@mds:def-a) cite no source, and an "@" inside an address starts no key.
_CROSSREF = (r"(?:fig|tbl|lst|sec|eq|def|thm|lem|cor|prp|cnj|exm|exr|sol|rem|alg|"
             r"nte|tip|wrn|imp|cau|apx|ch|vid|dat)-")
CITATION_RE = re.compile(rf"(?<![\w/.@])@(?!(?:\w+:)?{_CROSSREF})\{{?[A-Za-z0-9_]")
_ABBREVIATION = "".join(
    rf"(?<!\b{word})" for word in (
        "p", "pp", "al", "vs", "cf", r"e\.g", r"i\.e", "approx",
        "Ch", "Chap", "Sec", "Fig", "Figs", "Eq", "Eqs", "No", "no", "Vol", "vol"))
SENTENCE_END_RE = re.compile(rf"{_ABBREVIATION}[.?!][\"')*_]*\s+(?!\s|\[-?@)")
QUOTE_RE = re.compile(r"^(?:\s*>)+")
# "- ", "1. ", "a) ", "(iv) ", or a footnote's "[^1]: ". A line that a wrapped
# "p. 313" opens is no item.
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\(?\d+[.)]|\(?(?!p\.)(?:[a-z]|[ivx]+)[.)]|\[\^[^\]]+\]:)\s")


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


class ProseLine(NamedTuple):
    index: int
    new_block: bool    # starts a paragraph, a list item, or a table row
    masked: str        # comments and code blanked, citations kept
    plain: str         # ... and everything in MASK_PATTERNS blanked
    outside_math: str  # ... and math blanked


def _blank_cited(block: List[ProseLine]) -> List[Tuple[int, str, str]]:
    """Blank each sentence that cites a source from what ``typed-result`` reads.

    A number beside a citation is most often that source's own result (gha#2556).
    ``block`` is one paragraph or list item, whose sentences may span lines.
    """
    text = "\n".join(line.masked for line in block)
    outside = "\n".join(line.outside_math for line in block)
    ends = [m.end() for m in SENTENCE_END_RE.finditer(text)] + [len(text)]
    start = 0
    for end in ends:
        if CITATION_RE.search(text, start, end):
            blank = re.sub(r"[^\n]", " ", outside[start:end])
            outside = outside[:start] + blank + outside[end:]
        start = end
    return [(line.index, line.plain, kept)
            for line, kept in zip(block, outside.split("\n"))]


def _blocks(lines: List[ProseLine]) -> List[List[ProseLine]]:
    """Group prose lines into paragraphs, list items, and table rows."""
    blocks: List[List[ProseLine]] = []
    for line in lines:
        if line.new_block or not blocks:
            blocks.append([])
        blocks[-1].append(line)
    return blocks


def _mask_prose(text: str) -> str:
    for pattern in MASK_PATTERNS:
        text = pattern.sub(lambda m: " " * len(m.group(0)), text)
    return text


def parse_file(lines: List[str]) -> PageFile:
    """Split a Quarto file into prose (masked), executable code, and references."""
    prose: List[ProseLine] = []
    code: List[Tuple[int, str]] = []
    includes: List[str] = []
    code_files: List[str] = []
    fence: Optional[Tuple[str, int, bool]] = None
    in_front = in_comment = in_display = executable = False
    new_block = True
    attrs_end = 0  # the line after a div's attribute block that spans lines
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
            new_block = True
            continue
        if idx < attrs_end:
            continue  # the rest of a div's attributes, such as its alt text
        if not (in_comment or in_display):
            attrs_end = idx + mdmask.join_div_attrs(lines, idx)[1]
        masked, in_comment = mdmask.mask_markdown_line(text, in_comment, "\x00")
        spans, in_display = mdmask.math_spans(masked, in_display)
        unquoted = QUOTE_RE.sub("", masked)
        if (DIV_RE.match(unquoted) or HEADING_RE.match(unquoted)
                or not QUOTE_RE.sub("", text).strip()):
            new_block = True
            continue
        if not masked.strip():
            continue  # a comment on its own line does not end a paragraph
        masked = masked.replace("\x00", " ")
        plain = _mask_prose(masked)
        outside = list(plain)
        for start, end in spans:
            outside[start:end] = " " * (end - start)
        is_row = "|" in "".join(outside)  # a pipe table need not open with one
        new_block = new_block or is_row or bool(ITEM_RE.match(unquoted))
        prose.append(ProseLine(idx, new_block, masked, plain, "".join(outside)))
        new_block = False
    for _, line in code:
        for m in SOURCE_RE.finditer(line):
            parts = STRING_PART_RE.findall(m.group(2))
            if parts:
                prefix = "/" if m.group(1) else ""
                code_files.append(prefix + "/".join(parts))
    scanned = [item for block in _blocks(prose) for item in _blank_cited(block)]
    return PageFile(scanned, code, executable, includes, code_files)


STRING_RE = re.compile(r"\"(?:\\.|[^\"\\])*\"?|'(?:\\.|[^'\\])*'?")


def strip_code(line: str) -> str:
    """Blank string literals and drop a trailing ``#`` comment from a code line."""
    return STRING_RE.sub(lambda m: " " * len(m.group(0)), line).split("#", 1)[0]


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
        def kids(rel: str, top: str = os.path.dirname(root)) -> Set[str]:
            # A nested include resolves against the top-level page, as Quarto's does.
            found = {_resolve(t, [top, os.path.dirname(rel)], known)
                     for t in files[rel].includes} - {None, rel}
            children[rel] |= found
            for child in found:
                parents[child].add(rel)
            return found
        trees[root] = _reach(root, kids)
    return Corpus(files, lines, trees, children, parents)


def _reach(start: str, neighbours) -> List[str]:
    """``start`` and every file reachable from it, in visit order.

    ``neighbours`` is a mapping or a function from a file to its neighbours.
    """
    step = neighbours if callable(neighbours) else (lambda rel: neighbours.get(rel, ()))
    order: List[str] = []
    stack = [start]
    while stack:
        rel = stack.pop()
        if rel in order:
            continue
        order.append(rel)
        stack.extend(sorted(step(rel), reverse=True))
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
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.line}::{format_message(found)}")
    if not report.findings:
        print("No examined line holds a hand-typed number.")
        return 0
    print(f"\n{len(report.findings)} hand-typed number(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
