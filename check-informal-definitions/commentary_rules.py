# check-one-function-per-file: allow-multiple
"""Find a term or a general rule that an example, exercise, or remark introduces.

An example, an exercise, a solution, and a remark apply or comment on what a
definition or a result says. A term named there, or a rule stated there, has no
div of its own, so no other block can link it (Ezra, 2026-12-29, on mcs#562;
gha#3161).
"""

import os
import re
import sys
from typing import List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import mdmask  # noqa: E402

COMMENTARY_DIV_RE = re.compile(r"^:{3,}\s*\{[^}]*#(?:exm|exr|sol|rem)-(?!source-)")
DIV_OPEN_RE = re.compile(r"^(:{3,})\s*[^:\s]")
DIV_CLOSE_RE = re.compile(r"^:{3,}\s*$")
CODE_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
OPT_OUT_RE = re.compile(
    r"<!--\s*check-informal-definitions:\s*(?:allow|ignore)\b.*?-->", re.IGNORECASE)

# "is sometimes called *vacuously true*", "known as the **handshake lemma**".
# A term inside a link already has a definition to point to.
NAMED_RE = re.compile(
    r"\b(?:is|are|was|were|be|cases?|it|this|these|also|sometimes|often|usually)\s+"
    r"(?:(?:also|sometimes|often|usually|commonly)\s+)*"
    r"(?:called|known\s+as|termed)\s+(?:(?:the|an?)\s+)?"
    r"(?P<mark>\*\*|\*)(?=[A-Za-z])(?P<term>[^*\n\[\]]{3,60})(?P=mark)(?!\]\()",
    re.IGNORECASE)

# "An implication about $x$ is false when ..., and true otherwise".
SENTENCE_RE = re.compile(r"(?<=[.!?:])\s+(?=[A-Z$\"*\[])")
RULE_RE = re.compile(
    r"^(?:An?|Any|Every)\s+(?P<subject>[^.;:]{3,80}?)\s+(?:is|are)\s+[^.;:]*?"
    r"(?:"
    r"\b(?:when|if|whenever)\b.*\botherwise\b"
    r"|\b(?:exactly\s+when|if\s+and\s+only\s+if|precisely\s+when)\b"
    r")",
    re.IGNORECASE | re.DOTALL)


def _paragraphs(lines: Sequence[str]) -> List[List[Tuple[int, str]]]:
    """[(line number, text)] of each paragraph of a commentary div with no opt-out."""
    stack: List[bool] = []
    fence = ""
    in_comment = False
    div = 0
    opted_out: Set[int] = set()
    found: List[Tuple[int, List[Tuple[int, str]]]] = []
    para: List[Tuple[int, str]] = []
    for number, raw in enumerate(lines, start=1):
        code = None if in_comment else CODE_FENCE_RE.match(raw)
        if fence:
            fence = "" if code and code.group(1).startswith(fence) else fence
            continue
        text, in_comment = mdmask.strip_comments(raw, in_comment)
        line = text.strip()
        boundary = (not raw.strip() or bool(code) or line.startswith((":::", "#", "|", "$$"))
                    or re.match(r"(?:[-*+]|\d+[.)])\s", line) is not None)
        if boundary and para:
            found.append((div, para))
            para = []
        if code:
            fence = code.group(1)
            continue
        if DIV_CLOSE_RE.match(line):
            if stack:
                stack.pop()
            continue
        if DIV_OPEN_RE.match(line):
            if not any(stack):
                div += 1
            stack.append(bool(COMMENTARY_DIV_RE.match(line)))
            continue
        if not any(stack):
            continue
        if OPT_OUT_RE.search(raw):
            opted_out.add(div)
        if line and not line.startswith(("#", "|", "$$")):
            para.append((number, line))
    if para:
        found.append((div, para))
    return [para for div, para in found if div not in opted_out]


def find_commentary_rules(
    lines: Sequence[str], added: Optional[Set[int]] = None
) -> List[Tuple[int, str, str]]:
    """(line, rule name, term or subject) of each term or rule commentary introduces.

    ``added`` limits the findings to paragraphs with an added line.
    """
    found: List[Tuple[int, str, str]] = []
    for para in _paragraphs(lines):
        if added is not None and not any(n in added for n, _ in para):
            continue
        text = "\n".join(t for _, t in para)

        def line_at(offset: int) -> int:
            return para[text.count("\n", 0, offset)][0]

        for match in NAMED_RE.finditer(text):
            found.append((line_at(match.start("term")), "term-in-commentary",
                          match.group("term")))
        start = 0
        for sentence in SENTENCE_RE.split(text):
            start = text.index(sentence, start)
            match = RULE_RE.match(sentence)
            if match:
                subject = re.sub(r"\]\([^)]*\)|\[", "", match.group("subject"))
                found.append((line_at(start), "rule-in-commentary",
                              re.sub(r"\s+", " ", subject)))
            start += len(sentence)
    return found
