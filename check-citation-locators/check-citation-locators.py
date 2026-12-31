#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a citation locator that Pandoc does not read whole.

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
  inside the citation. Braces that start with a label Pandoc knows need "in"
  first, as in ``{in Section 8.1, p. 278}``: without it the style still
  rewrites the label, and prints "Secs. 8.1, p. 278" (gha#3313).

With ``CCL_WHOLE_LOCATOR`` true (off by default), any other locator that is
not in braces and that Pandoc does not read whole is flagged too (gha#2683):

- a label Pandoc does not know (``Appendix B``, ``equation 4``,
  ``Theorem 1``, ``Lecture 3``, a quoted section name), which prints
  "[2], Appendix B";
- text after the numbers (``Section 3.4, equation 3.41``, ``sections 3 to 5``),
  which prints "[2, Sec. 3.4], equation 3.41".

``WHOLE_RE`` holds the forms Pandoc reads whole: an optional known label, then
numbers, ranges, and commas. It is off by default because an author-date style
prints the same text inside the parentheses.

With ``CCL_WEB_PARTS`` true (off by default), two forms of a web link that
names one part of a page and doesn't take the reader there give a warning
(gha#2476), whatever ``CCL_FAIL`` says:

- an external link with no ``#`` fragment in a sentence that names a part of
  the page: a quoted title or a capitalized one before "section" ("the
  Grading section of [the syllabus](https://...)"), "the section on ...", or
  "Section 3.2 of". The link nearest the words is reported;
- a link whose fragment is only a text fragment (``#:~:text=``), which stops
  working when the page's wording changes. A heading's id outlasts that.

A sentence in which another link already has a fragment passes, as do links
to a PDF or another download, a DOI, or an arXiv abstract, which have no
headings, "the next section" and the like, which are this document's own, and
"the lab section on Friday", which is a class meeting.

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
as for ``check-write-idiom`` (see its docstring), CCL_WHOLE_LOCATOR, and
CCL_WEB_PARTS.
"""

import importlib.util
import re
import sys
from functools import partial
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple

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

# The locator labels Pandoc reads in an English document, in any case. Each was
# checked with Quarto's Pandoc 3.10; "sec 3" and "appendix B" are not read.
_LABEL_WORDS = (
    "book chapter column figure folio issue line note page paragraph part "
    "section verse volume").split()
_LABEL_ABBREVIATIONS = (
    "bk bks c cc ch chap chaps col cols fig figs fol fols l ll n nn no nos "
    "op opp p para paras pp pt pts s.v s.vv sec secs v vol vols vv").split()
_LABEL = (
    r"(?:(?:" + "|".join(_LABEL_WORDS) + r")s?\s+"
    r"|(?:opus|opera|sub\s+verbo|sub\s+verbis)\s+"
    r"|(?:" + "|".join(map(re.escape, _LABEL_ABBREVIATIONS)) + r")\.\s*"
    r"|\u00a7{1,2}\s*|\u00b6{1,2}\s*)")
# One number: a word holding a digit ("3", "A.2", "2.4(b)"), or a Roman
# numeral ("iv", "II.B"), which Pandoc reads only after a label. It does not
# end in a period, and its parentheses close. The end of a range can be any
# word ("II-B").
_PIECE = r"(?:[^\W_]|[:+]|\.(?=[^\W_:+])|\([^\W_]*\))"
_DIGITS = rf"(?=[\w.:()+]*\d){_PIECE}+"
_RANGE_END = rf"{_PIECE}+"
_ROMAN = r"(?=[ivxlcdm])m*(?:cm|cd|d?c*)(?:xc|xl|l?x*)(?:ix|iv|v?i*)(?!\w)(?:\.\w+|\([^\W_]*\))*"


def _number_list(number: str) -> str:
    """Numbers, ranges ("3-5", "3--5", an en dash), and commas."""
    span = rf"{number}(?:(?:--?|\u2013){_RANGE_END})?"
    return rf"{span}(?:(?:,\s*|\s+){span})*"


# A locator that Pandoc reads whole.
WHOLE_RE = re.compile(
    rf"{_LABEL}{_number_list(f'(?:{_DIGITS}|{_ROMAN})')}"
    # With no label the locator is a page, so its first number starts with a
    # digit: Pandoc prints "Ch02" as "p. Ch02".
    rf"|(?=\(?\d){_number_list(_DIGITS)}",
    re.IGNORECASE)
# A locator that is one braced group. Pandoc reads one level of braces inside
# it, and no ";", which ends the citation even in braces.
BRACED_RE = re.compile(r"\{(?:[^{}]|\{[^{}]*\})+\}")
# The spellings of a non-breaking space, which Pandoc reads as a space.
NBSP_RE = re.compile(r"\\ |&nbsp;")

# -- Links that stop at the top of a page (CCL_WEB_PARTS) --

# An inline link to a web page, "[text](https://...)", but not an image. The
# text may hold one level of brackets, and the URL one level of parentheses.
WEB_LINK_RE = re.compile(
    r"(?<!!)\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"\(<?(?P<url>https?://(?:[^\s()<>]|\([^\s()]*\))+)>?[^()]*\)")
TEXT_FRAGMENT_RE = re.compile(r"https?://[^\s()<>#]+#:~:text=[^\s()<>]*")
# Pages with no headings to link: downloads, DOIs, and arXiv abstracts.
NO_HEADINGS_RE = re.compile(
    r"^https?://(?:(?:dx\.)?doi\.org/|arxiv\.org/(?:abs|pdf)/)"
    r"|\.(?:pdf|zip|docx?|pptx?|xlsx?|csv|tsv|png|jpe?g|gif|svg|mp4)(?:\?.*)?$",
    re.IGNORECASE)
_PART = r"(?:sub)?section"
_TITLE = r"(?:\"[^\"]+\"|\u201c[^\u201d]+\u201d|\*[^*]+\*)"
# "The next section on ..." is a part of this document, and "the lab section
# on Friday" a class meeting, so neither word may come before "section".
_OWN = (
    r"(?:next|previous|last|first|following|preceding|current|same|earlier|later"
    r"|this|that|each|every|any|an?|the|my|your|our|his|her|their)")
_MEETING = (
    r"(?i:labs?|discussion|lecture|recitation|tutorial|honors|online|zoom|hybrid|canvas|class|course|mwf|tth|tuth|\d+"
    r"|quarter|semester|fall|winter|spring|summer|morning|afternoon|evening"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)")
_WORD = r"[\w'\u2019-]+"
PART_RE = re.compile(
    # A quoted title and its part: the "How We Grade" section.
    rf"{_TITLE}\s+(?:{_PART}|part|heading|chapter)\b"
    # A part and its quoted title: the section "How We Grade".
    rf"|\b(?i:{_PART}|part|heading)\s+(?:(?:titled|called|named|headed)\s+)?{_TITLE}"
    # The section titled Grading.
    rf"|\b(?i:{_PART})\s+(?:titled|headed)\s+[A-Z]\w*"
    # A capitalized title: the Grading section, or a site's Grading section.
    rf"|(?:\b[Tt]he|['\u2019]s)\s+(?=[A-Z])(?:{_WORD}\s+){{0,5}}(?!{_MEETING}\b)(?!{_OWN}\b){_WORD}\s+{_PART}\b"
    # The section on grading, but not the section on Friday.
    rf"|\b[Tt]he\s+(?:(?!{_OWN}\b)(?!{_MEETING}\b){_WORD}\s+)?{_PART}\s+(?:on|about)\s+(?!{_MEETING}\b)"
    # Section 3.2 of the guide, and the guide, section 3.2.
    rf"|\b(?i:{_PART})\s+\d[\w.]*(?=\s+(?:of|in)\s)"
    rf"|\),?\s*\(?(?i:{_PART})\s+\d[\w.]*")
SENTENCE_END_RE = re.compile(r"(?<=[.!?])[\"\u201d)*]*\s+")

BRACES_NOTE = (
    'If the text in the braces starts with a label such as "Section", start '
    'it with "in", as in "[@key, {{in Section 8.1, p. 278}}]", or the style '
    'can print "Secs. 8.1" for one section (gha#3313). '
)

MESSAGE = (
    'The locator in {cite} holds "{joiner}", and Pandoc ends a locator at '
    "that word, so the rest prints outside the citation, as in "
    '"[4, Sec. 1.1] and 4.1" (lds#3923). Write the locator as a list '
    '("Sections 1.1, 4.1") or put it in braces ("{{Lectures 3 and 4}}"). '
    + BRACES_NOTE +
    "Mark a deliberate use with <!-- check-citation-locators: allow: <reason> -->."
)

UNREAD_MESSAGE = (
    'Pandoc does not read the locator "{locator}" in {cite} whole, so all or '
    "part of it prints outside the citation, as in "
    '"[2], Appendix B" (gha#2683). Put the locator in braces '
    '("[@key, {{Appendix B}}]"), or write a label Pandoc knows and a list of '
    'numbers ("Sections 1.1, 4.1"). '
    + BRACES_NOTE +
    "Mark a deliberate use with <!-- check-citation-locators: allow: <reason> -->."
)


WEB_PART_MESSAGE = (
    'The sentence names "{part}", and {cite} opens the top of the page '
    "(gha#2476). Link that part's heading id, as in "
    '"https://example.org/syllabus#grading". '
    "Mark a deliberate use, such as a page whose headings have no ids, with "
    "<!-- check-citation-locators: allow: <reason> -->."
)

TEXT_FRAGMENT_MESSAGE = (
    "{cite} points at quoted words, and stops working when the page's wording "
    "changes (gha#2476). Link the heading's id instead, if it has one. "
    "Mark a deliberate use with <!-- check-citation-locators: allow: <reason> -->."
)


class Finding(NamedTuple):
    line: int
    cite: str
    joiner: str  # "and" or "&", or "" when the whole-locator rule fired
    locator: str = ""  # or, for a web link, the part the sentence names
    rule: str = "locator"  # or "web-part", "text-fragment"


def locators(bracket: str, whole: bool = False) -> List[str]:
    """The locator of each citation in a bracket's text: what follows the
    key's comma, up to the next ``;``. A citation with no locator gives none.

    Pandoc also reads a locator with no comma before it ("[@key p. 3]"), and
    prints any other text there outside the citation, as it does a locator
    with a space before its comma. ``whole`` returns that text too."""
    found = []
    for item in bracket[1:-1].split(";"):
        hit = KEY_RE.search(item)
        if hit is None:
            continue
        tail = item[hit.end():]
        rest = tail.lstrip()
        if whole and rest != tail:
            if not KEY_RE.search(rest):
                found.append(rest.rstrip())
        elif rest.startswith(","):
            found.append(rest[1:].strip())
    return found


def judge(locator: str, whole: bool) -> Optional[str]:
    """What is wrong with one locator: the word that cuts it, "" when Pandoc
    does not read it whole for another reason (judged only when ``whole`` is
    true), or None when it passes."""
    joiner = None if locator.startswith("{") else JOINER_RE.search(locator)
    if joiner:
        return joiner.group(0)
    if whole and locator and not (WHOLE_RE.fullmatch(locator) or BRACED_RE.fullmatch(locator)):
        return ""
    return None


def find_in_line(masked: str, whole: bool = False) -> List[Tuple[str, str, str]]:
    """``[(citation bracket, joiner, locator), ...]`` for one masked line, at
    most one per bracket."""
    found = []
    for bracket in BRACKET_RE.finditer(masked):
        text = bracket.group(0)
        judged = NBSP_RE.sub("\u00a0", text) if whole else text
        for locator in locators(judged, whole):
            joiner = judge(locator, whole)
            if joiner is not None:
                found.append((text, joiner, locator))
                break
    return found


def sentences(masked: str) -> List[Tuple[int, str]]:
    """``[(start, sentence), ...]`` for one line. A period inside a link's URL
    ends nothing."""
    blank = WEB_LINK_RE.sub(lambda m: "x" * len(m.group(0)), masked)
    starts = [0] + [m.end() for m in SENTENCE_END_RE.finditer(blank)]
    return [(a, masked[a:b]) for a, b in zip(starts, starts[1:] + [len(masked)])]


def web_parts(masked: str) -> List[Tuple[str, str, str, str]]:
    """``[(link, "", the part named, rule), ...]`` for one masked line: at most
    one link to a page's top per sentence, and every text fragment."""
    found = []
    for _start, sentence in sentences(masked):
        links = list(WEB_LINK_RE.finditer(sentence))
        # The words of a link's text count, and its URL doesn't.
        words = WEB_LINK_RE.sub(
            lambda m: m.group(0)[:m.start("url") - m.start()]
            + " " * (m.end() - m.start("url") - 1) + ")", sentence)
        part = PART_RE.search(words)
        if part and not any("#" in m.group("url") for m in links):
            tops = [m for m in links if not NO_HEADINGS_RE.search(m.group("url"))]
            if tops:
                nearest = min(tops, key=lambda m: max(
                    m.start() - part.end(), part.start() - m.end(), 0))
                found.append((nearest.group(0), "", part.group(0).strip(" ,()"), "web-part"))
        found.extend((m.group(0), "", "", "text-fragment")
                     for m in TEXT_FRAGMENT_RE.finditer(sentence))
    return found


def judge_line(masked: str, whole: bool, web: bool) -> List[Tuple[str, ...]]:
    """Every finding in one masked line, as ``Finding``'s fields after its line."""
    return [*find_in_line(masked, whole), *(web_parts(masked) if web else [])]


def scan_file(lines: List[str], whole: bool = False, web: bool = False) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    hits, examined = engine.scan_markdown(
        lines, partial(judge_line, whole=whole, web=web), ALLOW_RE)
    return [Finding(number, *hit) for number, hit in hits], examined


def format_message(finding: Finding) -> str:
    if finding.rule == "web-part":
        return WEB_PART_MESSAGE.format(cite=finding.cite, part=finding.locator)
    if finding.rule == "text-fragment":
        return TEXT_FRAGMENT_MESSAGE.format(cite=finding.cite)
    if not finding.joiner:
        return UNREAD_MESSAGE.format(cite=finding.cite, locator=finding.locator)
    return MESSAGE.format(cite=finding.cite, joiner=finding.joiner)


def main() -> int:
    whole = engine.diffscope.env_flag("CCL_WHOLE_LOCATOR", False)
    web = engine.diffscope.env_flag("CCL_WEB_PARTS", False)
    return engine.main(
        scan=partial(scan_file, whole=whole, web=web), prefix="CCL_", name="citation-locators",
        clean=("Pandoc reads every citation locator whole." if whole else
               'No citation locator is cut in two by "and" or "&".'),
        summary=("point the reader at a source in a way that doesn't get them there." if web else
                 "write a citation locator that Pandoc does not read whole." if whole else
                 'write a citation locator that "and" or "&" cuts in two.'),
        format_finding=format_message, default_fail=_DEFAULT_FAIL,
        warn_only=frozenset({"web-part", "text-fragment"}))


if __name__ == "__main__":
    sys.exit(main())
