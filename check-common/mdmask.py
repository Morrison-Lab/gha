# check-one-function-per-file: allow-multiple
"""Shared Markdown masking for the diff-scoped checks (gha#1856).

A check that scans prose must skip code and comments, or it reports a phrase
that sits inside a code span, a fenced block or an HTML comment.  Several
checks carried the same copy of that masking, so a fix to one copy stayed out
of the others.  This module is the one copy, beside ``diffscope.py``: a check
puts this directory on ``sys.path`` and imports it.

``mask_markdown_line`` blanks code spans and HTML comments on one line and
carries an open comment across lines.  Fence state stays with the caller,
because the checks differ on which fences they read: ``check-local-macros``
reads ``tex`` fences that the others skip.  Each check matches ``FENCE_RE``
and keeps its own fence state.

Masked text keeps the line's length, so a column found in it is a column in
the source line.  Stdlib only.
"""

import re
from typing import Callable, List, Sequence, Tuple, Union


# A code fence: three or more backticks or tildes, then the info string's
# first word (the language) in group 2.
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*(\S*)")

# A code span: a backtick run, its contents, and a closing run of exactly the
# same length, as CommonMark reads it.  The lookarounds stop a run from
# matching part of a longer one, so ``a``b`` is one span and `a``b` is one
# span, where the plain ``(`+).+?\1`` closed both early (gha#1856).
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")

# The same span over a paragraph's text, where CommonMark lets a span run
# across a line break.  Use it only on text that is one paragraph or one
# body, never on a whole file.
PARAGRAPH_CODE_SPAN_RE = re.compile(CODE_SPAN_RE.pattern, re.S)

# What precedes an id in an attribute block, `{#fig-a}` or `{.wide #fig-a}`.
# Pandoc needs no space before the `#`, so `{.wide#fig-a}` counts too.
# A LaTeX link target, `\href{page.html#def-a}{text}`, defines no id (gha#3301).
ATTR_ID_OPEN = r"(?<!\\href)\{[^{}]*?#"

# The opening fence of a recall div, which restates a definition made elsewhere,
# so a def div there would be a second definition of the term (gha#3338, gha#3339).
# The class name must end there: ``recall.x`` and ``recall:::`` are other classes.
RECALL_DIV_RE = re.compile(
    r"^:{3,}\s*(?:recall(?!\S)|\{(?:.*\s)?\.recall(?=[\s}#]|$))")

# A line that opens a div, as Pandoc 3.10 reads it (gha#3343): a colon run, then
# an attribute block or any one word, which Pandoc takes whole as the class, so
# ``::: wide:::`` has the class ``wide:::``.  The attributes run to the line's
# last brace, since a title may hold braces and quotes; ``{.x`` with no closing
# brace is a word, or attributes that go on to the next line.  Attributes that
# go on after a space, as in ``{.x title="T"``, need the later lines:
# ``join_div_attrs`` joins them before this pattern reads the line (gha#3346).
# Colons may follow, but only after a space when the class is a word.
DIV_OPEN_RE = re.compile(
    r"^\s*:{3,}(?!:)\s*"
    r"(?:\{(?P<attrs>.*)\}(?:\s*:+)?|(?P<word>\{[^\s}]*|[^\s{]\S*)(?:\s+:+)?)\s*$")
DIV_CLOSE_RE = re.compile(r"^\s*:{3,}\s*$")
# A div's opening line whose attribute block is still open at the line's end.
WRAPPED_DIV_OPEN_RE = re.compile(r"^\s*:{3,}(?!:)\s*\{[^}]*$")


def join_div_attrs(lines: Sequence[str], index: int) -> Tuple[str, int]:
    """``(line, lines used)`` for the div opening at ``lines[index]``.

    Pandoc 3.10 lets a div's attribute block go on to later lines (gha#3346).
    An opening line whose brace is still open is joined, with single spaces,
    to the lines up to the one that closes it.
    Without a closing brace before a blank line or the end, the line stands alone.
    """
    first = lines[index].rstrip("\n")
    if not WRAPPED_DIV_OPEN_RE.match(first):
        return first, 1
    parts = [first.rstrip()]
    for later in range(index + 1, len(lines)):
        text = lines[later].strip()
        if not text:
            break
        parts.append(text)
        if "}" in text:
            return " ".join(parts), later - index + 1
    return first, 1


def mask_code_spans(line: str, fill: str = " ") -> str:
    """Blank every code span on one line with ``fill``, keeping the line's length."""
    return CODE_SPAN_RE.sub(lambda m: fill * len(m.group(0)), line)


def replace_comments(
    text: str,
    repl: Union[str, Callable[[str], str]] = "",
    bang: bool = False,
) -> str:
    """Replace each closed ``<!-- ... -->`` in ``text`` with ``repl``.

    ``repl`` is a string, or a function given the comment's text that returns
    its replacement.  With ``bang``, ``--!>`` also closes a comment, as an HTML
    parser reads it.  An unclosed ``<!--`` and the text after it stay.

    A scan with ``find`` rather than a regex such as ``<!--.*?-->``, which
    CodeQL flags as bad HTML filtering; the scan closes each comment at the
    same place that regex does (gha#1856).
    """
    out = []
    pos = 0
    while True:
        start = text.find("<!--", pos)
        if start < 0:
            break
        end, width = text.find("-->", start + 4), 3
        if bang:
            alt = text.find("--!>", start + 4)
            if alt >= 0 and (end < 0 or alt < end):
                end, width = alt, 4
        if end < 0:
            break
        comment = text[start:end + width]
        out.append(text[pos:start])
        out.append(repl(comment) if callable(repl) else repl)
        pos = end + width
    out.append(text[pos:])
    return "".join(out)


def strip_comments(raw: str, in_comment: bool) -> Tuple[str, bool]:
    """Remove HTML comment text from one line; say whether one stays open.

    A ``<!--`` inside an inline code span is prose, not a comment, a backtick
    inside a comment opens no code span, and text after a closing ``-->`` stays
    on the line.
    """
    out: List[str] = []
    pos = 0
    if in_comment:
        end = raw.find("-->")
        if end < 0:
            return "", True
        pos = end + 3
    span = CODE_SPAN_RE.search(raw, pos)
    while True:
        start = raw.find("<!--", pos)
        if start < 0:
            return "".join(out) + raw[pos:], False
        while span and span.end() <= start:
            span = CODE_SPAN_RE.search(raw, span.end())
        if span and span.start() < start:
            out.append(raw[pos:span.end()])
            pos = span.end()
            continue
        out.append(raw[pos:start])
        end = raw.find("-->", start + 4)
        if end < 0:
            return "".join(out), True
        pos = end + 3
        if span and span.start() < pos:
            span = CODE_SPAN_RE.search(raw, pos)


def blank_closed_comments(line: str) -> str:
    """Blank each ``<!-- ... -->`` that opens and closes on this line.

    The comment-open state is carried across lines by the caller, so only
    comments closed on this line are blanked.
    """
    return replace_comments(line, lambda c: " " * len(c))


def mask_markdown_line(
    line: str, in_comment: bool, code_fill: str = " "
) -> Tuple[str, bool]:
    """Blank code spans and HTML comments; track a comment open across lines.

    Returns the masked line and whether an HTML comment is still open at its
    end.  A line inside a comment that does not close returns ``""``.
    Code spans are filled with ``code_fill``, so a caller can hold them as a
    character of its own and tell them apart from real spaces.
    """
    out = []
    pos = 0
    if in_comment:
        end = line.find("-->")
        if end < 0:
            return "", True
        pos = end + 3
        out.append(" " * pos)
    # Whichever opens first wins: a comment opener in a code span is text, and
    # so is a backtick in a comment.
    span = CODE_SPAN_RE.search(line, pos)
    while True:
        if span and span.start() < pos:
            span = CODE_SPAN_RE.search(line, pos)
        start = line.find("<!--", pos)
        if span and (start < 0 or span.start() < start):
            out += [line[pos:span.start()], code_fill * len(span.group(0))]
            pos = span.end()
            continue
        if start < 0:
            return "".join(out) + line[pos:], False
        out.append(line[pos:start])
        end = line.find("-->", start + 4)
        if end < 0:
            return "".join(out), True
        pos = end + 3
        out.append(" " * (pos - start))


def math_spans(line: str, in_display: bool) -> Tuple[List[Tuple[int, int]], bool]:
    """Character spans of ``line`` that are math, and the display state after it.

    ``$...$`` is inline math and ``$$...$$`` display math, which may span
    lines: pass the returned state into the next line's call. A backslash
    escapes the next character, so a backslash-dollar is not a delimiter, and an
    unclosed inline ``$`` ends with the line. Moved here from
    check-macro-expansions so check-precedence-parens shares it.
    """
    spans: List[Tuple[int, int]] = []
    pos, start = 0, 0 if in_display else None
    n = len(line)
    while pos < n:
        ch = line[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == "$":
            double = line.startswith("$$", pos)
            if double:
                if start is not None and in_display:
                    spans.append((start, pos))
                    in_display, start = False, None
                elif start is None:
                    in_display, start = True, pos + 2
                pos += 2
                continue
            if in_display:
                pos += 1
                continue
            if start is None:
                start = pos + 1
            else:
                spans.append((start, pos))
                start = None
        pos += 1
    if start is not None:
        spans.append((start, n))  # an unclosed inline $ ends with the line
    return spans, in_display
