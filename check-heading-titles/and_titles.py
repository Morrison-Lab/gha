# check-one-function-per-file: allow-multiple
r"""
List the headings and div titles that hold the word "and", for review.

The rule: psw, ``chapters/paper-organization.qmd``, "Give each heading one
topic" (psw#801). An "and" often means that a section covers two topics, but
only a reader can tell whether a pair is one unit, so this is a list and not a
finding: it never fails the check, and it is written to the log and the job
summary, never as an annotation. ``annotation-gate`` fails a pull request on a
notice as well as on a warning, so a notice would block it (psw#803).

``classify`` is a token heuristic, not a parser. It reads the title up to its
first "and" and the word after it, so it misses a clause that starts with
another word and a second action written in the imperative.
"""

import re
from typing import List, NamedTuple, Optional, Sequence, Tuple

from title_words import INTERROGATIVES, PREPOSITIONS

STRONG = "strong"
WEAK = "weak"

AND_RE = re.compile(r"\band\b", re.IGNORECASE)
# A verb form such as "using"; the length rules out "ring" and "king".
ACTION_RE = re.compile(r"[a-z]{3,}ing", re.IGNORECASE)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z-]*")

# The reason ``classify`` gives for "X, and Y" with no earlier comma: two topics
# joined, not the last item of a list. ``check-heading-titles`` fails a remark
# title for it (gha#3012).
COMMA_BEFORE_AND = 'a comma comes before the "and"'

HINTS = {
    STRONG: "split the section, or name the concept that covers both parts",
    WEAK: "keep it only if the parts are one unit",
}


class AndTitle(NamedTuple):
    path: str
    line: int
    title: str
    strength: str
    why: str


def classify(title: str) -> Optional[Tuple[str, str]]:
    """(strength, reason) for a title that holds "and", else None.

    ``title`` is prose: the caller masks math, code and link targets.
    """
    joint = AND_RE.search(title)
    if joint is None:
        return None
    # A thousands separator ("1,000 rows") is not a comma between parts.
    before = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", title[:joint.start()]).rstrip()
    if "," in before.rstrip(","):
        return WEAK, 'an earlier comma suggests a list of three or more items'
    if before.endswith(","):
        return STRONG, COMMA_BEFORE_AND
    follower = WORD_RE.match(title[joint.end():].lstrip())
    word = follower.group(0).lower() if follower else ""
    if word in PREPOSITIONS or word == "as":
        return STRONG, f'the "and" joins a prepositional phrase ("and {word}")'
    if word in INTERROGATIVES:
        return STRONG, f'the "and" joins a clause ("and {word}")'
    opener = WORD_RE.match(before)
    if opener and ACTION_RE.fullmatch(opener.group(0)) and ACTION_RE.fullmatch(word):
        return STRONG, f'the "and" joins a second action ("and {word}")'
    return WEAK, 'the "and" joins two phrases'


def report_lines(titles: Sequence[AndTitle]) -> List[str]:
    """The log's lines, strong cases first. None starts a workflow command."""
    if not titles:
        return []
    strong = sum(t.strength == STRONG for t in titles)
    return [f'{len(titles)} title(s) with "and" to review, {strong} strong. '
            "This list never fails the check:"] + [
        f"  {t.strength}: {t.path}:{t.line}: '{t.title}': {t.why}; {HINTS[t.strength]}"
        for t in in_order(titles)]


def summary_section(titles: Sequence[AndTitle]) -> str:
    """The job summary's section, or an empty string with nothing to list.

    A list, not a table, so a ``|`` in a title needs no escape.
    """
    if not titles:
        return ""
    items = [f"- {t.strength}, `{t.path}:{t.line}`: {t.title} ({t.why})"
             for t in in_order(titles)]
    return "\n".join([
        '### Titles with "and", for review', "",
        "This list never fails the check. For a strong case, "
        f"{HINTS[STRONG]}. For a weak case, {HINTS[WEAK]}.", "",
        *items]) + "\n\n"


def in_order(titles: Sequence[AndTitle]) -> List[AndTitle]:
    """Strong cases first, then by file and line."""
    return sorted(titles, key=lambda t: (t.strength != STRONG, t.path, t.line))
