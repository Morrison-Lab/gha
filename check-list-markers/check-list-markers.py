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
from typing import List, NamedTuple, Tuple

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

LABEL = r"[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+"
MARKER_RE = re.compile(
    r"^\s*(?:"
    rf"\((?P<paren>{LABEL})\)\s"  # (A)  (c)  (ii)
    rf"|(?P<close>{LABEL})\)\s"  # A)  c)  iv)
    r"|(?P<lower>[a-z]|[ivxlcdm]+)\.\s"  # c.  ii.
    r"|(?P<upper>[A-Z]|[IVXLCDM]+)\.\s{2}"  # C.<two spaces>
    r")"
)
FIRST_LABELS = {"a", "A", "i", "I"}
# A bullet, a number, "#.", an example list's "(@)", or a definition list's ":".
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\(\d+\)|#\.|\(@[\w-]*\)|:)\s")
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


class Finding(NamedTuple):
    line: int
    marker: str
    bare: bool = False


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
            found.append(Finding(number, bare.group("marker"), bare=True))
        # After a blank line, only an indented line continues an item.
        in_item = bool(ITEM_RE.match(line)) or (
            in_item and (bool(run) or bool(INDENTED_RE.match(line))))
        if in_item and not bare and misread(line, run):
            found.append(Finding(number, line.split()[0]))
        run.append(line)
    return found, examined


def format_message(finding: Finding) -> str:
    template = BARE_MESSAGE if finding.bare else MESSAGE
    return template.format(marker=finding.marker)


def main() -> int:
    os.environ.setdefault("CLM_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CLM_", name="list-markers",
        clean="No wrapped line opens with a list marker.",
        summary="open with a marker that Pandoc reads as a new list.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
