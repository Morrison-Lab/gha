#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a sentence that says the notes already did something and links nothing.

The rule is psw's "Link liberally": a sentence such as "these notes have
already fit this model" makes a claim about the notes themselves, so the words
that name the work link to the place that did it (Morrison-Lab/psw#617,
gha#2586). A reader who skipped that place can then go there, and a writer who
looks for it finds out whether any place did the work. The motivating sentence,
from Morrison-Lab/lds, claimed a fit that no page of the notes held.

What is flagged, in the prose of ``.qmd`` files, when the sentence has no link,
no citation, and no cross-reference:

- "we have shown", "we already know", "we showed earlier", "you fit ... earlier",
  except after a word such as "if", "once", or "suppose";
- "these notes have already fit", and the same with chapter, page, section,
  lecture, course, or book;
- "as we saw", "as shown earlier", "the previously defined loss", "the rule
  derived earlier";
- "the previous exercise", "both earlier examples", "the last lecture";
- "the exercise just before this one", "the problem above", "the question
  before", for the items of a homework or exam (csci201g#452);
- "as before", except in a comparison ("as close as before").

"Already" and "earlier" alone are not flagged: of 194 lds sentences that hold
one of the issue's words, nearly all say nothing about the notes.

The check sees that a link is missing, not that a link goes to the right place
or that the claim is true. Those are the writer's and the reviewer's, and the
reference page gives both instructions. ``<!-- back-reference-ok: reason -->``
in the paragraph exempts it, and the reason is required.

The paragraph parsing, the masking (code, math, comments, front matter,
headings, tables, quotations, and paragraphs with a counter-example mark), and
the diff model come from ``check-joined-clauses``, so keep that directory and
``check-common`` beside this one. A paragraph or list item is checked when the
diff adds a line to it, moved lines are exempt, and no base-ref means the run
is skipped.

Configuration (environment variables, set by the composite action):
  CBKR_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  CBKR_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CBKR_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CBKR_FAIL          "true" => error annotations and a failing exit;
                    default "false" (warn-only).
  CBKR_WHOLE_TREE    "true" => check every paragraph in the tree.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "check-common"))
import diffscope  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "check_joined_clauses_base", _HERE.parent / "check-joined-clauses" / "check-joined-clauses.py")
assert _spec is not None and _spec.loader is not None
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False

ADVICE = (
    "link the words that name the work to the place that did it, after reading "
    "that place; if no place did it, state the fact or the assumption instead; "
    "if a link would not help, add <!-- back-reference-ok: reason --> to the "
    "paragraph"
)

ALLOW_RE = re.compile(r"<!--\s*back-reference-ok:\s*(?!-->)\S", re.IGNORECASE)
# A link, a citation or cross-reference (`@x`, or LaTeX's `\eqref{x}`), or a bare address.
LINK_RE = re.compile(r"\]\(|\\(?:eq|auto|[cC])?ref\{|\]\[|(?<![\w.\\])@[\w{]|https?://")
LINK_MARK = "\u25c6"

DID = (r"(?:seen|saw|shown|showed|proved|proven|derived|defined|met|introduced|discussed|"
       r"learned|learnt|studied|computed|calculated|found|established|covered|explained|"
       r"built|constructed|fit|fitted|used|applied|solved|stated|noted|mentioned|described|"
       r"encountered|obtained|estimated|trained|plotted|simulated)")
TOLD = (r"(?:shown|proved|proven|derived|defined|introduced|discussed|studied|established|"
        r"covered|explained|stated|noted|mentioned|described|encountered)")
PLACE = (r"(?:sections?|chapters?|pages?|lectures?|lessons?|modules?|labs?|examples?|"
         r"exercises?|problems?|questions?|definitions?|theorems?|lemmas?|proofs?|solutions?|"
         r"derivations?)")
# The items of a homework or exam, which a back-reference names by position.
ITEM = r"(?:exercises?|problems?|questions?)"
NOTES = r"(?:these|the|this|our) (?:notes|chapter|page|section|lecture|lesson|course|book)"
WHEN = r"(?:already|earlier|previously)"
END = r"(?=\s*(?:[.,;:!?()]|$))"
# "earlier" after the verb is a time only at the end of a clause or before one
# of these words: "an earlier version" and "earlier stopping" describe a noun.
# "before" there is a time only at the end: "we split before scaling" is not.
LATER = (rf"(?:(?<!\ban )(?<!\bthe )\b(?:earlier|previously)(?:{END}|"
         rf"(?=\s+(?:that|how|why|in|on|for|to|with|by|using|a|an|the|is|are|was|were)\b))|\bbefore{END})")

CLAIM_RE = re.compile("|".join([
    # we have shown; we already showed; these notes have already fit
    rf"\bwe(?:['\u2019]ve| have) (?:(?:just|also|now) )?(?!found\b){DID}\b",
    rf"\b(?:we|you|{NOTES})(?:['\u2019]ve| have| has)? {WHEN} (?:have |has )?{DID}\b",
    r"\bwe already (?:know|have)\b",
    # we showed (that x holds) earlier
    rf"\b(?:we|you) {DID}\b[^.;:]{{0,80}}{LATER}",
    # as we saw; as shown earlier; previously defined; derived earlier
    rf"\bas we (?:have )?{DID}\b",
    rf"\bas {TOLD} {LATER}",
    # "the", since "a fact proved earlier" names no place
    rf"\bthe (?:earlier|previously) {TOLD}\b",
    rf"\bthe (?:[\w-]+ ){{1,4}}{TOLD} (?:earlier|previously)\b",
    # the previous exercise
    rf"\b(?:the|these|those|both|our)(?: \w+)? (?:earlier|previous|preceding) {PLACE}\b",
    # the exercise just before this one; the problem above (csci201g#452)
    rf"\bthe {ITEM} (?:(?:just|right|immediately) )?(?:before this one\b|before{END}|above\b(?! all\b))",
    rf"\b(?:the )?last (?:lecture|chapter|lesson)\b(?! (?:of|in)\b)",
    r"\bas before\b",
]), re.IGNORECASE)
COMPARISON_RE = re.compile(r"\b(?:as|same)\b[^,;:]*$", re.IGNORECASE)
# "Suppose we have fit a model" and "once we have fit it" claim nothing.
CONDITION_RE = re.compile(
    r"\b(?:if|once|when|whenever|after|until|unless|whether|provided|suppose|supposing|assume|assuming|imagine)\b"
    r"[^,;:]*$", re.IGNORECASE)


class Claim(NamedTuple):
    words: str
    sentence: str
    nth: int  # how many times the paragraph used the same first words before


def opening(words: str) -> "re.Pattern[str]":
    """The first two words of a claim, which a line break may separate."""
    return re.compile(r"\s+".join(map(re.escape, words.split()[:2])), re.IGNORECASE)


def claims(text: str) -> List[Claim]:
    """The unlinked claims about earlier work in one paragraph or list item."""
    found = []
    marked = LINK_RE.sub(lambda m: f"{LINK_MARK} {m.group(0)}", text)
    earlier = ""
    for sentence in base.SENTENCE_RE.split(base.mask(marked)):
        read, earlier = earlier, f"{earlier}{sentence}\n"
        if LINK_MARK in sentence:
            continue
        for match in CLAIM_RE.finditer(sentence):
            words, before = match.group(0).lower(), sentence[:match.start()]
            if words == "as before" and COMPARISON_RE.search(before):
                continue
            if words.startswith(("we", "you")) and CONDITION_RE.search(before):
                continue
            nth = len(opening(match.group(0)).findall(read + before))
            found.append(Claim(match.group(0), sentence, nth))
            break
    return found


def claim_line(lines: List[str], first: int, last: int, claim: Claim) -> int:
    """1-based number of the line where the claim starts, or the unit's first."""
    body = "\n".join(lines[first:last + 1])
    starts = [match.start() for match in opening(claim.words).finditer(body)]
    at = starts[min(claim.nth, len(starts) - 1)] if starts else 0
    return first + 1 + body.count("\n", 0, at)


def check_file(path: str, lines: List[str], touched: Optional[Set[int]]) -> list:
    """The findings in one page; ``touched`` holds its added line numbers."""
    findings = []
    for first, last, text in base.units(lines):
        if touched is not None and touched.isdisjoint(range(first + 1, last + 2)):
            continue
        if ALLOW_RE.search(text) or "\u274c" in text:
            continue
        for claim in claims(text):
            findings.append(base.Finding(
                path, claim_line(lines, first, last, claim),
                f"back-reference with no link (heuristic): \"{claim.words}\" in "
                f"\"{claim.sentence[:140]}\". Fix: {ADVICE}"))
    return findings


def main() -> int:
    base_ref = os.environ.get("CBKR_BASE_REF", "").strip()
    globs = os.environ.get("CBKR_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CBKR_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CBKR_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CBKR_WHOLE_TREE", False)
    report = base.run_check(base_ref, globs, ignores, whole_tree, check=check_file)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the back-references "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    level = "error" if fail else "warning"
    for finding in report.findings:
        print(f"::{level} file={diffscope.escape_property(finding.path)},"
              f"line={finding.line}::{finding.message}")
    if not report.findings:
        print("No touched sentence claims earlier work without a link.")
        return 0
    print(f"\n{len(report.findings)} sentence(s) claim earlier work without a link.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
