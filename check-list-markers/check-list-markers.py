#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a wrapped line that Pandoc reads as a lettered or roman list marker.

Inside a list item, Pandoc's ``fancy_lists`` extension reads a line that opens
with ``(A)``, ``C)``, ``c.``, ``(ii)``, ``iv)`` and the like as the start of a
new list, even in the middle of a sentence, and it renumbers that list. So a
poll written as

    3.  Could it be
        (A) underfit, (B) overfit,
        (C) either, or (D) neither?

renders "(B) either", since the third line became the second item of a list
that started at (A). Nothing in the build warns (Morrison-Lab/lds#370). lds,
which writes no lettered lists, flagged every such line, and gha#2499 moved the
check here with a rule that leaves a deliberate list alone.

What is flagged, in ``.qmd`` files: a line that opens with a
lettered or roman marker, continues a list item's text, and is not the start of
a list:

- the line follows a text line with no blank line, heading, or div fence
  between them, and no line before it in that run of lines opens with such a
  marker, so an item of a lettered list passes;
- the run is part of a bulleted, numbered, or definition-list item. Pandoc reads
  a marker in an ordinary paragraph as text;
- it does not start inside math that an earlier line opened;
- either the marker is not the first of a list (``a``, ``A``, ``i``, ``I``), or
  the text line before it stops in the middle of a sentence. So ``a.`` on the
  line after ``1. Do these steps:`` passes as a nested list.

An upper-case letter or numeral followed by a period counts only before two or
more spaces, since Pandoc reads "C. Smith" as text.

The fix is to reflow the lines so that no line opens with the marker.

Also flagged, outside code, comments, and front matter: a line that is only an
ordered-list marker, such as ``10.``, ``10)``, ``(10)``, ``a.``, ``(b)``, or
``ii.``, and that starts a block (after a blank line, a heading, or a div
fence). Inside a paragraph Pandoc reads the line as text, so it passes there.
At the start of a block Pandoc reads it as the marker of a list numbered
from it, so an answer key that opens with the bare answer ``10.`` renders the
lines below it as item 10 and never prints the answer (Morrison-Lab/mcsg#89).
The fix is to write the answer in a sentence: "The answer is 10." The rule
reads the raw line, because the masking blanks code spans and would make
``1. `(+ 1 2)``` look bare. It moved here from mcsg's
``tools/check_bare_number_answers.py`` (Morrison-Lab/mcsg#452).

Also flagged: a line whose text opens with a cross-reference written as
``(@sec-foo)``, ``@sec-foo.``, or ``@sec-foo)`` and followed by a space or the
end of the line, in a list item or at the start of a block. Pandoc reads it as
the marker of a numbered example, such as ``(@good)``, so it starts a list
there, and every other use of that label on the page prints a bare number
(gha#3236). Only Quarto's cross-reference prefixes count, so an example list
with other labels passes. Pandoc reads the same text as a reference inside an ordinary
paragraph, and before a comma or any other character, so those pass.

Limitations: a list inside a blockquote is not read, and neither is a marker of
one kind inside an item of a list of another kind, such as ``(ii)`` under
``a)``.

What is not flagged: code fences, HTML comments, YAML front matter, and a line
carrying, or following, ``<!-- check-list-markers: allow: <reason> -->``. The
reason is required.

The diff model (moved lines exempt, skip-not-fall-back) and the Markdown
masking come from ``check-write-idiom``, whose engine this script reuses.
Blocks by default (``CLM_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CLM_BASE_REF, CLM_GLOBS, CLM_PATHS_IGNORE, CLM_FAIL, CLM_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

# GitHub's own Markdown has no lettered lists, so .md files are left out.
DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-list-markers:\s*allow:\s*[^\s>-][^>]*-->")

# A roman numeral takes two or more letters here, so that each label matches in
# one way only: CROSSREF_MARKER_RE repeats it, and would backtrack otherwise.
LABEL = r"[A-Za-z]|[ivxlcdm]{2,}|[IVXLCDM]{2,}"
MARKER_RE = re.compile(
    r"^\s*(?:"
    rf"\((?P<paren>{LABEL})\)\s"  # (A)  (c)  (ii)
    rf"|(?P<close>{LABEL})\)\s"  # A)  c)  iv)
    r"|(?P<lower>[a-z]|[ivxlcdm]+)\.\s"  # c.  ii.
    r"|(?P<upper>[A-Z]|[IVXLCDM]+)\.\s{2}"  # C.<two spaces>
    r")"
)
# The same markers, without the space that follows. Pandoc reads "p. 5" as a page.
LETTERED = (
    rf"(?:\((?:{LABEL})\)|(?:{LABEL})\)"
    r"|(?!p\.\s+\d)(?:[a-z]|[ivxlcdm]{2,})\.|(?:[A-Z]|[IVXLCDM]{2,})\.(?=\s{2}))"
)
FIRST_LABELS = {"a", "A", "i", "I"}
# Quarto crossref prefixes.
CROSSREF_PREFIXES = (
    "fig tbl lst sec eq def thm lem cor prp cnj exm exr sol rem alg nte tip "
    "wrn imp cau apx ch vid dat".split()
)
# A label Pandoc accepts for a numbered example: words joined by one "-" or "_".
CROSSREF = rf"@(?i:{'|'.join(CROSSREF_PREFIXES)})-[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*"
# A bullet, a number, "#.", an example list's "(@)", or a definition list's ":".
LIST_MARKER = r"(?:[-*+]|\d+[.)]|\(\d+\)|#\.|\(@[\w-]*\)|:)"
ITEM_RE = re.compile(rf"^\s*{LIST_MARKER}\s")
DEFINITION_RE = re.compile(r"^\s*:\s")
# A cross-reference read as an example's marker, after the markers of any items
# that open on the same line.
CROSSREF_MARKER_RE = re.compile(
    rf"^\s*(?:(?:{LIST_MARKER}|{LETTERED})\s+)*"
    rf"(?P<marker>\({CROSSREF}\)|{CROSSREF}[.)])(?!\S)"
)
# One marker that opens an item, a misread cross-reference included.
OPENER_RE = re.compile(rf"\s*(?:{LIST_MARKER}|{LETTERED}|{CROSSREF}[.)])(?:\s+|$)")
# Pandoc finds no list marker on a line indented this much past the item's text.
CODE_INDENT = 4
# The line under a table's header row: dashes, with any "|", ":", or "+".
TABLE_RULE_RE = re.compile(r"^(?=.*-)[\s|:+-]+$")
# The first and last line of a table whose rows may stand apart: only dashes.
DASHES_RE = re.compile(r"^\s*--[\s-]*$")
CLOSING_DIV_RE = re.compile(r"^\s*:{3,}\s*$")
# The last line of a code fence or of the front matter.
FENCE_END_RE = re.compile(r"^\s*(?:`{3,}|~{3,}|---|\.\.\.)\s*$")
INDENTED_RE = re.compile(r"^(?: {2,}|\t)\s*\S")
# A blank line, a div fence, or a heading ends a run of lines.
BREAK_RE = re.compile(r"^\s*(?:$|:{3,}|#{1,6}\s)")
# Closing punctuation, then any closing quotes, brackets, or emphasis.
SENTENCE_END_RE = re.compile(r"[.:;!?)][\"'*_\]]*\s*$")

# A line that is only an ordered-list marker: "10.", "10)", "(10)", "a.",
# "(b)", "ii.". Pandoc reads it as the start of a list numbered from that
# marker, so an answer written as a bare "10." never prints (mcsg#89).
BARE_RE = re.compile(
    r"^\s*(?P<marker>\((?:\d+|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+)\)"
    r"|(?:\d+|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+)[.)])\s*$"
)

BARE_MESSAGE = (
    "This line is only '{marker}', so Pandoc reads it as the marker of an "
    "ordered list and does not print it (Morrison-Lab/mcsg#89). Write it in a "
    "sentence, such as \"The answer is 10.\" Mark a deliberate use with "
    "<!-- check-list-markers: allow: <reason> -->."
)

MESSAGE = (
    "This line continues a list item but opens with '{marker}', so Pandoc "
    "starts a new list here and renumbers it (lds#370). Reflow the lines so "
    "that the marker does not open one, or put a blank line before a list you "
    "mean to start. Mark a deliberate use with "
    "<!-- check-list-markers: allow: <reason> -->."
)

CROSSREF_MESSAGE = (
    "This line opens with '{marker}', so Pandoc reads the cross-reference as "
    "the marker of a numbered example: it starts a list here, and every other "
    "use of the label prints a bare number (gha#3236). Break the line "
    "elsewhere, so that a word comes before the reference. Mark a deliberate "
    "use with <!-- check-list-markers: allow: <reason> -->."
)

MESSAGES = {"wrapped": MESSAGE, "bare": BARE_MESSAGE, "crossref": CROSSREF_MESSAGE}


class Finding(NamedTuple):
    line: int
    marker: str
    kind: str = "wrapped"  # a key of MESSAGES


def opens_math(run: List[str]) -> bool:
    """Whether math that opens in ``run`` is still open at its end."""
    text = "\n".join(run).replace("\\$", "")
    return text.count("$$") % 2 == 1 or text.replace("$$", "").count("$") % 2 == 1


def misread(line: str, run: List[str]) -> bool:
    """Whether ``line``, after the item text in ``run``, starts a list by accident."""
    marker = MARKER_RE.match(line)
    if marker is None or not run or any(MARKER_RE.match(prior) for prior in run):
        return False
    if opens_math(run):
        return False
    label = next(text for text in marker.groups() if text)
    return label not in FIRST_LABELS or not SENTENCE_END_RE.search(run[-1])


def crossref_marker(line: str, raw: str) -> str:
    """The cross-reference that Pandoc would read as ``line``'s list marker, or ""."""
    # Both, since the masking blanks a code span before the reference, and
    # the raw line may hold one that a comment hides.
    if not CROSSREF_MARKER_RE.match(line):
        return ""
    marker = CROSSREF_MARKER_RE.match(raw)
    return marker.group("marker") if marker else ""


def indent_of(line: str) -> int:
    text = line.expandtabs(4)
    return len(text) - len(text.lstrip())


def in_table(line: str, below: str, run: List[str]) -> bool:
    """Whether ``line`` is a row of a table, whose cells hold no list marker."""
    return bool(TABLE_RULE_RE.match(below)) or (
        "|" in line and any(TABLE_RULE_RE.match(above) for above in run)) or any(
        # A gap tells the columns' dashes from an underlined heading.
        DASHES_RE.match(above) and len(above.split()) > 1 for above in run)


def framed_rows(kept: List[Tuple[int, str]], lines: List[str]) -> Set[int]:
    """The lines inside a table that opens and ends with a line of dashes.

    Blank lines may separate the rows of such a table. It opens at the start of
    a block, with a row right below, and ends where a blank line follows.
    """
    rows: Set[int] = set()
    table: List[int] = []  # the lines of the table that is open
    starts = {number for number, _ in kept}
    for number, line in enumerate(lines, 1):
        dashes = bool(DASHES_RE.match(line))
        above = lines[number - 2].strip() if number > 1 else ""
        below = lines[number].strip() if number < len(lines) else ""
        if table and dashes and not below:
            rows.update(table)
            table = []
        elif table or (dashes and below and not above and number in starts):
            table.append(number)
    return rows


def item_columns(line: str) -> List[int]:
    """The column where the text of each item that opens on ``line`` starts."""
    columns: List[int] = []
    opener = OPENER_RE.match(line)
    while opener:
        end = len(line[:opener.end()].expandtabs(4))
        if "@" in opener.group():  # Pandoc counts an example's marker as four wide.
            start = len(line[:opener.start()].expandtabs(4)) + indent_of(opener.group())
            end = min(end, start + 4)
        columns.append(end)
        opener = OPENER_RE.match(line, opener.end())
    return columns


def is_definition(line: str, run: List[str], previous: List[str]) -> bool:
    """Whether ``line`` opens a definition, not a table's caption.

    A definition follows a term of one line, or an earlier definition, with or
    without a blank line between them. A table takes two lines or more.
    """
    above = run or previous
    return bool(DEFINITION_RE.match(line)) and bool(above) and (
        len(above) == 1 or bool(DEFINITION_RE.match(above[0]))
        or bool(DEFINITION_RE.match(above[1])))


def scan_crossrefs(kept: List[Tuple[int, str]], lines: List[str]) -> List[Finding]:
    """The cross-references in ``kept`` that Pandoc reads as example markers.

    Pandoc looks for a list marker at the start of a block and on every line of
    a list item, but not inside an ordinary paragraph. So this follows the
    blocks, and the column where the text of each open item starts.
    """
    found: List[Finding] = []
    run: List[str] = []  # the lines of the current block, before this one
    previous: List[str] = []  # the lines of the block before that
    items: List[int] = []  # the text columns of the open items
    last = 0
    framed = framed_rows(kept, lines)
    for number, line in kept:
        raw = lines[number - 1]
        if number != last + 1:
            above = lines[number - 2]
            # An allowed line is skipped too, and does not end a block.
            run = [] if FENCE_END_RE.match(above) or not above.strip() else [above]
        last = number
        if not raw.strip():
            previous, run = run or previous, []
            continue
        if CLOSING_DIV_RE.match(line) or (not run and BREAK_RE.match(line) and line.strip()):
            previous, run, items = [], [], []
            continue
        indent = indent_of(raw)
        if not run:
            while items and items[-1] > indent:
                items.pop()
        if not line.strip():  # only a comment or a code span
            if "`" in raw and "<!--" not in raw and "-->" not in raw:
                run.append(raw)
            continue
        if indent - (items[-1] if items else 0) >= CODE_INDENT:
            run.append(line)
            continue
        definition = is_definition(line, run, previous)
        reads_markers = bool(items) or definition or (
            not run and not DEFINITION_RE.match(line))
        if reads_markers:
            marker = crossref_marker(line, raw)
            below = lines[number] if number < len(lines) else ""
            is_row = number in framed or in_table(line, below, run)
            if marker and is_row and raw.lstrip().startswith(marker):
                run.append(line)  # a cell, so it opens no item
                continue
            if marker and not is_row and not opens_math(run):
                found.append(Finding(number, marker, "crossref"))
            items += item_columns(line)
        run.append(line)
    return found


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    # The engine drops fenced, front-matter, and allowed lines, so a gap in the
    # line numbers ends a run.
    kept, examined = engine.scan_markdown(lines, lambda masked: [masked], ALLOW_RE)
    found: List[Finding] = []
    run: List[str] = []
    in_item = False
    last = 0
    for number, line in kept:
        if number != last + 1 or BREAK_RE.match(line):
            run = []
        last = number
        if BREAK_RE.match(line):
            in_item = in_item and not line.strip()
            continue
        # Read the raw line: the masking blanks code spans, so "1. `(+ 1 2)`"
        # would look like a bare "1.".
        bare = BARE_RE.match(lines[number - 1])
        # Only at the start of a block: inside a paragraph Pandoc reads the
        # line as text.
        if bare and not run:
            found.append(Finding(number, bare.group("marker"), "bare"))
        # After a blank line, only an indented line continues an item.
        in_item = bool(ITEM_RE.match(line)) or (
            in_item and (bool(run) or bool(INDENTED_RE.match(line))))
        if in_item and not bare and misread(line, run):
            found.append(Finding(number, line.split()[0]))
        run.append(line)
    found += scan_crossrefs(kept, lines)
    return sorted(found), examined


def format_message(finding: Finding) -> str:
    return MESSAGES[finding.kind].format(marker=finding.marker)


def main() -> int:
    os.environ.setdefault("CLM_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CLM_", name="list-markers",
        clean="No line opens with a marker that Pandoc misreads.",
        summary="open with a marker that Pandoc reads as a new list.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
