# check-one-function-per-file: allow-multiple
r"""
Tell whether the right side of a defining equation is only another symbol.

``\Est{\balacc} \eqdef \Est{\TPR}_{\mathrm{macro}}`` defines its term as a quantity
that already has a name, so the term becomes a second name for it (gha#3348).

A right side is only a symbol when nothing is left of it after one letter, macro or
word, with its accents, its subscripts, and a superscript that labels it. An argument
is allowed only when the left side has the same one: ``\predvalf{x} \eqdef \emuf{x}``
renames a function, while ``\fitted_i \eqdef \predvalf{x_i}`` says where to evaluate
it. An operator, such as ``\Var{X}`` or ``\frac{a}{b}``, is an expression.
"""

import re
from typing import List, NamedTuple, Optional

ACCENTS = frozenset(
    "acute bar bm boldsymbol breve check dot ddot est Est grave hat mat mathbb mathbf "
    "mathbfit mathcal mathfrak mathit mathsf mathscr matr tilde underline v vec "
    "vecf vc widehat widetilde".split())
WORDS = frozenset("mathrm operatorname text textbf textit textrm textsf texttt".split())
# Brackets drawn by a macro, which hold an argument when they follow a symbol.
BRACKETS = frozenset("cb paren sb".split())
# Macros that compute something, or that stand for a constant or a standard set. The
# call form that ends in "f" (``\Varf``) counts as the same macro. A macro missing here
# matters only when it has no argument, or when the left side has the same one.
OPERATORS = frozenset(
    "abs arg argmax argmin bform binom bias cb ceil complexes condcov condCov condE condp "
    "condpmf condPr condSD condVar cor Cor cos Corr cov Cov deriv det dfrac diag dim "
    "dprod E e ef emptyset evalAt exp Exp Expfc Expp expit floor frac gcd hSD hSE hVar "
    "indic indicator indiccb indicp inf infty integers int ints inv invn iprod ker lim ln log "
    "logit max min naturals nonnegints norm odds oprod overbrace overline P p paren pdf pmat "
    "pmatrix pmf posints Pr probs prod Prunder qform range rank rationals reals sb SD SE set "
    "setbuild sign sin span sq sqrt sum sumin sumto sup supp tan tfrac tp tr trace "
    "underbrace Var varnothing".split())

DECORATION_RE = re.compile(
    r"\\(?:tag|label|begin|end)\{[^}]*\}|\\(?:ba|ea)(?![A-Za-z])"
    r"|\\(?:left|right|[bB]igg?[lrm]?|displaystyle|quad|qquad)(?![A-Za-z])"
    r"|\\[,;!: \\]|[&~]")
COMMAND_RE = re.compile(r"\\([A-Za-z]+)|[A-Za-z]")
# ``^2`` or ``^\top`` computes something; ``^*``, ``^{(j)}`` and ``^{\text{adj}}`` label.
LABEL_EXPONENT_RE = re.compile(r"\*|\\(?:ast|star|dagger|prime)|'+|[({]\w+[)}]")
WORD_GROUP_RE = re.compile(rf"\\(?:{'|'.join(sorted(WORDS))})\s*\{{[^{{}}]*\}}")
PAIRS = {"{": "}", "(": ")", "[": "]"}


class Part(NamedTuple):
    """One brace group, command or character of a formula, and where it ends."""
    text: str
    end: int


def group(math: str, start: int) -> Optional[Part]:
    """The contents of the bracket group that opens at ``start``, or None."""
    opener, depth = math[start], 0
    for i in range(start, len(math)):
        if i > start and math[i - 1] == "\\":
            continue
        if math[i] == opener:
            depth += 1
        elif math[i] == PAIRS[opener]:
            depth -= 1
            if depth == 0:
                return Part(math[start + 1:i], i + 1)
    return None


def operand(math: str, start: int) -> Optional[Part]:
    """What a script or an accent at ``start`` applies to: a group or one token."""
    if math[start:start + 1] == " ":
        start += 1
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
    """The formula without its spaces, sizing, tags and end punctuation.

    A space that ends a command or stands between two words stays.
    """
    math = re.sub(r"\s+", " ", DECORATION_RE.sub(" ", math)).strip().rstrip(".,; ")
    return re.sub(r"(?<![A-Za-z]) | (?![A-Za-z])", "", math)


def braced(math: str) -> str:
    """The formula with every kind of bracket written as a brace."""
    return math.translate(str.maketrans("([)]", "{{}}"))


def computes(name: str) -> bool:
    return name in OPERATORS or (name.endswith("f") and name[:-1] in OPERATORS)


def base_end(math: str) -> Optional[int]:
    """Where the letter, macro or word that starts ``math`` ends, or None."""
    if math.startswith("{"):
        inner = group(math, 0)
        return inner.end if inner and arguments(inner.text) == [] else None
    command = COMMAND_RE.match(math)
    if not command:
        return None
    name = command.group(1)
    if name is None:
        return command.end()
    if name in ACCENTS:
        held = operand(math, command.end())
        return held.end if held and arguments(held.text) == [] else None
    if name in WORDS:
        held = operand(math, command.end())
        return held.end if held and re.fullmatch(r"[\w-]*[A-Za-z][\w-]*", held.text) else None
    return None if computes(name) or name in BRACKETS else command.end()


def is_label(script: str) -> bool:
    """True for a superscript that labels a symbol, rather than a power."""
    return bool(LABEL_EXPONENT_RE.fullmatch(script) or WORD_GROUP_RE.fullmatch(script))


def is_index(script: str) -> bool:
    """True for a subscript that applies no function, as ``c_{g(x)}`` does."""
    return not re.search(r"[({\[]", WORD_GROUP_RE.sub("", script))


def arguments(math: str) -> Optional[List[str]]:
    """The arguments of a formula that is one symbol, or None for any other."""
    pos = base_end(math)
    if pos is None:
        return None
    found: List[str] = []
    while pos < len(math):
        char = math[pos]
        bracket = COMMAND_RE.match(math, pos)
        if char == "'":
            pos += 1
            continue
        if char in "_^":
            part = operand(math, pos + 1)
            if not part or not (is_index if char == "_" else is_label)(part.text):
                return None
        elif char in PAIRS or (bracket and bracket.group(1) in BRACKETS):
            at = pos if char in PAIRS else (bracket.end() if bracket else pos)
            part = group(math, at) if math[at:at + 1] in PAIRS else None
            if not part:
                return None
            found.append(part.text)
        else:
            return None
        pos = part.end
    return found


def renames(left: str, right: str) -> bool:
    """True when ``right`` is one symbol whose arguments ``left`` also shows.

    A symbol that ``left`` also uses is a value, as in ``P(u + v) \\eqdef u``.
    """
    symbol = braced(compact(right))
    found = arguments(symbol)
    shown = braced(compact(left))
    if found is None or re.search(rf"(?<![A-Za-z\\]){re.escape(symbol)}(?![A-Za-z])", shown):
        return False
    given = arguments(shown)
    if given is None:  # the left side starts with an operator, such as E{Y}
        return all("{" + arg + "}" in shown for arg in found)
    return all(arg in given for arg in found)
