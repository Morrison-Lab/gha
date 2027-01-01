#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
# One stdlib script, copied whole into a cluster job's helper directory beside
# render-site.sh; a package split would add files every copy site must track.
"""Fail a Quarto render whose log holds a warning (stdlib only).

Usage: check-render-warnings.py LOG_FILE

Environment:
  FAIL_ON_WARN    'true' (the default) fails the step on any warning that
                  ALLOW_PATTERNS does not cover; 'false' reports each one as a
                  ::warning:: annotation and passes.
  ALLOW_PATTERNS  newline-separated Python regular expressions. A warning is
                  allowed when one of them matches anywhere in its text (its
                  first line and its continuation lines). Blank lines and lines
                  starting with '#' are ignored. The patterns in ALWAYS_ALLOWED
                  apply on top of these, for every site.

The render log holds three kinds of warning, and the old grep in
render-site.sh and preview/action.yml matched none of the last two
(measured on Morrison-Lab/mcs run 48005029436, whose "Warning message:" lines
from R and "[WARNING]" lines from Pandoc passed a log that the gate read):

- Quarto's own: a line starting `WARN` or `WARNING`.
- Pandoc's: a line starting `[WARNING]`.
- R's (knitr, a package loaded during the render): `Warning message:`,
  `Warning messages:`, `Warning in f(x) :`, or `Warning:`. R prints the text of a
  `Warning message:` on the next line, so continuation lines join the record.

A warning reached the log because nobody read it, so the check reports each one
as an annotation, which a pull request shows on its Checks page, instead of
leaving it in a log that only a failure makes anyone open.
"""

from __future__ import annotations

import os
import re
import sys

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# The four ways a warning record starts. Case-sensitive on purpose: a page's
# prose or a file name containing "warning" is not one.
START_RES = (
    # Not `\b`: that would match a file name such as `WARNING.md`.
    re.compile(r"^\s*WARN(?:ING)?(?=[\s:(\[]|$)"),
    re.compile(r"^\s*\[WARNING\]"),
    re.compile(r"^\s*Warning messages?:"),
    re.compile(r"^\s*Warning(?: in .*?)?\s*:"),
)
# A line that is plainly the next thing the render did, never warning text.
PROGRESS_RE = re.compile(r"^\s*(?:\[\s*\d+/\d+\]|Output created:|processing file:|output file:)")
# Warnings no site can remove and that say nothing about the page a reader sees.
# Add one only after reading, in the source of the program that prints it, every
# case that prints it and every use of the value it warns about.
ALWAYS_ALLOWED = (
    # Quarto, src/execute/ojs/compile.ts: printed when a page has more {ojs}
    # chunks than its own file shows, as when one comes from an include, from
    # executed code, or from a notebook. Quarto then has no line number for the
    # chunk. Wrong numbers can show in an OJS error message and beside the chunk's
    # source on a site that sets code-line-numbers; the chunk renders (gha#3409).
    re.compile(r"OJS block count mismatch\. Line number reporting is likely to be wrong"),
)
MAX_CONTINUATION = 6
MAX_ANNOTATIONS = 20


def strip_ansi(line: str) -> str:
    return ANSI_RE.sub("", line).rstrip("\r\n")


def starts_record(line: str) -> bool:
    return any(rx.match(line) for rx in START_RES)


def bare_r_header(line: str) -> bool:
    """True for `Warning message:` alone, whose text is on the next lines."""
    return re.fullmatch(r"\s*Warning messages?:\s*", line) is not None


def find_warnings(lines: list[str]) -> list[str]:
    """Return each warning record's text, in log order."""
    clean = [strip_ansi(line) for line in lines]
    records = []
    i = 0
    while i < len(clean):
        line = clean[i]
        if not starts_record(line):
            i += 1
            continue
        record = [line.strip()]
        need_text = bare_r_header(line)
        j = i + 1
        while j < len(clean) and len(record) <= MAX_CONTINUATION:
            nxt = clean[j]
            if not nxt.strip() or starts_record(nxt) or PROGRESS_RE.match(nxt):
                break
            # After the R header the text is not indented; elsewhere only an
            # indented line continues the record.
            if not (need_text or nxt[:1].isspace()):
                break
            record.append(nxt.strip())
            need_text = False
            j += 1
        records.append("\n".join(record))
        i = j
    return records


def parse_patterns(text: str) -> list[re.Pattern[str]]:
    patterns = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            patterns.append(re.compile(stripped))
        except re.error as exc:
            print(f"::error title=allow-render-warnings::Invalid pattern {stripped!r}: {exc}")
            sys.exit(2)
    return patterns


def escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check-render-warnings.py LOG_FILE", file=sys.stderr)
        return 2
    log_path = argv[1]
    if not os.path.isfile(log_path):
        print(f"No render log at {log_path}; nothing to check.")
        return 0
    fail = os.environ.get("FAIL_ON_WARN", "true").strip().lower() != "false"
    patterns = [*ALWAYS_ALLOWED, *parse_patterns(os.environ.get("ALLOW_PATTERNS", ""))]
    with open(log_path, encoding="utf-8", errors="replace") as handle:
        records = find_warnings(handle.readlines())

    counts: dict[str, int] = {}
    for record in records:
        counts[record] = counts.get(record, 0) + 1
    allowed = {r: n for r, n in counts.items() if any(p.search(r) for p in patterns)}
    blocking = {r: n for r, n in counts.items() if r not in allowed}

    if allowed:
        total = sum(allowed.values())
        print(f"{total} render warning(s) were allowed, by allow-render-warnings or for every site:")
        for record, n in allowed.items():
            print(f"  ({n}x) {record.splitlines()[0]}")
    if not blocking:
        print("No other render warnings.")
        return 0

    level = "error" if fail else "warning"
    total = sum(blocking.values())
    print(f"{total} render warning(s), {len(blocking)} distinct, not covered by allow-render-warnings:")
    for k, (record, n) in enumerate(blocking.items()):
        print(f"--- ({n}x)\n{record}")
        if k < MAX_ANNOTATIONS:
            title = f"Quarto render warning ({n}x)" if n > 1 else "Quarto render warning"
            print(f"::{level} title={title}::{escape_data(record)}")
    if len(blocking) > MAX_ANNOTATIONS:
        print(f"::{level} title=Quarto render warnings::{len(blocking) - MAX_ANNOTATIONS} more distinct warnings are in the step log.")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### Quarto render warnings ({total})\n\n")
            for record, n in blocking.items():
                fence = "````" if "```" in record else "```"
                out.write(f"{n}x\n\n{fence}text\n{record}\n{fence}\n\n")
    if fail:
        print("::error title=fail-on-render-warning::The render emitted warnings. "
              "Fix their cause, or list a regular expression for a known-benign one "
              "in allow-render-warnings.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
