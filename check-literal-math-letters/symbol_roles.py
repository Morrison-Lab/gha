# check-one-function-per-file: allow-multiple
r"""Symbols whose role the prose states, written with the wrong kind of symbol.

Two trial rules, on with ``LML_ROLES`` and always a warning:

- **a parameter written with a Latin letter** (gha#2336): "the parameter $w$",
  "with coefficients $a$ and $b$", and, in a ``#def-`` div that speaks of a
  family, parameters or coefficients, "for some vector $\vec{w}$ and number
  $b$". Parameters take Greek letters (psw#779).
- **a prediction written with a model macro** (gha#2328): ``\hfx{\Predvar}`` in
  a paragraph that says "predict" or "prediction". ``\predvalf{\Predvar}``
  names the predicted value.

No text says for certain what a letter stands for, so letters that usually
count or index something pass, and so does an argument such as "for any $u$".
"""

import re
from typing import List, NamedTuple, Set, Tuple

# Counts, indices, dimensions and probabilities.
NOT_PARAMETERS = frozenset("ijklmnpdNKMPDe")
# What a definition most often quantifies over besides its parameters.
ARGUMENTS = frozenset("xyzstXYZST")

_MATH = r"\$(?![\s$])[^$]+\$"
_NEXT = r"(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+)"
NAMED_RE = re.compile(
    r"(?<![\w-])(?<!number of )(?<!correlation )(?:parameters?|coefficients?)"
    r"(?:\s+(?:vectors?|matrix|matrices))?\s+"
    rf"(?P<list>{_MATH}(?:{_NEXT}{_MATH})*)", re.IGNORECASE)
CHOSEN_RE = re.compile(
    r"\bfor\s+some\s+(?:[A-Za-z-]+\s+){0,3}"
    rf"(?P<list>{_MATH}(?:{_NEXT}(?:[A-Za-z-]+\s+){{0,3}}{_MATH})*)", re.IGNORECASE)
MATH_RE = re.compile(r"\$([^$]+)\$")
# One letter, perhaps marked as a vector or matrix, with an optional subscript,
# alone or before a relation: `w`, `\vec{w}`, `a_1`, `b > 0`.
LETTER_RE = re.compile(
    r"\s*(?:\\(?:vecf?|matf?|mathbf|boldsymbol|bm)\s*)?\{?\s*([A-Za-z])\s*\}?"
    r"(?:_(?:\{[^{}]*\}|\\[A-Za-z]+|\w))?\s*"
    r"(?:(?:[=<>]|\\(?:in|geq?|leq?|neq?)(?![A-Za-z])).*)?$")
FAMILY_RE = re.compile(r"\b(?:family|families|parameters?|coefficients?)\b", re.IGNORECASE)
PREDICTION_RE = re.compile(r"(?<!\\)\bpredict(?:s|ed|ions?)?\b", re.IGNORECASE)
MODEL_CALL_RE = re.compile(
    r"\\(hfx|epredfnf|modmemf|fhatf)\s*\{\s*(\\(?:new)?v?[pP]redvar)(?![A-Za-z])")
FENCE_RE = re.compile(r"^[\s>]*(`{3,}|~{3,})")
DIV_RE = re.compile(r"^ {0,3}:{3,}\s*(.*?)\s*:*\s*$")
DISPLAY_RE = re.compile(r"^[\s>]*(?:\$\$|\\begin\{)")


class Roles(NamedTuple):
    families: Set[int]
    predictions: Set[int]


def role_context(lines: List[str]) -> Roles:
    """Line numbers of the family definitions and of the prediction paragraphs.

    A display equation set off by a blank line belongs to the paragraph before
    it, which says what it shows.
    """
    families: Set[int] = set()
    predictions: Set[int] = set()
    opened: List[Tuple[int, bool]] = []
    fence = ""
    block: List[int] = []
    predicts = False
    for number, line in enumerate([*lines, ""], 1):
        mark = FENCE_RE.match(line)
        if mark and (not fence or mark.group(1).startswith(fence)):
            fence = "" if fence else mark.group(1)
        div = None if fence or mark else DIV_RE.match(line)
        if div and div.group(1):
            opened.append((number, "#def-" in div.group(1)))
        elif div and opened:
            first, is_definition = opened.pop()
            if is_definition and FAMILY_RE.search("\n".join(lines[first:number - 1])):
                families.update(range(first, number))
        if fence or mark:  # a predict() call in code says nothing about the prose
            continue
        if line.strip() and not div:
            block.append(number)
        elif block:
            own = any(PREDICTION_RE.search(lines[n - 1]) for n in block)
            predicts = own or (predicts and bool(DISPLAY_RE.match(lines[block[0] - 1])))
            if predicts:
                predictions.update(block)
            block = []
    return Roles(families, predictions)


def role_messages(line: str, math: List[str], number: int, roles: Roles) -> List[str]:
    """What the two rules say about one line, whose code spans are masked."""
    out: List[str] = []
    lists = [(m.group("list"), frozenset()) for m in NAMED_RE.finditer(line)]
    if number in roles.families:
        lists += [(m.group("list"), ARGUMENTS) for m in CHOSEN_RE.finditer(line)]
    letters: List[str] = []
    for symbols, arguments in lists:
        for symbol in MATH_RE.findall(symbols):
            letter = LETTER_RE.match(symbol)
            if (letter and letter.group(1) not in NOT_PARAMETERS | arguments
                    and letter.group(1) not in letters):
                letters.append(letter.group(1))
    if letters:
        out.append(f"Parameter(s) written with a Latin letter: {', '.join(letters)}. "
                   "Fix: use the macro that prints the parameter's Greek letter, such as "
                   r"\param or \regcoef (psw#779; gha#2336)")
    if number in roles.predictions:
        for name, predictor in dict.fromkeys(
                m.groups() for seg in math for m in MODEL_CALL_RE.finditer(seg)):
            out.append(f"\\{name}{{{predictor}}} where the text speaks of a prediction. "
                       f"Fix: write the predicted value as \\predvalf{{{predictor}}}, or "
                       f"\\candpredvalf{{{predictor}}} for a candidate model's (gha#2328)")
    return out
