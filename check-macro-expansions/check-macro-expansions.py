#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag math that spells out, by hand, what a shared macro already says.

The lab's rule (Morrison-Lab/gha#1218, prose in psw
``chapters/notation/concise-expressions.qmd``): write each chunk of math with
the semantic macro that names it, and in its most compact form.  Two cases
motivated the check: ``\E{\paren{\newoutvar - \predvalf{\newpredval}}^2}``
where ``\E{\sqf{\prederrf{\predvalf{\newpredval}}}}`` names the same prediction
error (Morrison-Lab/mlg#193), and a hand-built squared bias where
``\sqf{\biassymf{...}}`` exists (Morrison-Lab/mlg#192).

The table of expansions is read from a macros file (``CME_MACROS_FILE``,
default ``latex-macros/macros.qmd``): every single-line
``\providecommand``, ``\newcommand``, ``\renewcommand`` or ``\def`` whose body
is structured enough to recognise.  A body's ``#1``, ``#2``, ... become
wildcards, and a repeated ``#1`` must match the same text each time.  When the
file is missing the check skips with a warning.

A body is *structured enough* when it has at least ``MIN_TOKENS`` tokens
(commands, symbols and placeholders, not braces) and is not an alias of other
macros.  A lone font wrapper such as ``\mathcal{H}`` or ``\operatorname{rank}``
has two tokens and is never flagged, because the same glyphs are often a
different concept; ``\sum_{i=1}^n`` (``\sumin``) has seven and is.

A transpose product is structured enough at any size.  The self outer product
``#1 \tp{#1}`` (``\soprod``), the outer product ``#1 \tp{#2}`` (``\oprod``) and
the cross product ``\tp{#1} #2`` (``\tprod``, ``\ccprod``) have three tokens
each, below ``MIN_TOKENS``, yet a ``\tp`` between two arguments is never a
font wrapper: it is the product the macro names (Ezra, 2026-11-20, pds#478,
where hand-written ``\vX \tp{\vX}`` and ``\tp{\va}\vX`` went unflagged).  So a
body that holds ``\tp`` and at least two placeholders is always kept.

A body that is one call of a transpose product defined in the same file, such
as ``\stprod``'s ``\ccprod{#1}{#1}``, is also read as that product's body with
the arguments put in, so the Gram matrix ``\tp{\mX} \mX`` is matched as
``\stprod`` as well as ``\ccprod``.

A body that uses argument-free macros of the same file is also read with them
expanded, so ``\nonnegints``, defined as ``\bbZ_{\geq 0}``, is matched when the
math says ``\mathbb{Z}_{\geq 0}`` (gha#2263).

A body that is only a sequence of two or more macros, each defined in the same
file, is a shorthand for that sequence, as ``\diffvpredvar`` is for
``\diff \vpredvar`` (gha#2000).  It is kept at any size, and only its spelling
as written is matched.  A body of one macro, or one with a command that the
file doesn't define, such as ``\hat``, stays out.

An argument is a macro, or a letter or number with an optional subscript.  In
a transpose product it may also be a macro other than ``\tp`` applied to one
braced group, such as ``\paren{\vX - \Expp\vX}``, so a product of
parenthesized factors is matched as a whole.  A macro followed by two braced
groups takes two arguments and is no argument here.  Other macros keep the narrow
argument, because a braced one there matches far more ordinary notation.

What is flagged: in ``.qmd``, ``.md`` and ``.Rmd`` files, inside ``$...$`` and
``$$...$$`` math, text that matches a macro's expansion, on a line where that
macro is not already used.  When several macros match overlapping text, only
the longest match is reported.  The message names every macro with that
expansion.

Two macros that print the same symbol are flagged too, when one math
expression uses both (gha#3128).  ``\Pr{\Noise \le \noise}`` prints
"Pr(e <= e)", since both macros print an epsilon: the source says that a random
noise is at most a threshold, and the page does not.  Only argument-free macros
count, and a subscript is part of the symbol, so ``\noise_1`` and ``\noise_2``
are different.  Two names of one macro, where one is defined as the other or
both as a third, are one object and pass.

``\devof`` is the one macro whose printed form is never matched (gha#3208).  It
prints ``\paren{a - b}`` and means a deviation: a value minus a fixed reference,
such as a mean or an estimand.  The printed form cannot show whether ``b`` is a
reference, so matching it asked for ``\devof`` on every subtraction in
parentheses.  A ``\devof`` whose first argument is ``1`` is flagged instead: a
complement such as ``1 - p`` is not a deviation, and ``\paren{1 - p}`` says so.
Other numbers pass, since ``\devof{40}{\smean{x}}`` is an observed value minus a
mean.

A link to the definition of a deviation does show that a subtraction is one
(gha#3309).  So a squared difference, such as ``\sqf{a - b}``, is flagged in an
outermost div that links ``def-deviation`` or ``def-deviation-pop-mean`` and uses
no macro for a deviation, an error or a residual.

``\genentd``, an entry ``d_{ij}`` of a matrix, is suggested only in a file whose math
names the matrix, ``\matr{D}`` (gha#3211).  ``d_{gi}`` is also how survival analysis
writes the number of events in group ``g`` at time ``i``, and the printed form
cannot tell the two apart.

What is not flagged:

- code fences and code spans, HTML comments, and YAML front matter;
- the line of a macro definition;
- ``#1^{(#2)}`` (``\iterpoint``) unless its index is ``t`` or ``\iter``;
- a line carrying, or following,
  ``<!-- check-macro-expansions: allow: <reason> -->``,
  the opt-out for a derivation that rewrites the chunk on purpose.

Design notes, in the model of ``check-fform-paren``:

- **Diff-scoped by default.** Only lines *added* since ``CME_BASE_REF`` are
  reported.  An added line whose exact text was also deleted in the same diff
  is treated as moved.  ``CME_WHOLE_TREE=true`` scans everything.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning instead of scanning the whole tree.
- **Warn-only by default** (``CME_FAIL`` defaults to false).
- **The search space is reported.** Every run prints how many files, lines and
  expansions it examined.

Configuration (environment variables, set by the composite action):
  CME_BASE_REF      Git ref/SHA to diff against.  Empty and not whole-tree =>
                    skip the check.
  CME_MACROS_FILE   Path of the macros file defining the expansions.
  CME_GLOBS         Space-separated git pathspecs.
  CME_PATHS_IGNORE  Comma/newline-separated glob patterns to skip (``*``,
                    ``?`` and recursive ``**``).
  CME_EXCLUDE       Comma/newline-separated macro names (no backslash) never
                    flagged.
  CME_FAIL          "true" => exit 1 on a finding.
  CME_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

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
DEFAULT_MACROS_FILE = "latex-macros/macros.qmd"
_DEFAULT_FAIL = False
MIN_TOKENS = 4

# The reason is optional, since older comments carry none.
ALLOW_RE = re.compile(r"<!--\s*check-macro-expansions:\s*allow(?:\s*:.*?)?\s*-->")

# A single-line macro definition; the body is the rest of the line.
DEF_RE = re.compile(
    r"^\s*\\(?:def\\(?P<n1>[A-Za-z]+)"
    r"|(?:providecommand|newcommand|renewcommand)\*?\s*\{\\(?P<n2>[A-Za-z]+)\}"
    r"(?:\[\d\])?)(?P<body>\{.*\})\s*(?:%.*)?$"
)
TOKEN_RE = re.compile(r"\\[A-Za-z]+|\\.|#\d|[A-Za-z]+|\d+|[^\sA-Za-z\d{}]")
# What an argument may be: a macro, or a letter or number with an optional
# subscript.  Anything longer is left to a human.  A macro name must end where
# the name ends, so \vX is never split into \v and X.
# Text, spacing, environment and delimiter commands (\text, \quad, \begin,
# \left, ...) are never an argument: \tp{\va} \text{, with } is not a product.
# Neither is an operator, a relation or a row of dots.
_NOT_ARGS = ("text|textrm|textit|textbf|mbox|quad|qquad|tp"
             "|begin|end|left|right"
             # An operator or a relation is never a factor (gha#3098):
             # \tp{\mA} \otimes \mB is a Kronecker product, not \tp{\mA} times \otimes.
             "|otimes|oplus|odot|ominus|circ|bullet|times|div|pm|mp|cdot|cd"
             "|sim|approx|equiv|cong|propto|eqdef|le|leq|ge|geq|ne|neq|ll|gg"
             "|in|notin|subset|subseteq|to|mapsto|mid|given|cdots|ldots|dots|vdots|ddots")
_MACRO_ARG = (r"\\(?!(?:" + _NOT_ARGS + r")(?![A-Za-z]))"
              r"[A-Za-z]+(?![A-Za-z])")
_SUBSCRIPT = r"(?:_(?:[A-Za-z0-9]|\{[^{}]*\}))?"
ARG_PATTERN = r"(?:(?:" + _MACRO_ARG + r"|[A-Za-z0-9]+)" + _SUBSCRIPT + ")"
# A transpose product's argument may also be a macro applied to one braced
# group, such as \paren{\vX - \vmu}, other than \tp itself: \tp{a} \tp{b} is
# not an outer product of a and b.  It may not be a number: 2\tp{\vd} is a
# scalar multiple, and the 1 of ^{-1}\tp{\mQ} is an exponent.  Other macros keep
# the narrow pattern, since a braced argument there matches far more ordinary
# notation.
#
# A bare macro is an argument only when no braced group follows it, so
# \tp{\matr{Q}} is not read as \matr times Q, and a bare letter only when it
# stands alone, so the "out" of \text{factor out } is not one.  Any argument
# may carry a subscript and a superscript, as \matr{\Omega}_{11} and
# \matr{\Eigvals}^{-1} do.  A macro followed by two braced groups takes two
# arguments, so \devof{a}{b} is not \devof{a} times b.
_SUPERSCRIPT = r"(?:\^(?:[A-Za-z0-9]|\{[^{}]*\}))?"
PRODUCT_ARG_PATTERN = (r"(?:(?:" + _MACRO_ARG + r"\{(?:[^{}]|\{[^{}]*\})*\}(?!\s*\{)"
                       r"|" + _MACRO_ARG + r"(?!\s*\{)"
                       r"|(?<![A-Za-z])[A-Za-z](?![A-Za-z]))"
                       + _SUBSCRIPT + _SUPERSCRIPT + ")")


# A parenthesized superscript indexes a step, a layer, or a class, and only the
# index tells which.  So \iterpoint's bare body is matched for an iteration
# index alone, the ones check-iterate-subscripts defaults to: a number or
# another letter, as in \matr{W}^{(1)} and \ntp^{(c)}, is left to a human.
_INDEXED_BODY = "#1 ^ ( #2 )"
_ITERATION_INDICES = ("t", "\\iter")

# The fence that opens a div, with its attributes or class, or closes one.
DIV_RE = re.compile(r"^\s*:{3,}\s*(\S.*?)?[\s:]*$")

# A macro whose printed form is ordinary notation, so the form never shows that
# the macro is meant.  This holds in every repository, so it is not part of the
# default of `exclude`, which a caller's own list replaces.
DEVIATION = "devof"
# \devof with a first argument of 1: a complement, not a deviation.  Without
# braces TeX takes one character, so \devof1{p} is the same call.
COMPLEMENT_RE = re.compile(r"\\" + DEVIATION + r"\s*(?:\{\s*1\s*\}|1)\s*")
# A link or a citation, on this site or another, to the definition of a deviation.
# The div's own id, `{#def-deviation}`, is not a link.
DEVIATION_LINK_RE = re.compile(
    r"(?:\]\([^)\s]*#|@(?:\w+:)?)def-deviation(?:-pop-mean)?(?![\w-])")
# What a macro for a deviation, an error or a residual is built from.
DEVIATION_ROOTS = {DEVIATION, "devsym", "devval", "errsym", "Noise", "noise"}
MACRO_RE = re.compile(r"\\([A-Za-z]+)")
# What can open a group, each ending in its opening bracket.  After a letter or a brace,
# "(" and any square bracket may hold the argument of a function, as in f(a - b)^2,
# unless the letters are an operator that takes no brackets of its own.
GROUP_OPEN_RE = re.compile(
    r"\\paren\s*\{|\\left\s*\(|"
    r"(?:(?<![A-Za-z}])|(?<=\\sum)|(?<=\\cdot)|(?<=\\times))"
    r"(?:\\sb\s*\{|(?:(?:\\left|\\[Bb]igg?l?)\s*)?[(\[])")
SQUARE_OPEN_RE = re.compile(r"\\sqf\s*\{|" + GROUP_OPEN_RE.pattern)
CLOSING_SIZE_RE = re.compile(r"\\(?:right|[Bb]igg?r?)\s*$")
CLOSING = {"(": ")", "[": "]", "{": "}"}
SQUARED_RE = re.compile(r"[\s}]*\^\s*(?:2|\{\s*2\s*\})")
# A macro for an entry of a matrix, and the macro for that matrix.  The entry is
# suggested only in a file whose math names the matrix.  \genent, \genentb, and
# \genentc are not here: nearly all of their suggestions were real entries.
MATRIX_OF_ENTRY = {"genentd": "genmatd"}
# An argument without braces: one command or one character.
BARE_ARG_RE = re.compile(r"\\[A-Za-z]+|[^\s\\{}%]")


class Expansion(NamedTuple):
    names: Tuple[str, ...]
    body: str
    regex: "re.Pattern[str]"
    closes_first: bool = False  # the first command's group ends before the body
    sequence: bool = False  # nothing but macros of the same file
    paired: Tuple[Tuple[str, str], ...] = ()  # captures that share one script


class Finding(NamedTuple):
    line: int
    names: Tuple[str, ...]
    text: str
    same_symbol: bool = False  # two macros that print one symbol
    complement: str = ""  # what to write for a \devof that is a complement
    deviation: str = ""  # what to write for a deviation that is spelled out


def _strip_outer_braces(body: str) -> str:
    """Strip outer brace pairs that wrap the whole body."""
    body = body.strip()
    while body.startswith("{") and body.endswith("}"):
        depth = 0
        for i, ch in enumerate(body):
            depth += (ch == "{") - (ch == "}")
            if depth == 0 and i < len(body) - 1:
                return body
        body = body[1:-1].strip()
    return body


def _is_alias(tokens: List[str]) -> bool:
    return all(t.startswith("\\") and t[1:].isalpha() for t in tokens)


def _is_sequence(tokens: List[str], bodies: Dict[str, str]) -> bool:
    """Two or more macros of the same file, and nothing else."""
    return len(tokens) > 1 and _is_alias(tokens) and all(t[1:] in bodies for t in tokens)


def _is_transpose_product(tokens: List[str]) -> bool:
    """A ``\\tp`` between two arguments, as in ``#1 \\tp{#2}``."""
    placeholders = [t for t in tokens if re.fullmatch(r"#\d", t)]
    return "\\tp" in tokens and len(placeholders) >= 2


# An argument-free macro nested in a body: its name, up to where the name ends.
NAME_RE = re.compile(r"\\([A-Za-z]+)(?![A-Za-z])")
MAX_ROUNDS = 5
CALL_RE = re.compile(r"\\([A-Za-z]+)((?:\{[^{}]*\})+)")


def _expand_call(body: str, bodies: Dict[str, str]) -> str:
    """The body of the macro a body calls whole, with its arguments put in.

    ``\\ccprod{#1}{#1}`` becomes ``\\tp{#1} #1``.  A body that is anything but
    one call of a macro defined with arguments is returned unchanged.
    """
    m = CALL_RE.fullmatch(body.strip())
    if not m or m.group(1) not in bodies:
        return body
    args = re.findall(r"\{([^{}]*)\}", m.group(2))
    inner = bodies[m.group(1)]
    used = {int(d) for d in re.findall(r"#(\d)", inner)}
    if not used or max(used) != len(args):
        return body
    return re.sub(r"#(\d)", lambda d: args[int(d.group(1)) - 1], inner)


def _grouped(body: str) -> str:
    """The body in braces, unless it is one bare command, which takes what follows."""
    return body if NAME_RE.fullmatch(body) else "{" + body + "}"


def _expand_nested(body: str, bodies: Dict[str, str]) -> List[str]:
    """The body after each round of expanding the argument-free macros in it.

    ``\\bbZ_{\\geq 0}`` gives ``\\mathbb{Z}_{\\geq 0}``.  The list is empty when
    the body uses no such macro.  The rounds stop when nothing changes, and
    ``MAX_ROUNDS`` stops a macro that is defined through itself.
    """
    forms: List[str] = []
    for _ in range(MAX_ROUNDS):
        after = NAME_RE.sub(
            lambda m: (_grouped(bodies[m.group(1)])
                       if m.group(1) in bodies and "#" not in bodies[m.group(1)]
                       else m.group(0)), body)
        if after == body:
            break
        body = after
        forms.append(body)
    return forms


def _to_regex(body: str) -> "re.Pattern[str]":
    """Regex matching the body with its placeholders as wildcards."""
    seen: Set[str] = set()
    parts: List[str] = []
    tokens = TOKEN_RE.findall(body)
    arg = PRODUCT_ARG_PATTERN if _is_transpose_product(tokens) else ARG_PATTERN
    for token in tokens:
        if re.fullmatch(r"#\d", token):
            if token in seen:
                parts.append("(?P=a" + token[1] + ")")
            else:
                seen.add(token)
                parts.append("(?P<a" + token[1] + ">" + arg + ")")
        elif re.fullmatch(r"\\?[A-Za-z]+", token):
            parts.append(re.escape(token) + r"(?![A-Za-z])")
        else:
            parts.append(re.escape(token))
    return re.compile(r"(?<![A-Za-z\\])" + r"(?:\s|[{}])*".join(parts))


def _opens_on_factor(body: str) -> bool:
    """A transpose product whose body starts with an argument, as \\oprod's."""
    tokens = TOKEN_RE.findall(body)
    return (_is_transpose_product(tokens) and bool(tokens)
            and re.fullmatch(r"#\d", tokens[0]) is not None)


def _mid_product(math: str, m: "re.Match[str]") -> bool:
    """Whether a match of a product that opens on a factor starts mid-product.

    In ``\\matr{Q}\\matr{\\Eigvals}\\tp{\\matr{Q}}`` the last two factors are
    the middle of a longer product, so a factor (a letter, a digit or a closing
    brace) just before the match rules it out.  So does an opening brace whose
    group closes right after the first factor, as the ``\\Eigvals`` of
    ``\\matr{\\Eigvals}`` is the inside of one factor, and an enclosing
    ``\\tp{``, as in ``\\tp{\\va} \\tp{\\vb}``.  An opening brace whose group
    goes on, as in ``\\E{\\vX \\tp{\\vX}}``, starts a product.
    """
    before = math[:m.start()].rstrip()
    if not before:
        return False
    if before[-1].isalnum() or before[-1] == "}":
        return True
    if before[-1] == "{":
        if re.search(r"\\tp\s*$", before[:-1]):
            return True
        after = math[m.end("a1"):].lstrip()
        return after.startswith("}")
    return False


def _whole_groups(math: str, start: int, end: int) -> bool:
    """Whether the braces around a sequence's macros hold those macros alone.

    ``\\diff{\\vx}`` is the sequence ``\\diff\\vx``.  ``\\diff{\\vx + \\vb}`` and
    ``\\tp{\\diff} \\vx`` are not.
    """
    if math[:start].rstrip().endswith(("_", "^")):
        return False  # the first macro is a script of what comes before it
    depth = 0
    for ch in math[start:end]:
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return False
    return re.match(r"\s*\}" * depth, math[end:]) is not None


def _closes_first_group(text: str, end: int) -> Optional[bool]:
    """Whether the braced group of the command that opens ``text`` ends by ``end``.

    ``None`` when no braced group follows that command.
    """
    m = re.match(r"\\[A-Za-z]+\s*(?=\{)", text)
    if not m:
        return None
    depth = 0
    for i in range(m.end(), len(text)):
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0:
            return i < end - 1
    return False


def _group_end(text: str, start: int) -> int:
    """Where the braced group that opens at ``start`` closes, or the text's end."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0:
            return i
    return len(text)


def _script_pairs(body: str) -> Tuple[Tuple[str, str], ...]:
    """First and last placeholder of each script that holds two, as in ``b_{#1 #2}``.

    A placeholder that the body uses before the script is left out, since its
    capture is that earlier use.
    """
    pairs: List[Tuple[str, str]] = []
    for m in re.finditer(r"[_^]\s*\{", body):
        inside = body[m.end():_group_end(body, m.end() - 1)]
        names = [n for n in dict.fromkeys(re.findall(r"#(\d)", inside))
                 if f"#{n}" not in body[:m.start()]]
        if len(names) > 1:
            pairs.append((f"a{names[0]}", f"a{names[-1]}"))
    return tuple(pairs)


def _is_one_call(script: str) -> bool:
    """Whether a script is one macro with its braced arguments, and nothing else."""
    m = re.match(r"\s*\\[A-Za-z]+\s*(?=\{)", script)
    at = m.end() if m else 0
    while script[at:at + 1] == "{":
        at = _group_end(script, at) + 1
        at += len(script[at:]) - len(script[at:].lstrip())
    return m is not None and at >= len(script)


def _scripts_around(math: str, m: "re.Match[str]", name: str) -> Iterator[Tuple[int, int]]:
    """Start and end of what each braced script in the match that holds a capture contains."""
    for script in re.finditer(r"[_^]\s*\{", math):
        end = _group_end(math, script.end() - 1)
        if m.start() <= script.start() and script.end() <= m.start(name) < end:
            yield script.end(), end


def _in_one_script(math: str, m: "re.Match[str]", first: str, last: str) -> bool:
    r"""Whether one braced script inside the match holds both captures.

    In ``b_k c_k`` and ``b_{k} c_k`` the script closes before ``c_k``, so the
    text is a product and not an entry of ``b`` with two indices (gha#2996).
    ``c_{\clusterassignf{x}}`` has one index, a macro with its argument, and not
    the two indices ``\clusterassignf`` and ``x`` (gha#3211).
    """
    for start, end in _scripts_around(math, m, first):
        if m.end(last) <= end:
            return not _is_one_call(math[start:end])
    return False


def _holds_pairs(exp: Expansion, math: str, m: "re.Match[str]") -> bool:
    """Whether each script of the body that holds two placeholders holds both captures."""
    return all(_in_one_script(math, m, *pair) for pair in exp.paired)


# What may stand between a match and the end of its script: braces, blanks, and the
# one-character spacing commands.  Anything else there, a \quad or a comment too,
# drops the suggestion, since a missed one costs less than a wrong one.
SCRIPT_TAIL_RE = re.compile(r"(?:[\s}~]|\\[,;:! ])*")
# What shows that a third index follows the two matched: a comma or dots.
NEXT_INDEX_RE = re.compile(r"[\s}~]*(?:,|\\[cl]?dots(?![A-Za-z]))")


def _cuts_a_script(exp: Expansion, math: str, m: "re.Match[str]") -> bool:
    r"""Whether the match stops inside a braced script that goes on after it.

    ``\invn``'s body ends at the ``1`` of ``^{-1}``, and so does its match in
    ``x^{-1/2}``, which is no inverse (gha#3225).  A body that ends with a
    placeholder passes, since its argument can be longer than what matched.  A
    placeholder used earlier in the body too is fixed by that use, so it is no reason
    to pass.  In a script of two indices the rest can be a third index instead, as in
    ``a_{i_1 i_2 \cdots i_k}``, and then the macro does not fit (gha#3228).
    """
    last = exp.body[-2:]
    if last[0] == "#" and exp.body.count(last) == 1:
        return any(f"a{last[1]}" == b and NEXT_INDEX_RE.match(math, m.end(), end)
                   for a, b in exp.paired for _, end in _scripts_around(math, m, a))
    for script in re.finditer(r"[_^]\s*\{", math[m.start():m.end()]):
        end = _group_end(math, m.start() + script.end() - 1)
        if m.end() < end and not SCRIPT_TAIL_RE.fullmatch(math, m.end(), end):
            return True
    return False


def _matches(exp: Expansion, math: str) -> Iterator["re.Match[str]"]:
    r"""The matches of an expansion whose paired captures share one script.

    The pattern is greedy, so in ``a_{ij} x`` it first takes ``ij`` and ``x`` as the
    two indices.  Such a match is tried again on the text up to the end of the
    script, which gives ``i`` and ``j`` (gha#3215).  When that fails too, the search
    goes on just after the start of the match, so in ``b_k b_{ij}`` the entry after
    the product's first factor is still found.  A match that cuts a script short is
    dropped.
    """
    at = 0
    while True:
        m = exp.regex.search(math, at)
        if m is None:
            return
        start = m.start()
        if not _holds_pairs(exp, math, m):
            shorter = [exp.regex.match(math, start, end) for first, _ in exp.paired
                       for _, end in _scripts_around(math, m, first)]
            m = next((s for s in shorter if s and _holds_pairs(exp, math, s)), None)
        if m and _cuts_a_script(exp, math, m):
            m = None
        if m:
            yield m
        at = m.end() if m else start + 1


def load_bodies(path: str) -> Optional[Dict[str, str]]:
    """Each macro's body in a macros file, or ``None`` if unreadable."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    bodies: Dict[str, str] = {}
    for line in text.splitlines():
        m = DEF_RE.match(line)
        if m:
            name = m.group("n1") or m.group("n2")
            bodies.setdefault(
                name, _strip_outer_braces(_strip_outer_braces(m.group("body"))))
    return bodies


def _alias_root(name: str, bodies: Dict[str, str]) -> str:
    """The macro of the same file that ``name`` is only another name for."""
    for _ in range(MAX_ROUNDS):
        m = NAME_RE.fullmatch(bodies[name])
        if not m or m.group(1) not in bodies:
            break
        name = m.group(1)
    return name


def _printed(body: str, bodies: Dict[str, str]) -> str:
    """The tokens of a body, once every argument-free macro in it is expanded."""
    return " ".join(TOKEN_RE.findall([body, *_expand_nested(body, bodies)][-1]))


_OPERATOR_RE = re.compile(r"\\(?:" + _NOT_ARGS + r")")


def shared_symbols(bodies: Dict[str, str], exclude: Set[str]) -> Dict[str, str]:
    """What each argument-free macro prints, for those that print the same symbol.

    An operator or a relation, such as ``\\cdot``, is not a symbol for an object,
    so two macros that print one are left out.
    """
    printed: Dict[str, str] = {}
    for name, body in bodies.items():
        if name in exclude or "#" in body:
            continue
        symbol = _printed(body, bodies)
        if symbol and not _OPERATOR_RE.fullmatch(symbol):
            printed[name] = symbol
    counts = Counter(printed.values())
    return {name: symbol for name, symbol in printed.items() if counts[symbol] > 1}


def load_expansions(bodies: Dict[str, str], exclude: Set[str]) -> List[Expansion]:
    """The expansion table of the macros in a file."""
    by_body: Dict[str, List[str]] = {}
    closing: Dict[str, bool] = {}
    paired: Dict[str, Tuple[Tuple[str, str], ...]] = {}
    sequences: Set[str] = set()
    for name, body in bodies.items():
        if name in exclude or name == DEVIATION:
            continue
        if _is_sequence(TOKEN_RE.findall(body), bodies):
            key = " ".join(TOKEN_RE.findall(body))
            sequences.add(key)
            by_body.setdefault(key, []).append(name)
            continue
        # Both spellings: the body as written, and, when that is one call of a
        # transpose product, the product's body (\stprod's \ccprod{#1}{#1} is
        # \tp{#1} #1).  Other calls are left as written, as before.
        expanded = _expand_call(body, bodies)
        for form in dict.fromkeys((body, expanded)):
            tokens = TOKEN_RE.findall(form)
            if _is_alias(tokens):
                continue
            product = _is_transpose_product(tokens)
            if form is expanded and form != body and not product:
                continue
            if len(tokens) < MIN_TOKENS and not product:
                continue
            for spelled in (form, *_expand_nested(form, bodies)):
                key = " ".join(TOKEN_RE.findall(spelled))
                paired.setdefault(key, _script_pairs(spelled))
                spelled = _strip_outer_braces(spelled)
                # \powf's {\paren{#1}}^{#2} opens with a brace of its own (gha#2967).
                opened = spelled.lstrip("{ ")
                closing.setdefault(
                    key, _closes_first_group(opened, len(opened)) is True)
                if name not in by_body.setdefault(key, []):
                    by_body[key].append(name)
    return [Expansion(tuple(names), key, _to_regex(key), closing.get(key, False), key in sequences,
                      paired.get(key, ()))
            for key, names in by_body.items()]


def matrix_patterns(bodies: Dict[str, str]) -> Dict[str, "re.Pattern[str]"]:
    """What names the matrix of each macro in ``MATRIX_OF_ENTRY``.

    ``\\matr{D}`` written out, or any argument-free macro that prints it.  A macro
    whose matrix the file does not define gets no pattern.
    """
    printed = {name: _printed(body, bodies)
               for name, body in bodies.items() if "#" not in body}
    patterns: Dict[str, "re.Pattern[str]"] = {}
    for entry, matrix in MATRIX_OF_ENTRY.items():
        if matrix not in printed:
            continue
        names = [name for name, symbol in printed.items() if symbol == printed[matrix]]
        patterns[entry] = re.compile(
            _to_regex(printed[matrix]).pattern
            + r"|\\(?:" + "|".join(names) + r")(?![A-Za-z])")
    return patterns


def for_file(expansions: List[Expansion], lines: List[str],
             matrices: Dict[str, "re.Pattern[str]"]) -> List[Expansion]:
    """The table without the entry macros whose matrix this file never names."""
    math = "\n".join(span for line in _math_lines(lines) for span in line.spans)
    unnamed = {entry for entry in MATRIX_OF_ENTRY
               if entry not in matrices or not matrices[entry].search(math)}
    table = [exp._replace(names=tuple(n for n in exp.names if n not in unnamed))
             for exp in expansions]
    return [exp for exp in table if exp.names]


# The math-span scanner lives in check-common (shared with check-precedence-parens).
_math_spans = mdmask.math_spans


def _quoted(math: str, start: int, end: int) -> str:
    r"""The matched text with the closing braces of the groups it opens.

    A match ends at its last token, so the one in ``b_{ij}`` stops before the
    brace (gha#3223).  Only the quotation grows: overlapping matches are compared
    by length, so a longer match could change which macro is reported.
    """
    unclosed = 0
    for brace in re.findall(r"\\.|[{}]", math[start:end]):  # \{ opens no group
        if brace == "{":
            unclosed += 1
        elif brace == "}" and unclosed:
            unclosed -= 1
    closing = re.compile(r"(?:\s*\}){0,%d}" % unclosed).match(math, end)
    return math[start:closing.end()]


def expansion_hits(math: str, expansions: List[Expansion], line: str = ""
                   ) -> List[Tuple[Tuple[str, ...], str]]:
    """``(names, matched text)`` for each longest, non-overlapping match.

    ``math`` is one math span, so no match crosses the prose between two.
    ``line`` is all the math on its line: a macro used there is not reported.
    """
    found: List[Tuple[int, int, Tuple[str, ...]]] = []
    for exp in expansions:
        if any("\\" + n in (line or math) for n in exp.names):
            continue
        check_start = _opens_on_factor(exp.body)
        for m in _matches(exp, math):
            if check_start and _mid_product(math, m):
                continue
            if exp.sequence and not _whole_groups(math, m.start(), m.end()):
                continue
            # \underbrace{\vu_i ...}: the match ran out of the group that the
            # body closes, so its "_i" is not the subscript of \underbrace.
            if exp.closes_first and _closes_first_group(
                    math[m.start():], m.end() - m.start()) is False:
                continue
            if exp.body == _INDEXED_BODY and m.group("a2") not in _ITERATION_INDICES:
                continue
            found.append((m.start(), m.end(), exp.names))
    found.sort(key=lambda f: (-(f[1] - f[0]), f[0]))
    kept: Dict[Tuple[int, int], Tuple[str, ...]] = {}
    for start, end, names in found:
        if (start, end) in kept:
            kept[(start, end)] += tuple(n for n in names
                                        if n not in kept[(start, end)])
        elif all(end <= s or start >= e for s, e in kept):
            kept[(start, end)] = names
    return [(names, _quoted(math, s, e)) for (s, e), names in sorted(kept.items())]


class MathLine(NamedTuple):
    number: int
    raw: str
    spans: List[str]
    continues: bool  # the first span goes on from the line before
    open: bool  # the last span goes on into the next line


def _math_lines(lines: List[str]) -> Iterator[MathLine]:
    """The lines that hold math, outside front matter, code and comments."""
    fence: Optional[Tuple[str, int]] = None  # (marker, length)
    in_comment = False
    in_display = False
    in_front = bool(lines) and lines[0].strip() == "---"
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
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        continues = in_display
        spans, in_display = _math_spans(masked, in_display)
        if spans:
            yield MathLine(number, raw, [masked[s:e] for s, e in spans],
                           continues, in_display)


def _allowed(lines: List[str], number: int) -> bool:
    """Whether a line, or the one before it, carries the allow comment."""
    return any(ALLOW_RE.search(line) for line in lines[max(number - 2, 0):number])


def scan_file(lines: List[str], expansions: List[Expansion]
              ) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    found: List[Finding] = []
    for math in _math_lines(lines):
        if _allowed(lines, math.number) or DEF_RE.match(math.raw):
            continue
        line = " ".join(math.spans)
        for span in math.spans:
            for names, text in expansion_hits(span, expansions, line):
                found.append(Finding(math.number, names, text))
    return found, len(lines)


def complement_hits(lines: List[str]) -> List[Finding]:
    r"""One finding for each ``\devof`` whose first argument is ``1``."""
    found: List[Finding] = []
    for math in _math_lines(lines):
        if _allowed(lines, math.number) or DEF_RE.match(math.raw):
            continue
        for span in math.spans:
            for m in COMPLEMENT_RE.finditer(span):
                end = m.end()
                second = "..."  # no second argument that this line shows whole
                bare = BARE_ARG_RE.match(span, end)
                if bare:
                    second, end = bare.group(), bare.end()
                elif span[end:end + 1] == "{" and _group_end(span, end) < len(span):
                    close = _group_end(span, end)
                    second, end = span[end + 1:close].strip(), close + 1
                found.append(Finding(math.number, (DEVIATION,), span[m.start():end].strip(),
                                     complement=f"\\paren{{1 - {second}}}"))
    return found


def _expressions(lines: List[str]) -> Iterator[List[Tuple[int, str]]]:
    """Each math expression, as the numbered pieces of the lines it covers."""
    pending: List[Tuple[int, str]] = []
    for math in _math_lines(lines):
        for i, span in enumerate(math.spans):
            pending.append((math.number, span))
            if not (math.open and i == len(math.spans) - 1):
                yield pending
                pending = []


# A macro name with the subscript that follows it, which is part of the symbol.
SUBSCRIPTED_RE = re.compile(
    r"\\([A-Za-z]+)(?![A-Za-z])"
    r"(?:\s*_\s*(\\[A-Za-z]+|\{(?:[^{}]|\{[^{}]*\})*\}|[^\s{}\\]))?")


def same_symbol_hits(lines: List[str], symbols: Dict[str, str],
                     bodies: Dict[str, str], keep: Optional[Set[int]] = None
                     ) -> List[Finding]:
    """One finding for each symbol that two macros print in one expression.

    ``keep`` holds the line numbers that count, or ``None`` for all of them.
    The finding is on the first such line that uses one of the macros.
    """
    found: List[Finding] = []
    for pieces in _expressions(lines):
        uses: Dict[str, List[Tuple[int, str]]] = {}
        for number, text in pieces:
            for m in SUBSCRIPTED_RE.finditer(text):
                if m.group(1) in symbols:
                    script = "".join(re.findall(r"[^\s{}]", m.group(2) or ""))
                    uses.setdefault(symbols[m.group(1)] + "_" + script, []).append(
                        (number, m.group(1)))
        for used in uses.values():
            names = tuple(dict.fromkeys(name for _, name in used))
            changed = [n for n, _ in used if keep is None or n in keep]
            if (len({_alias_root(name, bodies) for name in names}) < 2 or not changed
                    or any(_allowed(lines, n) for n, _ in pieces)):
                continue
            found.append(Finding(changed[0], names, symbols[names[0]], True))
    return found


def _outermost_divs(lines: List[str]) -> List[Tuple[int, int]]:
    """The first and last line number of each div that no other div holds."""
    fence: Optional[Tuple[str, int]] = None  # (marker, length)
    in_comment = False
    depth = start = 0
    found: List[Tuple[int, int]] = []
    for number, raw in enumerate(lines, 1):
        m = mdmask.FENCE_RE.match(raw)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                    and not m.group(2):
                fence = None
            continue
        if m and not in_comment:
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        div = DIV_RE.match(masked)
        if not div:
            continue
        if div.group(1):
            depth += 1
            start = number if depth == 1 else start
        elif depth:
            depth -= 1
            if not depth:
                found.append((start, number))
    return found + ([(start, len(lines))] if depth else [])


def _group(math: str, opening: "re.Match[str]") -> Optional[Tuple[str, int]]:
    """What is inside the bracket that ``opening`` ends in, and where it closes."""
    bracket = opening.group()[-1]
    depth = 0
    for end in range(opening.end() - 1, len(math)):
        depth += (math[end] == bracket) - (math[end] == CLOSING[bracket])
        if not depth:
            return CLOSING_SIZE_RE.sub("", math[opening.end():end]), end
    return None


def _ungrouped(math: str) -> str:
    """The text without the brackets that hold all of it, as in ``\\paren{a - b}``."""
    math = math.strip()
    opening = GROUP_OPEN_RE.match(math)
    group = _group(math, opening) if opening else None
    return _ungrouped(group[0]) if group and group[1] == len(math) - 1 else math


def _difference(math: str) -> Optional[Tuple[str, str]]:
    """``(a, b)`` when the text is ``a - b`` and holds no other sum."""
    depth = 0
    signs = []
    for i, char in enumerate(math):
        depth += (char in "{([") - (char in "})]")
        if not depth and char in "+-":
            signs.append(i)
    if len(signs) != 1 or math[signs[0]] == "+":
        return None
    first, second = math[:signs[0]].strip(), math[signs[0] + 1:].strip()
    # A number is no reference value, 1 - p is a complement, and a sign with one side
    # is no difference.
    if not first or not second or first == "1" or re.fullmatch(r"[\d.]+", second):
        return None
    return first, second


def _squared_differences(math: str) -> Iterator[Tuple[int, str, str]]:
    """``(position, a, b)`` for each ``(a - b)^2``, in any of its forms."""
    past = 0  # the end of the last one, so that its inner brackets count once
    for m in SQUARE_OPEN_RE.finditer(math):
        group = _group(math, m)
        if group is None or m.start() < past:
            continue
        inside = _difference(_ungrouped(group[0]))
        if inside and (m.group().startswith("\\sqf") or SQUARED_RE.match(math, group[1] + 1)):
            past = group[1]
            yield (m.start(), *inside)


def deviation_macros(bodies: Dict[str, str]) -> Set[str]:
    r"""Each macro that prints a deviation, an error or a residual, as ``\devn``.

    A macro with a fraction prints a formula that uses one, such as a log-likelihood.
    """
    found = set(DEVIATION_ROOTS)
    size = 0
    while size != len(found):
        size = len(found)
        found |= {name for name, body in bodies.items()
                  if "\\frac" not in body and not found.isdisjoint(MACRO_RE.findall(body))}
    return found


def deviation_hits(lines: List[str], bodies: Dict[str, str]) -> List[Finding]:
    """One finding for each squared difference in a div that links a deviation."""
    masked: Dict[int, str] = {}
    in_comment = False
    for number, raw in enumerate(lines, 1):
        masked[number], in_comment = mdmask.mask_markdown_line(raw, in_comment)
    divs = [(start, end) for start, end in _outermost_divs(lines)
            if any(DEVIATION_LINK_RE.search(masked[n]) for n in range(start, end + 1))]
    if DEVIATION not in bodies or not divs:
        return []
    macros = deviation_macros(bodies)
    found: List[Finding] = []
    for start, end in divs:
        inside = [e for e in _expressions(lines) if start <= e[0][0] <= end]
        used = {name for e in inside for _, text in e for name in MACRO_RE.findall(text)}
        if used & macros:
            continue
        for pieces in inside:
            text = "\n".join(piece for _, piece in pieces)
            for position, first, second in _squared_differences(text):
                number = pieces[text.count("\n", 0, position)][0]
                if not _allowed(lines, number):
                    first, second = " ".join(first.split()), " ".join(second.split())
                    found.append(Finding(number, (DEVIATION,), f"{first} - {second}",
                                         deviation=f"\\devof{{{first}}}{{{second}}}^2"))
    return found


def format_message(finding: Finding) -> str:
    if finding.deviation:
        return (f"{finding.text} is squared in a div that links the definition of a "
                f"deviation, and no macro in the div says that it is one; write "
                f"{finding.deviation}, or a symbol for the deviation such as \\devn, or, if "
                f"it is not a deviation, mark it with "
                f"<!-- check-macro-expansions: allow: <reason> -->.")
    if finding.complement:
        return (f"{finding.text} -> {finding.complement}: \\{DEVIATION} names a deviation, "
                f"a value minus a reference such as a mean, and 1 minus a quantity is its "
                f"complement; write the subtraction, or, if 1 is an observed value, mark it "
                f"with <!-- check-macro-expansions: allow: <reason> -->.")
    if finding.same_symbol:
        macros = " and ".join("\\" + n for n in finding.names)
        return (f"{macros} print the same symbol ({finding.text}) in one expression, "
                f"so a reader cannot tell them apart; give one of the objects another "
                f"symbol, or, if they are one object, use one macro for it; mark a "
                f"deliberate use with <!-- check-macro-expansions: allow: <reason> -->.")
    macros = " or ".join("\\" + n for n in finding.names)
    return (f"{finding.text} -> {macros}: this expression spells out what "
            f"{macros} already says; write the macro, or mark a deliberate "
            f"derivation step with <!-- check-macro-expansions: allow: <reason> -->.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              bodies: Dict[str, str], exclude: Set[str], whole_tree: bool) -> Report:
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
        diff = diffscope.run_git([*engine.GIT_DIFF_ARGS, base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}

    expansions = load_expansions(bodies, exclude)
    symbols = shared_symbols(bodies, exclude)
    matrices = matrix_patterns(bodies)
    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        by_line = scan_file(content, for_file(expansions, content, matrices))[0]
        if DEVIATION not in exclude:
            by_line += complement_hits(content) + deviation_hits(content, bodies)
        for finding in by_line:
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
        findings += [(rel, f) for f in same_symbol_hits(content, symbols, bodies, keep)]
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CME_BASE_REF", "").strip()
    macros_file = (os.environ.get("CME_MACROS_FILE", "").strip()
                   or DEFAULT_MACROS_FILE)
    globs = os.environ.get("CME_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CME_PATHS_IGNORE", "")))
    exclude = {n.lstrip("\\") for n in diffscope.split_list(os.environ.get("CME_EXCLUDE", ""))}
    fail = diffscope.env_flag("CME_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CME_WHOLE_TREE", False)

    bodies = load_bodies(macros_file)
    if bodies is None:
        print(
            f"::warning::Skipping the macro-expansion check: macros file "
            f"'{macros_file}' not found. Check out the latex-macros submodule "
            f"(submodules: true) or set 'macros-file'."
        )
        return 0

    report = run_check(base_ref, globs, ignores, bodies, exclude, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        # With no base-ref (a push run) the skip is expected, so it is not an annotation.
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the macro-expansion check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every use the repository already has)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s) "
        f"against {len(bodies)} macro(s) from {macros_file} (scope: {scope})."
    )
    if not report.findings:
        print("No math spells out a shared macro's expansion, "
              "no expression prints one symbol for two macros, "
              f"no \\{DEVIATION} is a complement, "
              "and no div that links a deviation writes one out.")
        return 0

    severity = "error" if fail else "warning"
    for rel, finding in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={finding.line}::"
              f"{format_message(finding)}")
    same = sum(f.same_symbol for _, f in report.findings)
    complements = sum(bool(f.complement) for _, f in report.findings)
    deviations = sum(bool(f.deviation) for _, f in report.findings)
    expansions = len(report.findings) - same - complements - deviations
    print(f"\n{expansions} expression(s) spell out a shared "
          f"macro's expansion, {same} print one symbol for two macros, "
          f"{complements} write a complement with \\{DEVIATION}, and "
          f"{deviations} write out a deviation.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
