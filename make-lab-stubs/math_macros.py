# check-one-function-per-file: allow-multiple
"""Read the shared math macros file (Morrison-Lab/macros ``macros.qmd``), and expand its macros."""

from __future__ import annotations  # `str | None` on Python 3.9

import re
import sys
from pathlib import Path

COMMAND_START = re.compile(r"^\\(def|providecommand|newcommand|renewcommand)\b")
# TeX's delimited \def: `\def\sumi1n{...}` defines `\sumi`, to be followed by
# the literal text `1n`. LaTeX handles it; MathJax's macro table cannot.
DELIMITED_DEF = re.compile(r"^\\def\\([A-Za-z]+)([^A-Za-z{\s#\\][^{#]*)\{")
FENCE = r"^(`{3,}|~{3,}).*?^\1[ \t]*$"
# Code (a fence or a code span) is left alone; math is the rest's $...$ and $$...$$.
CODE = re.compile(FENCE + r"|`[^`\n]+`", re.MULTILINE | re.DOTALL)
# Inline math may cross one line break but not a blank line,
# and a closing $ followed by a digit closes nothing, as in Pandoc.
MATH = re.compile(
    r"\$\$.+?\$\$|(?<![\\$])\$(?!\s)(?:[^$\n]|\n(?![ \t]*\n))+?(?<!\s)\$(?!\d)", re.DOTALL)
# A control sequence, a run of whitespace, or one character.
TOKEN = re.compile(r"\\(?:[A-Za-z]+|.)|\s+|.", re.DOTALL)
MAX_EXPANSIONS = 10_000
# A symbol in a text-mode box, raised or not, as in \vecf:
# \raise.3ex\hbox{$\sim$}
MATH_BOX = re.compile(r"(?:\\raise[\d.]+ex)?\\hbox\{\$([^$]*)\$\}")


def brace_balance(text):
    balance = 0
    backslashes = 0
    for ch in text:
        if ch == "\\":
            backslashes += 1
            continue
        escaped = backslashes % 2 == 1
        backslashes = 0
        if ch == "{" and not escaped:
            balance += 1
        elif ch == "}" and not escaped:
            balance -= 1
    return balance


def brace_content(text, start):
    """Return (content, next index) for the brace group opening at `start`."""
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    backslashes = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "\\":
            backslashes += 1
            continue
        escaped = backslashes % 2 == 1
        backslashes = 0
        if escaped:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
    return None


def skip_space(text, i):
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def parse_definition(text):
    """Parse one definition into (name, body, argument count), or None."""
    if text.startswith("\\def\\"):
        i = len("\\def\\")
        name = ""
        while i < len(text) and not (text[i].isspace() or text[i] == "{"):
            name += text[i]
            i += 1
        body = brace_content(text, skip_space(text, i))
        # A TeX control sequence is a run of letters or one other character;
        # anything else (`\def\name#1{...}`) is a signature this parser
        # does not read, so it goes to the failures.
        valid_name = name.isalpha() or (len(name) == 1 and not name.isalpha())
        if not valid_name or body is None:
            return None
        args = [int(n) for n in re.findall(r"#(\d)", body[0])]
        return name, body[0], max(args, default=0)
    match = re.match(r"^\\(providecommand|newcommand|renewcommand)", text)
    if not match:
        return None
    i = skip_space(text, match.end())
    name_block = brace_content(text, i)
    if name_block is None or not name_block[0].startswith("\\"):
        return None
    name = name_block[0][1:]
    i = skip_space(text, name_block[1])
    argc = 0
    if i < len(text) and text[i] == "[":
        close = text.index("]", i)
        argc = int(text[i + 1:close] or 0)
        i = skip_space(text, close + 1)
    body = brace_content(text, i)
    if body is None:
        return None
    return name, body[0], argc


def parse_macros(source, failures=None, delimited=None):
    r"""Parse every definition.

    Delimited `\def`s go to `delimited` (they work in the PDF only), and any
    other definition that cannot be parsed goes to `failures`.
    """
    macros = {}
    current = ""
    for raw in source.splitlines():
        line = raw.strip()
        if not line or line.startswith(("%", "<!--")):
            continue
        if current or COMMAND_START.match(line):
            current = f"{current}\n{line}" if current else line
        else:
            continue
        balance = brace_balance(current)
        if balance < 0:
            current = ""
            continue
        if balance != 0:
            continue
        delim = DELIMITED_DEF.match(current)
        if delim:
            if delimited is not None:
                delimited.append(delim.group(1) + delim.group(2))
            current = ""
            continue
        parsed = parse_definition(current)
        if parsed:
            name, body, argc = parsed
            macros[name] = [body, argc] if argc else body
        elif failures is not None:
            failures.append(current)
        current = ""
    return macros


def load_macros(source: Path) -> dict:
    if not source.exists():
        sys.exit(f"{source} is missing: run `git submodule update --init latex-macros`")
    return parse_macros(source.read_text(encoding="utf-8"))


def definition(macros: dict, name: str) -> tuple[str, int]:
    """A macro's body and argument count, with no ``$``-delimited box.

    A ``$`` inside a body would end the Markdown math span of a stub,
    so a boxed symbol stays in math mode instead.
    That drops its raise, which KaTeX (notebooks in VS Code) does not support.
    """
    value = macros[name]
    body, argc = (value[0], value[1]) if isinstance(value, list) else (value, 0)
    return MATH_BOX.sub(r"{\1}", body), argc


def control_sequence(token: str) -> str | None:
    """The name of a control sequence, a word (``\\alpha``) or a symbol (``\\'``), else None."""
    return token[1:] if len(token) > 1 and token[0] == "\\" else None


def control_word(token: str) -> str | None:
    """The name of a control word token (``\\alpha``), else None."""
    name = control_sequence(token)
    return name if name and name[0].isalpha() else None


def read_argument(stack: list) -> list:
    """Pop one undelimited argument off ``stack``: a brace group's tokens, or one token."""
    while stack and stack[-1][0].isspace():
        stack.pop()
    if not stack:
        raise ValueError("a macro is missing an argument")
    first = stack.pop()
    if first[0] == "}":
        raise ValueError("a macro's argument is an extra }")
    if first[0] != "{":
        return [first]
    group, depth = [], 1
    while stack:
        token = stack.pop()
        depth += {"{": 1, "}": -1}.get(token[0], 0)
        if depth == 0:
            return group
        group.append(token)
    raise ValueError("a macro argument's brace group is not closed")


def substitute(body: str, args: list, active: frozenset) -> list:
    """The tokens of ``body`` with each ``#n`` replaced by argument n's tokens."""
    tokens = TOKEN.findall(body)
    out = []
    i = 0
    while i < len(tokens):
        if tokens[i] == "#" and i + 1 < len(tokens) and tokens[i + 1].isdigit():
            out += args[int(tokens[i + 1]) - 1]
            i += 2
            continue
        out.append((tokens[i], active))
        i += 1
    return out


def expand_macros(text: str, macros: dict, kept: set | None = None) -> str:
    """Expand every macro in ``macros`` within ``text``, as TeX expands them.

    The expansion is put back in front of the rest of the text,
    so a command in a body takes its arguments from what follows
    (``\\Var`` is ``\\var``, and ``\\var`` takes the argument after ``\\Var``).
    A macro is not expanded inside its own body, so a body that names the
    command it redefines (``\\exp``) keeps the built-in.
    A macro whose body still holds a ``$`` after ``definition`` is kept
    as written, with its arguments, since that ``$`` would end the Markdown math span,
    and its name is added to ``kept``.
    A macro that calls such a macro is still expanded.
    """
    kept = kept if kept is not None else set()
    # Only a body that holds a $ itself: a macro calling one expands around it.
    dollars = {name for name in macros if "$" in definition(macros, name)[0]}
    stack = [(token, frozenset()) for token in reversed(TOKEN.findall(text))]
    out = []
    budget = MAX_EXPANSIONS

    def emit(token: str) -> None:
        # A control word must not run into a letter that follows it.
        if out and control_word(out[-1]) and token[0].isalpha():
            out.append(" ")
        out.append(token)

    while stack:
        token, active = stack.pop()
        name = control_sequence(token)
        if name not in macros or name in active:
            emit(token)
            continue
        budget -= 1
        if budget < 0:
            raise ValueError("macro expansion did not terminate")
        body, argc = definition(macros, name)
        args = [read_argument(stack) for _ in range(argc)]
        if name in dollars:
            kept.add(name)
            emit(token)
            # Its arguments, braced, go back on the stack, so their own macros expand.
            braced = [tok for arg in args for tok in [("{", active), *arg, ("}", active)]]
            stack += reversed(braced)
            continue
        stack += reversed(substitute(body, args, active | {name}))
    return "".join(out)


def map_prose(text: str, replace) -> str:
    """``text`` with ``replace`` applied to each piece of it that is not code."""
    out = []
    i = 0
    for code in CODE.finditer(text):
        out += [replace(text[i:code.start()]), code.group(0)]
        i = code.end()
    return "".join([*out, replace(text[i:])])


def expand_math(text: str, macros: dict, kept: set | None = None) -> str:
    """Expand the macros in each math span of ``text``, leaving code alone."""
    def expand(match: re.Match) -> str:
        return expand_macros(match.group(0), macros, kept=kept)

    return map_prose(text, lambda prose: MATH.sub(expand, prose))
