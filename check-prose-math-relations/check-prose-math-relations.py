#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a sentence whose relation word disagrees with the display it introduces.

Ezra asked (2026-12-02, in the lds project) why Morrison-Lab/lds's
``thm-bayes-rule-classifier`` said the posterior "is proportional to" the prior
times the class density while its display showed an equality, and whether a
check should catch that kind of mismatch. The rule is psw's "Match the prose to
the math": the relation a sentence names is the relation its display shows.

What is checked, in ``.qmd``, ``.md`` and ``.Rmd`` files: the sentence that
introduces each ``$$ ... $$`` display, meaning the last sentence of the
paragraph just before it, when that paragraph does not end with a full stop,
question mark or exclamation mark (so the display is part of the sentence).
Each relation phrase in that sentence needs one of its symbols:

- "proportional to" needs ``\propto``;
- "approximately", "approximates", "is approximated by" need ``\approx``,
  ``\simeq``, ``\sim``, ``\doteq`` or ``\asymp``;
- "at most", "no more than", "less than or equal to", "bounded above by"
  need ``\le`` or ``<``;
- "at least", "no less than", "greater than or equal to", "bounded below by"
  need ``\ge`` or ``>``;
- "less than", "smaller than", "lower than" need ``<``;
- "greater than", "larger than", "more than", "exceeds" need ``>``;
- "equals", "is equal to", "is exactly" need ``=`` (or ``\eqdef``,
  ``\equiv``, ``\coloneqq``), and are flagged only when the display shows an
  approximation, a proportionality or an inequality instead.

A phrase passes when the display, or the sentence's own inline math, holds one
of its symbols. A phrase with "not", "never", "no" or the like in the three
words before it passes, as does a counting phrase ("at least one",
"more than two", "at most $k$ of"), whose number is the relation's other side.

Not checked: code fences and code spans, HTML comments, YAML front matter,
and a display whose sentence or display lines carry, or follow,
``<!-- check-prose-math-relations: allow: <reason> -->``. The reason is
required.

Diff-scoped, skip-not-fall-back and moved lines exempt, in the model of
check-double-inequalities, but warn-only by default while its false-positive
rate is measured. A finding is in scope when a PR adds any line of the
sentence or the display. Env vars use the ``CPMR_`` prefix:
  CPMR_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CPMR_GLOBS        Space-separated git pathspecs.
  CPMR_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CPMR_FAIL         "true" => fail on a finding (default "false").
  CPMR_WHOLE_TREE   "true" => scan every tracked matching file in full.
  CPMR_MACROS_FILE  The shared macros file (default latex-macros/macros.qmd).
                    A macro whose body is one relation symbol (``\dsim``,
                    ``\eqdef``) counts as that symbol. Empty => none.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.Rmd *.md"
DEFAULT_MACROS_FILE = "latex-macros/macros.qmd"
_DEFAULT_FAIL = False

ALLOW_RE = re.compile(r"<!--\s*check-prose-math-relations:\s*allow:\s*\S[^>]*?-->")

# A command name ends where its letters do, so \le does not match \left.
_END = r"(?![a-zA-Z])"


def _commands(*names: str) -> str:
    return "|".join(re.escape("\\" + n) + _END for n in names)


_LE = _commands("le", "leq", "leqslant", "preceq") + "|≤"
_GE = _commands("ge", "geq", "geqslant", "succeq") + "|≥"
_LT = "<|" + _commands("lt", "ll", "prec")
_GT = ">|" + _commands("gt", "gg", "succ")
_APPROX = _commands("approx", "simeq", "sim", "doteq", "thickapprox", "asymp",
                    "approxeq") + "|≈"
_PROP = _commands("propto", "varpropto") + "|∝"
_EQ = r"(?<![<>!\\:])=(?!=)|" + _commands("eqdef", "equiv", "coloneqq", "defeq",
                                          "triangleq", "eqqcolon")


class Relation(NamedTuple):
    name: str
    phrase: "re.Pattern[str]"
    symbols: "re.Pattern[str]"
    says: str  # how the message names the wanted symbol


# A number, a count word or an inline math span followed by a count noun after
# the phrase makes it a count ("at least two classes"), not a relation.
_COUNT = (r"(?!\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|once|twice|"
          r"half|a\s+few|several|some|a\s+(?:handful|fraction|third|quarter)|\d|"
          "" r"\s+(?:of|nonzero|non-zero|distinct|different|times|steps|"
          r"iterations|observations|points|samples|classes|features|elements|"
          r"values|terms|roots|zeros|entries|rows|columns|nodes|edges|parameters|"
          r"neighbors|clusters|components|layers|units)\b))")

RELATIONS = [
    Relation("proportional",
             re.compile(r"\bproportional(?:ly)?\s+to\b|∝", re.I),
             re.compile(_PROP), r"\propto"),
    Relation("approximately",
             re.compile(r"\bapproximately\b|\bapproximates\b|\bis\s+approximated\s+by\b",
                        re.I),
             re.compile(_APPROX), r"\approx"),
    # Direction is not checked: "each term is at least the one before it"
    # rightly introduces a_n \le a_{n+1}, with the sides swapped.
    Relation("inequality",
             re.compile(r"\b(?:at\s+most|at\s+least|"
                        r"no\s+(?:more|greater|larger|bigger|less|smaller|fewer|lower)\s+than|"
                        r"(?:less|greater)\s+than\s+or\s+equal\s+to|"
                        r"bounded\s+(?:above|below)\s+by)\b" + _COUNT, re.I),
             re.compile("|".join([_LE, _GE, _LT, _GT])), r"\le or \ge"),
    Relation("strict inequality",
             re.compile(r"\b(?<!no\s)(?:less|smaller|lower|greater|larger|more|bigger|higher)"
                        r"\s+than\b(?!\s+or\s+equal)" + _COUNT + r"|\bexceeds\b", re.I),
             re.compile(_LT + "|" + _GT), "< or >"),
]
# Every symbol a family accepts: a display holding none of them states no
# relation, so the relation is the sentence's ("is at most $$ \tfrac14 $$").
ANY_RELATION = re.compile("|".join([_PROP, _APPROX, _LE, _GE, _LT, _GT, _EQ]))
# A phrase followed at once by inline math, a number or a dollar amount has
# its other side in the prose ("degree at most $d$", "more than \$250,000").
COMPLETED_RE = re.compile("\\s*(?:\uE000|\\d|\\\\\\$|\\$)")
# A clause ends at a comma, semicolon or colon followed by more text, or
# before "so", "hence", "thus", "then" or "therefore".
CLAUSE_END_RE = re.compile(r"[,;:]\s+(?=\S)|\s(?=(?:so|hence|thus|then|therefore)\b)",
                           re.I)
BOLD_RE = re.compile(r"\*\*.+?\*\*|__.+?__")
# "the amount by which A exceeds B", "larger than B by": the display is the
# difference, not the comparison.
DIFFERENCE_RE = re.compile(r"\bby\s+(?:which|how\s+much)\b|\bthan\b.*\bby\s*:?\s*$", re.I)

EQUALS = re.compile(r"\b(?:equals|is\s+equal\s+to|is\s+exactly)\b", re.I)
EQ_SYMBOLS = re.compile(_EQ)
NOT_EQ_SYMBOLS = re.compile("|".join([_APPROX, _PROP, _LE, _GE, _LT, _GT]))
NEGATION = re.compile(r"not|never|no|nor|cannot|neither|isn't|aren't|doesn't",
                      re.I)

TERMINAL_RE = re.compile(r"[.?!][\"')\]*_]*\s*$")
# A sentence ends at a full stop, question mark or exclamation mark followed
# by space and a capital, a link, a citation, a crossref or a math span.
SENTENCE_END_RE = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?<!\bcf)"
                             "[.?!][\"')\\]*_]*\\s+(?=[A-Z\\[@*_\"(])")
LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
# A line that starts a block of its own: a div fence, heading, shortcode,
# table row, list item, or blockquote ends the paragraph above it.
BLOCK_START_RE = re.compile(r"^\s*(?::::|#{1,6}\s|\{\{<|\||>)")
MATH_MARK = ""  # stands for an inline math span in the prose


class Finding(NamedTuple):
    line: int        # the display's opening line
    first: int       # first line of the introducing sentence
    last: int        # the display's closing line
    relation: str
    phrase: str
    wanted: str


class Display(NamedTuple):
    start: int  # 1-based line numbers
    end: int
    body: str


def mask(lines: List[str]) -> List[str]:
    """Each line with fences, front matter, comments and code spans blanked."""
    out: List[str] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_front = bool(lines) and lines[0].strip() == "---"
    for number, raw in enumerate(lines, 1):
        raw = raw.rstrip("\n")
        if in_front:
            if number > 1 and raw.strip() in ("---", "..."):
                in_front = False
            out.append("")
            continue
        m = mdmask.FENCE_RE.match(raw)
        if fence is None and m and not in_comment:
            fence = (m.group(1)[0], len(m.group(1)))
            out.append("")
            continue
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and not m.group(2):
                fence = None
            out.append("")
            continue
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        out.append(masked)
    return out


def segments(masked: List[str]) -> Tuple[List[str], List[List[str]], List[Display]]:
    """Split masked lines into prose, inline math, and display math.

    ``prose[i]`` is line ``i + 1`` with each inline span replaced by
    ``MATH_MARK`` and display math left out, ``inline[i]`` holds that line's
    inline spans, and the displays carry their line range and body. A
    backslash escapes the next character, and an inline span ends with its
    line, as in ``mdmask.math_spans``.
    """
    prose: List[List[str]] = [[] for _ in masked]
    inline: List[List[str]] = [[] for _ in masked]
    displays: List[Display] = []
    state = None  # None, "inline" or "display"
    buf: List[str] = []
    opened = 0
    for idx, line in enumerate(masked):
        pos, n = 0, len(line)
        while pos < n:
            ch = line[pos]
            if ch == "\\":
                (buf if state else prose[idx]).append(line[pos:pos + 2])
                pos += 2
                continue
            if ch == "$":
                double = line.startswith("$$", pos)
                if state is None:
                    state = "display" if double else "inline"
                    opened, buf = idx + 1, []
                    if state == "inline":
                        prose[idx].append(MATH_MARK)
                elif state == "display" and double:
                    displays.append(Display(opened, idx + 1, "".join(buf)))
                    state = None
                elif state == "inline":
                    inline[idx].append("".join(buf))
                    state = None
                    pos += 1
                    continue
                pos += 2 if double else 1
                continue
            (buf if state else prose[idx]).append(ch)
            pos += 1
        if state == "inline":
            inline[idx].append("".join(buf))
            state = None
        elif state == "display":
            buf.append("\n")
    return ["".join(p) for p in prose], inline, displays


def intro_sentence(prose: List[str], inline: List[List[str]],
                   displays: List[Display], display: Display
                   ) -> Optional[Tuple[int, str, List[str]]]:
    """``(first line, sentence, its inline math)`` of the sentence before a display.

    None when the paragraph before the display ends a sentence, or there is no
    paragraph (a heading, a div fence or another display comes first).
    """
    inside = {n for d in displays for n in range(d.start, d.end + 1)
              if not (n == d.start and prose[n - 1].strip())}
    taken: List[int] = []
    n = display.start
    if prose[n - 1].strip():
        taken.append(n)  # text on the line before the opening $$
    n -= 1
    if not taken:
        while n >= 1 and n not in inside and not prose[n - 1].strip():
            n -= 1
    while n >= 1 and n not in inside and prose[n - 1].strip():
        if BLOCK_START_RE.match(prose[n - 1]) and not prose[n - 1].lstrip().startswith(("- ", "* ")):
            break
        taken.append(n)
        if re.match(r"^\s*(?:[-*+]|\d+[.)])\s", prose[n - 1]):
            break  # a list item is its own paragraph
        n -= 1
    if not taken:
        return None
    taken.sort()
    pieces = [LINK_RE.sub(r"\1", prose[i - 1].strip()) for i in taken]
    text = " ".join(pieces)
    if not text.strip() or TERMINAL_RE.search(text):
        return None
    cuts = [m.end() for m in SENTENCE_END_RE.finditer(text)]
    start = cuts[-1] if cuts else 0
    sentence = text[start:]
    maths = [m for i in taken for m in inline[i - 1]]
    maths = maths[text[:start].count(MATH_MARK):]
    first, consumed = taken[0], 0
    for i, piece in zip(taken, pieces):
        consumed += len(piece) + 1
        if consumed > start:
            first = i
            break
    return first, sentence, maths


def _negated(sentence: str, start: int) -> bool:
    words = re.findall(r"[\w']+", sentence[:start])[-3:]
    return any(NEGATION.fullmatch(w) for w in words)


def last_clause(sentence: str) -> str:
    """The clause of ``sentence`` that runs into the display after it."""
    cuts = [m.end() for m in CLAUSE_END_RE.finditer(sentence)]
    return sentence[cuts[-1]:] if cuts else sentence


def _live(pattern: "re.Pattern[str]", clause: str) -> List["re.Match[str]"]:
    """The matches of ``pattern`` that make a claim about the display."""
    if DIFFERENCE_RE.search(clause):
        return []
    bold = [m.span() for m in BOLD_RE.finditer(clause)]
    return [m for m in pattern.finditer(clause)
            if not _negated(clause, m.start())
            and not COMPLETED_RE.match(clause, m.end())
            and not any(a <= m.start() < b for a, b in bold)]


def check_sentence(sentence: str, maths: List[str], body: str) -> List[Tuple[str, str, str]]:
    """``(relation, phrase, wanted symbol)`` for each mismatch in one sentence."""
    return relation_mismatches(last_clause(sentence), maths, body)


def relation_mismatches(clause: str, maths: List[str], body: str) -> List[Tuple[str, str, str]]:
    """The test a sentence's last clause and a result title share.

    ``body`` is the display math; ``maths`` is the inline math beside it.
    """
    if not ANY_RELATION.search(body):
        return []
    found: List[Tuple[str, str, str]] = []
    shown = body + " " + " ".join(maths)
    for rel in RELATIONS:
        hits = _live(rel.phrase, clause)
        if hits and not rel.symbols.search(shown):
            found.append((rel.name, " ".join(hits[0].group(0).split()), rel.says))
    hits = _live(EQUALS, clause)
    if hits and not EQ_SYMBOLS.search(shown) and NOT_EQ_SYMBOLS.search(body):
        found.append(("equals", " ".join(hits[0].group(0).split()), "="))
    return found


DIV_OPEN_RE = re.compile(r"^\s*(:{3,})\s*\{\s*#(?:thm|lem|cor|prp|def)-[^\s}]*([^}]*)\}")
DIV_CLOSE_RE = re.compile(r"^\s*(:{3,})\s*$")
HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*?)\s*(?:\{[^}]*\})?\s*$")
TITLE_ATTR_RE = re.compile(r"""\btitle\s*=\s*(["'])(.*?)\1""")


def result_titles(lines: List[str], masked: List[str]):
    """``(title line, title, first line, last line)`` of each result div."""
    out = []
    for i, line in enumerate(masked):
        m = DIV_OPEN_RE.match(line)
        if not m:
            continue
        depth = len(m.group(1))
        end = len(masked)
        for j in range(i + 1, len(masked)):
            close = DIV_CLOSE_RE.match(masked[j])
            if close and len(close.group(1)) >= depth:
                end = j + 1
                break
        attr = TITLE_ATTR_RE.search(m.group(2))
        if attr:
            out.append((i + 1, attr.group(2), i + 1, end))
            continue
        for j in range(i + 1, end):
            if masked[j].strip():
                head = HEADING_RE.match(masked[j])
                if head:
                    out.append((j + 1, head.group(1), i + 1, end))
                break
    return out


def check_titles(lines: List[str], masked: List[str], prose: List[str],
                 inline: List[List[str]], displays: List[Display]) -> List[Finding]:
    """A result title naming a relation that none of the div's math shows."""
    found: List[Finding] = []
    for title_line, title, first, last in result_titles(lines, masked):
        if any(ALLOW_RE.search(lines[i - 1])
               for i in range(max(1, first - 1), title_line + 1)):
            continue
        bodies = [d.body for d in displays if first <= d.start <= last]
        if not bodies:
            continue
        maths = [m for i in range(first, last + 1) for m in inline[i - 1]]
        title_text = title.replace("$", MATH_MARK)
        for _, phrase, says in relation_mismatches(title_text, maths, " ".join(bodies)):
            found.append(Finding(title_line, title_line, title_line, "title", phrase, says))
    return found


MACRO_DEF_RE = re.compile(
    r"\\(?:def\s*\\([a-zA-Z]+|.)\s*(?:#1)?|(?:provide|new|renew)command\s*\{?\\([a-zA-Z]+|.)\}?"
    r"(?:\s*\[1\])?)\s*\{")
_DECORATION_RE = re.compile(r"\\text\{[^{}]*\}|\\(?:stackrel|overset|underset|dot|mathrel"
                            r"|quad|qquad|[ ,;:!])(?![a-zA-Z])|_\{[^{}]*\}|_\\?[a-zA-Z]+|#1|[{}\s]")
_ONE_RELATION_RE = re.compile("(?:" + "|".join([_PROP, _APPROX, _LE, _GE, _LT, _GT, _EQ]) + ")$")


def _braced(text: str, start: int) -> Optional[str]:
    """The text of the brace group that opens just before ``start``."""
    depth, pos = 1, start
    while pos < len(text):
        if text[pos] == "\\":
            pos += 2
            continue
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                return text[start:pos]
        pos += 1
    return None


def relation_macros(path: str) -> Dict[str, str]:
    """Macros whose body is one relation symbol, mapped to that symbol.

    ``\\dsim`` (``\\ \\dot{\\sim} \\``) maps to ``\\sim`` and ``\\eqdef``
    (``\\stackrel{\\text{def}}{=}``) to ``=``, so a display written with the
    shared macros shows its relation. Empty when the file cannot be read.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}
    table: Dict[str, str] = {}
    for m in MACRO_DEF_RE.finditer(text):
        name = m.group(1) or m.group(2)
        body = _braced(text, m.end())
        if body is None:
            continue
        core = _DECORATION_RE.sub("", body)
        if core and _ONE_RELATION_RE.match(core):
            table["\\" + name] = core
        elif core in table:  # an alias, such as \simiid for \siid
            table["\\" + name] = table[core]
    return table


def expand_relations(text: str, table: Dict[str, str]) -> str:
    """``text`` with each relation macro of ``table`` replaced by its symbol."""
    if not table:
        return text
    names = sorted(table, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(n) + (_END if n[-1].isalpha() else "")
                                  for n in names))
    return pattern.sub(lambda m: " " + table[m.group(0)] + " ", text)


def scan_file(lines: List[str], macros: Optional[Dict[str, str]] = None
              ) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    masked = mask(lines)
    prose, inline, displays = segments(masked)
    table = macros or {}
    inline = [[expand_relations(m, table) for m in row] for row in inline]
    displays = [d._replace(body=expand_relations(d.body, table)) for d in displays]
    found: List[Finding] = check_titles(lines, masked, prose, inline, displays)
    for display in displays:
        intro = intro_sentence(prose, inline, displays, display)
        if intro is None:
            continue
        first, sentence, maths = intro
        if any(ALLOW_RE.search(lines[i - 1])
               for i in range(max(1, first - 1), display.end + 1)):
            continue
        for relation, phrase, wanted in check_sentence(sentence, maths, display.body):
            found.append(Finding(display.start, first, display.end,
                                 relation, phrase, wanted))
    return found, len(lines)


def format_message(finding: Finding) -> str:
    if finding.relation == "title":
        return (f"The title says '{finding.phrase}', but none of the div's math "
                f"shows {finding.wanted}: show that relation, or retitle the div "
                f"with the relation its math shows (psw: Make the prose say what the formula says).")
    if finding.relation == "equals":
        return (f"The sentence says '{finding.phrase}', but the display it "
                f"introduces shows no equality: name the relation the display "
                f"shows, or show the equality (psw: Make the prose say what the formula says).")
    return (f"The sentence says '{finding.phrase}', but neither the display it "
            f"introduces nor the sentence's own math shows {finding.wanted}: "
            f"show that relation, or reword the prose to name the relation the "
            f"display shows (psw: Make the prose say what the formula says).")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores, whole_tree: bool,
              macros: Optional[Dict[str, str]] = None) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, 0, True)
        for rel in paths:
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

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for finding in scan_file(content, macros)[0]:
            span = range(finding.first, finding.last + 1)
            if keep is None or any(n in keep for n in span):
                findings.append((rel, finding))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CPMR_BASE_REF", "").strip()
    globs = os.environ.get("CPMR_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CPMR_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CPMR_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CPMR_WHOLE_TREE", False)
    macros_file = os.environ.get("CPMR_MACROS_FILE", DEFAULT_MACROS_FILE).strip()
    macros = relation_macros(macros_file) if macros_file else {}
    if macros_file and not macros:
        print(f"Read no relation macros from '{macros_file}': a display that "
              f"writes its relation with a macro (\\dsim, \\eqdef) is read "
              f"as showing none.")

    report = run_check(base_ref, globs, ignores, whole_tree, macros)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the prose-math relation check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every mismatch the repository already has).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) for "
          f"prose naming a relation its display does not show (scope: {scope}).")
    if not report.findings:
        print("No prose-math relation mismatches.")
        return 0
    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::{format_message(finding)}")
    print(f"\n{len(report.findings)} prose-math relation mismatch(es).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
