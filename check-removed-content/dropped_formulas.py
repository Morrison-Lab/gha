# check-one-function-per-file: allow-multiple
r"""Find formulas that a change drops from code comments and plot labels.

A rewording of ``# plot the cumulative hazard H(t) = -log(S(t))`` into words
alone keeps the comment and loses its formula, which the prose rules of
check-removed-content cannot see, since they skip code (gha#2841).

A formula here is plain text in a comment or a quoted string of a fenced code
block, with a function of at most three letters on its left side, such as
``H(t) = -log(S(t))`` or ``Pr(T > t) = S(t)``. Two formulas match when most of
the operators, numbers, and function names of one are in the other, whatever
the letters, so ``Λ(t) = -log(S(t))`` still counts as ``H(t) = -log(S(t))``.
"""
import re
from collections import Counter
from typing import Dict, Iterable, List, Tuple

RELATION = r"(?:<=|>=|[≤≥≈∝]|(?<![<>=!:])=(?![=~]))"
# A call's arguments may hold calls, two levels deep.
CALL = r"[^\W\d_]\w*\((?:[^()\n]|\((?:[^()\n]|\([^()\n]*\))*\))*\)"
TERM = rf"[-+−]?\s?(?:{CALL}|\((?:[^()\n]|\([^()\n]*\))*\)|[\w.]+)"
FORMULA_RE = re.compile(
    rf"(?<![\w.$\\])[^\W\d_]\w{{0,2}}\([^()=\"'\n]{{1,40}}\)\s*{RELATION}\s*"
    rf"{TERM}(?:\s*(?:[-+−*/^|]|{RELATION})\s*{TERM})*")
# The text of a line's comment, then of each quoted string: a plot label is one.
COMMENT_RE = re.compile(r"(?:^|\s)(?:#|//)(.*)$")
STRING_RE = re.compile(r"\"([^\"\n]*)\"|'([^'\n]*)'")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
PIECE_RE = re.compile(
    r"\d+(?:\.\d+)?|<=|>=|[<>=≤≥≈∝+*/^−-]|(?:log|ln|exp|sum|prod|sqrt|int|min|max|lim)\b")
# Correcting `P(T >= t)` to `P(T > t)` drops no formula, so every comparison is one.
SAME = {"≤": "<", "≥": "<", "<=": "<", ">=": "<", ">": "<", "−": "-", "ln": "log"}
MIN_SHARED = 0.75


def code_lines(text: str) -> List[Tuple[int, str]]:
    """The 1-based number and text of each line inside a fenced code block."""
    found: List[Tuple[int, str]] = []
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        m = FENCE_RE.match(line)
        if fence and m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
            fence = ""
        elif fence:
            found.append((number, line))
        elif m:
            fence = m.group(1)
    return found


def formulas(text: str) -> List[Tuple[int, str]]:
    """The line and text of each formula in a page's code comments and strings."""
    found: Dict[Tuple[int, str], None] = {}
    for number, line in code_lines(text):
        parts = COMMENT_RE.findall(line)
        parts += [double or single for double, single in STRING_RE.findall(line)]
        for part in parts:
            for m in FORMULA_RE.finditer(part):
                found[(number, m.group().strip())] = None
    return list(found)


def structure(formula: str) -> Counter:
    """The operators, numbers and function names of a formula, without its letters."""
    return Counter(SAME.get(p, p) for p in PIECE_RE.findall(formula))


def dropped(before: Iterable[str], after: Iterable[str]) -> List[str]:
    """The formulas of ``before`` that no formula of ``after`` matches."""
    kept = [structure(f) for f in after]
    found = []
    for formula in before:
        parts = structure(formula)
        shared = max((sum((parts & other).values()) for other in kept), default=0)
        if shared < MIN_SHARED * sum(parts.values()):
            found.append(formula)
    return found
