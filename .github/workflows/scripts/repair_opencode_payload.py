#!/usr/bin/env python3
"""Replace an unreadable review-data comment with its visible copy (gha#3349).

The reviewer writes its verdict twice: in a hidden `<!-- review-data: -->`
comment, and in a `json` fence right after it.  A model can leave a stray comma
in the hidden copy only, and check_opencode_support.py then refuses an approving
review.  The visible copy takes its place when all of these hold:

- only blank lines separate the comment from the fence;
- the fence holds a readable object with a verdict;
- the hidden copy differs from it only in commas and white space, so it states
  the same verdict and the repair removes no finding or other text.

Anything else is left as it is, so the review is still refused.

Usage: repair_opencode_payload.py REVIEW_FILE

Rewrites REVIEW_FILE in place and reports each repair on standard error.
"""

import json
import re
import sys
from pathlib import Path

from check_opencode_support import PAYLOAD_RE, payloads

# The comment's body, up to the `-->` alone on its line, then the fence.
PAIR_RE = re.compile(
    r"(?P<hidden>(?:(?!^[^\S\n]*(?:-->|```)).*\n)*?)"
    r"(?P<close>[^\S\n]*-->[^\S\n]*\n"
    r"(?:[^\S\n]*\n)*"
    r"[^\S\n]*```json[^\S\n]*\n)"
    r"(?P<visible>(?:(?![^\S\n]*```).*\n)*?)"
    r"(?=[^\S\n]*```[^\S\n]*$)",
    re.MULTILINE,
)
# A JSON string, a bracket, a colon, or a run of anything else.  A quote that
# opens no string is a token too, so that it cannot pass unnoticed.
TOKEN_RE = re.compile(r'"[^"\\\n]*(?:\\.[^"\\\n]*)*"|[{}\[\]:"]|[^\s",{}\[\]:]+')


def has_verdict(text):
    """Say whether `text` is a JSON object with a verdict."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return False
    if not isinstance(value, dict):
        return False
    verdict = value.get("verdict")
    return isinstance(verdict, str) and bool(verdict)


def repair(review):
    """Return `review` with each repairable hidden copy replaced."""
    parts, done = [], 0
    for marker in PAYLOAD_RE.finditer(review):
        pair = PAIR_RE.match(review, marker.end())
        if not pair or payloads(review[marker.start() : pair.end("close")]) != [None]:
            continue
        if not has_verdict(pair["visible"]):
            continue
        if TOKEN_RE.findall(pair["hidden"]) != TOKEN_RE.findall(pair["visible"]):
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
