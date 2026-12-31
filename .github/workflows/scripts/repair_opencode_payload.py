#!/usr/bin/env python3
"""Replace an unreadable review-data comment with its visible copy (gha#3349).

The reviewer writes its verdict twice: in a hidden `<!-- review-data: -->`
comment, and in a `json` fence right after it.  A model can leave a stray comma
in the hidden copy only, and check_opencode_support.py then refuses an approving
review.  The visible copy takes its place when all of these hold:

- only blank lines separate the comment from the fence;
- the fence holds a readable object with a verdict;
- the hidden copy states that same verdict.

Anything else is left as it is, so the review is still refused.

Usage: repair_opencode_payload.py REVIEW_FILE

Rewrites REVIEW_FILE in place and reports each repair on standard error.
"""

import json
import re
import sys
from pathlib import Path

from check_opencode_support import PAYLOAD_RE, payloads

# The comment's body, up to the `-->` alone on its line, then the fence.  A JSON
# string holds no raw newline, so neither closing line can sit inside one.
PAIR_RE = re.compile(
    r"(?P<hidden>(?:(?!^[^\S\n]*(?:-->|```)).*\n)*?)"
    r"(?P<close>[^\S\n]*-->[^\S\n]*\n"
    r"(?:[^\S\n]*\n)*"
    r"[^\S\n]*```json[^\S\n]*\n)"
    r"(?P<visible>(?:(?![^\S\n]*```).*\n)*?)"
    r"(?=[^\S\n]*```[^\S\n]*$)",
    re.MULTILINE,
)
VERDICT_FIELD_RE = re.compile(r'"verdict"\s*:\s*"([^"\\\n]*)"')


def readable_verdict(text):
    """Return the verdict of the JSON object `text`, or None."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return value.get("verdict") if isinstance(value, dict) else None


def repair(review):
    """Return `review` with each repairable hidden copy replaced."""
    parts, done = [], 0
    for marker in PAYLOAD_RE.finditer(review):
        pair = PAIR_RE.match(review, marker.end())
        if not pair or payloads(review[marker.start() : pair.end("close")]) != [None]:
            continue
        verdict = readable_verdict(pair["visible"])
        stated = set(VERDICT_FIELD_RE.findall(pair["hidden"]))
        if not verdict or stated != {verdict}:
            continue
        parts += [review[done : pair.start("hidden")], pair["visible"]]
        done = pair.end("hidden")
    return "".join(parts) + review[done:]


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(argv[1])
    review = path.read_text(encoding="utf-8", errors="replace")
    repaired = repair(review)
    if repaired != review:
        path.write_text(repaired, encoding="utf-8")
        print(
            "Replaced an unreadable review-data comment with its visible copy.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
