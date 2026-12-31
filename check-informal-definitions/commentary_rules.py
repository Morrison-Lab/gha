# check-one-function-per-file: allow-multiple
"""Find a term or a general rule that the wrong kind of div introduces.

An example, an exercise, a solution, and a remark apply or comment on what a
definition or a result says. A term named there, or a rule stated there, has no
div of its own, so no other block can link it (Ezra, 2026-12-29, on mcs#562;
gha#3161). An exercise that asks for a rule, and the solution that derives it, may
state the rule, because the definition or result that holds it comes next. A
theorem, lemma, corollary, or proposition may state a rule, but a new term in one
has the same problem.
"""

import itertools
import os
import re
import sys
from typing import List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import mdmask  # noqa: E402

COMMENTARY_DIV_RE = re.compile(r"^:{3,}\s*\{[^}]*#(?:exm|rem)-(?!source-)")
EXERCISE_DIV_RE = re.compile(r"^:{3,}\s*\{[^}]*#(?:exr|sol)-(?!source-)")
RESULT_DIV_RE = re.compile(r"^:{3,}\s*\{[^}]*#(?:thm|lem|cor|prp)-")
# A recall div restates a definition made elsewhere, so a def div there would be
# a second definition of the term (gha#3338).
RECALL_DIV_RE = re.compile(r"^:{3,}\s*(?:|\{(?:.*\s)?\.)recall(?![\w-])")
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

# "A number is **perfect** if ...".
BOLD_RE = re.compile(
    r"\b(?:is|are)\s+(?:an?\s+)?\*\*(?=[A-Za-z])(?P<term>[^*\n\[\]]{3,60})\*\*(?!\]\()\s+"
    r"(?:if|when|exactly\s+when|provided)\b")

# "This result is known as the **handshake lemma**" names the result itself.
RESULT_NAME_RE = re.compile(
    r"\b(?:theorem|lemma|corollary|proposition|law|laws|rule|principle|inequality|identity"
    r"|formula|property|test|criterion)$", re.IGNORECASE)

# "An implication about $x$ is false when ..., and true otherwise".
SENTENCE_RE = re.compile(r"(?<=[.!?:])\s+(?=[A-Z$\"*\[])")
RULE_RE = re.compile(
    r"^(?:An?|Any|Every)\s+(?P<subject>[^.;:]{3,80}?)\s+(?:is|are)\s+[^.;:]*?"
    r"(?:"
    r"\b(?:when|if|whenever)\b.*\botherwise\b"
    r"|\b(?:exactly\s+when|if\s+and\s+only\s+if|precisely\s+when)\b"
    r")",
    re.IGNORECASE | re.DOTALL)


def _div_kind(line: str) -> str:
    """"commentary", "exercise", "result", "recall", or "" for any other div."""
    if RECALL_DIV_RE.match(line):
        return "recall"
    if COMMENTARY_DIV_RE.match(line):
        return "commentary"
    if EXERCISE_DIV_RE.match(line):
        return "exercise"
    return "result" if RESULT_DIV_RE.match(line) else ""


def _paragraphs(lines: Sequence[str]) -> List[Tuple[str, List[Tuple[int, str]]]]:
    """(div kind, [(line number, text)]) of each paragraph of a div with no opt-out."""
    stack: List[str] = []
    kind = ""
    fence = ""
    in_comment = False
    div = 0
    opted_out: Set[int] = set()
    found: List[Tuple[int, str, List[Tuple[int, str]]]] = []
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
            found.append((div, kind, para))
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
            stack.append(_div_kind(line))
            continue
        kind = next((k for k in reversed(stack) if k), "")
        if kind in ("", "recall"):
            continue
        if OPT_OUT_RE.search(raw):
            opted_out.add(div)
        if line and not line.startswith(("#", "|", "$$")):
            para.append((number, line))
    if para:
        found.append((div, kind, para))
    return [(kind, para) for div, kind, para in found if div not in opted_out]


def find_commentary_rules(
    lines: Sequence[str], added: Optional[Set[int]] = None
) -> List[Tuple[int, str, str]]:
    """(line, rule name, term or subject) of each misplaced term or rule.

    ``added`` limits the findings to paragraphs with an added line.
    """
    found: List[Tuple[int, str, str]] = []
    for kind, para in _paragraphs(lines):
        if added is not None and not any(n in added for n, _ in para):
            continue
        text = "\n".join(t for _, t in para)

        def line_at(offset: int) -> int:
            return para[text.count("\n", 0, offset)][0]

        for match in itertools.chain(NAMED_RE.finditer(text), BOLD_RE.finditer(text)):
            term = match.group("term")
            if kind == "result" and RESULT_NAME_RE.search(term):
                continue
            rule = "term-in-result" if kind == "result" else "term-in-commentary"
            found.append((line_at(match.start("term")), rule, term))
        if kind != "commentary":
            continue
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
