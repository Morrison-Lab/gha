#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a definition-div title that lists its synonyms the wrong way.

The lab's rule (Ezra, 2026-10-23; Morrison-Lab/psw#338): the title of a
``#def-`` div names a term and its synonyms as a comma-separated list with the
primary term first, as in "Logistic function, sigmoid, expit". Not
"Logistic function (also called the sigmoid or expit)", and not
"Level set (level curve, contour)".

A title is the first heading line inside a ``#def-`` div, or its ``title=``
attribute. It is flagged when it is on a line the diff adds and holds a
parenthesis, "also called", "also known as", "a.k.a.", "aka" or "or simply".
Math (``$...$``) and a parenthetical that contains math are ignored, because
"Almost everywhere ($f = g$ a.e.)" gives notation, not a synonym.

A title that lists two or more names is also flagged when its definition states
the term twice: two display equations that each carry a defining operator, or
prose such as "equivalently". The definition may sit inside another div, such as
a callout or a tabset. Code fences, code spans, and HTML comments are not read
for this rule, and a title inside a code fence or a comment is not a title.

Diff-scoped like check-one-div-per-subfile: only an added line is reported, an
untouched title keeps its form, and with no base ref the check skips rather
than scanning the whole tree. ``DTS_WHOLE_TREE=true`` measures a corpus.

Configuration (environment variables, set by the composite action):
  DTS_BASE_REF    Git ref/SHA to diff against. Empty and not whole-tree => skip.
  DTS_GLOBS       Space-separated git pathspecs (default: '*.qmd').
  DTS_PATHS_IGNORE  Comma/newline-separated glob patterns of files to
                    skip, matched against the repo-relative path.
  DTS_FAIL        "true" => exit 1 on a finding; default "false" => warnings.
  DTS_WHOLE_TREE  "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

# What one line or display is (a fence, a definition div, an equation) comes from
# check-definition-equations. The walk over a file is this script's own: unlike
# find_divs there, it skips HTML comments and reads on past an unclosed fence.
_DE_PATH = (Path(__file__).resolve().parent.parent
            / "check-definition-equations" / "check-definition-equations.py")
_de_spec = importlib.util.spec_from_file_location("check_definition_equations_base", _DE_PATH)
assert _de_spec is not None and _de_spec.loader is not None
de = importlib.util.module_from_spec(_de_spec)
_de_spec.loader.exec_module(de)

DEFAULT_GLOBS = "*.qmd"
ADVICE = ('write the title as a comma list with the primary term first, '
          'for example "Logistic function, sigmoid, expit"')

HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
TITLE_ATTR_RE = re.compile(r"""title\s*=\s*(["'])(.*?)\1""")
# Stands for a line that held only code or a comment. It is not blank, since a
# heading after it is not the first thing in its div and so is no title.
HIDDEN = "\x00"
MATH_RE = re.compile(r"\$[^$]*\$")
BAD_RE = re.compile(r"[()]|\balso (?:called|known as)\b|\ba\.k\.a\.|\baka\b|\bor simply\b",
                    re.IGNORECASE)


MATH_PAREN_RE = re.compile(r"\([^()]*\x00[^()]*\)")


def bad_title(title: str) -> bool:
    masked = MATH_RE.sub("\x00", title)
    plain = MATH_PAREN_RE.sub("", masked)
    return bool(BAD_RE.search(plain))


def fence_end(lines: List[str], start: int, fence: Tuple[str, int]) -> Optional[int]:
    """Index of the line that closes ``fence``, opened at ``start``, or None."""
    for idx in range(start + 1, len(lines)):
        if not de.next_fence(fence, lines[idx]):
            return idx
    return None


def visible_lines(lines: List[str]) -> List[str]:
    """The lines, with code fences and HTML comments hidden.

    A fence or a ``<!--`` that nothing closes is plain text to Pandoc, so it
    hides no line after it.
    """
    out: List[str] = []
    last_close = max((i for i, raw in enumerate(lines) if "-->" in raw), default=-1)
    in_comment = False
    # The shortest fence of each character found unclosed. A later one at least as
    # long is unclosed too, so it needs no search to the end of the file.
    unclosed: Dict[str, int] = {}
    for idx, raw in enumerate(lines):
        if idx < len(out):  # inside a fence already hidden
            continue
        fence = None if in_comment else de.next_fence(None, raw)
        if fence and fence[1] < unclosed.get(fence[0], sys.maxsize):
            end = fence_end(lines, idx, fence)
            if end is not None:
                out += [HIDDEN] * (end + 1 - idx)
                continue
            unclosed[fence[0]] = fence[1]
        text, in_comment = mdmask.strip_comments(raw, in_comment)
        if in_comment and idx >= last_close:
            text, in_comment = raw, False
        out.append(HIDDEN if raw.strip() and not text.strip() else text)
    return out


def opens_def(text: str) -> bool:
    """True when the line opens a ``#def-`` div."""
    div = de.DIV_RE.match(text)
    return bool(div and de.def_ident(div.group(2)))


def def_titles(lines: List[str]) -> List[Tuple[int, str]]:
    """``(line number, title)`` of each ``#def-`` div's title."""
    found: List[Tuple[int, str]] = []
    waiting = False
    for idx, text in enumerate(visible_lines(lines)):
        if opens_def(text):
            attr = TITLE_ATTR_RE.search(text)
            if attr:
                found.append((idx + 1, attr.group(2)))
                waiting = False
            else:
                waiting = True
            continue
        if waiting and text.strip():
            heading = HEADING_RE.match(text)
            if heading:
                found.append((idx + 1, heading.group(1)))
            waiting = False
    return found


EQUIV_RE = re.compile(
    r"\b(?:equivalently|in other words|is equivalent to|is the same as|"
    r"also defined as|alternatively)\b", re.IGNORECASE)
ALLOW_RE = re.compile(r"<!--\s*def-title-synonyms\s*:\s*allow\b", re.IGNORECASE)


def def_bodies(lines: List[str]) -> Dict[int, str]:
    """Source text of each ``#def-`` div, keyed by the line number of its title."""
    numbers = [number for number, _title in def_titles(lines)]
    bodies: Dict[int, str] = {}
    open_divs: List[Tuple[int, bool]] = []  # line index, and whether it is a definition
    for idx, text in enumerate(visible_lines(lines)):
        div = de.DIV_RE.match(text)
        if not div:
            continue
        if div.group(2):
            open_divs.append((idx, opens_def(text)))
            continue
        start, is_def = open_divs.pop() if open_divs else (idx, False)
        if not is_def:
            continue
        # An inner definition closes first, so its title keeps its own body.
        for number in numbers:
            if start < number <= idx:
                bodies.setdefault(number, "\n".join(lines[start + 1:idx]))
    return bodies


def alias_names(title: str) -> List[str]:
    plain = MATH_RE.sub("\x00", title)
    return [n.strip() for n in plain.split(",") if n.strip()]


def two_definitions(title: str, body: str) -> bool:
    """True when a comma-list title has a body that defines the term twice.

    Names that share a title are synonyms for one concept, which has one
    definition. A body with two defining equations, or prose giving an
    equivalent second definition, describes two concepts that happen to agree.
    """
    if len(alias_names(title)) < 2 or ALLOW_RE.search(body):
        return False
    text = "\n".join(mdmask.mask_code_spans(line)
                     for line in visible_lines(body.split("\n")))
    defining = [d for d in de.displays(text) if de.DEFINER_RE.search(d)]
    return len(defining) >= 2 or bool(EQUIV_RE.search(de.outside_displays(text)))


def added_lines(diff: str) -> Dict[str, Set[int]]:
    """New line numbers per path from ``git diff -U0`` output, moved ones left out."""
    return diffscope.new_lines(diff)


def wanted_lines(base_ref: str, globs: List[str], whole_tree: bool
                 ) -> Optional[Dict[str, Optional[Set[int]]]]:
    """Files to scan, each with its added lines (None = every line)."""
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        return None if paths is None else {p: None for p in paths}
    if not base_ref:
        return None
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    return None if diff is None else added_lines(diff)


def main() -> int:
    base_ref = os.environ.get("DTS_BASE_REF", "").strip()
    globs = os.environ.get("DTS_GLOBS", DEFAULT_GLOBS).split() or [DEFAULT_GLOBS]
    fail = os.environ.get("DTS_FAIL", "").strip().lower() in ("1", "true", "yes", "on")
    whole = os.environ.get("DTS_WHOLE_TREE", "").strip().lower() in ("1", "true", "yes", "on")
    wanted = diffscope.drop_ignored(wanted_lines(base_ref, globs, whole),
                                    "DTS_PATHS_IGNORE")
    if wanted is None:
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the definition-title synonym check for this run "
              f"({'could not diff against ' + repr(base_ref) if base_ref else 'no base-ref given'}).")
        return 0
    severity = "error" if fail else "warning"
    titles = findings = 0
    for rel in sorted(wanted):
        try:
            with open(rel, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().split("\n")
        except OSError:
            continue
        keep = wanted[rel]
        bodies = def_bodies(lines)
        for number, title in def_titles(lines):
            titles += 1
            if not (keep is None or number in keep):
                continue
            if bad_title(title):
                findings += 1
                print(f"::{severity} file={diffscope.escape_property(rel)},line={number}::Definition title "
                      f"'{title}' lists synonyms with parentheses or 'also called'. "
                      f"Fix: {ADVICE}")
            elif two_definitions(title, bodies.get(number, "")):
                findings += 1
                print(f"::{severity} file={diffscope.escape_property(rel)},line={number}::Definition title "
                      f"'{title}' lists aliases, but the definition states the "
                      f"term twice. Only true synonyms share a title; give "
                      f"equivalent but distinct concepts their own definitions "
                      f"and a theorem that they agree, or add "
                      f"<!-- def-title-synonyms: allow --> (heuristic).")
    print(f"Examined {titles} definition title(s) in {len(wanted)} file(s); "
          f"{findings} flagged.")
    return 1 if findings and fail else 0


if __name__ == "__main__":
    sys.exit(main())
