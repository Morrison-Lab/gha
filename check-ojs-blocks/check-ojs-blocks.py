#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an unnamed OJS block cell that returns nothing.

Quarto shows the value of an unnamed ``{ojs}`` cell. A block cell, ``{ ... }``
at the top level of a chunk, has the value it returns, so one with no
``return`` prints the word ``undefined`` on the page. Morrison-Lab/lds#2467 is
the case: a cell that redraws two surfaces in place printed ``undefined`` over
a figure caption, and lds#2468 fixed it by naming the cell. gha#2591 asks for
this check.

What is flagged, in ``.qmd`` files: a block cell with no name in an ``{ojs}``
chunk that never returns or yields a value itself. A ``return`` inside a
function written in the block belongs to that function, and a bare ``return``
returns nothing.

What is not flagged:

- a named cell (``redraw = { ... }``), whose value Quarto shows only when it
  is a DOM node;
- a block that returns or yields a value on some path;
- a chunk with ``//| output: false``, ``//| include: false``, or
  ``//| eval: false`` in its option block;
- a chunk shown inside a longer fence or written as ``{{ojs}}``, and a chunk
  that opens inside an HTML comment;
- a block with ``check-ojs-blocks: allow: <reason>`` in a comment on the line
  that opens it or the line before. The reason is required.

A finding is in scope when a pull request adds any line of the block. A pull
request that only deletes the ``return`` adds no line, so it is not seen.
The rest of the diff model (moved lines exempt, skip-not-fall-back) comes from
``check-write-idiom``, whose engine this script reuses. Blocks by default
(``COJ_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  COJ_BASE_REF, COJ_GLOBS, COJ_PATHS_IGNORE, COJ_FAIL, COJ_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
from mdmask import mask_markdown_line  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"check-ojs-blocks:\s*allow:\s*(?!\*/)\S")

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
OJS_RE = re.compile(r"^\s*\{ojs[\s,}]")
OPTION_RE = re.compile(r"^\s*//\|")
HIDDEN_RE = re.compile(r"^\s*//\|\s*(?:output|include|eval)\s*:\s*false\s*(?:#.*)?$", re.I)

WORD_RE = re.compile(r"[\w$]+")
REGEX_RE = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*")
STRING_RE = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
OPENERS = {"(": ")", "[": "]", "{": "}"}
# After one of these words a "/" opens a regex, and a line break does not end
# the statement.
UNFINISHED_WORDS = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new",
                    "else", "do", "yield", "await", "instanceof", "import", "export", "from",
                    "class", "extends", "function", "async", "viewof", "mutable"}
# The words whose "(...) {" opens a statement, not a function's body.
CONTROL_WORDS = {"if", "for", "while", "switch", "with", "catch", "await"}

MESSAGE = (
    "This OJS block cell has no name and returns no value, so the page prints "
    "'undefined' where the cell is (lds#2467). Name it, as in 'redraw = "
    "{{ ... }}', return the value it should show, or set '//| output: false' "
    "on the chunk. Mark a deliberate use with a 'check-ojs-blocks: allow: "
    "<reason>' comment."
)


class Finding(NamedTuple):
    line: int
    end: int


class Token(NamedTuple):
    # A word, "property" for one after a dot, one punctuation mark, "=>", or '""'
    # for a string or a regex.
    text: str
    line: int


class Chunk(NamedTuple):
    first: int  # the line number of the first line of code
    code: List[str]


def template_end(code: str, pos: int) -> int:
    """The index after the template literal whose backtick is at ``pos``."""
    pos += 1
    while pos < len(code) and code[pos] != "`":
        if code.startswith("${", pos):
            pos = tokenize(code, pos + 2, until_brace=True)[1]
        else:
            pos += 2 if code[pos] == "\\" else 1
    return pos + 1


def regex_may_start(tokens: List[Token], line: int) -> bool:
    """Whether a ``/`` on ``line`` after these tokens opens a regex rather than divides."""
    if not tokens:
        return True
    last = tokens[-1].text
    if last == "}" and tokens[-1].line < line:
        return True  # a block ended, so a statement starts here
    if last == '""' or last in ")]}":
        return False
    return not WORD_RE.fullmatch(last) or last in UNFINISHED_WORDS


def after_dot(tokens: List[Token]) -> bool:
    """Whether the next word is a property's name, as in ``this.in``, not after a ``...``."""
    dots = [token.text for token in tokens[-2:]]
    return dots[-1:] == ["."] and dots != [".", "."]


def tokenize(code: str, pos: int = 0, until_brace: bool = False) -> Tuple[List[Token], int]:
    """``(tokens, end)`` of JavaScript code, without its comments.

    With ``until_brace``, stop after the ``}`` that closes an interpolation
    opened before ``pos``. Line numbers count from 1.
    """
    tokens: List[Token] = []
    line = code.count("\n", 0, pos) + 1
    depth = 0
    while pos < len(code):
        char = code[pos]
        end = pos + 1
        text = char
        if char.isspace():
            text = ""
        elif code.startswith("//", pos):
            end = code.find("\n", pos)
            end, text = len(code) if end < 0 else end, ""
        elif code.startswith("/*", pos):
            end = code.find("*/", pos + 2)
            end, text = len(code) if end < 0 else end + 2, ""
        elif char == "`":
            end, text = template_end(code, pos), '""'
        elif char in "\"'" and STRING_RE.match(code, pos):
            end, text = STRING_RE.match(code, pos).end(), '""'
        elif char == "/" and regex_may_start(tokens, line) and REGEX_RE.match(code, pos):
            end, text = REGEX_RE.match(code, pos).end(), '""'
        elif WORD_RE.match(code, pos):
            end = WORD_RE.match(code, pos).end()
            text = "property" if after_dot(tokens) else code[pos:end]
        elif code.startswith("=>", pos):
            end, text = pos + 2, "=>"
        elif until_brace and char == "{":
            depth += 1
        elif until_brace and char == "}":
            if depth == 0:
                return tokens, end
            depth -= 1
        if text:
            tokens.append(Token(text, line))
        line += code.count("\n", pos, end)
        pos = end
    return tokens, pos


def match_brackets(tokens: List[Token]) -> dict:
    """The index of each bracket's partner; an unmatched one has no entry."""
    partner = {}
    stack: List[int] = []
    for index, token in enumerate(tokens):
        if token.text in OPENERS:
            stack.append(index)
        elif token.text in OPENERS.values():
            if stack and OPENERS[tokens[stack[-1]].text] == token.text:
                partner[index] = stack.pop()
                partner[partner[index]] = index
            else:
                stack.clear()
    return partner


def opens_function(tokens: List[Token], partner: dict, index: int) -> bool:
    """Whether the ``{`` at ``index`` opens the body of a function."""
    before = tokens[index - 1].text
    if before == "=>":
        return True
    if before != ")":
        return False
    head = partner.get(index - 1, 0) - 1
    return head < 0 or tokens[head].text not in CONTROL_WORDS


def shows_value(tokens: List[Token], partner: dict, start: int) -> bool:
    """Whether the block opening at ``start`` returns or yields a value itself."""
    index, end = start + 1, partner[start]
    while index < end:
        text = tokens[index].text
        if text == "{" and opens_function(tokens, partner, index):
            index = partner[index]
        elif text in ("return", "yield"):
            after = tokens[index + 1]
            if after.text not in (";", "}", ":") and after.line == tokens[index].line:
                return True
        index += 1
    return False


def in_header(tokens: List[Token], partner: dict, index: int) -> bool:
    """Whether the token at ``index`` can end a function's or a class's header."""
    if tokens[index].text == ")":
        head = partner.get(index, 0)
        return any(t.text == "function" for t in tokens[max(head - 3, 0):head])
    return any(t.text == "class" for t in tokens[max(index - 5, 0):index])


def starts_cell(tokens: List[Token], partner: dict, index: int) -> bool:
    """Whether the top-level ``{`` at ``index`` is the first token of a cell."""
    if index == 0 or tokens[index - 1].text == ";":
        return True
    last = tokens[index - 1]
    if last.line == tokens[index].line or last.text in UNFINISHED_WORDS:
        return False
    if last.text in "]}" or last.text == '""':
        return True
    if last.text != ")" and not WORD_RE.fullmatch(last.text):
        return False
    return not in_header(tokens, partner, index - 1)


def silent_blocks(code: List[str]) -> List[Finding]:
    """The unnamed block cells of one chunk that return nothing."""
    tokens = tokenize("\n".join(code))[0]
    partner = match_brackets(tokens)
    found = []
    index = 0
    while index < len(tokens):
        if tokens[index].text not in OPENERS:
            index += 1
            continue
        if index not in partner:
            break  # unbalanced code, which Quarto refuses too
        if (tokens[index].text == "{" and starts_cell(tokens, partner, index)
                and not shows_value(tokens, partner, index)):
            found.append(Finding(tokens[index].line, tokens[partner[index]].line))
        index = partner[index] + 1
    return found


def shown_chunks(lines: List[str]) -> List[Chunk]:
    """The ``{ojs}`` chunks whose cells the page shows."""
    chunks = []
    fence: Optional[str] = None
    start: Optional[int] = None  # the line after an {ojs} chunk's fence
    in_comment = False
    for number, line in enumerate(lines, 1):
        mark = FENCE_RE.match(line)
        if fence is None:
            if mark and not in_comment:
                fence = mark.group(1)
                start = number + 1 if OJS_RE.match(mark.group(2)) else None
            else:
                in_comment = mask_markdown_line(line, in_comment)[1]
        elif mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            if start is not None:
                chunks.append(Chunk(start, lines[start - 1:number - 1]))
            fence = None
    return [chunk for chunk in chunks if not hidden(chunk.code)]


def hidden(code: List[str]) -> bool:
    """Whether the chunk's option block hides its output or stops it running."""
    for line in code:
        if not OPTION_RE.match(line):
            return False
        if HIDDEN_RE.match(line):
            return True
    return False


def find_all(lines: List[str]) -> List[Finding]:
    """Every silent block cell in a page, without the allowed ones."""
    found = []
    for chunk in shown_chunks(lines):
        for block in silent_blocks(chunk.code):
            line = chunk.first + block.line - 1
            if not any(ALLOW_RE.search(text) for text in lines[line - 2:line]):
                found.append(Finding(line, chunk.first + block.end - 1))
    return found


def scan_file(lines: List[str], keep: Optional[Set[int]] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    found = [f for f in find_all(lines)
             if keep is None or keep.intersection(range(f.line, f.end + 1))]
    return found, len(lines)


scan_file.wants_scope = True


def format_message(finding: Finding) -> str:
    return MESSAGE.format()


def main() -> int:
    os.environ.setdefault("COJ_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="COJ_", name="ojs-blocks",
        clean="No unnamed OJS block cell returns nothing.",
        summary="leave an OJS cell that prints 'undefined'.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
