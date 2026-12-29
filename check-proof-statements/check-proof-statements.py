#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a proof hidden from the slides or nested in its theorem, reasoning inside a theorem statement,
and page-wide notation defined inside a proof.

Four rules from Ezra (2026-10-29, Morrison-Lab/mds#534 review; Morrison-Lab/psw#426;
Morrison-Lab/gha#1351; the nested-proof and notation rules are 2026-12-29,
Morrison-Lab/gha#3181 and Morrison-Lab/gha#3182):

- **proof hidden from slides**: a proof inside ``::: {.content-hidden
  when-format="revealjs"}`` (or ``.content-visible unless-format="revealjs"``)
  is hidden from the deck. Every proof is shown on slides. The finding sits on
  the proof's opening line, or on an include of a ``_prf-`` / ``_proof-``
  subfile, and is reported when the pull request adds any line to the file
  (not only the proof's own lines), because the proof is read in the context of
  the file being edited. There is no sweep: an untouched file is never flagged.
  gha#1491 removed this rule on a paraphrase that Ezra did not confirm
  (2026-11-11); psw's rule, "Show every proof on the slides", stands.
- **proof nested in a theorem**: a proof div, or an include of a ``_prf-`` / ``_proof-``
  subfile, inside a ``#thm-``, ``#lem-``, ``#cor-`` or ``#prp-`` div prints as part of
  the statement. The proof goes after the div that states the result.
  Reported, like a hidden proof, when the pull request adds any line to the file.
  When the pull request only deletes or moves lines of the file, a nested proof
  is reported if the file at the merge base did not have it (gha#3196).
- **reasoning in a theorem statement**: a line the pull request adds, inside a
  ``#thm-``, ``#lem-``, ``#cor-`` or ``#prp-`` div and outside any proof div it
  holds, that uses "so", "because", "hence", "therefore", "thus" or "since",
  or an aside such as "without loss of generality", "moreover" or
  "furthermore".
  Halmos ("How to Write Mathematics", 1970, section 10) says these
  "do not belong in the statement of a theorem" (Morrison-Lab/psw#422).
  A statement gives the result and its hypotheses; the proof gives the
  reasoning.
  "so that" and "so-called" pass, and words inside inline or display math,
  code and comments are not read.
- **page-wide notation in a proof**: a line the pull request adds, inside a proof div,
  that gives a meaning to more than the proof: "in this chapter", "on this page",
  "throughout this section", "from here on", or "the ... notation ... means".
  A reader who skips the folded proof never sees the notation.
  Notation for the proof alone ("let", "in this proof") passes.
  The check reads the wording, so a reviewer judges the rest.

The check fails by default (gha#1471: a whole-tree run found every sampled hit real).
The diff model, Markdown masking (code fences, spans, HTML comments, front
matter), and skip-not-fall-back come from ``check-write-idiom``, whose engine
this script reuses.
The div tracking, rules and failing default are its own.
Silence a line with ``<!-- check-proof-statements: allow -->``
on it or on the line before.

Configuration (environment variables, set by the composite action):
  CPS_BASE_REF, CPS_GLOBS, CPS_PATHS_IGNORE, CPS_FAIL, CPS_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = engine.DEFAULT_GLOBS
_DEFAULT_FAIL = True
ALLOW_RE = re.compile(r"<!--\s*check-proof-statements:\s*allow(?:\s*:.*?)?\s*-->")
NEVER_RE = re.compile(r"(?!x)x")

DIV_RE = re.compile(r"^\s*(:{3,})\s*(.*?)\s*:*\s*$")
KEY_VALUE_RE = re.compile(r"""([\w-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s}]+)""")
THEOREM_ID_RE = re.compile(r"(?:thm|lem|cor|prp)-")
RESULT_ID_RE = re.compile(r"#((?:thm|lem|cor|prp)-[^\s}]+)")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\S+)\s*>\}\}")
# Reads the file name only, so an include from a "proof-methods/" folder is not a proof.
PROOF_FILE_RE = re.compile(r"(?:^|[/_])(?:prf|proof)[-_.][^/]*$")
INLINE_MATH_RE = re.compile(r"\$[^$]*\$")
# Text that is not prose: link targets, autolinks and URLs, cross-references,
# and a trailing `{#id}` or `{.class}` attribute block.
NON_PROSE_RE = re.compile(
    r"\]\([^)]*\)|<[^>\s]*>|https?://\S+|@[\w:.-]+|\{[#.][^}]*\}")
REASONING_RE = re.compile(
    r"(?i)\b(?:so(?!\s+that\b|-called\b|\s+far\b)|because|hence|therefore|thus|since"
    r"|without\s+loss\s+of\s+generality|moreover|furthermore)\b")
# Wording that gives notation a scope wider than the proof that holds it.
# "in the section on limits" is an ordinary cross-reference, and "in the notation of
# Rudin, f denotes the map" speaks for the proof alone, so neither form counts.
PAGE_SCOPE_RE = re.compile(
    r"(?i)\b(?:in|on|for|throughout)\s+(?:the\s+rest\s+of\s+the|(?:the\s+rest\s+of\s+)?(?:this|these))\s+"
    r"(?:chapter|section|page|book|course|site|appendix|notes)\b"
    r"|\bfrom\s+(?:here|now)\s+on\b"
    r"|\bthe\s+(?:[\w-]+\s+){0,2}notation\b(?!\s+of\b)[^.]*\b(?:means|denotes|stands\s+for)\b")

PROOF_MESSAGE = (
    "Show every proof on slides: remove the content-hidden wrapper around this "
    "proof (Ezra, 2026-10-29, mds#534; psw#426).")
NESTED_MESSAGE = (
    "Close the theorem, lemma, corollary or proposition div before its proof: a proof "
    "inside it prints as part of the statement (Ezra, 2026-12-29, gha#3181).")
STATEMENT_MESSAGE = (
    'A theorem statement gives the result and its hypotheses; move the reasoning '
    'or aside ("{word}") into the proof (Ezra, 2026-10-29, mds#534; psw#426, psw#422).')

NOTATION_MESSAGE = (
    'A proof uses notation; define notation for the whole page before the result, where a '
    'reader who skips the proof sees it ("{word}"; Ezra, 2026-12-29, gha#3182).')


class Finding(NamedTuple):
    line: int
    rule: str
    phrase: str


def _classify(attrs: str) -> Set[str]:
    """Kinds (``hidden``, ``proof``, ``theorem``) of a div from its attribute text.

    The attribute text is read as tokens, so attribute order and quoting do not
    matter and a word inside a quoted value (``title="a proof of concept"``) is
    not a class.
    """
    values = {key: value.strip("\"'") for key, value in KEY_VALUE_RE.findall(attrs)}
    tokens = KEY_VALUE_RE.sub(" ", attrs).replace("{", " ").replace("}", " ").split()
    classes = {t[1:] for t in tokens if t.startswith(".")}
    ids = {t[1:] for t in tokens if t.startswith("#")}
    bare = {t for t in tokens if t[0] not in ".#"}
    kinds: Set[str] = set()
    when = values.get("when-format", "").replace(",", " ").split()
    unless = values.get("unless-format", "").replace(",", " ").split()
    if ("content-hidden" in classes and "revealjs" in when) or \
            ("content-visible" in classes and "revealjs" in unless):
        kinds.add("hidden")
    if "proof" in classes or "proof" in bare \
            or any(c.startswith("proof-") for c in classes) \
            or any(i.startswith("prf-") for i in ids):
        kinds.add("proof")
    if any(THEOREM_ID_RE.match(i) for i in ids):
        kinds.add("theorem")
    return kinds


def _outside_math(line: str, in_display: bool) -> Tuple[str, bool]:
    """The text of ``line`` outside ``$$...$$`` and ``$...$``, and the display
    state at its end. A ``$$`` toggles display math wherever it falls on the line.
    """
    parts = line.split("$$")
    prose = [part for index, part in enumerate(parts) if (index % 2 == 1) == in_display]
    text = INLINE_MATH_RE.sub(" ", " ".join(prose))
    return text, in_display != (len(parts) % 2 == 0)


def lines_at_base(path: str) -> List[str]:
    """The lines ``path`` had at the merge base, under its old name if the diff renames it.

    Empty when the file is new.
    """
    base = engine.diffscope.run_git(["merge-base", os.environ.get("CPS_BASE_REF", ""), "HEAD"])
    if not base:
        return []
    base = base.strip()
    renames = engine.diffscope.run_git(
        ["diff", "--name-status", "-M", "-z", "--diff-filter=R", base]) or ""
    fields = renames.split("\0")
    old_names = dict(zip(fields[2::3], fields[1::3]))
    text = engine.diffscope.run_git(["show", f"{base}:{old_names.get(path, path)}"])
    return (text or "").split("\n")


def scan_file(lines: List[str], keep: Optional[Set[int]] = None,
              path: Optional[str] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` is the added-line set.

    ``keep`` of ``None`` means a whole-tree scan, where every file counts as touched.
    An empty ``keep`` means the diff only deletes or moves lines of ``path``: then the
    proofs that its merge-base version did not nest are reported.
    A nested proof's ``phrase`` is the id of the result that holds it.
    """
    touched = keep is None or bool(keep)
    stack: List[Set[str]] = []
    results: List[str] = []
    in_display = False

    def hidden_now() -> bool:
        return any("hidden" in kinds for kinds in stack)

    def result_now() -> str:
        """The id of the innermost open result div, or an empty string."""
        return next((result for result in reversed(results) if result), "")

    def proof_hits(result: str) -> List[Tuple[str, str]]:
        """Findings for a proof that opens on this line, inside ``result`` if it is not empty."""
        hits = [("proof", "proof")] if hidden_now() else []
        if result:
            hits.append(("nested", result))
        return hits

    def step(masked: str) -> List[Tuple[str, str]]:
        nonlocal in_display
        div = DIV_RE.match(masked)
        if div and div.group(2):
            kinds = _classify(div.group(2))
            outer = result_now()
            stack.append(kinds)
            own = RESULT_ID_RE.search(div.group(2)) if "theorem" in kinds else None
            results.append(own.group(1) if own else "")
            return proof_hits(outer) if "proof" in kinds else []
        if div:
            if stack:
                stack.pop()
                results.pop()
            return []
        include = INCLUDE_RE.search(masked)
        if include and PROOF_FILE_RE.search(include.group(1)):
            return proof_hits(result_now())
        prose, in_display = _outside_math(masked, in_display)
        if masked.lstrip().startswith("#"):
            return []
        for kinds in reversed(stack):
            if "proof" in kinds:
                hit = PAGE_SCOPE_RE.search(NON_PROSE_RE.sub(" ", prose))
                return [("notation", hit.group(0).lower())] if hit else []
            if "theorem" in kinds:
                hit = REASONING_RE.search(NON_PROSE_RE.sub(" ", prose))
                return [("statement", hit.group(0).lower())] if hit else []
        return []

    hits, examined = engine.scan_markdown(lines, step, NEVER_RE)
    already: Counter = Counter()
    if path is not None and not touched and any(rule == "nested" for _, (rule, _) in hits):
        already.update(f.phrase for f in scan_file(lines_at_base(path))[0] if f.rule == "nested")
    findings: List[Finding] = []
    for number, (rule, phrase) in hits:
        allowed = ALLOW_RE.search(lines[number - 1]) or (
            number > 1 and ALLOW_RE.search(lines[number - 2]))
        if allowed:
            continue
        if rule == "nested" and path is not None and not touched:
            keep_it = already[phrase] == 0
            already[phrase] -= not keep_it
        elif rule in ("proof", "nested"):
            keep_it = touched
        else:
            keep_it = keep is None or number in keep
        if keep_it:
            findings.append(Finding(number, rule, phrase))
    return findings, examined


scan_file.wants_scope = True  # type: ignore[attr-defined]
scan_file.wants_path = True  # type: ignore[attr-defined]


def format_message(finding: Finding) -> str:
    if finding.rule == "proof":
        return PROOF_MESSAGE
    if finding.rule == "nested":
        return NESTED_MESSAGE
    if finding.rule == "notation":
        return NOTATION_MESSAGE.format(word=finding.phrase)
    return STATEMENT_MESSAGE.format(word=finding.phrase)


def main() -> int:
    return engine.main(
        scan=scan_file, prefix="CPS_", name="proof-statements",
        clean="No hidden or nested proof, no reasoning in a theorem statement, "
              "and no page-wide notation in a proof found.",
        summary="hide a proof from slides, nest a proof in its theorem, put reasoning in a "
                "theorem statement, or define page-wide notation in a proof.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
