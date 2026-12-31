#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a definition div that shows more than its defining equation.

The lab's rule (Ezra, 2026-10-29; psw ``chapters/defining-terms.qmd``): a
definition div holds only the equation that links the symbol of the defined term
to its definitional expression. An equality between expressions, or an
equivalence between concepts, is stated as a result (``#thm-``, ``#lem-``,
``#cor-`` or ``#prp-``) after the definition.

The check reads every ``#def-`` div and flags it when

- a display equation chains equalities: it has a defining operator (``:=``,
  ``\eqdef``, ``\coloneqq``, ``\triangleq``) followed by another top-level ``=``,
  or, with no defining operator, two or more top-level ``=``;
- the div displays more than one equation; or
- the prose says the defined concept is equivalent to something else
  ("equivalently", "in other words", "is equivalent to", "is the same as",
  "also written", "which equals"); or
- a display has no left-hand side: no relation symbol (``=``, a defining
  operator, an order relation, ``\in``, ``\sim``, ``\to``, ``:`` and the rest
  of ``RELATION_RE``) appears anywhere in its math, so it shows the definitional
  expression without the symbol it defines (Ezra, 2026-12-19, gha#2535).
  A relation inside brackets counts here, so ``\Prf{X = x}`` alone passes:
  the test errs toward passing.
  ``<!-- def-lhs-ok: reason -->`` in the div exempts this reason alone.

The left-hand side rule also covers a table's "Definition" or "Formula" column,
where a cell that is one formula with no relation symbol, such as
``$\hat{y} - y$``, names no symbol (Ezra, 2026-12-28, Morrison-Lab/sds#802).
A row passes when another of its cells is only math, since that cell shows the
symbol, or when the row holds ``<!-- def-lhs-ok: reason -->``.

It also points out a definition that displays no equation at all, because a
definition is stated both in prose and in a display equation (Ezra, 2026-12-08,
gha#2346; psw ``chapters/defining-terms.qmd``). This is a warning by default,
since some terms have no mathematical form: ``<!-- def-prose-ok: reason -->`` in
the div says so, and needs the reason. A definition with an ``include`` shortcode
is passed over, because the equation may be in the included file. A line that is
only moved, respelled or relinked does not bring a definition into this rule.

It also points out a definition that says what its term does before it names the
category of the term (Ezra, 2026-12-21 and 2026-12-29, gha#3185; psw
``defining-terms.qmd#define-by-what-it-is``): "a **truth table** has one row for each ..."
rather than "a **truth table** is a table that ...". The rule reads the sentence that
holds the first bold term, past any aside such as ", also called a **...**,", and
reports it when its first verb is one of ``ACTION_VERBS`` or ``NOUN_VERBS``. A sentence
with "is", "means", "if" or "when" before such a verb passes, and so does one with a
verb before the bold term, which defines a property or a relation, or with the
category before it ("the decision problem **CLIQUE** asks ..."). It cannot tell
whether the category is the right one, so a reviewer still reads it. This is a warning
by default; ``<!-- def-category-ok: reason -->`` in the div exempts it, and needs the
reason.

It also points out a definition whose right side is only another symbol, as in
``\Est{\balacc} \eqdef \Est{\TPR}_{\mathrm{macro}}`` (gha#3348). That makes the term a
second name for the other quantity: two synonyms belong in one definition, and any
other equality is a result. ``second_name.py`` says what counts as one symbol. This is
a warning by default; ``<!-- def-second-name-ok: reason -->`` in the div exempts it,
and needs the reason, such as shorthand notation.

A ``def-lhs-ok`` comment shows only in the source, so one that the pull request adds
must be named in the pull request's description, where its requester reads it
(gha#3252). The rule looks for the word ``def-lhs-ok`` there; whether the reason is
good is for a reviewer. With no description to read, as on a local run, it reports
nothing.

It cannot tell which side of a single ``a = b`` is the defined symbol, so a
definition that displays one equation between two expressions is not flagged.
A display with cases (``\begin{cases}``), or several defining equations that each
carry their own defining operator, is not flagged for its number of equations.
Equations separated by ``\quad`` or ``\qquad`` are read one at a time,
so a display that lists two defining equations, or an index range such as
``i = 1, \ldots, n``, is not a chain.
The check fails by default (gha#1479):
a whole-tree sample over lds, mds, pds, sds and psw found every sampled hit a real violation.
``<!-- def-equiv-ok: reason -->`` in the div exempts it.

A div is checked when the diff adds a line inside it, or always with
``DE_WHOLE_TREE=true``. A div that the diff moves whole is not checked.
No base-ref means the run is skipped.

Configuration (environment variables, set by the composite action):
  DE_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  DE_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  DE_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  DE_FAIL          "false" => warning annotations only; default "true".
  DE_WHOLE_TREE    "true" => check every definition div in the tree.
  DE_PROSE_ONLY    What a definition with no display equation gets: "warn"
                   (default) never fails the run, "fail" lets DE_FAIL decide,
                   "off" skips the rule.
  DE_CATEGORY      The same choices for a definition that says what its term does
                   and never names its category.
  DE_SECOND_NAME   The same choices for a definition whose right side is only
                   another symbol.
  DE_PR_BODY       The pull request body from the event, searched for
                   ``def-lhs-ok``. With PR_BODY_TOKEN set, the current body is
                   read instead.
"""

import importlib.util
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Container, Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import prbody  # noqa: E402

# Other checks load this script by its path, which does not put its directory here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import second_name  # noqa: E402

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
_DEFAULT_PROSE_ONLY = "warn"
_DEFAULT_CATEGORY = "warn"
_DEFAULT_SECOND_NAME = "warn"
_LEVELS = ("off", "warn", "fail")

ADVICE = (
    "write the defined symbol on the left of a bare expression "
    "(\\obsloss{i} = H(\\vp_i, \\vq_i), not H(\\vp_i, \\vq_i)), or add "
    "<!-- def-lhs-ok: reason --> when the display is not the defining equation; "
    "keep only the equation linking the defined symbol to its definitional "
    "expression in the definition, state the equality or equivalence as a "
    "#thm-, #lem-, #cor- or #prp- div after it, or add "
    "<!-- def-equiv-ok: reason --> to the definition"
)

# psw's rule: define an estimator that comes from a strategy by that strategy,
# and state its closed form as a result.
ESTIMATOR_RULE_URL = (
    "https://morrison-lab.github.io/psw/chapters/statistical-terms.html#introduce-an-estimator")

# Stands for a line that held only code or a comment. It is not blank, so
# check-def-title-synonyms reads no heading after it as its div's title.
HIDDEN = "\x00"
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ID_RE = re.compile(r"#(def-[A-Za-z0-9_-]+)")
QUOTED_RE = re.compile(r"\"[^\"]*\"|'[^']*'")
ALLOW_RE = re.compile(r"<!--\s*def-equiv-ok\b", re.IGNORECASE)
LHS_ALLOW_RE = re.compile(r"<!--\s*def-lhs-ok\b", re.IGNORECASE)
# The whole comment, or its first line when it runs on.
LHS_COMMENT_RE = re.compile(r"<!--\s*def-lhs-ok\b(?:(?!--!?>).)*", re.IGNORECASE)
PROSE_ALLOW_RE = re.compile(r"<!--\s*def-prose-ok:\s*(?!-->)\S", re.IGNORECASE)
INCLUDE_RE = re.compile(r"\{\{<\s*include\s")
# Pandoc's rule: no space inside the dollars, and no digit after the closing one.
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?=\S)[^$]*(?<=\S)\$(?!\d)")
# Any one of these in a display's math gives it a left-hand side. ``:`` covers
# a label such as ``H_0: ...``; ``\:`` is spacing, not a colon.
RELATION_RE = re.compile(
    r"=|<|>|(?<!\\):|\\(?:"
    r"eqdef|defeq|coloneqq|eqqcolon|triangleq|doteq|equiv|approx|simeq|cong|asymp|propto|"
    r"le|ge|leq|geq|lt|gt|leqslant|geqslant|ll|gg|ne|neq|prec|succ|preceq|succeq|"
    r"in|notin|ni|subset|subseteq|supset|supseteq|subsetneq|supsetneq|"
    r"sim|dsim|iid|siid|simiid|sciid|simind|distiid|perp|indep|models|vdash|mid|"
    r"to|mapsto|colon|iff|implies|Leftrightarrow|Rightarrow|Longrightarrow|"
    r"rightarrow|longrightarrow|leftarrow|xrightarrow|downarrow|uparrow|nearrow|searrow"
    r")(?![A-Za-z])")
DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
# One pattern for all, so an environment inside another is not a second display.
# Pandoc reads ``\[`` as a literal bracket, so it opens no display.
TEX_DISPLAY_RE = re.compile(
    r"\\begin\{(aligned|(?:align|alignat|displaymath|eqnarray|equation|flalign|"
    r"gather|multline)\*?)\}(.+?)\\end\{\1\}|\\ba\b(.+?)\\ea\b",
    re.DOTALL)
CASES_RE = re.compile(r"\\begin\{cases\}.*?\\end\{cases\}", re.DOTALL)
QQUAD_RE = re.compile(r"\\q?quad")
TEXT_RE = re.compile(r"\\(?:text|textrm|mathrm|operatorname)\{[^{}]*\}")
LABEL_RE = re.compile(r"\{#eq-[^}]*\}")
DEFINER_RE = re.compile(r":=|\\eqdef\b|\\coloneqq\b|\\triangleq\b|\\doteq\b")
# A pipe table's delimiter row, and the headers of a column that states definitions.
TABLE_RULE_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
FORMULA_HEADER_RE = re.compile(r"^[*_]*(?:definition|formula)s?[*_]*$", re.IGNORECASE)
CELL_RE = re.compile(r"(?:\$[^$]*\$|\\.|[^|\\$]|\$)*")
EQUIV_RE = re.compile(
    r"\b(?:equivalently|in\s+other\s+words|is\s+equivalent\s+to|is\s+the\s+same\s+as|"
    r"also\s+written|which\s+(?:equals|is\s+equal\s+to))\b", re.IGNORECASE)
OPEN, CLOSE = "([{", ")]}"

CATEGORY_ALLOW_RE = re.compile(r"<!--\s*def-category-ok:\s*(?!-->)\S", re.IGNORECASE)
BOLD_RE = re.compile(r"\*\*[^*]+\*\*")
# Stands for math and code in a masked sentence: a word that is not a verb.
OBJECT = "\x01"
# What a term does. No word here is also a common plural noun. "Holds" and "occurs"
# are left out: "positivity holds when ..." states the condition that the term names.
ACTION_VERBS = (
    "allows|applies|asks|assigns|assumes|begins|breaks|builds|chooses|combines|"
    "compares|computes|connects|consists|contains|converts|describes|divides|draws|"
    "expresses|extends|fits|follows|gives|has|helps|joins|makes|moves|"
    "picks|predicts|produces|proves|provides|quantifies|reaches|removes|replaces|"
    "represents|requires|says|sends|shows|starts|summarizes|takes|tells|"
    "transforms|tries|turns|uses|writes")
# These are also plural nouns ("the counts of ..."), so each needs an object after it
# and no article, number or preposition before it.
NOUN_VERBS = (
    "changes|counts|estimates|finds|lists|maps|measures|names|returns|sets|splits|"
    "states|tests|updates|works")
# Words that show the sentence states a category, a condition or a clause first.
CATEGORY_WORDS = (
    "is|are|was|were|be|means|denotes|equals|refers|if|when|where|that|which|whose|who|"
    "whenever|provided")
VERB_RE = re.compile(
    rf"\b(?:(?P<category>{CATEGORY_WORDS})|(?P<action>{ACTION_VERBS})|"
    rf"(?P<noun>{NOUN_VERBS}))\b", re.IGNORECASE)
OBJECT_AFTER_RE = re.compile(
    rf"\s+(?:{OBJECT}|(?:a|an|the|each|every|its|their|one|two|all|both|how|what|whether|"
    r"which|that|out)\b)", re.IGNORECASE)
NOUN_BEFORE_RE = re.compile(
    rf"(?:{OBJECT}|\b(?:a|an|the|its|their|these|those|two|three|all|both|some|many|of|"
    r"for|from|in|to|and|or|between|with|by|on))\s+$", re.IGNORECASE)
SENTENCE_END_RE = re.compile(r"[.:!?](?=\s)|\n[ \t]*\n")
# ", also called a **...**," and ", written $...$," sit between a term and its verb.
ASIDE_RE = re.compile(
    r"\s*,\s*(?:also\s+|or\s+|sometimes\s+|often\s+)*"
    r"(?:called|known|named|written|abbreviated|denoted|or)\b[^,]*,", re.IGNORECASE)
# "The decision problem **CLIQUE** asks" names the category before the term.
CATEGORY_BEFORE_RE = re.compile(
    r"\s*(?:the|an?)\s+(?:[a-z-]+\s+){0,2}(?!(?:at|by|for|from|in|of|on|to|with)\s)"
    r"[a-z-]+\s+", re.IGNORECASE)
HEADING_RE = re.compile(r"^\s*#.*$", re.MULTILINE)
# A link target, a citation group, a cross-reference and an attribute block are not prose.
NOT_PROSE_RE = re.compile(r"\]\([^)]*\)|\[[^\]]*@[^\]]*\]|(?<!\w)@[\w:.-]+|\{[#.][^}]*\}")


SECOND_NAME_ALLOW_RE = re.compile(
    r"<!--\s*def-second-name-ok:\s*(?!-->)\S", re.IGNORECASE)


class Div(NamedTuple):
    ident: str
    start: int  # index into the file's lines
    end: int
    body: Tuple[str, ...]


class Finding(NamedTuple):
    path: str
    line: int
    message: str
    rule: str = ""  # "prose-only", "category" or "second-name", for the rules with a level of their own


def next_fence(fence: Optional[Tuple[str, int]],
               raw: str) -> Optional[Tuple[str, int]]:
    """The code fence open after this line: its character and length, or None.

    A fence closes on the same character, at least as long, with nothing after
    it, and a line of inline code (```` ```x``` ````) opens none.
    """
    m = FENCE_RE.match(raw)
    if not m:
        return fence
    char, length, rest = m.group(1)[0], len(m.group(1)), m.group(2)
    if fence is not None:
        closes = char == fence[0] and length >= fence[1] and not rest.strip()
        return None if closes else fence
    if char == "`" and "`" in rest:
        return None
    return char, length


def fence_end(lines: List[str], start: int, fence: Tuple[str, int]) -> Optional[int]:
    """Index of the line that closes ``fence``, opened at ``start``, or None."""
    for idx in range(start + 1, len(lines)):
        if not next_fence(fence, lines[idx]):
            return idx
    return None


def visible_lines(lines: List[str]) -> List[str]:
    """The lines, with code fences and HTML comments hidden.

    A fence or a ``<!--`` that nothing closes is plain text to Pandoc, so it
    hides no line after it.
    """
    out: List[str] = []
    last_close = max((i for i, raw in enumerate(lines) if "-->" in raw), default=-1)
    in_comment = False
    # The shortest fence of each character found unclosed. A later one at least as
    # long is unclosed too, so it needs no search to the end of the file.
    unclosed: Dict[str, int] = {}
    for idx, raw in enumerate(lines):
        if idx < len(out):  # inside a fence already hidden
            continue
        fence = None if in_comment else next_fence(None, raw)
        if fence and fence[1] < unclosed.get(fence[0], sys.maxsize):
            end = fence_end(lines, idx, fence)
            if end is not None:
                out += [HIDDEN] * (end + 1 - idx)
                continue
            unclosed[fence[0]] = fence[1]
        text, in_comment = mdmask.strip_comments(raw, in_comment)
        if in_comment and idx >= last_close:
            text, in_comment = raw, False
        out.append(HIDDEN if raw.strip() and not text.strip() else text)
    return out


def def_ident(attrs: str) -> Optional[str]:
    """The ``def-`` id in a div's attributes; one inside a quoted value is text."""
    found = ID_RE.search(QUOTED_RE.sub("", attrs))
    return found.group(1) if found else None


def find_divs(lines: List[str]) -> List[Div]:
    """Outermost divs with a ``def-`` id, outside code fences and comments.

    A div that nothing closes runs to the end of the file, as Pandoc reads it
    outside a list.
    """
    depth = 0
    cur: Optional[Tuple[int, str, int]] = None
    found: List[Div] = []
    for idx, text in enumerate(visible_lines(lines)):
        dm = DIV_RE.match(text)
        if not dm:
            continue
        if dm.group(2):
            ident = def_ident(dm.group(2))
            if cur is None and ident:
                cur = (idx, ident, depth)
            depth += 1
        elif depth > 0:
            depth -= 1
            if cur is not None and depth == cur[2]:
                found.append(Div(cur[1], cur[0], idx, tuple(lines[cur[0] + 1:idx])))
                cur = None
    if cur is not None:
        found.append(Div(cur[1], cur[0], len(lines) - 1, tuple(lines[cur[0] + 1:])))
    return found


def strip_fences(body: Tuple[str, ...]) -> str:
    """The body's text without its code fences and comments."""
    shown = [text for text in visible_lines(list(body)) if text != HIDDEN]
    return mdmask.replace_comments("\n".join(shown), bang=True)


def displays(text: str) -> List[str]:
    """The math of each display equation: ``$$...$$`` or a TeX display environment."""
    found = [m.group(1) for m in DISPLAY_RE.finditer(text)]
    rest = DISPLAY_RE.sub(" ", text)
    found += [m.group(2) or m.group(3) for m in TEX_DISPLAY_RE.finditer(rest)]
    return [LABEL_RE.sub("", d) for d in found]


def outside_displays(text: str) -> str:
    """The text with the display equations that ``displays`` reads taken out."""
    return TEX_DISPLAY_RE.sub(" ", DISPLAY_RE.sub(" ", text))


def top_level_equals(math: str) -> List[int]:
    """Indices of ``=`` signs outside brackets, ``\\text`` and cases."""
    math = CASES_RE.sub(" ", math)
    math = TEXT_RE.sub(lambda m: " " * len(m.group(0)), math)
    depth = 0
    hits: List[int] = []
    for i, c in enumerate(math):
        if i and math[i - 1] == "\\":
            # an escaped brace is a literal set or indicator brace: it still groups
            if c == "{":
                depth += 1
            elif c == "}":
                depth = max(0, depth - 1)
            continue
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth = max(0, depth - 1)
        elif c == "=" and depth == 0:
            prev = math[i - 1] if i else ""
            # ``<=``, ``>=``, ``!=`` and ``==`` are not equalities, and ``:=`` is a
            # definer handled by the caller.
            if prev in "<>!:" or math[i + 1:i + 2] == "=":
                continue
            hits.append(i)
    return hits


def chained(math: str) -> bool:
    """True when the display chains equalities after, or without, a definer."""
    scrubbed = CASES_RE.sub(" ", math)
    return any(_chained_part(part) for part in QQUAD_RE.split(scrubbed))


def _chained_part(part: str) -> bool:
    """One equation of a display, after splitting on ``\\qquad``."""
    definer = DEFINER_RE.search(part)
    if definer:
        return bool(top_level_equals(part[definer.end():]))
    return len(top_level_equals(part)) >= 2


def has_lhs(math: str) -> bool:
    """True when the display's math holds a relation anywhere outside ``\\text``."""
    return bool(RELATION_RE.search(TEXT_RE.sub(" ", math)))


def reasons(div: Div) -> List[str]:
    out: List[str] = []
    text = strip_fences(div.body)
    shown = displays(text)
    if not any(LHS_ALLOW_RE.search(line) for line in div.body):
        bare = sum(1 for d in shown if not has_lhs(d))
        if bare:
            out.append(f"{bare} display equation{'s' if bare > 1 else ''} "
                       f"{'have' if bare > 1 else 'has'} no left-hand side "
                       f"(no relation symbol names the defined term)")
    if any(ALLOW_RE.search(line) for line in div.body):
        return out
    if any(chained(d) for d in shown):
        out.append("a display equation chains equalities after the defining one")
    carries_definer = [d for d in shown if DEFINER_RE.search(CASES_RE.sub(" ", d))]
    if len(shown) > 1 and len(carries_definer) < len(shown):
        out.append(f"the definition displays {len(shown)} equations")
    if EQUIV_RE.search(outside_displays(text)):
        out.append("the prose states an equivalence")
    return out


def table_cells(row: str) -> List[str]:
    """The cells of a pipe-table row; a pipe inside math does not end a cell."""
    row = row.strip().strip("|") if "|" in row else row
    cells: List[str] = []
    pos = 0
    while pos <= len(row):
        cell = CELL_RE.match(row, pos)
        assert cell is not None  # the pattern matches the empty string
        cells.append(cell.group(0).strip())
        pos = cell.end() + 1
    return cells


def only_math(cell: str) -> Optional[str]:
    """The math of a cell that holds one formula and nothing else, or None."""
    found = INLINE_MATH_RE.fullmatch(cell.rstrip(".,;"))
    return found.group(0)[1:-1] if found else None


def table_faults(path: str, lines: List[str]) -> Iterator[Tuple[int, int, Finding]]:
    """Each table row whose definition is a bare expression, as ``new_faults`` takes it."""
    columns: List[int] = []
    shown = visible_lines(lines)
    for idx, text in enumerate(shown):
        if "|" not in text:
            columns = []
        elif idx + 1 < len(shown) and "|" in shown[idx + 1] and TABLE_RULE_RE.match(shown[idx + 1]):
            columns = [i for i, cell in enumerate(table_cells(text))
                       if FORMULA_HEADER_RE.match(cell)]
        elif columns and not LHS_ALLOW_RE.search(lines[idx]):
            maths = [only_math(cell) for cell in table_cells(text)]
            shows_symbol = any(m for i, m in enumerate(maths) if i not in columns)
            for i in columns:
                math = maths[i] if i < len(maths) else None
                if math and not has_lhs(math) and not shows_symbol:
                    yield idx, idx, Finding(
                        path, idx + 1,
                        f"The definition ${math}$ in this table has no left-hand side, so "
                        f"no symbol names it (heuristic). Write the defined symbol on its "
                        f"left, as in $\\prederri{{i}} = \\fitted_i - \\outvar_i$, or "
                        f"add <!-- def-lhs-ok: reason --> to the row.")


def new_faults(faults: Iterable[Tuple[int, int, Finding]], lines: List[str],
               touched: Optional[Set[int]],
               carried: Container[str] = ()) -> List[Finding]:
    """The findings of ``faults`` whose block the diff adds a line to.

    Each fault comes with the indices of its block's first and last lines.
    A block in ``carried`` moved here as it was, so it is not a new fault.
    """
    return [f for start, last, f in faults
            if touched is None
            or (any(n + 1 in touched for n in range(start, last + 1))
                and diffscope.block_text(lines[start:last + 1]) not in carried)]


def carried_over(base: str, globs: List[str], ignores: List["re.Pattern[str]"],
                 faults: Callable[[str, List[str]], Iterable[Tuple[int, int, Finding]]]
                 ) -> diffscope.CarriedOver:
    """The texts of the faulty blocks that the diff from ``base`` only moves."""
    return diffscope.CarriedOver(base, globs, ignores, lambda path, lines: [
        diffscope.block_text(lines[start:last + 1]) for start, last, _ in faults(path, lines)])


def faults(path: str, lines: List[str]) -> Iterator[Tuple[int, int, Finding]]:
    """Each faulty definition of the file, as ``new_faults`` takes it."""
    yield from table_faults(path, lines)
    for d in find_divs(lines):
        why = reasons(d)
        if why:
            yield d.start, d.end, Finding(path, d.start + 1,
                f"#{d.ident}: {'; '.join(why)} (heuristic). A definition holds only "
                f"the equation linking the defined symbol to its definitional "
                f"expression; equalities and equivalences are results. Fix: {ADVICE}")


def check_file(path: str, lines: List[str], touched: Optional[Set[int]],
               carried: Container[str] = ()) -> List[Finding]:
    return new_faults(faults(path, lines), lines, touched, carried)


def lacks_display(div: Div) -> bool:
    """True when the definition shows no display equation and nothing excuses it."""
    if any(PROSE_ALLOW_RE.search(line) for line in div.body):
        return False
    text = strip_fences(div.body)
    return not (displays(text) or INCLUDE_RE.search(text))


def check_prose_only(path: str, lines: List[str],
                     touched: Optional[Set[int]]) -> List[Finding]:
    """Definitions, among those with a touched line, that display no equation."""
    findings: List[Finding] = []
    for d in find_divs(lines):
        if touched is not None and touched.isdisjoint(range(d.start + 1, d.end + 2)):
            continue
        if not lacks_display(d):
            continue
        has = ("has math only inside its sentences"
               if INLINE_MATH_RE.search(strip_fences(d.body)) else "is in words only")
        findings.append(Finding(
            path, d.start + 1,
            f"#{d.ident}: the definition {has}. State it in prose and also as a "
            f"display equation, with the defined symbol on the left. If the term has "
            f"no mathematical form, say so with <!-- def-prose-ok: reason --> in the "
            f"definition.", "prose-only"))
    return findings


def blank(match: "re.Match[str]", fill: str = " ") -> str:
    """The match with each character but a line break replaced, so offsets hold."""
    return re.sub(r"[^\n]", fill, match.group(0))


def prose_of(body: Tuple[str, ...]) -> str:
    """The body's prose, each character at the offset it has in the body.

    Code fences, comments, headings and displays become spaces, and inline math
    and code become ``OBJECT``.
    """
    shown = ["" if text == HIDDEN else text for text in visible_lines(list(body))]
    text = "\n".join(shown)
    for pattern in (DISPLAY_RE, TEX_DISPLAY_RE, HEADING_RE):
        text = pattern.sub(blank, text)
    for pattern in (INLINE_MATH_RE, mdmask.CODE_SPAN_RE):
        text = pattern.sub(lambda m: blank(m, OBJECT), text)
    return NOT_PROSE_RE.sub(blank, text).replace("[", " ").replace("]", " ")


def is_verb(match: "re.Match[str]", text: str) -> bool:
    """False for a ``NOUN_VERBS`` word that the words around it show to be a noun."""
    return not match.group("noun") or bool(
        OBJECT_AFTER_RE.match(text, match.end())
        and not NOUN_BEFORE_RE.search(text[:match.start()]))


def first_verb(text: str) -> Optional["re.Match[str]"]:
    """The first verb, or the first word that shows a category, in ``text``."""
    return next((m for m in VERB_RE.finditer(text) if is_verb(m, text)), None)


def action_verb(div: Div) -> Optional[Tuple[str, int, int]]:
    """The verb with which a definition says what its term does, or None.

    Comes with the indices of the lines that hold the bold term and the verb.
    """
    if any(CATEGORY_ALLOW_RE.search(line) for line in div.body):
        return None
    text = prose_of(div.body)
    term = BOLD_RE.search(text)
    if not term:
        return None
    ends = [m.end() for m in SENTENCE_END_RE.finditer(text, 0, term.start())]
    before = text[ends[-1] if ends else 0:term.start()]
    if first_verb(before) or CATEGORY_BEFORE_RE.fullmatch(before):
        return None
    stop = SENTENCE_END_RE.search(text, term.end())
    rest = text[term.end():stop.start() if stop else len(text)]
    rest = re.sub(r"\([^()]*\)", blank, rest)
    aside = ASIDE_RE.match(rest)
    if aside:
        rest = blank(aside) + rest[aside.end():]
    verb = first_verb(rest)
    if not verb or verb.group("category"):
        return None
    lines_to = [text.count("\n", 0, at) + div.start + 1
                for at in (term.start(), term.end() + verb.start())]
    return verb.group(0), lines_to[0], lines_to[1]


def check_category(path: str, lines: List[str],
                   touched: Optional[Set[int]]) -> List[Finding]:
    """Definitions whose touched defining sentence says what the term does."""
    findings: List[Finding] = []
    for d in find_divs(lines):
        found = action_verb(d)
        if not found:
            continue
        verb, first, last = found
        if touched is not None and touched.isdisjoint(range(first + 1, last + 2)):
            continue
        findings.append(Finding(
            path, first + 1,
            f"#{d.ident}: the definition says what the term does (\"{verb}\") and never "
            f"names its category (heuristic). Name the category first, as in \"a "
            f"truth table is a table that has ...\", or add "
            f"<!-- def-category-ok: reason --> to the definition.", "category"))
    return findings


def second_names(div: Div) -> List[str]:
    """The right side of each displayed defining equation that is only another symbol.

    A symbol on the left side too, or in another formula of the definition that
    relates it to something (``$r \\in \\set{0, 1}$``), is introduced here, so it is
    not the name of another quantity.
    """
    if any(SECOND_NAME_ALLOW_RE.search(line) for line in div.body):
        return []
    text = strip_fences(div.body)
    # A "0" keeps the place of cases, whose first branch is no whole right side.
    equations = [part for math in displays(text)
                 for part in QQUAD_RE.split(CASES_RE.sub("0", math))]
    inline = [math[1:-1] for math in INLINE_MATH_RE.findall(text)]
    found: List[str] = []
    for at, equation in enumerate(equations):
        definer = DEFINER_RE.search(equation)
        if not definer:
            continue
        symbol = second_name.compact(equation[definer.end():])
        others = equations[:at] + equations[at + 1:] + inline
        if (second_name.is_symbol(symbol)
                and not second_name.uses(equation[:definer.start()], symbol)
                and not any(has_lhs(math) and second_name.uses(math, symbol)
                            for math in others)):
            found.append(symbol)
    return found


def check_second_name(path: str, lines: List[str],
                      touched: Optional[Set[int]]) -> List[Finding]:
    """Definitions, among those with a touched line, that only rename a quantity."""
    return [Finding(
        path, d.start + 1,
        f"#{d.ident}: the right side is only another symbol, ${symbol}$, so the term is "
        f"a second name for it (heuristic). Write out the quantity's own expression, "
        f"and state that it equals ${symbol}$ as a #thm-, #lem-, #cor- or #prp- div "
        f"after the definition. For an estimator that comes from a strategy, such as "
        f"plug-in or maximum likelihood, write what the strategy says, not its closed "
        f"form ({ESTIMATOR_RULE_URL}). "
        f"If the two are synonyms, give both names in one definition. For shorthand notation, add "
        f"<!-- def-second-name-ok: reason --> to the definition.", "second-name")
        for d in find_divs(lines)
        if touched is None or not touched.isdisjoint(range(d.start + 1, d.end + 2))
        for symbol in second_names(d)]


def lhs_comments(text: str) -> List[str]:
    """The ``def-lhs-ok`` comments that open on a line, each with its reason there."""
    return [found.strip() for found in LHS_COMMENT_RE.findall(text)]


def removed_comments(diff: str) -> Counter[str]:
    """The ``def-lhs-ok`` comments on the lines that the diff deletes, counted."""
    return Counter(comment for _old, _new, texts in diffscope.deleted_by_file(diff)
                   for text in texts for comment in lhs_comments(text))


def mentions_exemption(body: str) -> bool:
    """True when ``body`` names ``def-lhs-ok`` outside every HTML comment.

    GitHub hides a comment, so none counts, quoted or not, and one that nothing
    closes runs to the end. That needs no reading of the body's Markdown, and it
    can only miss a mention, never count a hidden one.
    """
    shown = re.sub(r"<!--.*?(?:--!?>|\Z)", "", body, flags=re.DOTALL)
    return "def-lhs-ok" in shown.lower()


def check_unreported(path: str, lines: List[str], touched: Set[int], body: str,
                     removed: Counter[str]) -> List[Finding]:
    """New ``def-lhs-ok`` comments, when ``body`` does not name one.

    A comment that opens on a touched line is new unless ``removed``, the comments
    that the diff takes off other lines, still holds one like it, since an edit
    beside one, or a move, adds no exemption. Each match uses one up, so a copy is
    new. A quoted or fenced comment inside a div counts, because
    ``reasons`` reads the raw body and honors it.
    """
    if not body.strip() or mentions_exemption(body):
        return []
    in_div = {n for d in find_divs(lines) for n in range(d.start + 1, d.start + 1 + len(d.body))}
    in_row = {n for n, text in enumerate(visible_lines(lines)) if "|" in text}
    added = set()
    for n in sorted(in_div | in_row):
        for comment in lhs_comments(lines[n]) if n + 1 in touched else []:
            if removed[comment]:
                removed[comment] -= 1
            else:
                added.add(n)
    return [Finding(
        path, n + 1,
        "This pull request adds a def-lhs-ok exemption that its description does not "
        "mention, so only a reader of the source sees that a definition has no symbol. "
        "Write the symbol, or name the exemption and its reason in the description, "
        "without the comment marks, as in \"def-lhs-ok on #def-term: the display is "
        "an example\".")
        for n in sorted(added)]


# -- Git plumbing ------------------------------------------------------------

def parse_diff(diff: str) -> Dict[str, Set[int]]:
    """Added, non-blank line numbers per path.

    A line whose only change is British to American spelling is not added
    (gha#2095); a moved line still is, since a line moved into another div can
    bring in the fault. ``carried_over`` passes over a div that moved whole.
    """
    added, _deleted = diffscope.parse_diff(diff)
    spelling = diffscope.spelling_only_lines(diff)
    return {path: {n for n, text in numbered.items()
                   if text.strip() and n not in spelling.get(path, set())}
            for path, numbered in added.items()}


def reworded_lines(diff: str) -> Dict[str, Set[int]]:
    """Added, non-blank lines per path, without moved, respelled or relinked ones."""
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in numbered.items()
                   if text.strip() and text not in deleted}
            for path, numbered in added.items()}


compile_ignores = diffscope.compile_ignores

# Old names kept for the checks that load this script as their base
# (check-definition-expectation, check-results-in-remarks, and
# check-result-definition-links), until each moves onto diffscope directly.
_run_git = diffscope.run_git
_read_lines = diffscope.read_lines
_split_list = diffscope.split_list
_env_flag = diffscope.env_flag


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, prose_only: str = "off",
              category: str = "off", pr_body: str = "",
              second_name_level: str = "off") -> Report:
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], True)
    names = [r for r in paths if not diffscope.ignored(r, ignores)]
    touched: Optional[Dict[str, Set[int]]] = None
    carried: Container[str] = ()
    reworded: Dict[str, Set[int]] = {}
    removed: Counter[str] = Counter()
    if not whole_tree:
        if not base_ref:
            return Report([], True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], True)
        diff = diffscope.run_git([*engine.GIT_DIFF_ARGS, base.strip(), "--", *globs])
        if diff is None:
            return Report([], True)
        touched = parse_diff(diff)
        carried = carried_over(base.strip(), globs, ignores, faults)
        reworded = reworded_lines(diff)
        removed = removed_comments(diff)
    findings: List[Finding] = []
    for rel in names:
        if touched is not None and not touched.get(rel):
            continue
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        findings.extend(check_file(rel, content,
                                   None if touched is None else touched[rel], carried))
        if prose_only != "off":
            findings.extend(check_prose_only(
                rel, content, None if touched is None else reworded[rel]))
        if category != "off":
            findings.extend(check_category(
                rel, content, None if touched is None else reworded[rel]))
        if second_name_level != "off":
            findings.extend(check_second_name(
                rel, content, None if touched is None else reworded[rel]))
        if touched is not None:
            findings.extend(check_unreported(rel, content, touched[rel], pr_body, removed))
    return Report(sorted(findings), False)


def main() -> int:
    base_ref = os.environ.get("DE_BASE_REF", "").strip()
    globs = os.environ.get("DE_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(diffscope.split_list(os.environ.get("DE_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("DE_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("DE_WHOLE_TREE", False)
    levels = {
        "prose-only": os.environ.get("DE_PROSE_ONLY", "").strip().lower() or _DEFAULT_PROSE_ONLY,
        "category": os.environ.get("DE_CATEGORY", "").strip().lower() or _DEFAULT_CATEGORY,
        "second-name": (os.environ.get("DE_SECOND_NAME", "").strip().lower()
                        or _DEFAULT_SECOND_NAME),
    }
    for name, level in levels.items():
        if level not in _LEVELS:
            print(f"::error::{name} must be one of {', '.join(_LEVELS)}, got {level!r}")
            return 2
    report = run_check(base_ref, globs, ignores, whole_tree,
                       levels["prose-only"], levels["category"],
                       prbody.current_body(os.environ.get("DE_PR_BODY", "")),
                       levels["second-name"])
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the definition-equations "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    blocking = 0
    for f in report.findings:
        blocks = fail and levels.get(f.rule, "fail") == "fail"
        blocking += blocks
        print(f"::{'error' if blocks else 'warning'} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("Every touched definition holds only its defining equation, "
              "with its symbol on the left and an expression on the right, and names "
              "its term's category.")
        return 0
    bare = sum(f.rule == "prose-only" for f in report.findings)
    doing = sum(f.rule == "category" for f in report.findings)
    renamed = sum(f.rule == "second-name" for f in report.findings)
    more = len(report.findings) - bare - doing - renamed
    if more:
        print(f"\n{more} definition(s) with more than the defining equation, with no "
              "left-hand side, or with an exemption that the description does not name.")
    if bare:
        print(f"\n{bare} definition(s) with no display equation.")
    if doing:
        print(f"\n{doing} definition(s) with no category for the term.")
    if renamed:
        print(f"\n{renamed} defining equation(s) with only another symbol on the right.")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
