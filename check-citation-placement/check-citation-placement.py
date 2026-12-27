#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a citation that splits the phrase a definition defines.

The lab's rule is psw's "Place a citation right after the claim it supports"
(citations-evidence.html#place-citation-after-claim): a citation goes at the
end of the sentence or clause it supports, not between a defined term and the
rest of its sentence. Morrison-Lab/mcs#242 (Ezra's review, 2026-12-07) and
Morrison-Lab/lads#16 (2026-12-15, "why is the citation in the middle of the
phrase") both wrote

    A **unit vector**
    [@wikipedia_unit_vector]
    is a vector whose Euclidean norm is $1$.

where the citation belongs after "$1$" (Morrison-Lab/gha#2346, part 1).

What is flagged, inside a div whose id prefix is in ``CCP_PREFIXES``
(default ``def``): a bracketed citation ``[@key ...]`` that follows a bold or
italic term (``**term**``, ``__term__``, ``*term*``, ``_term_``) and is
followed by more of the same sentence. Between the term and the citation
there may be a line break, and up to ``MAX_GAP_WORDS`` words of the defined
phrase ("an **operation** on $S$ with $k$ inputs [@key] is ...") holding no
punctuation and no copula ("is", "are", "means", ...), since after a copula
the citation sits in the definition's claim, not in its term. After the
citation, with at most one line break, comes text that is not ``.``,
``:``, ``;``, ``!``, ``?``, a closing parenthesis or bracket, or the end of
the paragraph. A comma does not end the sentence, so ``**term** [@key], ...``
is flagged.

What is not flagged:

- a citation that ends its sentence or clause, ``are the **normal
  equations** [@key].``;
- a citation right after an alias, ``also called the **alias** [@key], is``:
  a bold term with an earlier bold term in its paragraph. It supports the
  alias's name, and psw's "Cite an alias directly" puts it there (gha#3022).
  A verb such as "is" right after the citation makes the bold term the one
  being defined, so that citation is still flagged;
- a crossref in brackets (``[@def-x]``, ``[@fig-x]`` and the other Quarto
  prefixes), a link ``[@key](url)``, and a span ``[@key]{.x}``;
- code fences and code spans, display math, HTML comments, headings (a div's
  title line), and YAML front matter;
- a citation on a line carrying, or following,
  ``<!-- check-citation-placement: allow: <reason> -->``. The reason is
  required.

Design notes, in the model of ``check-inline-examples``:

- **Diff-scoped by default.** A finding is reported when a PR adds the line
  of its term or of its citation. The whole file is parsed, since a div
  opens far above the changed line. An added line whose exact text was also
  deleted in the diff counts as moved.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CCP_WHOLE_TREE=true`` scans
  the whole tree.
- **Blocks by default** (``CCP_FAIL`` defaults to true): the shape is
  decidable, and the fix (move the citation to the end of the sentence)
  never changes what the text says.

Configuration (environment variables, set by the composite action):
  CCP_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CCP_GLOBS         Space-separated git pathspecs (default: '*.qmd *.md').
  CCP_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CCP_PREFIXES      Space-separated div id prefixes to read (default: 'def').
  CCP_FAIL          "true" (default) => error annotations and a failing
                    exit; "false" => warnings only.
  CCP_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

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

DEFAULT_GLOBS = "*.qmd *.md"
DEFAULT_PREFIXES = "def"
_DEFAULT_FAIL = True
MAX_GAP_WORDS = 8
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-citation-placement:\s*allow:\s*[^\s>-][^>]*-->")

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ID_PREFIX_RE = re.compile(r"#([A-Za-z]+)-")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s")
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?!\$)(?:\\.|[^$\\\n])+?\$")
DISPLAY_MATH_RE = re.compile(r"\$\$.*?\$\$")

# A bold or italic term. Inline math is masked to letters before matching,
# so a "*" in math cannot open one.
TERM = (
    r"(?:\*\*(?=\S)[^*\n]+?(?<=\S)\*\*"
    r"|__(?=\S)[^_\n]+?(?<=\S)__"
    r"|(?<![*\w])\*(?=[^\s*])[^*\n]+?(?<=[^\s*])\*(?![*\w])"
    r"|(?<![_\w])_(?=[^\s_])[^_\n]+?(?<=[^\s_])_(?![_\w]))"
)
# The rest of the defined phrase: words with no sentence punctuation.
# Each word needs a separator before it and ends at whitespace or a bracket,
# so a word cannot be split two ways (which backtracks exponentially).
GAP_WORD = r"[^\s.,:;!?\[\]()*_]+(?=[\s\[])"
GAP = rf"(?P<gap>(?:(?:[ \t]+|[ \t]*\n[ \t]*){GAP_WORD}){{0,{MAX_GAP_WORDS}}})"
# A citation bracket, not a link, reference link or span.
CITE = r"(?P<cite>\[[^\[\]]*?(?<![\w@])-?@[A-Za-z0-9_][^\[\]]*\])(?![(\[{])"
# More of the same sentence after the citation.
AFTER = r"[ \t]*\n?[ \t]*(?=[^\s.:;!?)\]])"
PATTERN = re.compile(rf"(?P<term>{TERM}){GAP}[ \t]*\n?[ \t]*{CITE}{AFTER}")
BOLD_RE = re.compile(r"\*\*(?=\S)[^*\n]+?(?<=\S)\*\*|__(?=\S)[^_\n]+?(?<=\S)__")

COPULA_RE = re.compile(
    r"\b(?:is|are|was|were|be|means|mean|denotes|denote|equals|equal|"
    r"refers|consists|holds)\b", re.IGNORECASE)
KEY_RE = re.compile(r"(?<![\w@])-?@([A-Za-z0-9_][\w:.#$%&+?<>~/-]*)")
CROSSREF_PREFIXES = {
    "fig", "tbl", "lst", "eq", "sec", "def", "thm", "lem", "cor", "prp", "cnj",
    "exm", "exr", "rem", "sol", "alg", "dat",
}

ADVICE = (
    "move the citation to the end of the sentence or clause it supports, "
    "so it no longer splits the defined phrase (psw: place a citation right "
    "after the claim it supports); or add "
    "<!-- check-citation-placement: allow: <reason> --> if it must stay"
)


class Finding(NamedTuple):
    line: int        # the citation's line
    term_line: int   # the term's line
    term: str
    cite: str
    kind: str


def div_kind(attrs: str, parent: Optional[str]) -> Optional[str]:
    """The kind of a div opening with ``attrs``: its id prefix, else its parent's."""
    m = ID_PREFIX_RE.search(attrs)
    if m:
        return m.group(1).lower()
    return parent


def _is_citation(bracket: str) -> bool:
    """True when the bracket cites a source: some key is not a crossref."""
    for m in KEY_RE.finditer(bracket):
        prefix = m.group(1).split("-", 1)[0].lower()
        if "-" not in m.group(1) or prefix not in CROSSREF_PREFIXES:
            return True
    return False


def _is_alias(para: str, match: "re.Match[str]") -> bool:
    """True when the citation directly follows a further bold name for the term."""
    term_start = match.start("term")
    return (not match.group("gap")
            and BOLD_RE.match(para, term_start) is not None
            and BOLD_RE.search(para, 0, term_start) is not None
            and COPULA_RE.match(para, match.end()) is None)


def prose_lines(lines: List[str], prefixes: Iterable[str]) -> List[Tuple[Optional[str], Optional[str]]]:
    """``[(masked prose or None, div kind), ...]`` per line; None breaks a paragraph."""
    wanted = {p.lower() for p in prefixes}
    out: List[Tuple[Optional[str], Optional[str]]] = []
    stack: List[Optional[str]] = []
    fence: Optional[Tuple[str, int]] = None
    in_math = in_comment = False
    in_front = bool(lines) and lines[0].strip() == "---"
    for idx, original in enumerate(lines):
        if in_front:
            if idx > 0 and original.strip() in ("---", "..."):
                in_front = False
            out.append((None, None))
            continue
        raw = original
        if fence is None:
            raw, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            out.append((None, None))
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            out.append((None, None))
            continue
        if raw.count("$$") % 2 == 1:
            in_math = not in_math
            out.append((None, None))
            continue
        if in_math:
            out.append((None, None))
            continue
        dm = DIV_RE.match(raw)
        if dm:
            if dm.group(2):
                stack.append(div_kind(dm.group(2), stack[-1] if stack else None))
            elif stack:
                stack.pop()
            out.append((None, None))
            continue
        kind = stack[-1] if stack else None
        if kind not in wanted or HEADING_RE.match(raw) or not raw.strip():
            out.append((None, None))
            continue
        prose = DISPLAY_MATH_RE.sub(lambda s: "x" * len(s.group(0)), raw)
        prose = INLINE_MATH_RE.sub(lambda s: "x" * len(s.group(0)), prose)
        out.append((prose, kind))
    return out


def scan(lines: List[str], prefixes: Iterable[str]) -> List[Finding]:
    """Citations that split a defined phrase, in divs of a kind in ``prefixes``."""
    masked = prose_lines(lines, list(prefixes))
    findings: List[Finding] = []
    idx = 0
    while idx < len(masked):
        if masked[idx][0] is None:
            idx += 1
            continue
        start = idx
        while idx < len(masked) and masked[idx][0] is not None:
            idx += 1
        para = "\n".join(text for text, _ in masked[start:idx])
        # Masking keeps lengths, so offsets into ``para`` index the source
        # too, which the message quotes (math and all) rather than the mask.
        source = "\n".join(lines[start:idx])
        if len(source) != len(para):
            source = para
        line_starts = [0]
        for text, _ in masked[start:idx - 1]:
            line_starts.append(line_starts[-1] + len(text) + 1)

        def line_of(offset: int) -> int:
            number = start
            for i, begin in enumerate(line_starts):
                if begin <= offset:
                    number = start + i
            return number

        for m in PATTERN.finditer(para):
            if (COPULA_RE.search(m.group("gap")) or _is_alias(para, m)
                    or not _is_citation(m.group("cite"))):
                continue
            cite_idx = line_of(m.start("cite"))
            if ALLOW_RE.search(lines[cite_idx]) or (
                    cite_idx > 0 and ALLOW_RE.search(lines[cite_idx - 1])):
                continue
            term_idx = line_of(m.start("term"))
            findings.append(Finding(cite_idx + 1, term_idx + 1,
                                    source[m.start("term"):m.end("term")],
                                    source[m.start("cite"):m.end("cite")],
                                    masked[cite_idx][1] or ""))
    return findings


def format_message(found: Finding) -> str:
    return (f"The citation {found.cite} splits the phrase that the #{found.kind}- "
            f"div defines, after {found.term}. Fix: {ADVICE}.")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores
parse_diff = diffscope.parse_diff


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, prefixes: Iterable[str]) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    prefixes = list(prefixes)
    wanted: Dict[str, Optional[Set[int]]] = {}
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
        for found in scan(content, prefixes):
            if keep is None or found.line in keep or found.term_line in keep:
                findings.append((rel, found))
    return Report(findings, files, False)


def main() -> int:
    base_ref = os.environ.get("CCP_BASE_REF", "").strip()
    globs = os.environ.get("CCP_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("CCP_PATHS_IGNORE", "")))
    prefixes = (os.environ.get("CCP_PREFIXES", "").split()
                or DEFAULT_PREFIXES.split())
    fail = diffscope.env_flag("CCP_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CCP_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, prefixes)

    if report.skipped and whole_tree:
        # A whole-tree run that cannot list files examined nothing: fail fast
        # rather than report a skip that blames the base ref.
        print("::error::The citation-placement check could not list files "
              "for its whole-tree scan (git ls-files failed).")
        return 2
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the citation-placement check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every citation the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}; "
          f"div kinds: {' '.join(prefixes)}).")
    severity = "error" if fail else "warning"
    for rel, found in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.line}::{format_message(found)}")
    if not report.findings:
        print("No citation splits a defined phrase.")
        return 0
    print(f"\n{len(report.findings)} citation(s) split a defined phrase.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
