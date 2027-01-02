#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an unchanged sentence that leans on the one before it, when an edit
changed the one before it (gha#2929).

"For example," illustrates the sentence just before it, "So" draws a
conclusion from it, and "This" names something in it.  An insertion, a removal
or a rewrite there can leave the opening word with nothing to refer to, while
the line that now misleads is not in the diff at all.  Reviewers who read added
lines never see it.

For each line that the diff leaves alone and that opens with such a word, the
check compares the passage just before it, at the base and now: a sentence, a
display, a code cell or a list item.  It reports the line when the two passages
are mostly different.  A reworded sentence, a renamed symbol or a new link
leaves the passages alike, so it is not reported.

The check cannot tell whether the line still follows.  It says where to reread.
Editing the line, or
``<!-- check-stranded-transitions: allow: reason -->`` on it or on the line
before it, clears the report; the reason is required.

With no base ref the check skips: without a base there is no edit to read.
A file that is new or renamed has no line to compare, so it is not read.
Warn-only by default.

Configuration (environment variables, set by the composite action):
  CST_BASE_REF     Git ref/SHA to diff against; empty => skip.
  CST_GLOBS        Space-separated git pathspecs.
  CST_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  CST_FAIL         "true" => exit 1 on a finding.
"""

import difflib
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
# Two passages less alike than this are different passages.
SAME_PASSAGE = 0.5

# An opening that only makes sense after the passage before it.
OPENING_RE = re.compile(
    r"(?:For (?:example|instance)|So|Thus|Hence|Therefore|Consequently|Accordingly|"
    r"As a result|That is|In other words|In particular|In contrast|By contrast|"
    r"On the other hand|Conversely|Similarly|Likewise|However|Instead|Otherwise|"
    r"Moreover|Furthermore|This|These|It|Its)(?![\w-])")
ALLOW_RE = re.compile(r"<!--\s*check-stranded-transitions:\s*allow:\s*(?!-->)\S.*?-->")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
DIV_RE = re.compile(r"\s*:::")
HEADING_RE = re.compile(r"#{1,6}\s")
SLIDE_BREAK_RE = re.compile(r"\{\{<\s*slidebreak\s*>\}\}")
DISPLAY_END_RE = re.compile(r"\$\$\s*(?:\{[^}]*\})?\s*$")
# An abbreviation's period ends no sentence.
_NOT_ABBREVIATED = r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bcf\.)(?<!\bvs\.)"
SENTENCE_END_RE = re.compile(rf"[.?!:]{_NOT_ABBREVIATED}[)\"'\]*_]*\s*$")
# Where one sentence ends and the next begins on the same line.
SENTENCE_BREAK_RE = re.compile(rf"(?<=[.?!]){_NOT_ABBREVIATED}[)\"'\]*_]*\s+(?=[A-Z@$\[*])")
# The end of a passage that is compared: enough for prose, and a cap for a long code cell.
TOKENS_COMPARED = 200
ITEM_RE = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")


class Page(NamedTuple):
    lines: List[str]      # the text, with comments removed and slide breaks blank
    code: List[bool]      # whether a line is in a code cell or the front matter
    comment: List[bool]   # whether a line holds nothing but a comment


class Finding(NamedTuple):
    line: int
    opening: str
    before: str           # the passage now before the line


def read_page(raw_lines: List[str]) -> Page:
    """A page's lines, each marked as code or prose."""
    lines: List[str] = []
    code: List[bool] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    # Before a blank line, `---` is a slide break, as in Pandoc.
    front_matter = (len(raw_lines) > 1 and raw_lines[0].strip() == "---"
                    and bool(raw_lines[1].strip()))
    for number, raw in enumerate(raw_lines):
        if front_matter:
            front_matter = number == 0 or raw.strip() not in ("---", "...")
            lines.append("")
            code.append(True)
            continue
        mark = None if in_comment else mdmask.FENCE_RE.match(raw)
        if fence is not None:
            if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= fence[1] \
                    and not mark.group(2):
                fence = None
            lines.append(raw)
            code.append(True)
            continue
        if mark:
            fence = (mark.group(1)[0], len(mark.group(1)))
            lines.append(raw)
            code.append(True)
            continue
        text, in_comment = mdmask.strip_comments(raw, in_comment)
        lines.append(SLIDE_BREAK_RE.sub("", text))
        code.append(False)
    comment = [not hidden and bool(raw.strip()) and not text.strip() and "slidebreak" not in raw
               for raw, text, hidden in zip(raw_lines, lines, code)]
    return Page(lines, code, comment)


def passage_before(page: Page, index: int) -> str:
    """The sentence, display, code cell or list item just before a line.

    Empty when a heading, a div fence or the top of the page comes first: the
    line then opens its section, with nothing before it to lean on.
    """
    last = index - 1
    while last >= 0 and not page.lines[last].strip():
        last -= 1
    if last < 0 or DIV_RE.match(page.lines[last]) or HEADING_RE.match(page.lines[last]):
        return ""
    first = last
    if page.code[last]:
        while first > 0 and page.code[first - 1]:
            first -= 1
    elif DISPLAY_END_RE.search(page.lines[last]):
        text = page.lines[last]
        while first > 0 and text.count("$$") < 2:
            first -= 1
            text = page.lines[first] + text
    else:
        while first > 0 and not ITEM_RE.match(page.lines[first]):
            above = page.lines[first - 1]
            if page.comment[first - 1]:
                first -= 1
                continue
            if not above.strip() or page.code[first - 1] or SENTENCE_END_RE.search(above) \
                    or DIV_RE.match(above) or HEADING_RE.match(above) \
                    or DISPLAY_END_RE.search(above):
                break
            first -= 1
        text = " ".join(" ".join(page.lines[first:last + 1]).split())
        return SENTENCE_BREAK_RE.split(text)[-1]
    return " ".join(" ".join(page.lines[first:last + 1]).split())


def base_lines(diff: str) -> Dict[str, List[Tuple[int, int, int, int]]]:
    """Each changed file's hunks as ``(old start, old count, new start, new count)``."""
    hunks: Dict[str, List[Tuple[int, int, int, int]]] = {}
    path: Optional[str] = None
    old_left = new_left = 0
    for line in diff.splitlines():
        if old_left > 0 or new_left > 0:
            new_left -= line.startswith("+")
            old_left -= line.startswith("-")
            continue
        if line.startswith("+++ "):
            target = diffscope.unquote_git_path(line[4:].rstrip("\t"))
            path = None if target == "/dev/null" else target[2:]
            continue
        hunk = HUNK_RE.match(line)
        if hunk and path is not None:
            old, old_left, new, new_left = (
                1 if part is None else int(part) for part in hunk.groups())
            hunks.setdefault(path, []).append((old, old_left, new, new_left))
    return hunks


def base_index(hunks: List[Tuple[int, int, int, int]], number: int) -> Optional[int]:
    """The base's line number for line ``number`` now, or None when the diff adds it."""
    shift = 0
    for _old, old_count, new, new_count in hunks:
        # A hunk with no new line names the line before the deletion.
        first = new if new_count else new + 1
        if number < first:
            break
        if number < first + new_count:
            return None
        shift += old_count - new_count
    return number + shift


def alike(before: str, now: str) -> bool:
    """Whether two passages are one passage, apart from small edits."""
    old, new = (re.findall(r"\\?\w+|[^\s\w]", diffscope.strip_links(t))[-TOKENS_COMPARED:]
                for t in (before, now))
    return difflib.SequenceMatcher(None, old, new, autojunk=False).ratio() >= SAME_PASSAGE


def scan_file(old_lines: List[str], new_lines: List[str],
              hunks: List[Tuple[int, int, int, int]]) -> List[Finding]:
    """Each unchanged line whose opening leans on a passage that the diff replaced."""
    old_page, new_page = read_page(old_lines), read_page(new_lines)
    found: List[Finding] = []
    for index, text in enumerate(new_page.lines):
        opening = None if new_page.code[index] else OPENING_RE.match(text)
        if not opening or ALLOW_RE.search(new_lines[index]) \
                or index and ALLOW_RE.search(new_lines[index - 1]):
            continue
        old_number = base_index(hunks, index + 1)
        if old_number is None:
            continue
        now = passage_before(new_page, index)
        before = passage_before(old_page, old_number - 1)
        if now != before and not alike(before, now):
            found.append(Finding(index + 1, opening.group(0), now))
    return found


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list) -> Report:
    """Every finding in the files that changed since ``base_ref``."""
    fork = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    diff = None
    if fork is not None and fork.strip():
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  fork.strip(), "--", *globs])
    if fork is None or diff is None:
        return Report([], 0, True)
    findings: List[Tuple[str, Finding]] = []
    files = 0
    for rel, hunks in sorted(base_lines(diff).items()):
        if diffscope.ignored(rel, ignores):
            continue
        now = diffscope.read_lines(rel)
        before = diffscope.run_git(["show", f"{fork.strip()}:{rel}"])
        if now is None or before is None:
            continue
        files += 1
        findings += [(rel, f) for f in scan_file(before.split("\n"), now, hunks)]
    return Report(findings, files, False)


def shorten(text: str, limit: int = 90) -> str:
    """The end of a passage, which is what the next line follows."""
    return text if len(text) <= limit else "..." + text[-limit:]


def main() -> int:
    base_ref = os.environ.get("CST_BASE_REF", "").strip()
    globs = os.environ.get("CST_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CST_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CST_FAIL", _DEFAULT_FAIL)

    report = run_check(base_ref, globs, ignores)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the stranded-transitions check "
              f"for this run ({reason}).")
        return 0
    print(f"Examined {report.files} changed file(s).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        where = f"It now follows: {shorten(f.before)!r}." if f.before \
            else "It now comes right after a heading, a div, or the top of the page."
        message = (f"This diff changed the passage just before this unchanged line, which opens "
                   f"with \"{f.opening}\". {where} Reread the two together, and reword or move "
                   "one if the line no longer follows.")
        message = message.replace("%", "%25")
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.line}::{message}")
    if not report.findings:
        print("No unchanged line leans on a passage that this diff replaced.")
        return 0
    print(f"\n{len(report.findings)} unchanged line(s) to reread.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
