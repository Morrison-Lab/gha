# check-one-function-per-file: allow-multiple
r"""The formulas in a paragraph, found by the rules of Pandoc's Markdown reader.

A dollar sign alone does not open a formula: "It costs $5" has none. So the
whole paragraph is read, and a ``$`` or ``$$`` that no other one closes stays
text, as in Pandoc:

- ``$$`` opens a display when another ``$$`` follows in the paragraph;
- ``$`` opens inline math when no space follows it and the next ``$`` outside a
  ``\text{...}`` has no space before it and no digit after it;
- a backslash keeps the next character from counting.

``\(...\)`` is not math in Quarto's Markdown.
"""

import re
from typing import List, NamedTuple, Optional

# A line that starts a block of its own, whatever precedes it.
FENCED_DIV_RE = re.compile(r"^[\s>]*:::")
# A line that starts a new block when the block before it is of the same kind:
# a list item after a list item, a table row after a table row.
LIST_ITEM_RE = re.compile(r"^[\s>]*(?:[-*+]|\(?(?:\d+|[A-Za-z]|#|@[\w-]*)[.)])\s")
TABLE_ROW_RE = re.compile(r"^[\s>]*\|")
HEADING_RE = re.compile(r"^[\s>]*#{1,6}\s")


class Formula(NamedTuple):
    """The text between a formula's delimiters is ``text[start:end]``."""

    start: int
    end: int


def starts_block(line: str, first: Optional[str]) -> bool:
    """Whether ``line`` starts a block, given the first line of the open one."""
    if first is None or FENCED_DIV_RE.match(line) or HEADING_RE.match(first):
        return True
    return any(kind.match(first) and kind.match(line) for kind in (LIST_ITEM_RE, TABLE_ROW_RE))


def text_argument_end(text: str, pos: int) -> int:
    r"""The end of the ``\text{...}`` at ``pos``, or ``pos`` when there is none."""
    if not text.startswith("\\text{", pos):
        return pos
    depth, at = 0, pos + len("\\text")
    while at < len(text):
        if text[at] == "\\":
            at += 2
            continue
        depth += {"{": 1, "}": -1}.get(text[at], 0)
        at += 1
        if depth == 0:
            return at
    return pos


def inline_end(text: str, start: int) -> Optional[int]:
    """Where the ``$`` that closes inline math opened just before ``start`` is, if any."""
    if text[start:start + 1].isspace():
        return None
    pos, after_space = start, False
    while pos < len(text):
        if text[pos] == "$":
            closes = pos > start and not after_space and not text[pos + 1:pos + 2].isdigit()
            return pos if closes else None
        after_space = text[pos].isspace()
        if text[pos] == "\\":
            pos = max(text_argument_end(text, pos), pos + 2)
        else:
            pos += 1
    return None


def find_formulas(text: str) -> List[Formula]:
    """The formulas in ``text``, one paragraph with its code and comments blanked."""
    found: List[Formula] = []
    pos = 0
    while pos < len(text):
        if text[pos] == "\\":
            pos += 2
            continue
        if text[pos] == "$":
            wide = 2 if text.startswith("$$", pos) else 1
            start = pos + wide
            end = text.find("$$", start + 1) if wide == 2 else inline_end(text, start)
            if end is not None and end > start:
                found.append(Formula(start, end))
                pos = end + wide
                continue
        pos += 1
    return found


def in_formula(text: str, pos: int, formula: Formula) -> bool:
    """Whether ``text[pos]`` is in the formula, and not in a TeX comment there."""
    return formula.start <= pos < formula.end and not commented_out(text, pos, formula.start)


def commented_out(text: str, pos: int, start: int) -> bool:
    """Whether an unescaped ``%`` after ``start``, on the line of ``pos``, comes before it."""
    line = text[max(start, text.rfind("\n", 0, pos) + 1):pos]
    return re.search(r"(?<!\\)(?:\\\\)*%", line) is not None
