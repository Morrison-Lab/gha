#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag the name of a course's notes that is not a link.

psw's "Link liberally" section asks for a link on the name of a set of notes,
a book, or a website, even when the same sentence links to one of its pages
(Morrison-Lab/psw#906). Only one part of that has a fixed pattern: a course's
notes, as in "the CSCI 481 notes" (gha#2714).

What is flagged, in ``.qmd`` files: a department code and a course number
followed by "notes", with an optional "course", "class" or "lecture" between
them. The name may run over a line break.

What is not flagged:

- a name inside a link's text, whatever page the link goes to;
- a name whose paragraph links the same course's notes somewhere;
- a name after "my", "your", "his", "her", "their" or "our", which means a
  person's own notes, and a name inside quotation marks;
- a name that a citation follows, as in "CS 103 lecture notes [@key]";
- a heading, a div fence, code, an HTML comment, front matter, and a quoted
  counterexample, a ``>`` line that opens with a cross mark;
- a line with ``check-notes-name-links: allow: <reason>`` in a comment on it
  or on the line before. The reason is required.

A finding is in scope when a pull request adds a line the name is on, a line
that only lost its link included. The rest of the diff model (moved lines
exempt, skip-not-fall-back) comes from ``check-write-idiom``, whose engine
this script reuses. Warns by default (``CNL_FAIL`` defaults to false).

Configuration (environment variables, set by the composite action):
  CNL_BASE_REF, CNL_GLOBS, CNL_PATHS_IGNORE, CNL_FAIL, CNL_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring), and
  CNL_SITES
one ``CSCI 481 = https://...`` per line, the home page of each course's notes,
which the message then gives.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
from mdmask import mask_markdown_line  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
# The reason after "allow:" is required, and "-->" is not one.
ALLOW_RE = re.compile(r"check-notes-name-links:\s*allow:\s*(?!-->)\S")

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
NOT_PROSE_RE = re.compile(r"^\s*(?:#{1,6}\s|:{3,}|>\s*❌)")
COURSE = r"(?P<course>[A-Z]{2,5}\s+\d{3}[A-Z]?)"
NAME_RE = re.compile(r"(?<![\w/-])" + COURSE + r"(?:\s+(?:course|class|lecture))?\s+notes\b")
# A person's own notes, or the name quoted as words.
OWNER_RE = re.compile(r"\b(?:my|your|his|her|their|our)\s+$|[\"\u201c](?:the\s+)?$", re.I)
CITED_RE = re.compile(r"\s*\[-?@")
LINK_RE = re.compile(r"\[(?P<text>[^\[\]]*)\](?:\([^()\s]*(?:\s+\"[^\"]*\")?\)|\[[^\[\]]*\])")


class Finding(NamedTuple):
    line: int
    end: int
    course: str


def paragraphs(lines: List[str]) -> Iterator[Tuple[int, List[str]]]:
    """``(line number, masked lines)`` of each run of prose lines."""
    fence: Optional[str] = None
    in_comment = False
    in_front = bool(lines) and lines[0].strip() == "---"
    start, run = 0, []
    for number, line in enumerate(lines, 1):
        text = ""
        mark = FENCE_RE.match(line)
        if in_front:
            in_front = number == 1 or line.strip() not in ("---", "...")
        elif fence is not None:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                fence = None
        elif mark and not in_comment:
            fence = mark.group(1)
        else:
            text, in_comment = mask_markdown_line(line, in_comment)
        if text.strip() and not NOT_PROSE_RE.match(text):
            start = start or number
            run.append(text)
        elif run:
            yield start, run
            start, run = 0, []
    if run:
        yield start, run


def course_key(course: str) -> str:
    return " ".join(course.split())


def names_in(start: int, run: List[str]) -> Iterator[Finding]:
    """The unlinked names of one paragraph whose course no link there names."""
    text = "\n".join(run)
    links = [m.span("text") for m in LINK_RE.finditer(text)]
    found = [(m, any(a <= m.start() and m.end() <= b for a, b in links))
             for m in NAME_RE.finditer(text)]
    linked = {course_key(m.group("course")) for m, inside in found if inside}
    for match, inside in found:
        course = course_key(match.group("course"))
        if (inside or course in linked or OWNER_RE.search(text[:match.start()])
                or CITED_RE.match(text, match.end())):
            continue
        first = start + text.count("\n", 0, match.start())
        yield Finding(first, first + match.group(0).count("\n"), course)


def scan_file(lines: List[str], keep: Optional[Set[int]] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    found = [f for start, run in paragraphs(lines) for f in names_in(start, run)
             if not any(ALLOW_RE.search(text) for text in lines[max(f.line - 2, 0):f.end])
             and (keep is None or keep.intersection(range(f.line, f.end + 1)))]
    return found, len(lines)


scan_file.wants_scope = True
scan_file.judges_links = True


def read_sites(text: str) -> Optional[Dict[str, str]]:
    """``{course: home page}``, or None after reporting a line that is not a pair."""
    sites = {}
    for line in filter(None, map(str.strip, text.splitlines())):
        course, _, url = line.partition("=")
        if not re.fullmatch(COURSE, course.strip()) or not url.strip().startswith("http"):
            print(f"::error::CNL_SITES holds {line!r}, not 'CSCI 481 = https://...'.")
            return None
        sites[course_key(course.strip())] = url.strip()
    return sites


def main() -> int:
    sites = read_sites(os.environ.get("CNL_SITES", ""))
    if sites is None:
        return 2

    def format_message(finding: Finding) -> str:
        target = sites.get(finding.course, "the notes' home page")
        return (f"The {finding.course} notes are named here with no link. Link the name, as in "
                f"[{finding.course} notes]({target}), even beside a link to one of their pages "
                f"(psw, 'Link liberally'). Mark a deliberate use with a "
                f"'check-notes-name-links: allow: <reason>' comment.")

    os.environ.setdefault("CNL_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CNL_", name="notes-name-links",
        clean="Every course's notes that the examined lines name are linked.",
        summary="name a course's notes with no link.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
