# check-one-function-per-file: allow-multiple
# These small functions read one formula together, and no other script needs one alone.
r"""
Tell whether the right side of a defining equation is only another symbol.

``\Est{\balacc} \eqdef \Est{\TPR}_{\mathrm{macro}}`` defines its term as a quantity
that already has a name, so the term becomes a second name for it (gha#3348).

A right side is only a symbol when nothing is left of it after one letter, macro or
word, with its accents, its subscripts, and a superscript that labels it. A macro or
letter applied to an argument passes, because no list can tell a renamed function
(``\emuf{x}``) from an operation (``\Var{X}``, ``\arccos(x)``).
"""

import re
from typing import NamedTuple, Optional

ACCENTS = frozenset(
    "acute bar bm boldsymbol breve check dot ddot est Est grave hat mat mathbf "
    "mathbfit mathcal mathfrak mathit mathsf mathscr matr tilde underline v vec vecf vc "
    "widehat widetilde".split())
WORDS = frozenset(
    "mathrm mathtt operatorname text textbf textit textrm textsf texttt".split())
# Macros that stand for a constant or a standard set, not for a named quantity.
# ``\mathbb`` is in no list, so ``\mathbb{R}`` passes as a macro with an argument.
CONSTANTS = frozenset(
    "bbC bbN bbQ bbR bbZ emptyset euler infty integers ints Nat naturals nonnegints "
    "pi posints rationals reals varnothing vone vzero".split())

DECORATION_RE = re.compile(
    r"\\(?:tag|label|begin|end)\{[^}]*\}|\\(?:ba|ea|displaystyle)(?![A-Za-z])"
    r"|\\[,;!: \\]|[&~]")
COMMAND_RE = re.compile(r"\\([A-Za-z]+)|[A-Za-z]")
# ``^2`` or ``^\top`` computes something; ``^*``, ``^{(j)}`` and ``^{\text{adj}}`` label.
LABEL_EXPONENT_RE = re.compile(r"\*|\\(?:ast|star|dagger|prime)|'+|\(\w+\)")
WORD_GROUP_RE = re.compile(rf"\\(?:{'|'.join(sorted(WORDS))})\s*\{{[^{{}}]*\}}")
TOKEN_RE = re.compile(rf"{WORD_GROUP_RE.pattern}|\\[A-Za-z]+|.")
# Groups nested deeper than this hold no plain symbol.
MAX_DEPTH = 20


class Part(NamedTuple):
    """One brace group, command or character of a formula, and where it ends."""
    text: str
    end: int


def group(math: str, start: int) -> Optional[Part]:
    """The contents of the brace group that opens at ``start``, or None."""
    depth = 0
    for brace in re.finditer(r"\\.|[{}]", math[start:]):
        depth += {"{": 1, "}": -1}.get(brace.group(0), 0)
        if depth == 0:
            return Part(math[start + 1:start + brace.start()], start + brace.end())
    return None


def operand(math: str, start: int) -> Optional[Part]:
    """What a script or an accent at ``start`` applies to: a group or one token."""
    start += math[start:start + 1] == " "
    if start >= len(math):
        return None
    if math[start] == "{":
        return group(math, start)
    command = COMMAND_RE.match(math, start)
    end = command.end() if command else start + 1
    name = command.group(1) if command else None
    if name in ACCENTS | WORDS and math[end:end + 1] == "{":
        held = group(math, end)
        return Part(math[start:held.end], held.end) if held else None
    return Part(math[start:end], end)


def compact(math: str) -> str:
    """The formula without its spaces, alignment, tags and end punctuation.

    A space between two letters stays, since it can end a command.
    """
    math = re.sub(r"\s+", " ", DECORATION_RE.sub(" ", math)).strip().rstrip(".,; ")
    return re.sub(r"(?<![A-Za-z]) | (?![A-Za-z])", "", math)


def base_end(math: str, depth: int) -> Optional[int]:
    """Where the letter, macro or word that starts ``math`` ends, or None."""
    command = COMMAND_RE.match(math)
    name = command.group(1) if command else None
    if math.startswith("{") or name in ACCENTS:
        held = operand(math, command.end() if command else 0)
        return held.end if held and is_symbol(held.text, depth + 1) else None
    if command and name in WORDS:
        held = operand(math, command.end())
        return held.end if held and re.fullmatch(r"[\w-]*[A-Za-z][\w-]*", held.text) else None
    return command.end() if command and name not in CONSTANTS else None


def is_label(script: str) -> bool:
    """True for a superscript that labels a symbol, rather than a power."""
    return bool(LABEL_EXPONENT_RE.fullmatch(script) or WORD_GROUP_RE.fullmatch(script))


def is_index(script: str) -> bool:
    """True for a subscript that applies no function, as ``c_{g(x)}`` does."""
    return not re.search(r"[({\[]", WORD_GROUP_RE.sub("", script))


def is_symbol(math: str, depth: int = 0) -> bool:
    """True when a compact formula is one symbol with its accents and labels."""
    pos = base_end(math, depth) if depth <= MAX_DEPTH else None
    while pos is not None and pos < len(math):
        if math[pos] == "'":
            pos += 1
            continue
        script = operand(math, pos + 1) if math[pos] in "_^" else None
        if not script or not (is_index if math[pos] == "_" else is_label)(script.text):
            return False
        pos = script.end
    return pos is not None


def uses(math: str, symbol: str) -> bool:
    """True when the formula holds the compact ``symbol``, not inside a name or a word."""
    math = compact(math)
    in_name = re.search(r"\\[A-Za-z]+$", symbol)  # a letter after it would go on the name
    return any(math.startswith(symbol, token.start())
               and not (in_name and math[token.start() + len(symbol):][:1].isalpha())
               for token in TOKEN_RE.finditer(math))
