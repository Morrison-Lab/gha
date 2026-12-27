# check-one-function-per-file: allow-multiple
r"""
Find chained equalities: one row of math holding two or more equals signs.

psw's rule "One equals sign per line" (Ezra, 2026-10-08, gha#1037) puts at
most one equals sign on each row of math. ``$a = b = c$`` and an aligned row
``&= b = c \\`` are chains, and a chain asks the reader to find where each
step starts and ends.

What is counted: ``=`` outside braces, parentheses and brackets, so the
index of ``\sum_{i=1}^n`` and the event of ``\Pr(X = x)`` do not count, and
neither do ``:=``, ``\eqdef``, ``\ne``, ``<=``, ``>=`` or ``==``.

What ends a chain: a row break (``\\``), a comma or semicolon, ``\quad``,
``\qquad``, ``\text{...}``, an implication or other connective, and a column
break ``&`` that no relation follows. So ``x = 1, \quad y = 2`` and a
``cases`` row ``1 & c = 0`` are not chains, while ``a &= b = c`` is one.
"""

import re
from typing import List, NamedTuple, Optional, Tuple

ALLOW_RE = re.compile(r"check-equation-runs:\s*allow:\s*[^\s-]")
FENCE_RE = re.compile(r"^[ \t>]*(`{3,}|~{3,})(.*)$")
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(?:.*?[^`])\1(?!`)", re.S)
MATH_RE = re.compile(
    r"(?<!\\)\$\$(?P<display>(?:\\.|[^\\$]|\$(?!\$))+?)\$\$"
    r"|(?<![\\$])\$(?![\s$])(?P<inline>(?:\\.|[^$\\\n]|\n(?!\s*\n))+?)(?<!\s)\$(?!\d)", re.S)
EQUALS_RE = re.compile(r"(?<![<>!:=\\])=(?!=)")
ROW_RE = re.compile(r"\\\\(?:\[[^\]]*\])?")
RELATION_AFTER_AMP_RE = re.compile(r"\s*(?:=|<|>|\\[A-Za-z]+)")
BREAK_RE = re.compile(
    r"[,;]|\\(?:quad|qquad|text|textrm|implies|impliedby|iff|land|lor|to|mapsto|mid"
    r"|Rightarrow|Leftarrow|Leftrightarrow|Longrightarrow|Longleftrightarrow|colon|begin|end)(?![A-Za-z])")


class Chain(NamedTuple):
    line: int
    lines: Tuple[int, ...]
    count: int
    row: str


def _visible_text(lines: List[str]) -> str:
    """The lines joined, with front matter, fences, comments and code blanked."""
    out: List[str] = []
    fence: Optional[str] = None
    in_front = bool(lines) and lines[0].strip() == "---"
    for idx, raw in enumerate(lines):
        text = raw.rstrip("\n")
        match = FENCE_RE.match(text)
        if in_front:
            in_front = idx == 0 or text.strip() not in ("---", "...")
            text = ""
        elif fence is not None:
            if match and match.group(1).startswith(fence) and not match.group(2).strip():
                fence = None
            text = ""
        elif match and "`" not in match.group(2):
            fence, text = match.group(1), ""
        out.append(re.sub(r"^\s*(?:>\s?)+", lambda m: " " * len(m.group(0)), text))
    joined = "\n".join(out)
    pos = joined.find("<!--")
    while pos >= 0:
        end = joined.find("-->", pos)
        end = len(joined) if end < 0 else end + 3
        joined = joined[:pos] + _blank(joined[pos:end]) + joined[end:]
        pos = joined.find("<!--", end)
    return joined


def _blank(text: str, fill: str = " ") -> str:
    return re.sub(r"[^\n]", fill, text)


def _top_level(tex: str) -> str:
    """``tex`` with everything inside braces, parentheses and brackets blanked."""
    out, depth, i = [], 0, 0
    while i < len(tex):
        char = tex[i]
        if char == "\\" and i + 1 < len(tex):
            out.append(tex[i:i + 2] if depth == 0 else "  ")
            i += 2
            continue
        if char in ")]}":
            depth = max(depth - 1, 0)
        out.append(char if depth == 0 or char == "\n" else " ")
        if char in "([{":
            depth += 1
        i += 1
    return "".join(out)


def _longest_chain(row: str) -> int:
    """The most equals signs in one chain of a top-level row."""
    cuts = [m.start() for m in BREAK_RE.finditer(row)]
    cuts += [m.start() for m in re.finditer(r"(?<!\\)&", row)
             if not RELATION_AFTER_AMP_RE.match(row, m.end())]
    bounds = [0, *sorted(cuts), len(row)]
    return max(len(EQUALS_RE.findall(row[a:b])) for a, b in zip(bounds, bounds[1:]))


def scan_chains(lines: List[str]) -> List[Chain]:
    """Every row of math in ``lines`` that chains two or more equals signs."""
    text = _visible_text(lines)
    # A letter, not a space, so `$a = `r b`$` still closes its math.
    code_free = CODE_SPAN_RE.sub(lambda m: _blank(m.group(0), "x"), text)
    chains: List[Chain] = []
    for math in MATH_RE.finditer(code_free):
        kind = "display" if math.group("display") is not None else "inline"
        body, offset = math.group(kind), math.start(kind)
        top = _top_level(body)
        breaks = [(m.start(), m.end()) for m in ROW_RE.finditer(top)]
        starts = [0, *(end for _, end in breaks)]
        ends = [*(start for start, _ in breaks), len(top)]
        for start, end in zip(starts, ends):
            count = _longest_chain(top[start:end])
            if count < 2:
                continue
            row = body[start:end]
            lead = len(row) - len(row.lstrip())
            first = code_free.count("\n", 0, offset + start + lead)
            last = first + row.strip().count("\n")
            opening = code_free.count("\n", 0, math.start())
            near = [opening - 1, opening, *range(first, last + 1)]
            equals = EQUALS_RE.search(top, start, end)
            shown = code_free.count("\n", 0, offset + equals.start()) if equals else first
            if any(ALLOW_RE.search(lines[i]) for i in near if i >= 0):
                continue
            chains.append(Chain(shown + 1, tuple(range(first + 1, last + 2)), count,
                                " ".join(row.split())))
    return chains
