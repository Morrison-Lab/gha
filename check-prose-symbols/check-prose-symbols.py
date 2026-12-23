#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a quantity named in prose with no symbol, in a definition or result div.

psw's "Pair each technical term with its mathematical symbol" asks that prose
naming a mathematical quantity in words write its symbol beside the name, in
every div and passage (Ezra, 2026-12-02, Morrison-Lab/psw#748). The case that
prompted it was a result in Morrison-Lab/lds whose statement read "The variance
of the prediction of the fitted model at $x$ equals ...": the only symbol in
the sentence names the input, so the reader cannot tell which expression in the
display below it is "the prediction".

What is flagged: inside a div whose id starts with one of ``prefixes`` (default
``def thm lem prp cor``), a quantity noun from ``NOUNS`` (prediction, fitted
model, variance, bias, risk, ...) that

- follows a determiner (``the``, ``a``, ``an``, ``its``, ``their``) within
  three words,
- heads its phrase (the next token is punctuation, math, or a word in
  ``FUNCTION_WORDS`` such as ``of``, ``at``, ``is`` or ``equals``; any other
  word, such as ``error`` or ``function``, makes the noun a modifier, and it is
  skipped), and
- is not paired with a symbol anywhere in the div.

A noun is paired when inline math follows it (after an optional comma or
opening parenthesis), when its ``of`` phrase ends in a symbol (``the variance
of $X$``, ``the variance of the prediction $\hat{y}$``), or when an argument
phrase is followed by a symbol in apposition (``the prediction at $x$,
$\hat{y}(x)$``). Math that only follows a preposition, as in ``at $x$``, names
the argument and does not pair the noun. A noun after ``that`` or ``this``
refers back: it is never reported, and an ``of`` phrase that ends in it is
paired when the same noun is paired elsewhere in the div. Display math pairs
nothing, because the rule is that the prose names the symbol.

One finding per unpaired noun per div, at its first mention. A finding is in
scope when a PR adds its line.

What is not examined: text outside the named divs, code fences and spans, HTML
comments, YAML front matter, blockquotes (a quoted counter-example), and a line
carrying, or following, ``<!-- check-prose-symbols: allow: <reason> -->``.

It is a heuristic, so it is warn-only by default (``CPSY_FAIL``).

Configuration (environment variables, set by the composite action):
  CPSY_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CPSY_GLOBS        Space-separated git pathspecs.
  CPSY_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CPSY_PREFIXES     Space-separated div id prefixes to examine.
  CPSY_FAIL         "true" => fail on a finding.
  CPSY_WHOLE_TREE   "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple, Union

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
DEFAULT_PREFIXES = "def thm lem prp cor"
_DEFAULT_FAIL = False

ALLOW_RE = re.compile(r"<!--\s*check-prose-symbols:\s*allow:\s*\S.*?-->")
DIV_OPEN_RE = re.compile(r"^\s*(:{3,})\s*\{([^}]*)\}")
DIV_OPEN_BARE_RE = re.compile(r"^\s*(:{3,})\s*\S")
DIV_CLOSE_RE = re.compile(r"^\s*(:{3,})\s*$")
ID_RE = re.compile(r"#([A-Za-z][\w:.-]*)")
# An inline link keeps its text: "[variance](#def-variance) of" reads "variance of".
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)\s]*\)")
MATH = "\x00"
DISPLAY = "\x01"
TOKEN_RE = re.compile(r"\x00|\x01|[A-Za-z][A-Za-z'-]*|[^\sA-Za-z]")

# Quantity nouns, singular and plural, each mapped to the name a finding uses.
_NOUN_FORMS = {
    "prediction": ("prediction", "predictions"),
    "estimate": ("estimate", "estimates"),
    "estimator": ("estimator", "estimators"),
    "variance": ("variance", "variances"),
    "covariance": ("covariance", "covariances"),
    "expectation": ("expectation",),
    "bias": ("bias",),
    "risk": ("risk",),
    "loss": ("loss",),
    "residual": ("residual", "residuals"),
    "gradient": ("gradient",),
    "derivative": ("derivative",),
    "likelihood": ("likelihood",),
    "probability": ("probability",),
    "density": ("density",),
    "coefficient": ("coefficient", "coefficients"),
    "slope": ("slope",),
    "correlation": ("correlation",),
    "mean": ("mean",),
    "error": ("error", "errors"),
    "fitted model": ("fitted model", "fitted models"),
    "fitted value": ("fitted value", "fitted values"),
    "predicted value": ("predicted value", "predicted values"),
    "expected value": ("expected value",),
    "standard deviation": ("standard deviation",),
}
NOUNS: Dict[Tuple[str, ...], str] = {
    tuple(form.split()): name
    for name, forms in _NOUN_FORMS.items() for form in forms
}
MAX_NOUN_WORDS = max(len(key) for key in NOUNS)

DETERMINERS = {"the", "a", "an", "its", "their"}
BACK_REFERENCES = {"that", "this", "these", "those", "each"}
# Words after a noun that leave it the head of its phrase.
FUNCTION_WORDS = {
    "of", "at", "for", "in", "on", "is", "are", "was", "were", "be", "equals",
    "equal", "minus", "plus", "and", "or", "with", "under", "from", "to",
    "given", "over", "between", "by", "that", "which", "as", "when", "where",
    "than", "has", "have", "can", "does", "do", "if", "then", "so", "but",
    "not", "attains", "exists", "converges", "decreases", "increases",
    "depends", "satisfies", "tends", "lies", "denotes", "denoted", "written",
}
# "the prediction is $\hat{y}$" and "$\hat{y}$ is the prediction" pair the noun.
COPULAS = {"is", "are", "denotes", "denoted", "written", "be"}
PREPOSITIONS = {"at", "for", "in", "on", "given", "over", "under", "from",
                "with", "by", "to", "between"}

# A pairing status: paired, not paired, or the token index of the inner
# mention whose pairing an ``of`` phrase inherits.
Status = Union[bool, int]


class Finding(NamedTuple):
    line: int
    noun: str


class Token(NamedTuple):
    text: str
    line: int


class Mention(NamedTuple):
    noun: str
    line: int
    first: int
    last: int
    back_reference: bool


def _is_word(tok: str) -> bool:
    return tok[0].isalpha()


def tokenize_line(text: str, spans: List[Tuple[int, int, bool]],
                  number: int) -> List[Token]:
    """Words, punctuation and math markers of one masked line."""
    pieces: List[str] = []
    last = 0
    for start, end, display in spans:
        delimiter = 2 if display else 1
        pieces.append(text[last:max(start - delimiter, last)])
        pieces.append(f" {DISPLAY if display else MATH} ")
        last = end + delimiter
    pieces.append(text[last:])
    return [Token(m.group(0), number) for m in TOKEN_RE.finditer("".join(pieces))]


def find_nouns(words: List[str]) -> List[Tuple[str, int, int]]:
    """``(name, first, last)`` for each quantity noun, longest match first."""
    lowered = [w.lower() for w in words]
    found: List[Tuple[str, int, int]] = []
    i = 0
    while i < len(words):
        hit = None
        for size in range(MAX_NOUN_WORDS, 0, -1):
            key = tuple(lowered[i:i + size])
            if len(key) == size and key in NOUNS:
                hit = (NOUNS[key], i, i + size - 1)
                break
        if hit is None:
            i += 1
            continue
        found.append(hit)
        i = hit[2] + 1
    return found


def _determiner(lowered: List[str], words: List[str], first: int) -> Optional[str]:
    for j in range(first - 1, max(first - 4, -1), -1):
        if not _is_word(words[j]):
            return None
        if lowered[j] in DETERMINERS or lowered[j] in BACK_REFERENCES:
            return lowered[j]
    return None


def _math_follows(words: List[str], k: int) -> bool:
    """Inline math at ``k``, after an optional comma or opening parenthesis."""
    if k < len(words) and words[k] in (",", "("):
        k += 1
    return k < len(words) and words[k] == MATH


def _math_precedes(words: List[str], lowered: List[str], first: int,
                   det: str) -> bool:
    """``$X$ is the noun`` or ``$X$, the noun``: the symbol comes first."""
    j = first - 1
    while j >= 0 and lowered[j] != det:
        j -= 1
    j -= 1
    if j >= 0 and (lowered[j] in COPULAS or words[j] == ","):
        j -= 1
    return j >= 0 and words[j] == MATH


def _object_status(words: List[str], lowered: List[str], k: int,
                   starts: Dict[int, int]) -> Status:
    """Pairing of a noun through the ``of`` phrase that starts at token ``k``."""
    if k < len(words) and words[k] == MATH:
        return True
    for j in range(k, min(k + 5, len(words))):
        if not _is_word(words[j]):
            return False
        if j in starts:
            return starts[j]
        if lowered[j] in PREPOSITIONS or lowered[j] == "of":
            return False
        if j + 1 < len(words) and words[j + 1] == MATH:
            return True
    return False


def _argument_status(words: List[str], k: int) -> bool:
    """``at $x$, $\\hat y(x)$``: a symbol in apposition after the argument."""
    for j in range(k, min(k + 4, len(words))):
        if words[j] == MATH:
            return j + 1 < len(words) and words[j + 1] in (",", "(") \
                and _math_follows(words, j + 1)
        if not _is_word(words[j]):
            return False
    return False


def analyze_div(tokens: List[Token]) -> List[Tuple[Mention, Status]]:
    """Each head-noun mention in a div, with its pairing status."""
    words = [t.text for t in tokens]
    lowered = [w.lower() for w in words]
    nouns = find_nouns(words)
    starts: Dict[int, int] = {}
    heads: List[Tuple[str, int, int, str]] = []
    for name, first, last in nouns:
        det = _determiner(lowered, words, first)
        if det is None:
            continue
        nxt = words[last + 1] if last + 1 < len(words) else "."
        if _is_word(nxt) and nxt.lower() not in FUNCTION_WORDS:
            continue  # a modifier, as in "the mean function"
        start = first - 1
        while start >= 0 and lowered[start] != det:
            start -= 1
        starts[start] = last
        heads.append((name, first, last, det))
    out: List[Tuple[Mention, Status]] = []
    for name, first, last, det in heads:
        k = last + 1
        status: Status = False
        if _math_follows(words, k) or _math_precedes(words, lowered, first, det) \
                or (k < len(words) and lowered[k] in COPULAS
                    and _math_follows(words, k + 1)):
            status = True
        elif k < len(words) and lowered[k] == "of":
            status = _object_status(words, lowered, k + 1, starts)
        elif k < len(words) and lowered[k] in PREPOSITIONS:
            status = _argument_status(words, k + 1)
        mention = Mention(name, tokens[last].line, first, last,
                          det in BACK_REFERENCES)
        out.append((mention, status))
    return out


def resolve(mentions: List[Tuple[Mention, Status]]) -> List[Finding]:
    """Findings for a div: each noun never paired, at its first mention."""
    by_last = {m.last: (m, s) for m, s in mentions}
    paired: Set[int] = {m.last for m, s in mentions if s is True}
    paired_nouns = {by_last[i][0].noun for i in paired}
    changed = True
    while changed:
        changed = False
        for mention, status in mentions:
            if mention.last in paired or isinstance(status, bool):
                continue
            inner = by_last.get(status)
            if inner is None:
                continue
            inner_mention = inner[0]
            if inner_mention.last in paired or (
                    inner_mention.back_reference
                    and inner_mention.noun in paired_nouns):
                paired.add(mention.last)
                paired_nouns.add(mention.noun)
                changed = True
    findings: List[Finding] = []
    reported: Set[str] = set()
    for mention, _status in mentions:
        if mention.back_reference or mention.noun in paired_nouns \
                or mention.noun in reported:
            continue
        reported.add(mention.noun)
        findings.append(Finding(mention.line, mention.noun))
    return findings


def _wanted(attrs: str, prefixes: List[str]) -> bool:
    return any("-" in i and i.split("-", 1)[0] in prefixes
               for i in ID_RE.findall(attrs))


def _typed_spans(masked: str, spans: List[Tuple[int, int]],
                 was_display: bool) -> List[Tuple[int, int, bool]]:
    typed = []
    for start, end in spans:
        display = (start == 0 and was_display) or masked[max(start - 2, 0):start] == "$$"
        typed.append((start, end, display))
    return typed


def scan_file(lines: List[str], prefixes: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    found: List[Finding] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_display = False
    in_front = bool(lines) and lines[0].strip() == "---"
    # (colon count, the examined div's own tokens, or None for another div);
    # a nested examined div keeps its own tokens, so a symbol in one div
    # never pairs a noun in another
    stack: List[Tuple[int, Optional[List[Token]]]] = []
    allowed: Set[int] = set()
    for number, raw in enumerate(lines, 1):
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
        if ALLOW_RE.search(raw) or (number > 1 and ALLOW_RE.search(lines[number - 2])):
            allowed.add(number)
        tokens = next((t for _, t in reversed(stack) if t is not None), None)
        if not in_display and not in_comment:
            opened = DIV_OPEN_RE.match(raw)
            closed = DIV_CLOSE_RE.match(raw)
            bare = DIV_OPEN_BARE_RE.match(raw)
            if opened or (closed and stack) or bare:
                # a comment opened on a fence line still runs on
                _, in_comment = mdmask.mask_markdown_line(raw, in_comment)
            if opened:
                wanted = _wanted(opened.group(2), prefixes)
                stack.append((len(opened.group(1)), [] if wanted else None))
                continue
            if closed and stack:
                _, own = stack.pop()
                if own is not None:
                    found.extend(f for f in resolve(analyze_div(own))
                                 if f.line not in allowed)
                continue
            if bare:
                stack.append((len(bare.group(1)), None))
                continue
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        masked = LINK_RE.sub(r"\1", masked)
        was_display = in_display
        spans, in_display = mdmask.math_spans(masked, in_display)
        if tokens is None:
            continue
        stripped = masked.lstrip()
        if not stripped or stripped.startswith(">"):
            tokens.append(Token(".", number))  # a break ends a phrase
            continue
        if stripped.startswith("#"):
            tokens.append(Token(".", number))  # a div title: judged by a reviewer
            continue
        tokens.extend(tokenize_line(masked, _typed_spans(masked, spans, was_display),
                                    number))
    return found, len(lines)


def format_message(noun: str) -> str:
    return (f"'{noun}' is named in prose with no symbol in this div. Write its "
            f"symbol right after the name, as in 'the fitted model $\\hat{{f}}$' "
            f"or 'the prediction $\\hat{{y}}(x)$ of the fitted model at $x$'; an "
            f"argument such as 'at $x$' names the input, not the quantity (psw, "
            f"'Pair each technical term with its mathematical symbol'). For a "
            f"passage that discusses the word itself, add "
            f"<!-- check-prose-symbols: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def _wanted_lines(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
                  whole_tree: bool) -> Optional[Dict[str, Optional[Set[int]]]]:
    """Files to read and, unless whole-tree, the added lines in each."""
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
              whole_tree: bool, prefixes: List[str]) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    wanted = _wanted_lines(base_ref, globs, ignores, whole_tree)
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
        for finding in scan_file(content, prefixes)[0]:
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CPSY_BASE_REF", "").strip()
    globs = os.environ.get("CPSY_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CPSY_PATHS_IGNORE", "")))
    prefixes = (os.environ.get("CPSY_PREFIXES", DEFAULT_PREFIXES).split()
                or DEFAULT_PREFIXES.split())
    fail = diffscope.env_flag("CPSY_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CPSY_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, prefixes)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the prose-symbols check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every unpaired name the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"for quantities named without a symbol in {', '.join(prefixes)} divs "
          f"(scope: {scope}).")
    if not report.findings:
        print("No quantity named without its symbol.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::"
              f"{format_message(finding.noun)}")
    print(f"\n{len(report.findings)} quantity name(s) without a symbol.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
