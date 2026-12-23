#!/usr/bin/env python3
"""Take OpenCode's summaries of its own work out of a review (gha#2689).

When a run fills the model's context, OpenCode has the model summarize the
session and carries on.  `opencode run` prints that summary with the review.
It quotes the review instructions, so a merge gate can read `REQUEST_CHANGES`
in it as the verdict of a clean review.

A summary is recognized by its headings, whose text and order OpenCode sets
(read in the CLI, 1.18.21).  Headings inside a code fence are quoted text.

A review printed before a summary can rest on a partial read, because nothing
the model read later can support it.  So the summary has to say that no work
was left: its "Active" and "Blocked" lists are "(none)".  Anything else marks
the review as unfinished, and check_opencode_support.py then refuses a clean
verdict.  A review printed after the summary is not affected.

Usage: drop_opencode_summary.py REVIEW_FILE OUTPUT_FILE

Writes the review without the summaries to OUTPUT_FILE and prints one line:

    unfinished=<1 when a summary after the review names work left, else 0>

What was left out goes to standard error, so that the run log keeps it.
"""

import re
import sys
from pathlib import Path

from check_opencode_support import payloads, stated_verdict

# The template's level-2 headings, in its order.  The last one may be missing.
HEADINGS = (
    "Objective",
    "Important Details",
    "Work State",
    "Next Move",
    "Relevant Files",
)
REQUIRED = 4
FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
HEADING_RE = re.compile(r"##[ \t]+(.*?)[ \t]*$")
# What the summary's last section may hold; any other line is new text.
LIST_LINE_RE = re.compile(r"\s*$|\s+\S|[-*+][ \t]|\d+[.)][ \t]|\(none\)")
SUBHEADING_RE = re.compile(r"#{2,3}[ \t]+(.*?)[ \t]*$")
NONE_RE = re.compile(r"[-*+\s]*\(?none\)?\.?\s*$", re.IGNORECASE)
PARTIAL_RE = re.compile(r"\bnot\s+(?:yet\s+)?(?:been\s+)?(?:fully|completely|entirely)\b", re.I)


def headings(lines):
    """Return (line number, text) of each level-2 heading outside a fence."""
    found = []
    fence = ""
    for number, line in enumerate(lines):
        mark = FENCE_RE.match(line)
        if fence:
            closes = mark and mark[1].startswith(fence) and not mark[2].strip()
            if closes:
                fence = ""
        elif mark and not (mark[1][0] == "`" and "`" in mark[2]):
            fence = mark[1]
        elif heading := HEADING_RE.match(line):
            found.append((number, heading[1]))
    return found


def summary_spans(lines):
    """Return the (start, end) line range of each summary in `lines`."""
    found = headings(lines)
    spans = []
    at = 0
    while at < len(found):
        size = 0
        while (
            size < len(HEADINGS)
            and at + size < len(found)
            and found[at + size][1] == HEADINGS[size]
        ):
            size += 1
        if size < REQUIRED:
            at += 1
            continue
        end = found[at + size - 1][0] + 1
        while end < len(lines) and LIST_LINE_RE.match(lines[end]):
            end += 1
        spans.append((found[at][0], end))
        at += size
    return spans


def work_left(summary):
    """Say whether `summary` (its lines) does not state that all work is done."""
    if PARTIAL_RE.search(" ".join(summary)):
        return True
    entries = {"Active": [], "Blocked": []}
    section = ""
    for line in summary:
        if heading := SUBHEADING_RE.match(line):
            section = heading[1]
        elif section in entries and line.strip():
            entries[section].append(line)
    return not all(
        lines and all(NONE_RE.match(line) for line in lines)
        for lines in entries.values()
    )


def split_review(text):
    """Return (review, dropped text, unfinished) for the CLI's output."""
    lines = text.splitlines(keepends=True)
    spans = summary_spans([line.rstrip("\r\n") for line in lines])
    if not spans:
        return text, "", False
    starts = [0] + [end for _, end in spans]
    ends = [start for start, _ in spans] + [len(lines)]
    parts = ["".join(lines[start:end]) for start, end in zip(starts, ends)]
    # The last part with a review-data block, or else with a verdict.
    reviews = [i for i, part in enumerate(parts) if payloads(part)] or [
        i for i, part in enumerate(parts) if stated_verdict(part)
    ]
    last = reviews[-1] if reviews else len(parts)
    kept, dropped = [], []
    for i, part in enumerate(parts):
        if i:
            dropped.append("".join(lines[slice(*spans[i - 1])]))
        # Closing words after the review go too, but never a second verdict.
        (kept if i <= last or stated_verdict(part) else dropped).append(part)
    unfinished = any(work_left(lines[start:end]) for start, end in spans[last:])
    return "".join(kept), "".join(dropped), unfinished


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    text = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
    review, dropped, unfinished = split_review(text)
    Path(argv[2]).write_text(review, encoding="utf-8")
    if dropped:
        print("Left out of the review comment:", dropped, sep="\n", file=sys.stderr)
    print(f"unfinished={int(unfinished)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
