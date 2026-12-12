#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a citation locator that "and" or "&" cuts in two.

Pandoc reads a locator as a label and a run of numbers, ranges and commas,
and ends it at the first word. So in

    ... is a function we choose [@boyd2004convex, Sections 1.1 and 4.1].

the locator is "Sections 1.1", and " and 4.1" becomes a suffix. A numeric
style then prints "[4, Sec. 1.1] and 4.1", with the tail outside the
citation's brackets and its link (Morrison-Lab/lds#3923). A locator whose
label the style does not know (``entries 2.14 and 2.15``, a quoted section
name) goes outside whole. Checked with Quarto's Pandoc 3.10 and the lab's
``numeric-author.csl`` with ``numeric-citations.lua``.

What is flagged, in ``.qmd`` and ``.md`` files: a citation in a bracket,
``[@key, <locator>]``, whose locator is not in braces and holds the word
"and" or an "&". Each citation of a bracket that holds several, separated by
``;``, is judged on its own. The fixes:

- write the locator as a list, ``[@key, Sections 1.1, 4.1]``, which a style
  prints as "Secs. 1.1, 4.1";
- or put it in braces, ``[@key, {Lectures 3 and 4}]``, which keeps the text
  inside the citation as written.

What is not flagged:

- a braced locator, ``[@key, {Chapter 1 and Section 2}]``;
- "and" in a prefix, ``[see @a and @b]``, or in a citation's key;
- a word that only contains "and", such as ``Sandwich``;
- a bracket that is a link, ``[@key](url)``, or a span, ``[@key]{.x}``;
- a citation bracket that spans a line break, since the scan is per line;
- code fences and code spans, HTML comments, and YAML front matter;
- a line carrying, or following,
  ``<!-- check-citation-locators: allow: <reason> -->``. The reason is
  required.

The diff model (moved lines exempt, skip-not-fall-back) and the Markdown
masking come from ``check-write-idiom``, whose engine this script reuses.
Blocks by default (``CCL_FAIL`` defaults to true), because the defect shows
in the render only as stray text after a citation, which a reviewer of the
source does not see.

Configuration (environment variables, set by the composite action):
  CCL_BASE_REF, CCL_GLOBS, CCL_PATHS_IGNORE, CCL_FAIL, CCL_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = engine.DEFAULT_GLOBS
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-citation-locators:\s*allow:\s*[^\s>-][^>]*-->")

# A bracket span with no nested brackets, not followed by "(", "[" or "{",
# which would make it a link, a reference link or a span.
BRACKET_RE = re.compile(r"\[[^\[\]]*\](?![(\[{])")
# One citation's key, "@key" or "-@key", not after a word character or "@"
# (so not an email). A key ends in a word character.
KEY_RE = re.compile(r"(?<![\w@])-?@[A-Za-z_](?:[\w:.#$%&+?<>~/-]*\w)?")
# The word "and", or an ampersand, in a locator.
JOINER_RE = re.compile(r"\band\b|&")

MESSAGE = (
    'The locator in {cite} holds "{joiner}", and Pandoc ends a locator at '
    "that word, so the rest prints outside the citation, as in "
    '"[4, Sec. 1.1] and 4.1" (lds#3923). Write the locator as a list '
    '("Sections 1.1, 4.1") or put it in braces ("{{Lectures 3 and 4}}"). '
    "Mark a deliberate use with <!-- check-citation-locators: allow: <reason> -->."
)


class Finding(NamedTuple):
    line: int
    cite: str
    joiner: str


def locators(bracket: str) -> List[str]:
    """The locator of each citation in a bracket's text: what follows the
    key's comma, up to the next ``;``. A citation with no locator gives none."""
    found = []
    for item in bracket[1:-1].split(";"):
        hit = KEY_RE.search(item)
        if hit is None:
            continue
        rest = item[hit.end():].lstrip()
        if rest.startswith(","):
            found.append(rest[1:].strip())
    return found


def find_in_line(masked: str) -> List[Tuple[str, str]]:
    """``[(citation bracket, joiner), ...]`` for one masked line, at most one
    per bracket."""
    found = []
    for bracket in BRACKET_RE.finditer(masked):
        text = bracket.group(0)
        for locator in locators(text):
            joiner = None if locator.startswith("{") else JOINER_RE.search(locator)
            if joiner:
                found.append((text, joiner.group(0)))
                break
    return found


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    hits, examined = engine.scan_markdown(lines, find_in_line, ALLOW_RE)
    return [Finding(number, cite, joiner) for number, (cite, joiner) in hits], examined


def format_message(finding: Finding) -> str:
    return MESSAGE.format(cite=finding.cite, joiner=finding.joiner)


def main() -> int:
    return engine.main(
        scan=scan_file, prefix="CCL_", name="citation-locators",
        clean='No citation locator is cut in two by "and" or "&".',
        summary='write a citation locator that "and" or "&" cuts in two.',
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
