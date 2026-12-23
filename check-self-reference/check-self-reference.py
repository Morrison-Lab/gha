#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag self-referential prose: a sentence in which the notes describe
themselves instead of their subject.

The lab's rule (Ezra, 2026-11-03, after lds sentences such as "This exercise
shows that the negative gradient is the best answer, and says what "best"
means here"): write about the content, not the structure of the notes. State
the content directly ("The negative gradient decreases the cost the most"),
and put an overview of a group of items in its own paragraph before the first
item. Rule text: psw, ``chapters/paper-organization.qmd``, "Avoid forward
references".

Flagged, in a line the diff adds: a sentence that starts with "This" or
"These" and a structural noun (exercise, solution, section, chapter, lecture,
page, handout), optionally followed by "and the ones that follow it",
and then a verb that reports what the structure does: shows, establishes,
explains, says, derives, proves, covers, introduces, demonstrates, illustrates,
describes, computes, handles, treats, discusses, presents, "focuses on",
or "is about". The last four came from "This page treats one input",
which Ezra called overexplaining (2026-11-24).

Also flagged: a sentence that narrates how a source's materials are laid
out, such as "Hastie and Tibshirani open their slides on this topic with"
(Ezra, 2026-11-24: "too much meta-discussion of materials; just block quote
them and move on"). Quote the source as a block quote with its citation.
Rule text: psw, ``chapters/citations-evidence.qmd``, "Put the content
first".

Also flagged: a possessive of a structural noun after "this" or "these", such
as "In this chapter's notation" or "this section's $p$" (Ezra, 2026-12-14,
"fix metacommentary", on lds#4031). It makes the notes the owner of the
content. Rule text: psw, ``chapters/conciseness.qmd``, "Write about the
subject, not about the text".

Also flagged: a sentence that credits a claim to one of the lab's notes sites,
such as "as the statistics notes also say" or "The probability notes contrast
this noise with" (Ezra, 2026-12-20, on lds#4216). State the claim and link its
definition or result. A pointer for further reading ("The psw notes cover")
and a credited proof ("The statistics notes prove it as") pass.

Warned about, whatever ``SRF_FAIL`` says: a sentence that opens with the format
the reader has open, such as "On the course website, the entries are flat
surfaces" or "In the handout, each component is scaled" (gha#2506, from
lds#4096). It describes how the page is drawn, not the mathematics. Some of
these sentences help the reader ("drag the surface to rotate it"), so this rule
never fails the run. It also reads the captions in a chunk's option lines
(``#| fig-cap:``), which the other rules skip with the rest of the chunk.

With ``SRF_PAGE_MENTIONS`` true (off by default), two more forms give a
warning, whatever ``SRF_FAIL`` says (gha#2707, from mcs#489): a sentence that
opens with "The" and page, chapter, section, handout or lecture and a verb
that reports what it does ("The page also follows the notes' order"), and
"on this page", "in this chapter" and the like ("Everything on this page is
new"). They are off by default because no notes repository was measured, and
"in this section" can be the plainest way to give a convention's reach.

What is not counted: code fences, HTML comments, YAML front matter; a
sentence that names a figure or table placed beside it ("Table 2 shows the
estimates" and "This figure shows" are fine, so figure, table and example are
not structural nouns here); a line carrying ``<!-- check-self-reference: allow
-->``.

Design notes, in the model of ``check-heading-titles``:

- **Diff-scoped by default.** A finding is reported only when the line was
  added, so existing prose is not swept (Ezra, 2026-11-03).
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``SRF_WHOLE_TREE=true`` scans the
  whole tree, which measures how much of the corpus carries the pattern.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).
- Placement of an overview before its first item is not detectable, so this
  check covers only the self-reference half of the rule.

Configuration (environment variables, set by the composite action):
  SRF_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  SRF_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  SRF_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  SRF_FAIL          "false" => warn only; default "true".
  SRF_WHOLE_TREE    "true" => scan every tracked matching file in full.
  SRF_PAGE_MENTIONS "true" => also warn on "The page ..." and "on this page".
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hl = _load_sibling("check-heading-levels")
ods = hl.ods
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
ALLOW_MARKER = "check-self-reference: allow"

NOUNS = ("exercise", "solution", "section", "chapter", "lecture", "page",
         "handout")
VERBS = ("shows?", "establish(?:es)?", "explains?", "says?", "derives?",
         "proves?", "covers?", "introduces?", "demonstrates?", "illustrates?",
         "describes?", "computes?", "handles?", "is about", "treats?",
         "discusses?", "presents?", "focuses on")
# "This exercise shows", "These exercises prove", "This exercise and the ones
# that follow it establish", at the start of a sentence.
PATTERN = re.compile(
    r"(?:^|[.!?]\s+)[\"'(\[*_\s]*(?:This|These|this|these)\s+(?:"
    + "|".join(NOUNS) + r")s?\b(?:\s+and\s+the\s+\w+\s+that\s+follow(?:s)?"
    r"(?:\s+it)?)?\s+(" + "|".join(VERBS) + r")\b(?!\s+(?:up|off|out)\b)",
    re.IGNORECASE)
ADVICE = ("state the content directly, and put an overview of a group of "
          "items in its own paragraph before the first item (psw, Avoid "
          "forward references), or add <!-- check-self-reference: allow -->")

# "The page also follows ...", "The chapter adapts ...": the definite article
# (gha#2707). "The solution shows" and "The exercise asks" are left out: they
# name one item and not the page.
_PAGE_NOUNS = r"(?:page|chapter|section|handout|lecture)"
_PAGE_VERBS = VERBS + (
    "adapts?", "adds?", "applies", "apply", "assumes?", "begins?", "builds?",
    "closes?", "compares?", "contains?", "continues?", "defines?", "ends?",
    "follows?", "gives?", "includes?", "keeps?", "leaves?", "lists?",
    "omits?", "opens?", "quotes?", "repeats?", "restates?", "reviews?",
    "skips?", "starts?", "states?", "summarizes?", "teach(?:es)?", "uses?",
    "walks?", "works?")
PAGE_PATTERN = re.compile(
    r"(?:^|[.!?]\s+)[\"'(\[*_\s]*(?:[-+]\s+)?(?P<phrase>The\s+" + _PAGE_NOUNS
    + r"s?\s+(?:(?:also|then|only|first|now|mostly|closely)\s+)?(?:"
    + "|".join(_PAGE_VERBS) + r"))\b"
    r"|\b(?P<place>(?:on|in|throughout|within)\s+this\s+" + _PAGE_NOUNS
    + r")\b(?!['\u2019])", re.IGNORECASE)
PAGE_ADVICE = ("state the content directly (psw, Write about the subject, not "
               "about the text), or add <!-- check-self-reference: allow -->")

# "The next exercises establish ...", "The previous section defined ...", at
# the start of a sentence: an item named by position instead of by label.
POSITION_PATTERN = re.compile(
    r"(?:^|[.!?]\s+)[\"'(\[*_\s]*The\s+(?:next|previous|preceding|following)"
    r"\s+(?:\w+\s+)?(?:exercises?|solutions?|sections?|chapters?|lectures?"
    r"|examples?)\b", re.IGNORECASE)
POSITION_ADVICE = ("name the items by cross-reference, as in \"Exercises "
                   "@exr-a through @exr-b establish ...\", not by position "
                   "(psw, Avoid forward references), or add "
                   "<!-- check-self-reference: allow -->")

# "Hastie and Tibshirani open their slides with ...": a sentence about how a
# source's materials are laid out, instead of the source's words.
SOURCE_PATTERN = re.compile(
    r"\b(?:opens?|opened|begins?|began|starts?|started|ends?|ended|closes?"
    r"|closed)\s+(?:their|his|her|its)\s+(?:own\s+)?(?:slides?|lectures?"
    r"|book|textbook|chapters?|notes|talks?)\b",
    re.IGNORECASE)
# "In this chapter's notation", "this section's p = 0.8": a possessive that
# makes the notes the owner of the content (Ezra, 2026-12-14, lds#4031).
POSSESSIVE_PATTERN = re.compile(
    r"\b(?:this|these)\s+(?:" + "|".join(NOUNS) + r")s?(?:'s|’s|'|’)"
    r"(?!\w)", re.IGNORECASE)
POSSESSIVE_ADVICE = ("state the content directly, as in \"A hyperplane in "
                     "$\\reals^p$ is ...\" rather than \"In this chapter's "
                     "notation, a hyperplane is ...\" (psw, Write about the "
                     "subject, not about the text), or add "
                     "<!-- check-self-reference: allow -->")

SOURCE_ADVICE = ("quote the source as a block quote followed by its "
                 "citation, and move on (psw, Put the content first), or add "
                 "<!-- check-self-reference: allow -->")


# "as the statistics notes also say", "The probability notes contrast", "as sds
# shows": a claim credited to a sibling notes site (gha#2560). A site's subject
# or short name must come first, so "the release notes say" passes.
SITE_CODES = ("acc", "afl", "csci201", "dsa", "dsc", "gla", "ifp", "lads",
              "lds", "mcs", "mcsg", "mds", "pds", "pdv", "psc", "psw", "rme",
              "sds")
SITE_SUBJECTS = ("computing", "data science", "linear algebra",
                 "machine learning", "math", "mathematics", "maths",
                 "probability", "programming", "regression", "statistics",
                 "visualization", "writing")
_CLAIM_VERBS = ("say", "call", "contrast", "define", "distinguish", "note",
                "separate", "show", "state")
_CLAIM_ADVERBS = r"(?:(?:also|already|both|instead|likewise|similarly|then)\s+)?"
SITE_PATTERN = re.compile(
    r"(?:\bthe\s+(?:" + "|".join(SITE_SUBJECTS + SITE_CODES) + r")\s+notes\s+"
    + _CLAIM_ADVERBS + r"(?:" + "|".join(_CLAIM_VERBS) + r")s?\b"
    # A bare short name takes a singular verb: "sds shows", not "pds notes".
    # In capitals it is an acronym: "MDS shows the clusters" (scaling).
    r"|(?<![\w./#:@-])(?-i:" + "|".join(SITE_CODES) + r")\s+"
    + _CLAIM_ADVERBS + r"(?:" + "|".join(
        v + "s" for v in _CLAIM_VERBS if v != "note") + r")\b"
    # "show how to" points the reader to a page.
    r")(?!\s+how\b)",
    re.IGNORECASE)
_LINK_PATTERN = re.compile(r"\[([^\[\]]*)\]\([^()\s]*\)")
SITE_ADVICE = ("state the claim itself and link its definition or result, as "
               "in \"The [noise](...) is defined only once the inputs are "
               "chosen\" (psw, Put the content first), or add "
               "<!-- check-self-reference: allow -->")


# "On the course website, the entries are flat surfaces": the sentence opens
# with the format, so it describes the rendering (gha#2506). "On the website of
# the CDC" and "In the slides [@key]" name somebody else's. "PDF" is matched in
# capitals only, since "pdf" is also a probability density.
_FORMAT_ADJECTIVES = (r"(?:(?:course|rendered|online|interactive|printed|static"
                      r"|web|live)\s+)*")
_FORMAT_KINDS = (r"(?:HTML|PDF|web|website|print|printed|online|interactive"
                 r"|static|slide|handout)")
FORMAT_PATTERN = re.compile(
    r"(?:^|[.!?][\"'*_)]*\s)\W*((?:On|In)\s+the\s+(?:"
    + _FORMAT_ADJECTIVES
    + r"(?:website|web\s?site|web\s?page|slides|slide\s+deck|handouts?|PDF)"
    + r"(?:\s+(?:version|format|output))?"
    + r"|(?:course\s+)?" + _FORMAT_KINDS + r"\s+(?:version|format|output)))"
    r"(?![\w'’-]|\s+(?:of|by|from|for)\b|\s*\[)")
FORMAT_ADVICE = ("state the mathematics, or what the figure shows, without "
                 "naming the format (psw, Write about the subject, not about "
                 "the text). If the sentence tells the reader something they "
                 "need, add <!-- check-self-reference: allow: <reason> -->, or "
                 "put it on the line before a chunk")
# A caption option of a chunk: "#| fig-cap: ...", "//| tbl-cap: ...".
_OPTION = re.compile(r"^\s*(?:#|//|%%|--)\|\s?(.*)$")
_OPTION_KEY = re.compile(r"^([A-Za-z][\w.-]*):(?:\s+|$)")
_CAPTION_KEY = re.compile(r"^(?:fig|tbl|lst)-(?:sub)?cap$")


class Finding(NamedTuple):
    path: str
    line: int
    message: str
    warn_only: bool = False


def prose_lines(lines: List[str]) -> List[Tuple[int, str]]:
    """The (line number, text) pairs outside front matter, code and comments."""
    out: List[Tuple[int, str]] = []
    in_front = bool(lines) and lines[0].strip() == "---"
    in_code = False
    in_comment = False
    for number, raw in enumerate(lines, start=1):
        text = raw.rstrip("\n")
        if number == 1 and in_front:
            continue
        if in_front:
            if text.strip() in ("---", "..."):
                in_front = False
            continue
        if text.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
            continue
        if in_code:
            continue
        stripped = text
        if in_comment:
            if "-->" in stripped:
                in_comment = False
                stripped = stripped.split("-->", 1)[1]
            else:
                continue
        # Cut each complete comment on the line, then an unterminated opener.
        # Lines are split before this point, so no comment spans a newline here.
        while "<!--" in stripped:
            head, _, rest = stripped.partition("<!--")
            if "-->" in rest:
                stripped = head + rest.split("-->", 1)[1]
            else:
                in_comment = True
                stripped = head
                break
        if ALLOW_MARKER in text:
            continue
        out.append((number, stripped))
    return out


def caption_lines(lines: List[str]) -> List[Tuple[int, str]]:
    """The (line number, text) pairs of the captions in chunk option lines.

    A caption runs on over the option lines after its key, up to the next key.
    A chunk is skipped when the line before its fence holds the allow marker.
    """
    out: List[Tuple[int, str]] = []
    in_code = allowed = in_caption = False
    before = ""
    for number, raw in enumerate(lines, start=1):
        text = raw.rstrip("\n")
        if text.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
            allowed = ALLOW_MARKER in before
            in_caption = False
            before = ""
            continue
        if not in_code:
            before = text if text.strip() else before
            continue
        option = _OPTION.match(text)
        if not option:
            in_caption = False
            continue
        value = option.group(1)
        key = _OPTION_KEY.match(value)
        if key:
            in_caption = bool(_CAPTION_KEY.match(key.group(1)))
            value = value[key.end():]
        if in_caption and not allowed and ALLOW_MARKER not in text:
            out.append((number, value))
    return out


def format_finding(text: str) -> Optional[str]:
    """The message for a sentence that opens with the output format, or None."""
    m = FORMAT_PATTERN.search(mdmask.mask_code_spans(text))
    if not m:
        return None
    return (f"'{m.group(1)}...' describes how the page is drawn, not its "
            f"subject. Fix: {FORMAT_ADVICE}")


def page_finding(text: str) -> Optional[str]:
    """The message for "The page follows ..." or "on this page", or None."""
    m = PAGE_PATTERN.search(mdmask.mask_code_spans(text))
    if not m:
        return None
    return (f"'{m.group('phrase') or m.group('place')}' describes the page instead of "
            f"its subject. Fix: {PAGE_ADVICE}")


def line_findings(text: str) -> Optional[str]:
    """The message for one line of prose, or None."""
    pos = POSITION_PATTERN.search(text)
    if pos:
        phrase = text[pos.start():pos.end()].strip(" .!?\"'([*_")
        return (f"'{phrase}...' names items by position. "
                f"Fix: {POSITION_ADVICE}")
    src = SOURCE_PATTERN.search(text)
    if src:
        phrase = text[src.start():src.end()]
        return (f"'{phrase}' narrates a source's materials. "
                f"Fix: {SOURCE_ADVICE}")
    site = SITE_PATTERN.search(
        _LINK_PATTERN.sub(r"\1", mdmask.mask_code_spans(text)))
    if site:
        return (f"'{site.group(0)}' credits a claim to another notes site. "
                f"Fix: {SITE_ADVICE}")
    own = POSSESSIVE_PATTERN.search(mdmask.mask_code_spans(text))
    if own:
        phrase = text[own.start():own.end()]
        return (f"'{phrase}' makes the notes the owner of the content. "
                f"Fix: {POSSESSIVE_ADVICE}")
    m = PATTERN.search(text)
    if not m:
        return None
    sentence = text[m.start():m.end()].strip(" .!?\"'([*_")
    return (f"'{sentence}...' describes the notes instead of the subject. "
            f"Fix: {ADVICE}")


def scan_file(path: str, page_mentions: bool = False) -> List[Finding]:
    """Findings for the prose lines of ``path``. ``page_mentions`` adds the
    warnings of ``page_finding`` on lines with no other finding."""
    lines = hl.read_lines(path) or []
    found: List[Finding] = []
    prose = prose_lines(lines)
    for number, text in prose:
        message = line_findings(text)
        if message:
            found.append(Finding(path, number, message))
            continue
        message = page_finding(text) if page_mentions else None
        if message:
            found.append(Finding(path, number, message, warn_only=True))
    for number, text in prose + caption_lines(lines):
        message = format_finding(text)
        if message:
            found.append(Finding(path, number, message, warn_only=True))
    return sorted(found, key=lambda f: f.line)


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, page_mentions: bool = False) -> Report:
    """Report findings whose line was added since ``base_ref``."""
    listing = ods._git_paths(["ls-files", "--", *globs])
    if listing is None:
        return Report([], 0, True)
    files = [f for f in listing
             if f and not ods._ignored(f, ignores)]
    keep: Dict[str, Set[int]] = {}
    if not whole_tree:
        if not base_ref:
            return Report([], 0, True)
        base = ods._run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = ods._run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, True)
        added, _deleted = ods.parse_diff(diff)
        for rel, numbered in added.items():
            keep[rel] = {n for n, text in numbered.items() if text.strip()}
    kept: List[Finding] = []
    for rel in sorted(files):
        for f in scan_file(rel, page_mentions):
            if not whole_tree and f.line not in keep.get(rel, set()):
                continue
            kept.append(f)
    return Report(kept, len(files), False)


def main() -> int:
    base_ref = os.environ.get("SRF_BASE_REF", "").strip()
    globs = os.environ.get("SRF_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = ods.compile_ignores(ods._split_list(os.environ.get("SRF_PATHS_IGNORE", "")))
    fail = ods._env_flag("SRF_FAIL", _DEFAULT_FAIL)
    whole_tree = ods._env_flag("SRF_WHOLE_TREE", False)

    page_mentions = ods._env_flag("SRF_PAGE_MENTIONS", False)

    report = run_check(base_ref, globs, ignores, whole_tree, page_mentions)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the self-reference check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every sentence the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}).")
    for f in report.findings:
        severity = "error" if fail and not f.warn_only else "warning"
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("No added sentence describes the notes instead of the subject.")
        return 0
    print(f"\n{len(report.findings)} self-referential sentence(s).")
    return 1 if fail and any(not f.warn_only for f in report.findings) else 0


if __name__ == "__main__":
    sys.exit(main())
