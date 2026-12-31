#!/usr/bin/env python3
"""Decide whether an OpenCode review supports the verdict it states (gha#2558).

A free model has answered a large diff with a bare "CLEAN" and no reasoning
(gha#2280), and ai-config's check-pr-fully-clean.py credits a clean OpenCode
review as the pull request's non-Claude read.  So a clean verdict with nothing
behind it must be reported as a failed review, not posted as a clean one.

A verdict that asks for changes needs no further support: it credits nothing.
Only the spellings in CHANGES_RE ask for changes.  Any other verdict is held to
the clean rules, since the merge gate reads several words as clean.

Usage: check_opencode_support.py REVIEW_FILE NAMES_FILE DIFF_TRUNCATED [UNFINISHED]

DIFF_TRUNCATED is 1 when the model did not see all of the diff, or when the CLI
replaced a long diff with a summary of the session.

UNFINISHED is 1 when drop_opencode_summary.py found work left after the review
(gha#2689).

Prints exactly two lines, read by report-opencode-run by line number:

    refusal=<reason, or empty when the review may be posted>
    coverage=<"N of M", the changed files the review names, or empty>
"""

import json
import re
import sys
from pathlib import Path

# The example values opencode-code-review.yml's prompt shows.  A review that
# hands them back assessed nothing.  The test suite reads the prompt and fails
# when it stops matching this list.
EXAMPLE_ASSESSMENTS = (
    "No detailed findings after tracing changed paths and failure modes.",
    "No whole-change concerns after checking requirements, integration, "
    "regression risk, scope, and validation.",
)
ASSESSMENT_FIELDS = ("detailed_assessment", "holistic_assessment")
MIN_DISTINCT_WORDS = 6  # the number the prompt asks for

# A marker opens its line, as the prompt shows it; one quoted mid-line is prose.
PAYLOAD_RE = re.compile(r"^[^\S\n]*<!--\s*review-data\s*:\s*", re.IGNORECASE | re.MULTILINE)
PAYLOAD_END_RE = re.compile(r"\s*-->")
VERDICT_RE = re.compile(
    r"^[ #>*_\d.)-]*(?:final |overall )?verdict\b(.*)", re.IGNORECASE | re.MULTILINE
)
CHANGES_RE = re.compile(
    r"(?:request|require)(?:ing|ed|s)?[\s_-]+changes"
    r"|changes[\s_-]+(?:request|require)(?:ed)?|blocked"
    r"|not[\s_-]+clean|needs?[\s_-]+(?:more[\s_-]+)?(?:work|changes)",
    re.IGNORECASE,
)


def words(text):
    """Return the lower-cased words of `text`, in order."""
    return re.findall(r"\w+", text.lower())


def payloads(review):
    """Return every review-data object in `review`, None for an unreadable one.

    All of them are judged, not the last one: the merge gate has its own rule
    for which one counts, and no copy of that rule here can drift from it.
    So a review that quotes an unsupported block at the start of a line, even
    in a fence, is refused, which costs a re-run rather than a false credit.
    raw_decode reads one JSON value from an offset, so a `-->` inside a JSON
    string does not cut the payload short.
    """
    found = []
    for match in PAYLOAD_RE.finditer(review):
        try:
            value, end = json.JSONDecoder().raw_decode(review, match.end())
        except (ValueError, RecursionError):
            found.append(None)
            continue
        closed = PAYLOAD_END_RE.match(review, end)
        readable = closed and isinstance(value, dict) and value.get("verdict")
        found.append(value if readable else None)
    return found


def stated_verdicts(review):
    """Return the text of each verdict in the prose, None for one with no text."""
    found = []
    for match in VERDICT_RE.finditer(review):
        # The verdict is the rest of its own line or the first text after it.
        lines = review[match.start(1):].splitlines()
        texts = (re.sub(r"^[\W_]+", "", line) for line in lines)
        found.append(next(filter(None, texts), None))
    return found


def stated_verdict(review):
    """Return the text of the last verdict in the prose, or None."""
    return (stated_verdicts(review) or [None])[-1]


def asks_for_changes(verdict):
    """Say whether `verdict` opens with a request for changes."""
    return bool(CHANGES_RE.match(str(verdict).strip()))


def assessment_problem(payload):
    """Return why `payload`'s assessments support nothing, or ''."""
    examples = [words(example) for example in EXAMPLE_ASSESSMENTS]
    for field in ASSESSMENT_FIELDS:
        value = payload.get(field)
        found = words(value) if isinstance(value, str) else []
        if not found:
            return f"its {field} is empty"
        if found in examples:
            return f"its {field} repeats the prompt's example"
        if len(set(found)) < MIN_DISTINCT_WORDS:
            return f"its {field} has fewer than {MIN_DISTINCT_WORDS} distinct words"
    if words(payload[ASSESSMENT_FIELDS[0]]) == words(payload[ASSESSMENT_FIELDS[1]]):
        return "its two assessments are the same text"
    return ""


def named_files(review, names):
    """Return the changed files whose base name appears in `review`."""
    return [
        name
        for name in names
        if re.search(rf"(?<![\w.-]){re.escape(Path(name).name)}(?![\w-])", review)
    ]


def refusal(review, names, truncated, unfinished=False):
    """Return why the review may not be posted as a review, or ''."""
    found = payloads(review)
    if not found:
        verdict = stated_verdict(review)
        if verdict is None:
            return "it states no verdict"
        if asks_for_changes(verdict):
            return ""
        return "it reads as clean but carries no readable review-data block"
    if None in found:
        if asks_for_changes(stated_verdict(review)):
            return ""
        return "it reads as clean but carries no readable review-data block"
    clean = [data for data in found if not asks_for_changes(data["verdict"])]
    if not clean:
        return ""
    if truncated:
        return "it reads as clean, but the diff was cut, or the session was summarized during the run"
    if unfinished:
        return "it reads as clean, but the model's own summary says work was left"
    for payload in clean:
        problem = assessment_problem(payload)
        if problem:
            return f"it reads as clean, but {problem}"
    if names and not named_files(review, names):
        return "it reads as clean, but names none of the changed files"
    return ""


def main(argv):
    if len(argv) not in (4, 5):
        print(__doc__, file=sys.stderr)
        return 2
    review = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
    names = []
    if argv[2]:
        text = Path(argv[2]).read_text(encoding="utf-8", errors="replace")
        names = [line.strip() for line in text.splitlines() if line.strip()]
    print(f"refusal={refusal(review, names, argv[3] == '1', argv[4:] == ['1'])}")
    coverage = f"{len(named_files(review, names))} of {len(names)}" if names else ""
    print(f"coverage={coverage}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
