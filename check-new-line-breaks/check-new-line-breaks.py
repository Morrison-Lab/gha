#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag newly-added Markdown lines that pack more than one sentence/clause onto
a single source line -- a diff-scoped check for semantic line breaks (one
clause/sentence per line).

Design notes:
- **Diff-scoped, always.** Only lines *added* since ``NLB_BASE_REF`` (on a PR,
  ``HEAD^1``) are checked, so a corpus that has already accumulated long lines
  (commonly because markdownlint's MD013 is disabled for exactly this
  reason) never gets reflagged on every unrelated edit.
- **Working-tree-aware scope.** When a *tracked* file the globs match (and
  ``NLB_PATHS_IGNORE`` does not cover) carries a staged or unstaged change,
  the diff is taken against the working tree instead of ``HEAD``, so a line
  added but not yet committed is examined too -- the check is meant to be
  run by hand before a commit, and a clean verdict over zero examined lines
  used to be indistinguishable from a genuine pass (see ``NLB_SCOPE``
  below). Inside CI the tree is always clean, so this has no effect there:
  scope stays committed-only. A brand new *untracked* file never widens
  scope on its own -- plain ``git diff`` cannot show untracked content, so
  letting one flip scope would promise an examination that never happens --
  and is instead named in an explicit warning; stage it (``git add``) to be
  examined for real.
- **No base_ref to diff against, or the diff can't be computed** (e.g. an
  unset base-ref on a push run, or a shallow clone missing the base commit):
  the check is *skipped* with a warning. There is no whole-tree fallback,
  unlike ``check-phi`` -- unlike PHI scanning, this check's entire purpose is
  to avoid ever reflagging pre-existing drift, so a whole-tree scan here
  would defeat the point, not just be less precise.
- **Blocking by default** (``NLB_FAIL`` defaults to true): a long line
  carrying multiple sentences/clauses on one source line fails CI.
- **Two checks, both on by default.** Rule 4 of the SemBr spec (the
  normative MUST: break after a sentence) always applies. A narrow slice of
  rule 5 (the SHOULD: break after an independent clause) applies too, and is
  opt-*out* via ``NLB_CLAUSE_BREAKS=false`` -- see ``has_late_semicolon``
  for why that slice is semicolons only, and why it is gated on line length.
- **The search space is reported.** Every run prints how many added lines
  and files it examined, and under which scope, so a run that examined zero
  lines prints something visibly different from a run that examined
  everything and found nothing.

Configuration, by environment variable (set by the composite action) or by the
flag of the same name (``--base-ref`` for NLB_BASE_REF, ``--no-fail`` for
NLB_FAIL=false; ``--help`` lists them):
  NLB_BASE_REF      Git ref/SHA to diff against. Empty => skip the check.
  NLB_GLOBS         Space-separated git pathspecs to check (default: '*.md').
  NLB_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  NLB_FAIL          "false" => non-blocking (annotations only); default "true" => blocking.
  NLB_CLAUSE_BREAKS "false" => skip the clause check; default "true" =>
                    also flag long lines carrying a mid-line semicolon.
  NLB_CLAUSE_MIN_LENGTH
                    Minimum *visible* line length before the clause check
                    applies, inclusive (default: 80); markup is stripped
                    first. Ignored when NLB_CLAUSE_BREAKS is false.
  NLB_TABLE_CELLS   "true" => also check each cell of an added pipe-table
                    row with the sentence and clause rules, and flag the row
                    when a cell fails (a row cannot take a line break, so
                    the fix is moving the prose out); default "false".
  NLB_CLAUSE_MARKERS
                    "true" => also warn on a line that carries on past a
                    word that opens a clause ("because", ", so", "when");
                    default "false". Always a warning, whatever NLB_FAIL is.
  NLB_CLAUSE_MARKER_MIN_BEFORE
                    Minimum *visible* characters before that word, inclusive
                    (default: 20). Ignored when NLB_CLAUSE_MARKERS is false.
  NLB_SCOPE         "auto" (default) => scope from the working tree when a
                    *tracked* file it matches carries a change, else from
                    HEAD; "worktree" => always scope from the working tree;
                    "committed" => always scope from HEAD only, even when
                    the tree is dirty. Line *content* is always read from
                    the working tree regardless of this setting, so forcing
                    "committed" on a dirty tree can desync line numbers --
                    it is meant for reproducing CI's own behavior on a
                    clean tree, not for selectively ignoring uncommitted
                    changes elsewhere. An untracked new file never widens
                    scope on its own (plain `git diff` cannot show it) and
                    is instead named in a warning.
  NLB_CODEQUALITY_REPORT
                    Path to write a GitLab Code Quality JSON report to,
                    "[]" when nothing was found or the check was skipped.
"""

import argparse
import bisect
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

# git calls and path unquoting come from check-common (gha#1856), which pins
# core.quotepath=false and the a/ b/ diff prefixes, and decodes the C-quoted
# paths git still writes for a name holding a quote, backslash or tab.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

# ── Sentence splitting ──────────────────────────────────────────────────────

# Abbreviations whose trailing period should NOT trigger a sentence split.
#
# These are protected on BOTH sentence-break branches, in their conventional
# case only (`No.`, `Dr.`, `Sec.`, `Fig.`, `e.g.`): a title or label
# abbreviation is essentially never a sentence end, whatever follows it.
# `_ABBREV_RE` runs once, up front, so it reaches both branches -- which is why
# the lowercase forms are handled separately below rather than added here.
_ABBREVS = [
    "e.g", "i.e", "vs", "etc", "Dr", "Mr", "Mrs", "Ms", "Jr", "Sr",
    "Fig", "Eq", "Ref", "Sec", "Ch", "Vol", "pp", "No", "approx",
    "incl", "excl", "ca", "cf", "ibid", "op", "pt", "Dept", "ed",
    "al",  # et al.
]


def _abbrev_pattern(forms) -> str:
    """A regex source matching any of `forms` as a whole token before a period."""
    return r"(?<!\w)(" + "|".join(re.escape(a) for a in forms) + r")\."


_ABBREV_RE = re.compile(_abbrev_pattern(_ABBREVS))

# A citation locator (`[@key, p. 331]`) is protected only when a digit follows
# (gha#998). `p` cannot join `_ABBREVS` outright: that would also protect a
# genuine boundary after a word "p." before an uppercase sentence. The digit
# follower is what #878 made a sentence opener, which is how the locator began
# splitting; `pp.` is already protected by `_ABBREVS`.
# The accepted cost: a sentence ending in a bare "p." whose next sentence
# opens with a digit is no longer split (a test pins this).
# The lowercase section, chapter, equation, figure, volume and number locators
# (`[@key, sec. 4.2]`) are protected by the same rule (gha#2042), at the same
# cost: `The answer is no. 2 of the cases fail.` is no longer split.
# So are the other forms Pandoc reads as those locators, plurals and `chap.`
# included, in either case (gha#2303).
_LOCATOR_RE = re.compile(
    r"(?<!\w)(p|(?i:(?:ch|chap|sec|eq|fig|vol|no|para)s?|bk))\.(?=\s+\d)"
)

# Lowercase abbreviation forms, protected ONLY on the lowercase-follower branch
# (#389) -- applied *after* the uppercase branch has already run (see
# split_sentences). This is the fix for a cross-branch leak caught over three
# review rounds: the disambiguator for a lowercase unit abbreviation is the
# follower's case. `It took 300 ms. The next run ...` (uppercase follower) is a
# genuine sentence boundary and must still split, so this protection must not
# reach the uppercase branch; but `set it to 3 sec. then wait` (lowercase
# follower) is mid-sentence and must not split. Scoping the lowercase forms to
# the lowercase branch is exactly that distinction. `no` is excluded (a
# lowercase `no.` is the English word and should split on either branch), and
# `min`/`hr`/`hrs` are added because bare time units are common in this repo's
# timeout/duration prose and would otherwise false-split before a lowercase
# word. The list is curated, not exhaustive: since the lowercase branch's
# lookbehind only inspects the two trailing characters, ANY unlisted
# abbreviation ending in two lowercase letters -- regardless of its overall case
# (`Inc.`, `Prof.`, `Mon.`, `Jan.`) -- can still false-split before a lowercase
# word, which is a disclosed limitation.
_ABBREV_LOWER = {a.lower() for a in _ABBREVS if a != "No"} | {"min", "hr", "hrs"}
_ABBREV_LOWER_RE = re.compile(
    _abbrev_pattern(sorted(_ABBREV_LOWER, key=len, reverse=True))
)

# An uppercase dotted initialism (`U.S.`) before a word that names an
# institution (`the U.S. Supreme Court`) does not end a sentence.
# Only words that almost never open a sentence are listed: `Court`,
# `Congress`, `Army`, and `Bank` all open sentences (`the U.K. Court
# records show ...`), so they are left out and those phrases still split.
# Emphasis between the initialism and the word (`**U.S.** Supreme`) is not
# matched, so such a line still splits.
# The lookbehind starts a match only at the first letter of an initialism, so
# a line of thousands of them is read once (gha#1942).
# Lowercase initialisms (`a.m.`) are left to the abbreviation lists.
# Ported from gla's copy of this script (gha#1927), narrowed: gla also
# protected lowercase common nouns after a determiner and widened the
# lowercase branch's lookbehind, which splits `9 a.m. sharp`.
_INITIALISM_FOLLOWERS = ("Supreme", "Dept", "Govt", "Geological")
_INITIALISM_FOLLOW_RE = re.compile(
    r"(?<!\b[A-Z]\.)\b((?:[A-Z]\.){2,})(?=\s+(?:" + "|".join(_INITIALISM_FOLLOWERS) + r")\b)"
)

# A middle initial in a person's name (`Robert C. Martin`, `David J. C. MacKay`)
# does not end a sentence (gha#3445). A letter also names a point, a plan, or a
# variable, so three guards keep a real boundary: the word before the initial is
# capitalized (`from A to Y. Arrows`), it is no word that takes a letter as a
# label (`Type A. Type B`), and the word after it is no common sentence opener
# (`He met Robert C. The`).
_LETTER_LABELS = (
    "Appendix Arm Base Box Case Chapter Circle Class Cohort Column Drug Event Exhibit Experiment Figure "
    "Grade Group Hepatitis Level Line Lot Matrix Method Model Node Option Panel Part Phase Plan Point "
    "Population Question Row Sample Scenario Section Set Site Stage Step Study Table Team Theorem "
    "Treatment Type Urn Variable Version Vitamin"
).split()
_SENTENCE_OPENERS = (
    "After All Also Although Among An And Are As At Because Before Both But By Can Consider Do Does Each "
    "Even Every Finally First For From Given He Hence Her Here His How However If In Instead Is It Its "
    "Let Many Most Next No Not Note Now Of On Once One Only Or Our Over Several She Similarly Since So "
    "Some Still Such Suppose Than That The Their Then There Therefore These They This Those Three Thus "
    "To Today Two Under Unlike Until Use We What When Where Whether Which While Who Why With Without "
    "Write Yet You Your"
).split()
_MIDDLE_INITIAL_RE = re.compile(
    r"\b(?!(?:" + "|".join(_LETTER_LABELS) + r")\b)([A-Z][a-z]+)((?: [A-Z]\.)+)"
    r"(?= (?!(?:" + "|".join(_SENTENCE_OPENERS) + r")\b)[A-Z]['\u2019a-z])"
)

# Sentence boundary: [.!?] + optional closing chars + whitespace + uppercase/quote/digit/opener.
# The closing-char class includes `*` and `_` so a sentence ending in Markdown
# emphasis (`**Some claim.** Explanation...`, or the `__claim.__` / `_claim._`
# underscore forms) is recognized: the emphasis close sits between the period
# and the whitespace and would otherwise defeat the boundary. A lowercase word
# after the close still blocks this branch's split via the uppercase-or-markup
# lookahead, so mid-sentence emphasis is left intact. Measured 2026-08-03, the
# two characters are worth their place in the class: they raise the
# multi-sentence lines detected across Morrison-Lab/ai-config's Markdown from
# 2837 to 3398 (+19.8%), and across this repo's from 719 to 784 (+9.0%).
# Widened 2026-09-19 (#878) to recognize digits (`0-9`), open parentheses (`(`),
# and underscore emphasis (`_`) as sentence openers: across ai-config, detected
# lines rise from 21,807 to 24,682 (+13.2%), and across this repo from 376 to 390
# (+3.7%).
_SENT_BREAK_RE = re.compile(r"([.!?][`\"')\]*_]*)\s+(?=[A-Z0-9\"'`*\[(_])")

# Lowercase-follower boundary (#389). Our prose routinely opens a sentence with
# a bare lowercase package or repo name (`renv`, `serodynamics`, `dplyr`), which
# the uppercase-or-markup lookahead above refuses -- so the check was silent on
# exactly the multi-sentence lines we most often write. This branch accepts a
# following lowercase letter. This comment is the map future widenings will be
# read against, so each attribution below was mutation-verified (remove a guard,
# check which case starts splitting) rather than reasoned about -- three review
# rounds on this PR corrected earlier guesses here.
#
# Two structural guards keep it from over-splitting:
#
#   1. The `(?<=[a-z][a-z])` lookbehind requires two lowercase letters
#      immediately before the terminal punctuation. It is the guard that refuses
#      a single-letter initial (`U.S.`, the `.` follows `S`), a dotted
#      abbreviation (`a.m.`, the `.` follows `.m`), a single-letter token
#      (`option a.`), a digit- or version-ending token (`plan9.`; and `v2.1.` at
#      a clause end, where the `.` DOES have a following space so only the
#      lookbehind blocks it), AND an ellipsis (`wait... foo`): the only dot with
#      a following space is the third, and the two characters before it are both
#      dots, so the lookbehind fails there.
#   2. The terminal `[.!?]` must be *immediately* followed by whitespace -- there
#      is no closing-character class here (unlike the uppercase branch). A
#      character wedged between the punctuation and the space blocks the split,
#      which is what keeps mid-sentence emphasis (`**critical.** yet`) and a
#      quoted or parenthesized fragment (`he said "stop." then`) on one line.
#      A closing class was tried here and removed. The uppercase branch safely
#      carries emphasis and quote closers -- #397 *added* `*`/`_` to its class so
#      a `**bold.**` sentence end is caught -- because its uppercase-follower
#      lookahead still refuses a mid-construct lowercase continuation. This
#      branch's follower is lowercase, so any closer would fire on exactly those
#      mid-construct cases (`"stop." then`, `**critical.** yet`) and re-introduce
#      an over-split; hence no closer class here.
#
# Separately from both guards, an *internal* decimal or version dot (`0.9012`,
# the `.` in `v2.1` between the digits) never even reaches a split attempt: it
# has no following space, so the pre-existing `\s+` requirement fails there.
_SENT_BREAK_LOWER_RE = re.compile(r"(?<=[a-z][a-z])([.!?])\s+(?=[a-z])")

# Numbering / list markers with emphasis (e.g. `**1.**`, `*1.*`, `__1.__`, `_1._`,
# `**1.1.**`, `**a.**`, `**A.**`, `**i.**`), protected against splitting as a
# sentence boundary (gha#947).
#
# A bare marker has no sentence content of its own; treating its trailing
# `.**` as a sentence end splits lines like `**1.** Only the sign constraint.`
# into two pseudo-sentences. Anchoring to line-start, whitespace, or list bullets
# protects the marker while allowing genuine emphasized sentence boundaries
# like `**Claim.** Explanation.` (which has words before the period) to split.
_NUM_MARKER_INNER = (
    r"(?:"
    r"\d+(?:\.\d+)*"
    r"|[a-zA-Z]"
    r"|x{0,3}(?:i{1,3}|iv|v|vi{0,3}|ix)|x{1,3}"
    r"|X{0,3}(?:I{1,3}|IV|V|VI{0,3}|IX)|X{1,3}"
    r"|\(\d+\)|\([a-zA-Z]\)"
    r")"
)
_NUM_MARKER_RE = re.compile(
    r"(^|\s)([*_]{1,2}" + _NUM_MARKER_INNER + r"\.)([*_]{1,2})(?=\s)"
)
# The same marker opening a longer emphasized label, `**2. Used up.**`
# (gha#1001): the emphasis closes after the label rather than after the
# number, so _NUM_MARKER_RE above cannot see it. Only the number's own dot is
# protected; the label's closing `.**` still ends a sentence, so
# `**2. Used up.** Then more.` splits after the label, as it should.
_NUM_LABEL_RE = re.compile(
    r"(^|\s)([*_]{1,2}" + _NUM_MARKER_INNER + r")\.(?= \S)"
)

_PLACEHOLDER = "\x00"


def _protect(text: str) -> str:
    """Replace sentence-ending punctuation in markup with placeholders."""
    return text.replace(".", _PLACEHOLDER).replace("!", "\x01").replace("?", "\x02")


def _protect_initialisms(text: str) -> str:
    """Protect every dot of an initialism that a listed institution word follows."""
    return _INITIALISM_FOLLOW_RE.sub(lambda m: m.group(1).replace(".", _PLACEHOLDER), text)


def _protect_middle_initials(text: str) -> str:
    """Protect the dot of each initial between a given name and a surname."""
    return _MIDDLE_INITIAL_RE.sub(lambda m: m.group(1) + m.group(2).replace(".", _PLACEHOLDER), text)


def split_sentences(text: str) -> List[str]:
    """Split text at sentence boundaries; return the list of sentences."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    protected = _ABBREV_RE.sub(lambda m: m.group(1) + _PLACEHOLDER, text)
    protected = _protect_initialisms(protected)
    protected = _protect_middle_initials(protected)
    protected = _LOCATOR_RE.sub(lambda m: m.group(1) + _PLACEHOLDER, protected)
    protected = _NUM_MARKER_RE.sub(
        lambda m: m.group(1) + m.group(2)[:-1] + _PLACEHOLDER + m.group(3), protected
    )
    protected = _NUM_LABEL_RE.sub(
        lambda m: m.group(1) + m.group(2) + _PLACEHOLDER, protected
    )
    protected = re.sub(r"`[^`]+`", lambda m: _protect(m.group()), protected)
    protected = _sub_spans(protected, _tag_spans(protected), _protect)
    # A `](` inside a code span, an HTML tag or comment, or math is not a link.
    protected = _sub_link_targets(
        protected,
        _protect,
        _LINK_SKIP,
    )
    # A comment never renders, so its punctuation ends no sentence (gha#2324).
    # This runs after the links, which read a comment's own `<!--`.
    protected = _sub_comments(protected, _protect)
    protected = _SENT_BREAK_RE.sub(lambda m: m.group(1) + "\n", protected)
    # Protect lowercase abbreviation forms only now, after the uppercase branch
    # has run, so they suppress the lowercase branch below without stopping the
    # uppercase branch from splitting a genuine `... ms. The next ...` boundary.
    protected = _ABBREV_LOWER_RE.sub(lambda m: m.group(1) + _PLACEHOLDER, protected)
    protected = _SENT_BREAK_LOWER_RE.sub(lambda m: m.group(1) + "\n", protected)
    parts = [
        p.replace(_PLACEHOLDER, ".").replace("\x01", "!").replace("\x02", "?").strip()
        for p in protected.split("\n")
    ]
    return [p for p in parts if p]


# ── Clause breaks (on by default; SemBr rule 5) ─────────────────────────────

# Markup carries punctuation that is not prose: `python3 -m`, a `;`-separated
# shell command, a URL's query string, an HTML entity's own trailing `;`.
# Strip all of it before looking for a clause boundary, or CLI flags and URLs
# dominate the hits.
#
# Order matters: link targets go before bare URLs, so `[text](url)` has
# already become `[text]` and leaves no URL behind.
#
# Code spans are removed by `_drop_code_spans`, so an N-backtick span
# (CommonMark's form for a span that itself contains a backtick) closes on a
# run of the same length rather than on the next backtick. A plain
# `` `[^`]*` `` matches the empty span between the two opening backticks of a
# doubled-backtick span, leaving its contents -- semicolons and all -- in the
# prose.
#
# The bare-URL pattern stops before trailing sentence punctuation, so a `;`
# that ends the clause a URL sits in survives the strip. `\S+` would eat it
# along with the URL and silence a genuine rule 5 break.


_AUTOLINK_RE = re.compile(r"<https?://[^>\s]*>")
_BARE_URL_RE = re.compile(r"https?://\S*[^\s.,;:!?)\]]")
_ENTITY_RE = re.compile(
    r"&(?:[A-Za-z][A-Za-z0-9]{1,31}|#[0-9]{1,7}|#[xX][0-9A-Fa-f]{1,6});"
)
# Inline HTML tags, ported from gla's copy (gha#1927): open and closing tags
# and processing instructions, following what Pandoc's markdown reader (the
# one Quarto uses) accepts as raw HTML.
# Punctuation inside a tag, such as the dot in `<img src="a.png" alt="Fig. 1">`
# or the `;` in `style="color: red; margin: 0"`, is markup rather than prose,
# so split_sentences protects it and strip_inline_markup drops the tag.
# The tag name must be followed by whitespace, `/` or `>`, so an autolink
# such as `<https://example.com>` (a `:` after the name) is not a tag.
# An attribute name may not contain a dot. Pandoc rejects one, so it renders
# `i<p holds. Then q>i` as visible text with a real sentence break, while it
# reads `n<k holds Then m>k`, with no dot, as raw HTML.
# CommonMark's declarations and CDATA sections are left out, because Pandoc
# renders `<!DOCTYPE x. Y>` and `<![CDATA[A. B]]>` as text.
# The pattern finds only the opener of a processing instruction, and
# `_tag_spans` looks for its closer. Use that function, not the pattern.
_INLINE_HTML_TAG_RE = re.compile(
    r"<[A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z_:][A-Za-z0-9_:\-]*"
    r"(?:\s*=\s*(?:[^\s\"'=<>`]+|'[^']*'|\"[^\"]*\"))?)*\s*/?>"
    r"|</[A-Za-z][A-Za-z0-9\-]*\s*>"
    r"|(?P<pi><\?)"
)
# TeX math (gha#998): a `;` inside `$f(x; \theta)$` separates arguments and
# never ends a clause, and breaking the source line inside the math to please
# the check is worse than the long line. The inline form follows Pandoc's
# tex_math_dollars rule: no space after the opening `$` or before the closing
# one, a closing `$` followed by a digit is not a delimiter (so `$5-$10` is
# currency), and an escaped `\$` is not a delimiter either.
_MATH_RE = re.compile(
    r"\$\$.+?\$\$|(?<!\\)\$(?!\s)[^$\n]+?(?<![\s\\])\$(?!\d)"
)
# A raw TeX math environment such as `\begin{align}` is TeX, not prose:
# Pandoc's raw_tex extension passes it through as raw TeX, which MathJax and
# LaTeX then typeset. The opener may follow a blockquote or list marker, or
# end a line of prose.
_TEX_MATH_ENV_OPEN = (
    r"\\begin\{(equation|align|alignat|gather|multline|flalign|eqnarray)(\*?)\}"
)
_TEX_MATH_ENV_RE = re.compile(
    r"(?:>\s*|[-*+]\s+|\d+[.)]\s+)*" + _TEX_MATH_ENV_OPEN
)
_TEX_MATH_ENV_TAIL_RE = re.compile(_TEX_MATH_ENV_OPEN + r"\s*$")


# ── Link targets ────────────────────────────────────────────────────────────

def _code_spans(text: str) -> List[Tuple[int, int]]:
    """Return CommonMark code spans: a backtick run closed by the next run of
    the same length.

    A run with no later run of its length is literal text, and the scan moves
    on to the next run. Runs of each length are listed once, so each lookup is
    a binary search, so a line of thousands of backticks stays fast, where a
    backreferencing regex backtracks.
    """
    runs = [(m.start(), m.end()) for m in re.finditer(r"`+", text)]
    by_len = {}
    for idx, (a, b) in enumerate(runs):
        by_len.setdefault(b - a, []).append(idx)
    spans = []
    idx = 0
    while idx < len(runs):
        a, b = runs[idx]
        same = by_len[b - a]
        pos = bisect.bisect_right(same, idx)
        if pos == len(same):
            idx += 1
            continue
        close = same[pos]
        spans.append((a, runs[close][1]))
        idx = close + 1
    return spans


def _drop_code_spans(text: str) -> str:
    """Return ``text`` with every code span from `_code_spans` removed."""
    kept = []
    last = 0
    for a, b in _code_spans(text):
        kept.append(text[last:a])
        last = b
    kept.append(text[last:])
    return "".join(kept)


def _comment_spans(text: str) -> List[Tuple[int, int]]:
    """Return HTML comment spans, each ``<!--`` closed by the next ``-->``.

    Once an opener finds no closer, no later opener can either, so the scan
    stops there and the whole line is read once.
    """
    spans = []
    k = text.find("<!--")
    while k != -1:
        end = text.find("-->", k + 4)
        if end == -1:
            break
        spans.append((k, end + 3))
        k = text.find("<!--", end + 3)
    return spans


_COMMENT_TOKEN_RE = re.compile(r"\\.|`+|<!--")


def _sub_comments(text: str, repl) -> str:
    """Replace each closed HTML comment with ``repl(comment)``.

    Reads left to right, so whichever of a comment and a code span opens first
    hides the other's marks. A ``<!--`` after a backslash opens no comment.
    """
    if "<!--" not in text:
        return text
    by_len = {}
    for run in re.finditer(r"`+", text):
        by_len.setdefault(len(run.group()), []).append(run.start())
    out: List[str] = []
    kept = 0
    token = _COMMENT_TOKEN_RE.search(text)
    while token:
        start, pos = token.span()
        if token.group() == "<!--":
            end = text.find("-->", pos)
            if end == -1:
                break
            pos = end + 3
            out.append(text[kept:start])
            out.append(repl(text[start:pos]))
            kept = pos
        elif text[start] == "`":
            same = by_len.get(pos - start, [])
            close = bisect.bisect_left(same, pos)
            if close < len(same):
                pos = same[close] + pos - start
        token = _COMMENT_TOKEN_RE.search(text, pos)
    out.append(text[kept:])
    return "".join(out)


def _tag_spans(text: str) -> List[Tuple[int, int]]:
    """Return inline HTML tags and processing instructions.

    Once a ``<?`` finds no closer, no later one can either, so the closer is
    not looked for again and a line of thousands of openers stays fast.
    """
    spans = []
    closers_left = True
    m = _INLINE_HTML_TAG_RE.search(text)
    while m:
        start, pos = m.span()
        if not m.group("pi"):
            spans.append((start, pos))
        elif closers_left:
            end = text.find("?>", pos)
            closers_left = end != -1
            if closers_left:
                pos = end + 2
                spans.append((start, pos))
        m = _INLINE_HTML_TAG_RE.search(text, pos)
    return spans


def _sub_spans(text: str, spans: List[Tuple[int, int]], repl) -> str:
    """Replace each span of ``text`` with ``repl(its text)``."""
    out = []
    kept = 0
    for start, end in spans:
        out += [text[kept:start], repl(text[start:end])]
        kept = end
    return "".join(out) + text[kept:]


def _math_spans(text: str) -> List[Tuple[int, int]]:
    return [m.span() for m in _MATH_RE.finditer(text)]


# A `](` inside any of these is not a link. strip_inline_markup has
# already removed code spans, so it passes the rest of the tuple.
# link_target_spans calls them only on a line that holds a `](`.
_LINK_SKIP = (
    _code_spans,
    _comment_spans,
    _tag_spans,
    _math_spans,
)


def _escape_map(text: str) -> List[bool]:
    """Mark each character a backslash escapes, reading left to right."""
    escaped = [False] * len(text)
    k = 0
    while k < len(text):
        if text[k] == "\\" and k + 1 < len(text):
            escaped[k + 1] = True
            k += 2
        else:
            k += 1
    return escaped


def _paren_matches(text: str, escaped: List[bool]) -> List[int]:
    """Map each unescaped ``(`` to its matching ``)``, or -1 when unmatched."""
    match = [-1] * len(text)
    stack = []
    for k, ch in enumerate(text):
        if escaped[k]:
            continue
        if ch == "(":
            stack.append(k)
        elif ch == ")" and stack:
            match[stack.pop()] = k
    return match


def _next_unescaped(text: str, escaped: List[bool], chars: str) -> dict:
    """For each char in ``chars``, map position k to its next unescaped index."""
    tables = {}
    n = len(text)
    for c in chars:
        nxt = [n] * (n + 1)
        for k in range(n - 1, -1, -1):
            nxt[k] = k if text[k] == c and not escaped[k] else nxt[k + 1]
        tables[c] = nxt
    return tables


def _next_non_space(text: str) -> List[int]:
    """Map each index to the first index at or after it that is not whitespace."""
    n = len(text)
    nns = [n] * (n + 1)
    for k in range(n - 1, -1, -1):
        nns[k] = nns[k + 1] if text[k].isspace() else k
    return nns


def _bracket_opens(text: str, escaped, inside) -> List[int]:
    """Map each unescaped ``]`` to the ``[`` it closes, or -1.

    Brackets inside a skip span (a code span, an HTML tag or comment, or math)
    take no part, as Pandoc reads them as text there.
    """
    opens = [-1] * len(text)
    stack = []
    for k, ch in enumerate(text):
        if escaped[k] or inside[k]:
            continue
        if ch == "[":
            stack.append(k)
        elif ch == "]" and stack:
            opens[k] = stack.pop()
    return opens


def _title_closes(text: str, quote: str) -> List[int]:
    """Map each index k to the quote that closes a title whose body starts at k.

    This follows Pandoc's quoted-title reader. A backslash escapes the next
    character. A ``quote`` followed by a letter or digit opens a nested
    quotation, which must close before the title can. Any other ``quote``
    closes the title. The value is ``len(text)`` when the title never closes.
    Each entry looks only to its right, so one right-to-left pass fills the
    table, and every title on the line shares it.
    """
    n = len(text)
    close = [n] * (n + 2)
    for k in range(n - 1, -1, -1):
        ch = text[k]
        if ch == "\\" and k + 1 < n:
            close[k] = close[k + 2]
        elif ch != quote:
            close[k] = close[k + 1]
        elif k + 1 < n and text[k + 1].isalnum():
            inner = close[k + 1]
            close[k] = n if inner >= n else close[inner + 1]
        else:
            close[k] = k
    return close


def _close_after_title(text: str, j: int, titles: dict, nns) -> int:
    """Return the index of the ``)`` that closes a title opening at ``j``.

    The title must be followed only by whitespace and the closing ``)``, or
    Pandoc reads no link at all, and then this returns -1.
    """
    n = len(text)
    close = titles[text[j]][j + 1]
    if close >= n:
        return -1
    k = nns[close + 1]
    return k if k < n and text[k] == ")" else -1


def _angle_target_end(text: str, j: int, nxt, titles, nns) -> int:
    """Return the ``)`` ending an angle destination at ``j``, or -1."""
    n = len(text)
    gt = nxt[">"][j + 1]
    if gt >= n:
        return -1
    k = nns[gt + 1]
    if k < n and text[k] == ")":
        return k
    if k < n and text[k] in "\"'":
        return _close_after_title(text, k, titles, nns)
    return -1


def _is_note_ref(text: str, o: int) -> bool:
    """Whether the ``[`` at ``o`` opens a footnote reference.

    Pandoc reads ``[^label]`` as a note when the label, up to the first
    ``]``, is not empty and holds no whitespace and no ``^``;
    so ``[^1]`` is a note, while ``[^a b]`` and ``[^x^]`` are link text.
    """
    if text[o + 1:o + 2] != "^":
        return False
    close = text.find("]", o + 2)
    label = text[o + 2:close]
    return (close != -1 and label != ""
            and not any(c.isspace() or c == "^" for c in label))


def _target_end(text: str, i: int, escaped, match, nxt, titles, nns) -> int:
    """Return the index of the ``)`` ending the target at ``i``, or -1."""
    n = len(text)
    j = nns[i + 2]
    if j < n and text[j] == "<":
        # An angle-bracket destination runs to the first unescaped `>`
        # and may hold spaces and parentheses.
        # With no unescaped `>` to close it, Pandoc reads the `<` as
        # ordinary destination text, so fall back to the plain walk.
        if nxt[">"][j + 1] < n:
            return _angle_target_end(text, j, nxt, titles, nns)
    while j < n:
        if escaped[j]:
            j += 1
            continue
        ch = text[j]
        if ch in "\"'" and text[j - 1].isspace():
            return _close_after_title(text, j, titles, nns)
        if ch == "(":
            # Jump over a nested balanced pair; a quote inside it is
            # destination text, as Pandoc reads it.
            if match[j] == -1:
                return -1
            j = match[j] + 1
            continue
        if ch == ")":
            return j
        j += 1
    return -1


def link_target_spans(
    text: str, skip=()
) -> List[Tuple[int, int]]:
    """Return the ``(start, end)`` span of each ``](...)`` link target.

    Ported from gla's copy (gha#1927), and fitted to what Pandoc 3.10's
    markdown reader (the one Quarto uses) reads as a link.
    The destination may hold spaces and balanced parentheses, so
    ``](https://x.org/A_(b. C))`` is one target.
    A destination in angle brackets runs to its ``>``, so
    ``](<a)b. C>)`` is one target.
    A title is a quoted string after whitespace; it may hold a ``)`` and a
    backslash-escaped quote, so ``](u "a) b. C")`` is one target too.
    A quote with no whitespace before it, or inside nested parentheses, is
    part of the destination, as in ``](https://example.org/O'Brien)``.
    Pandoc has no parenthesized titles: ``](u (Fig. 1. T))`` is one
    destination with spaces, which the balanced-parentheses rule covers.
    A ``](`` with no closing ``)``, or a title followed by more text, is not
    a link, so it yields no span and its text stays prose.
    ``skip`` holds span finders, run only on a line with a ``](``;
    a ``](`` inside a span one of them returns (a code span, an HTML tag or
    comment, or math) is not a link either.
    Nor is a ``]`` that closes a footnote reference such as ``[^1]``,
    or the second bracket of a reference link such as ``[x][r](u)``,
    whose ``[`` follows a ``]`` that closes a ``[`` of its own.
    A ``]`` that closes no ``[`` is read as the end of link text wrapped
    from the line before, as in ``continued](u. C)``, unless a ``[`` comes
    earlier on the line outside a skip span
    (an escaped one counts, since Pandoc shows it as a bracket).
    So ``(a, b](c. D)`` at a line's start is read as a link,
    an accepted cost, since this check reads one line at a time.

    Parentheses, brackets, quotes, and whitespace runs are each indexed once,
    up front, and each start walks only its own destination's top level,
    jumping over nested pairs.
    The tests time this on long adversarial lines rather than prove a bound.
    """
    if "](" not in text:
        return []
    skip = [span for find in skip for span in find(text)]
    escaped = _escape_map(text)
    match = _paren_matches(text, escaped)
    nxt = _next_unescaped(text, escaped, ">")
    titles = {q: _title_closes(text, q) for q in "\"'"}
    nns = _next_non_space(text)
    inside = bytearray(len(text))
    for start, end in skip:
        inside[start:end] = bytes([1]) * (end - start)
    opens = _bracket_opens(text, escaped, inside)
    first_open = next(
        (k for k, ch in enumerate(text)
         if ch == "[" and not inside[k]),
        -1,
    )
    spans = []
    i = text.find("](")
    while i != -1:
        # An escaped `]`, or one inside a skip span, ends no link. A `]`
        # that closes no `[` ends a link wrapped from the previous line,
        # unless a `[` earlier on this line shows it is something else.
        o = opens[i]
        if (escaped[i] or inside[i]
                or (o == -1 and -1 < first_open < i)
                or (o != -1 and _is_note_ref(text, o))
                or (o > 0 and opens[o - 1] != -1)):
            i = text.find("](", i + 1)
            continue
        end = _target_end(text, i, escaped, match, nxt, titles, nns)
        if end == -1:
            i = text.find("](", i + 2)
            continue
        spans.append((i, end + 1))
        i = text.find("](", end + 1)
    return spans


def _sub_link_targets(text: str, repl, skip=()) -> str:
    """Replace each link target span with ``repl(span_text)``."""
    out = []
    last = 0
    for start, end in link_target_spans(text, skip):
        out.append(text[last:start])
        out.append(repl(text[start:end]))
        last = end
    out.append(text[last:])
    return "".join(out)


# One home for each default; action.yml and the reusable workflow declare
# the same values, and a test pins all of them together.
_DEFAULT_FAIL = True
_DEFAULT_CLAUSE_BREAKS = True
_DEFAULT_CLAUSE_MIN_LENGTH = 80
# Off by default, so no caller starts failing on table rows without opting in.
_DEFAULT_TABLE_CELLS = False
# Off by default and warn-only: a marker word is weaker evidence than a
# semicolon, and existing callers did not ask for it (gha#2203).
_DEFAULT_CLAUSE_MARKERS = False
_DEFAULT_CLAUSE_MARKER_MIN_BEFORE = 20


def strip_inline_markup(text: str) -> str:
    """Drop non-prose markup, leaving the prose around it.

    Removes HTML comments, inline code spans, link targets, inline HTML tags,
    autolinks, bare URLs, TeX math, and HTML character entities -- every construct that can
    carry a ``;`` that is not a clause boundary, or inflate a line's length
    without adding visible text.
    The spec sanctions the length half of this directly: rule 13 says a line
    "MAY exceed the maximum line length if necessary, such as to accommodate
    hyperlinks, code elements, or other markup".

    Stripping only ever *removes* characters, so the result is a conservative
    lower bound on a line's visible length: an entity renders as one glyph and
    a code span as its contents, and both are removed outright. Under-counting
    can only suppress a flag, never invent one, which is the safe direction for
    the check.

    Punctuation *adjacent* to a stripped construct is prose, and is kept -- the
    bare-URL pattern deliberately stops short of it, so
    ``see https://example.com/x; the rest`` keeps the ``;`` that a greedy
    ``\\S+`` would have swallowed along with the URL.
    """
    # `]` keeps a bracketed link's visible text attached to its own sentence.
    text = _sub_comments(text, lambda comment: "")
    text = _drop_code_spans(text)
    text = _sub_link_targets(
        text, lambda target: "]", _LINK_SKIP[1:]
    )
    text = _sub_spans(text, _tag_spans(text), lambda tag: "")
    for pattern in (_AUTOLINK_RE, _BARE_URL_RE, _ENTITY_RE, _MATH_RE):
        text = pattern.sub("", text)
    return text


def has_late_semicolon(text: str, min_length: int = _DEFAULT_CLAUSE_MIN_LENGTH) -> bool:
    """True when ``text`` is long enough and carries a mid-line semicolon.

    That is a *proxy* for the SemBr spec's rule 5, not a test of it, which is
    why the name says what is measured rather than what is inferred. Rule 5
    asks for a break "after an independent clause as punctuated by a comma
    (,), semicolon (;), colon (:), or em dash". The punctuation marks how such
    a clause ends; it is not itself the trigger, and deciding whether a given
    mark ends an *independent* clause needs a parser. Of the four, the
    semicolon is the one whose unparsed hit rate is low enough to be useful:

    - A **comma** is overwhelmingly a list separator, an appositive, or an
      introductory phrase -- rule 6's MAY at most. Measured over
      Morrison-Lab/ai-config's tracked Markdown (22,820 prose lines, already
      conformant), keying on any mid-line ``, ; : --`` flags 50.5% of those
      lines, against 6.1% for the semicolon alone, and 0.7% once the length
      gate below applies. These are a re-measurement taken against the shipped
      code; Morrison-Lab/gha#336 records the original pass, whose figures differ
      because the corpus grew and because the stripping above was widened
      after it was written.
    - A **colon** usually introduces a list or an example, which rule 7
      already breaks before, since the list starts on the next line.
    - A **dash** is usually a paired parenthetical (``X --- Y --- Z``), where
      breaking at the first dash but not the second is wrong.

    The remaining 0.7% still includes hits rule 5 does not cover -- a
    semicolon-delimited list whose items carry their own commas is rule 8's
    MAY -- so what this returns is "worth a second look", which is what this
    check reports.

    The length gate is what separates a genuinely overlong clause chain from
    an ordinary short line that merely contains a semicolon, and it degrades
    gracefully -- a long line with no break opportunity never flags. Its
    default of 80 is the spec's own rule 12, "a maximum line length of 80
    characters is RECOMMENDED": under it, a line needs no break to conform.
    The gate measures the *stripped* length (see ``strip_inline_markup``, and
    rule 13 behind it), so a line that is only long because of a code span, a
    link target, an inline HTML tag, a bare URL, or an autolink does not
    qualify.
    ``min_length`` is inclusive: a line of exactly that many visible
    characters is checked.

    The semicolon must be interior. One in the last position ends the line
    where a break would go anyway, and one in the first ends nothing. The
    search therefore starts at index 1 rather than filtering afterwards: a
    leading semicolon is skipped over, not treated as the line's answer, so
    it cannot mask a real boundary further along.
    """
    stripped = strip_inline_markup(text).strip()
    if len(stripped) < min_length:
        return False
    semicolon = stripped.find(";", 1)
    return 0 < semicolon < len(stripped) - 1


# The closed list of phrases that open a clause (gha#2203). Add one only with
# a flagged and an unflagged test case. After a coordinator (", and") only a
# pronoun counts, since ", and the c" is usually the last item of a list.
_CLAUSE_MARKER_RE = re.compile(
    r"""(?<=\s)(?:
        (?:exactly\s+|only\s+|even\s+|just\s+)?(?:when|if)\b(?!-)
      | because\b(?!\s+of\b)
      | since\b(?!\s+(?:\d|then\b))
      | (?:although|though|unless|whenever|whereas|while|whose)\b
      | so\s+that\b
      | (?:at|by|for|from|in|on|to|with)\s+which\b
      )
    | (?<=,\s)(?:
        so\b(?!\s+(?:far|long|much|many)\b)
      | as\b(?!\s+(?:well|long|far|in|a|an)\b)
      | (?:which|where|(?-i:whom?))\b
      | (?:and|but|or)\s+(?:it|they|we|you|he|she|there|then|that\s+is)\b
      )""",
    re.IGNORECASE | re.VERBOSE,
)


def clause_marker(
    text: str, min_before: int = _DEFAULT_CLAUSE_MARKER_MIN_BEFORE
) -> Optional[str]:
    """Return the first mid-line phrase in ``text`` that opens a clause.

    Only a phrase with at least ``min_before`` visible characters before it
    counts: a line that starts with the word already breaks in the right
    place, and a short lead-in ("Then, when ...") is not a clause.
    A phrase that ends the line opens no clause on it.
    """
    if text.startswith(":::"):
        return None
    stripped = strip_inline_markup(text).strip()
    for match in _CLAUSE_MARKER_RE.finditer(stripped):
        if match.start() >= min_before and match.end() < len(stripped.rstrip(",:;.")):
            return match.group(0)
    return None


def classify_line(
    content: str,
    clause_breaks: bool = _DEFAULT_CLAUSE_BREAKS,
    clause_min_length: int = _DEFAULT_CLAUSE_MIN_LENGTH,
    marker_min_before: Optional[int] = None,
) -> Optional[str]:
    """Return the reason ``content`` is flagged, or None when it is clean.

    Rule 4 (the MUST) is checked first, so a line that breaks both rules is
    reported once, against the stronger one. The clause-marker check comes
    last, and only runs when ``marker_min_before`` is given.
    """
    if len(split_sentences(content)) > 1:
        return "sentence"
    if clause_breaks and has_late_semicolon(content, clause_min_length):
        return "clause"
    if marker_min_before is not None and clause_marker(content, marker_min_before):
        return "clause-marker"
    return None


# ── Block detectors (mirrors which lines a semantic-line-break pass would
# leave untouched: frontmatter, fenced code, tables, headings, horizontal
# rules, HTML comments, and blockquote structure lines) ────────────────────

# Lettered markers open list items under Pandoc's fancy_lists, as numbers do.
# An uppercase marker needs two spaces after it, so an initial ("J. Smith") is prose.
_BULLET_RE = re.compile(
    r"^(\s*)([-*+]|\d+\.|[a-z]\.|[A-Z]\.(?=\s\s))\s+(.*)", re.DOTALL
)
_HEADING_RE = re.compile(r"^\s*#{1,6}[\s#]")
_TABLE_RE = re.compile(r"^\s*\|")
_HR_RE = re.compile(r"^\s*[-*_]{3,}\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
# A closing fence is the run alone; one with an info string is content.
_FENCE_CLOSE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")
_BQ_RE = re.compile(r"^\s*>")
_BLANK_RE = re.compile(r"^\s*$")
_HTML_COMMENT_RE = re.compile(r"^\s*<!--")
_BQ_MARKERS_RE = re.compile(r"^(?:\s*>)+\s*")
_BQ_MARKER_RE = re.compile(r"^\s*> ?")
# Quote levels read one at a time; deeper ones are read as one level, so a
# line of thousands of markers stays fast.
_BQ_MAX_DEPTH = 8
_SETEXT_RE = re.compile(r"^ {0,3}(?:=+|-{2,})\s*$")
# A marker whose later paragraphs are indented: a list item, a definition, or
# a footnote. Over-matching is the safe direction, because an indented line
# under one of these stays prose.
_CONTAINER_RE = re.compile(
    r"^\s*(?:[-+*:~]|\(?(?:\d+|[A-Za-z]|[ivxlcdmIVXLCDM]+|#|@[\w-]*)[.)]|\[\^[^\]\s]+\]:)(?:\s|$)"
)
# A link reference definition, `[label]: target "title"`. A footnote
# definition (`[^1]: ...`) holds prose, so it is not one.
_REF_TITLE = r"""(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\((?:[^()\\]|\\.)*\))"""
_REF_DEF_RE = re.compile(
    r"^ {0,3}\[(?!\^)(?:[^\[\]\\]|\\.)+\]:[ \t]*(?:<[^<>]*>|[^\s<]\S*)"
    r"(?P<title>[ \t]+" + _REF_TITLE + r")?\s*$"
)
_REF_TITLE_RE = re.compile(r"^\s+" + _REF_TITLE + r"\s*$")


def _indent_width(line: str) -> int:
    """Columns of leading white space, with tab stops every four columns."""
    body = line.lstrip(" \t")
    return len(line[:len(line) - len(body)].expandtabs(4))


def _unquote(line: str, nested: bool) -> str:
    """Drop one quote marker, or all of them unless ``nested``, and the one
    column of white space Markdown drops after it.

    A tab reaches to the next tab stop of the whole line, so it is expanded
    before the marker goes.
    """
    head = _BQ_MARKERS_RE.match(line).group()
    line = head.expandtabs(4) + line[len(head):]
    if nested:
        return _BQ_MARKER_RE.sub("", line)
    cut = line.rindex(">", 0, len(head.expandtabs(4))) + 1
    return line[cut + (line[cut:cut + 1] == " "):]


def _is_table_row(line: str) -> bool:
    """True for a line that starts with a pipe or has a pipe between cells."""
    return bool(_TABLE_RE.match(line)) or len(table_cells(line)) > 1


def _starts_table(header: str, delimiter: str) -> bool:
    """True when ``delimiter`` is a row such as ``--- | :---:`` with as many
    cells as ``header``. GitHub reads other counts as text."""
    if "|" not in delimiter:
        return False
    cells = table_cells(delimiter.strip())
    return (
        bool(cells)
        and all(_TABLE_DELIM_CELL_RE.match(c) for c in cells)
        and len(table_cells(header.strip())) == len(cells)
    )


def _quote_prose(
    lines: List[str], first: int, tables: Optional[Set[int]], after_blank: bool,
    depth: int
) -> Tuple[Set[int], int]:
    """Prose lines of the blockquote starting at 0-indexed ``first``, and the
    0-indexed line after it.

    The quote's content is scanned as its own document, so a heading, table,
    comment, or code block in a quote is skipped as it is outside one, and a
    quote inside it is scanned the same way, at ``depth`` plus one. Pandoc
    reads ``>`` lines with no blank line before them as part of the paragraph,
    so there only fenced code and blank lines are skipped. A bullet in a quote
    is not checked.
    """
    end = first
    while end < len(lines) and _BQ_RE.match(lines[end]):
        end += 1
    inner = [_unquote(line, depth < _BQ_MAX_DEPTH) for line in lines[first:end]]
    if after_blank:
        inner_tables: Set[int] = set()
        prose = prose_line_numbers("\n".join(inner), inner_tables, depth=depth + 1)
        if tables is not None:
            tables |= {first + n for n in inner_tables}
    else:
        prose = set()
        in_code = False
        for n, line in enumerate(inner, start=1):
            if _FENCE_RE.match(line):
                in_code = not in_code
            elif not in_code and line.strip():
                prose.add(n)
    return {first + n for n in prose if not _BULLET_RE.match(inner[n - 1])}, end


def _closer_after(lines: List[str]) -> List[Dict[str, int]]:
    """For each 0-indexed line, the longest closing fence of each character on
    that line or a later one."""
    best = {"`": 0, "~": 0}
    after = [best] * (len(lines) + 1)
    for k in range(len(lines) - 1, -1, -1):
        m = _FENCE_CLOSE_RE.match(lines[k])
        if m and len(m.group(1)) > best[m.group(1)[0]]:
            best = {**best, m.group(1)[0]: len(m.group(1))}
        after[k] = best
    return after


def prose_line_numbers(
    text: str, tables: Optional[Set[int]] = None, depth: int = 0
) -> Set[int]:
    """1-indexed lines eligible for a sentence-count check.

    When ``tables`` is a set, the pipe-table rows the scan skips (outside
    frontmatter, code and comments) are added to it, for the table-cell
    check in ``table_cell_reason``.

    Excludes frontmatter, fenced and indented code, tables, headings (``#``
    and underlined), link reference definitions, horizontal rules, and HTML
    comments. Where Markdown readers disagree, or the answer depends on the
    list an indented line belongs to, the line counts as prose, so that the
    scan never hides prose. (Ported from Morrison-Lab/ai-config's
    semantic-line-breaks.py, which also excludes ai-config's own
    ``@shared/foo.md``-style include directives -- not carried over here,
    since that convention has no equivalent in this repo's own consumers.)
    Blockquote *prose* is included (checked); see ``_quote_prose``.

    ``depth`` is the number of quotes the text was taken out of. A first
    ``---`` opens front matter only at depth 0, a whole file.
    """
    lines = text.split("\n")
    prose: Set[int] = set()
    in_frontmatter = False
    frontmatter_done = depth > 0
    in_code = False
    fence_len = 0
    fence_char: Optional[str] = None
    # A comment or fence never closed is text in Pandoc, and must not hide the
    # rest of the file.
    closer_after = _closer_after(lines)
    last_close = max((k for k, l in enumerate(lines, 1) if "-->" in l), default=0)
    in_html_comment = False
    # Indented code: a line four or more columns in, after a blank line or
    # more such code, and not under a list item, definition or footnote.
    after_blank = True
    in_indented_code = False
    in_container = False
    quote_end = 0  # 0-indexed line after the last blockquote scanned
    table_last = -1  # last row of a table seen through its delimiter row
    ref_last = -1  # last line of a link reference definition
    ref_untitled = False  # that definition may take a title on the next line
    in_display_math = False
    tex_env_end: Optional[str] = None

    for idx, line in enumerate(lines, start=1):
        if idx <= quote_end:
            continue
        stripped = line.strip()
        was_blank, after_blank = after_blank, not stripped

        if not frontmatter_done and not in_frontmatter and idx == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
                frontmatter_done = True
            continue

        # Inside a fence nothing else opens, so its closer is looked for first.
        # The closer may be indented any amount: readers disagree on how far,
        # and a list item that ends closes a fence the item opened.
        if in_code:
            close_m = _FENCE_CLOSE_RE.match(line)
            if (
                close_m
                and close_m.group(1)[0] == fence_char
                and len(close_m.group(1)) >= fence_len
            ):
                in_code = False
            continue
        if in_html_comment:
            if "-->" in line:
                in_html_comment = False
            continue

        in_block = in_display_math or tex_env_end is not None
        if stripped and not in_block:
            if _indent_width(line) >= 4:
                if (was_blank or in_indented_code) and not in_container:
                    in_indented_code = True
                    continue
            else:
                in_indented_code = False
            if _CONTAINER_RE.match(line):
                in_container = True
            elif was_blank and _indent_width(line) == 0:
                in_container = False

        if _HTML_COMMENT_RE.match(line) and last_close >= idx:
            if "-->" not in line:
                in_html_comment = True
            continue

        fence_m = _FENCE_RE.match(stripped)
        # A backtick opener's info string holds no backtick, so a line that
        # starts with an inline code span opens nothing.
        # Outside a list, a line four or more columns in opens no fence either.
        if fence_m and (in_container or _indent_width(line) < 4) and not (
            fence_m.group(1)[0] == "`" and "`" in stripped[fence_m.end():]
        ):
            fence_str = fence_m.group(1)
            fence_len, fence_char = len(fence_str), fence_str[0]
            in_code = closer_after[idx][fence_char] >= fence_len
            continue

        if not in_block and _BQ_RE.match(line):
            quoted, quote_end = _quote_prose(lines, idx - 1, tables, was_blank, depth)
            prose |= quoted
            continue

        # A raw TeX math environment holds until its own `\end{...}`. Pandoc
        # carries it across blank lines, but stopping at a blank line here
        # keeps an unclosed `\begin` from hiding the rest of the file. A line
        # that closes the environment is skipped whole, so prose after the
        # `\end{...}` on the same line goes unchecked.
        if tex_env_end is not None:
            if tex_env_end in stripped or not stripped:
                tex_env_end = None
            continue
        # An opener that ends a line of prose opens the environment too, but
        # its own line stays prose, as a line opening a `$$` block after text
        # does. An opener named mid-sentence or inside a code span, or on a
        # line carrying `$$` (left to the display-math handling below), opens
        # nothing.
        env_m = _TEX_MATH_ENV_RE.match(stripped)
        tail_m = None
        if not env_m and "$$" not in stripped:
            tail_m = _TEX_MATH_ENV_TAIL_RE.search(stripped)
        m = env_m or tail_m
        if m and not in_display_math:
            end = "\\end{" + m.group(1) + m.group(2) + "}"
            if end not in stripped:
                tex_env_end = end
            if env_m:
                continue

        # A `$$ ... $$` display block spanning lines holds TeX, not prose
        # (gha#998). An odd count of `$$` on a line opens or closes one, and a
        # blank line ends it, as it ends the paragraph, so a stray `$$` cannot
        # hide the rest of the file. A line that opens a block after some
        # text stays prose; a line whose `$$` are balanced stays prose too,
        # and strip_inline_markup removes its math.
        # Pandoc's manual: "there can be no blank lines between the opening
        # and closing $$ delimiters", so a blank line inside one means the
        # closer is missing. Prose after a closer (not a `{#eq-...}` label)
        # stays prose.
        toggles_display = stripped.count("$$") % 2 == 1
        if in_display_math:
            if toggles_display or not stripped:
                in_display_math = False
            tail = stripped.rpartition("$$")[2].strip()
            if not (toggles_display and tail and not tail.startswith("{")):
                continue
        elif toggles_display:
            in_display_math = True
            if stripped.startswith("$$"):
                continue

        # A definition or a table without leading pipes starts after a blank
        # line or another definition, never in the middle of a paragraph.
        after_ref = ref_last == idx - 1
        if after_ref and ref_untitled and _REF_TITLE_RE.match(line):
            ref_last, ref_untitled = idx, False
            continue
        starts_block = was_blank or after_ref
        ref_m = _REF_DEF_RE.match(line) if starts_block else None
        if ref_m:
            ref_last, ref_untitled = idx, not ref_m.group("title")
            continue
        next_line = lines[idx] if idx < len(lines) else ""
        if (
            table_last == idx - 1 or (starts_block and _starts_table(line, next_line))
        ) and _is_table_row(line):
            table_last = idx
            if tables is not None:
                tables.add(idx)
            continue

        if _TABLE_RE.match(line):
            if tables is not None:
                tables.add(idx)
            continue
        if (
            _BLANK_RE.match(line)
            or _HEADING_RE.match(line)
            or _HR_RE.match(stripped)
        ):
            continue
        # An underlined (setext) heading: one line of text between a blank
        # line and a row of `=` or `-`.
        if was_blank and not in_container and _SETEXT_RE.match(next_line):
            continue

        prose.add(idx)

    return prose


# A delimiter-row cell: dashes with optional alignment colons.
_TABLE_DELIM_CELL_RE = re.compile(r"^\s*:?-+:?\s*$")


def table_cells(row: str) -> List[str]:
    """Split a pipe-table row into its cells.

    A pipe inside a code span, or escaped with a backslash, does not end a
    cell. The row's leading and trailing pipes are dropped, so
    ``| a | b |`` gives ``[" a ", " b "]``.
    """
    inside = [False] * len(row)
    for a, b in _code_spans(row):
        for k in range(a, b):
            inside[k] = True
    escaped = _escape_map(row)
    cells = []
    start = 0
    for k, ch in enumerate(row):
        if ch == "|" and not inside[k] and not escaped[k]:
            cells.append(row[start:k])
            start = k + 1
    cells.append(row[start:])
    if cells and not cells[0].strip():
        cells = cells[1:]
    if cells and not cells[-1].strip():
        cells = cells[:-1]
    return cells


def table_cell_reason(
    row: str,
    clause_breaks: bool = _DEFAULT_CLAUSE_BREAKS,
    clause_min_length: int = _DEFAULT_CLAUSE_MIN_LENGTH,
) -> Optional[str]:
    """Return ``"table-cell"`` when a cell of a pipe-table row would be
    flagged as a prose line, else None.

    A pipe-table row must stay on one source line, so a cell can never take
    a semantic break; the fix is to move the prose out of the table. A
    delimiter row (``|---|:--:|``) is never flagged.
    """
    cells = table_cells(row.strip())
    if cells and all(_TABLE_DELIM_CELL_RE.match(c) for c in cells):
        return None
    for cell in cells:
        if classify_line(cell.strip(), clause_breaks, clause_min_length):
            return "table-cell"
    return None


_EMPH_BULLET_RE = re.compile(
    r"^(\s*)([*_]{1,2}" + _NUM_MARKER_INNER + r"\.[*_]{1,2})\s+(.*)",
    re.DOTALL,
)


def line_content(line: str) -> str:
    """Strip bullet markers, emphasized numbering markers, or blockquote prefixes so the splitter sees plain prose."""
    if _BQ_RE.match(line):
        line = re.sub(r"^\s*>\s?", "", line).strip()
    while True:
        bullet_m = _BULLET_RE.match(line)
        if bullet_m:
            line = bullet_m.group(3)
            continue
        emph_m = _EMPH_BULLET_RE.match(line)
        if emph_m:
            line = emph_m.group(3)
            continue
        break
    return line.strip()


# ── Scope resolution ────────────────────────────────────────────────────────

def _run_git(args: List[str]) -> Optional[str]:
    try:
        return diffscope.run_git(args)
    except FileNotFoundError:
        return None


_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _status_path(line: str) -> str:
    """Extract the (post-rename) path from one ``git status --porcelain`` line.

    The format is ``XY PATH`` or, for a rename/copy, ``XY PATH -> PATH2``, in
    which case the new path is what matters here. A path git C-quotes (one
    holding a quote, backslash or tab) is decoded (gha#1927).
    """
    rest = line[3:]
    if " -> " in rest:
        rest = rest.split(" -> ", 1)[1]
    return diffscope.unquote_git_path(rest.strip())


def _has_uncommitted_changes(
    pathspecs: List[str], ignores: List["re.Pattern[str]"]
) -> bool:
    """True when the working tree or index carries a **tracked** change to a
    file the given pathspecs match and ``ignores`` does not cover.

    ``git status --porcelain -uno`` reports staged and unstaged
    modifications to tracked files, which is what "auto" scope needs to
    decide whether to widen the diff. Untracked files are deliberately
    excluded (``-uno``): plain ``git diff`` cannot show untracked content,
    so an untracked file alone must never flip scope to "worktree" -- that
    would promise an examination that then silently does not happen. See
    ``_untracked_matches`` for the warning that covers that gap instead.
    ``ignores`` is applied here too, so an uncommitted edit confined to an
    ignored file does not widen scope for everything else. A status call
    that fails (e.g. not a git repo) is read as "nothing to widen for", the
    same conservative default ``_run_git`` callers elsewhere use.
    """
    out = _run_git(["status", "--porcelain", "-uno", "--", *pathspecs])
    if not out:
        return False
    for line in out.splitlines():
        if not line:
            continue
        if not diffscope.ignored(_status_path(line), ignores):
            return True
    return False


def _untracked_matches(
    pathspecs: List[str], ignores: List["re.Pattern[str]"]
) -> List[str]:
    """Untracked files that match ``pathspecs`` and are not covered by
    ``ignores`` -- the set a warning names, since plain ``git diff`` cannot
    show their content even under worktree scope (see
    ``_has_uncommitted_changes``).
    """
    out = _run_git(["status", "--porcelain", "-uall", "--", *pathspecs])
    if not out:
        return []
    matches = []
    for line in out.splitlines():
        if not line.startswith("??"):
            continue
        rel = _status_path(line)
        if not diffscope.ignored(rel, ignores):
            matches.append(rel)
    return sorted(matches)


def _merge_base(base_ref: str) -> Optional[str]:
    """The merge base of ``base_ref`` and HEAD, computed explicitly.

    ``git diff A...B`` already resolves to this internally, but both scopes
    below need the same commit, so it is computed once here rather than
    left to two different diff invocations to each resolve on their own --
    which is also what keeps a stale ``base_ref`` from widening the diff:
    the merge base, not ``base_ref`` itself, is what gets diffed against.
    Empty or whitespace-only output (in addition to an outright failure) is
    treated as "could not resolve", since a blank ref satisfies none of the
    diff commands below.
    """
    out = _run_git(["merge-base", base_ref, "HEAD"])
    if out is None:
        return None
    out = out.strip()
    return out or None


def _added_line_numbers(
    base_ref: str,
    pathspecs: List[str],
    scope: str = "committed",
    ignores: Sequence["re.Pattern[str]"] = (),
) -> Optional[Tuple[dict, "Counter[str]"]]:
    """Return ({file: {new-file line numbers added}}, deleted-line multiset)
    vs the merge-base of base_ref and HEAD, or None if the diff could not be
    computed.

    ``scope`` is ``"committed"`` (diff the merge base against ``HEAD`` --
    CI's own behavior) or ``"worktree"`` (diff the merge base against the
    working tree and index, so an added-but-uncommitted line is examined
    too, the default when the tree carries a change). Either way the merge
    base of ``base_ref`` and ``HEAD`` is resolved once via ``_merge_base``,
    so both scopes share the same anchor and a stale ``base_ref`` cannot
    widen the diff.

    Only the *scope of what counts as added* changes between the two --
    line *content* is always read afterward from the current working tree
    (see ``find_violations``), never from ``HEAD``. That is harmless for
    ``"committed"`` on a clean tree (the two agree), but forcing
    ``"committed"`` on a dirty tree -- via an explicit ``NLB_SCOPE=committed``
    override -- reintroduces the desync this scope machinery exists to fix:
    a line number computed against ``HEAD`` can point at different content
    in the now-edited working tree. The override is meant for reproducing
    exactly what CI would see, which presumes a clean tree; it is not a way
    to selectively ignore uncommitted changes while other uncommitted edits
    are present.

    The deleted-contents set feeds the moved-content exemption (gha#684): an
    added line whose text, up to its indent, was also deleted somewhere in the
    same diff is relocated content rather than new writing. Collecting it here costs no
    extra git call, and keying the exemption on the diff's own deletions --
    rather than on membership anywhere in the base tree -- is what stops a
    genuinely new line that happens to duplicate untouched base content from
    being silently exempted. It is a multiset, not a set: N deletions of a
    text exempt at most N additions of it, so one deletion cannot launder
    unlimited duplicates (gha#700 round 2). A line deleted from a file
    ``ignores`` covers is not collected: that file was never checked, so its
    lines have no earlier pass for a new line elsewhere to inherit
    (gha#1927).
    """
    merge_base = _merge_base(base_ref)
    if merge_base is None:
        return None
    if scope == "worktree":
        # A single ref with no `--cached`/second ref compares that commit
        # directly to the working tree, folding staged and unstaged changes
        # into one diff -- exactly the population an uncommitted local run
        # needs. A brand-new untracked file still will not appear here:
        # plain `git diff` never shows untracked content (see the module
        # docstring's disclosed limitation).
        diff_args = ["diff", "--unified=0", "--no-color", merge_base, "--", *pathspecs]
    else:
        diff_args = ["diff", "--unified=0", "--no-color", f"{merge_base}..HEAD", "--", *pathspecs]
    diff = _run_git(diff_args)
    if diff is None:
        return None
    result: dict = {}
    deleted: "Counter[str]" = Counter()
    cur_path: Optional[str] = None
    old_ignored = False
    new_lineno = 0
    # Header lines (`--- a/f`, `+++ b/f`) appear only between a `diff` line
    # and that file's first `@@` hunk header, so header-vs-body is decided by
    # position, never by sniffing the line's own prefix: inside a hunk,
    # `--- x` is a deleted line whose content starts with `--`, and `+++ x`
    # an added line whose content starts with `++` (gha#700 round 2).
    in_hunk = False
    for raw in diff.splitlines():
        if raw.startswith("diff "):
            in_hunk = False
            continue
        if not in_hunk and raw.startswith("--- "):
            source = diffscope.unquote_git_path(raw[4:].rstrip("\t"))
            old_ignored = diffscope.ignored(source[2:], ignores)
            continue
        if not in_hunk and raw.startswith("+++ "):
            # git ends the header with a tab when the name holds a space,
            # and C-quotes a name holding a quote, backslash or tab, so the
            # target is trimmed and decoded before the b/ prefix is dropped
            # (gha#1927).
            target = diffscope.unquote_git_path(raw[4:].rstrip("\t"))
            cur_path = None if target == "/dev/null" else target[2:]
            if cur_path is not None:
                result.setdefault(cur_path, set())
            continue
        if raw.startswith("@@"):
            in_hunk = True
            m = _HUNK_RE.match(raw)
            new_lineno = int(m.group(1)) if m else 0
            continue
        if not in_hunk:
            continue
        if raw.startswith("-"):
            if not old_ignored:
                deleted[raw[1:].lstrip()] += 1
            continue
        if raw.startswith("+"):
            if cur_path is not None:
                result[cur_path].add(new_lineno)
            new_lineno += 1
    return result, deleted


class Violation(NamedTuple):
    """One flagged line. ``reason`` names which check flagged it."""

    path: str
    line: int
    preview: str
    reason: str


# The clause message hedges on purpose: the check finds a mid-line semicolon
# past the length gate, and infers a clause boundary from it without parsing
# (see ``has_late_semicolon``). Stating the inference as fact would misreport
# the cases it does not distinguish, such as a semicolon-delimited list.
_REASON_MESSAGES = {
    "sentence": "Line packs more than one sentence",
    "clause": "Long line with a mid-line semicolon; consider a break after the clause",
    "table-cell": (
        "Table cell packs more than one sentence or clause, and a pipe-table"
        " row cannot take a line break; keep the cell short and move its"
        " prose out of the table"
    ),
    "clause-marker": (
        "Line carries on past a word that opens a clause (such as 'because',"
        " 'when' or ', so'); consider a break before that word"
    ),
}

# Reasons that stay warnings even when ``fail`` is true (gha#2203).
_WARN_ONLY_REASONS = frozenset({"clause-marker"})


def find_violations(
    base_ref: str,
    globs: List[str],
    ignores: List["re.Pattern[str]"],
    clause_breaks: bool = _DEFAULT_CLAUSE_BREAKS,
    clause_min_length: int = _DEFAULT_CLAUSE_MIN_LENGTH,
    scope_mode: str = "auto",
    table_cells_check: bool = _DEFAULT_TABLE_CELLS,
    marker_min_before: Optional[int] = None,
) -> Tuple[List[Violation], bool]:
    """Return (violations, skipped). violations is empty and skipped is True
    whenever there's no diff to check against -- either base_ref was never
    given (e.g. a push run with no PR to diff against), or a base_ref was
    given but the diff could not be computed (e.g. a shallow clone). Unlike
    check-phi, there is no whole-tree fallback: this check's entire purpose
    is to avoid ever reflagging a corpus's pre-existing long lines, so a
    whole-tree scan here would defeat the point, not just be less precise.

    ``scope_mode`` is ``"auto"`` (widen to the working tree when it carries
    changes to a matched file, else committed-only), ``"worktree"``
    (always widen), or ``"committed"`` (never widen, even when the tree is
    dirty -- CI's own behavior, forced).

    ``marker_min_before`` turns the clause-marker check on for prose lines
    (never table cells, which cannot take a break); None leaves it off.
    """
    if not base_ref:
        return [], True
    if scope_mode == "worktree":
        scope_kind = "worktree"
    elif scope_mode == "committed":
        scope_kind = "committed"
    else:
        scope_kind = "worktree" if _has_uncommitted_changes(globs, ignores) else "committed"
    scoped = _added_line_numbers(base_ref, globs, scope_kind, ignores)
    if scoped is None:
        return [], True
    scope, deleted_contents = scoped
    print(f"Checking for missing semantic line breaks (lines added since {base_ref[:12]})\n")

    untracked = _untracked_matches(globs, ignores)
    if untracked:
        print(
            f"::warning::{len(untracked)} untracked file(s) match the glob "
            "but are not examined (git diff cannot see untracked content; "
            "run `git add` to include them): " + ", ".join(untracked)
        )

    violations: List[Violation] = []
    exempted_moves = 0
    examined_lines = 0
    examined_files = 0
    for rel_path in sorted(scope):
        if diffscope.ignored(rel_path, ignores):
            continue
        path = Path(rel_path)
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        lines = text.split("\n")
        tables: Set[int] = set()
        prose = prose_line_numbers(text, tables)
        if table_cells_check:
            prose = prose | tables
        target_lines = scope[rel_path] & prose
        # Only count a file toward the reported search space when it
        # actually contributed an examined line -- a file whose added
        # lines are all non-prose (a heading, a table row) would otherwise
        # print "0 added line(s) across 1 file(s)", which reads like the
        # zero-examined bug this whole feature exists to make visible.
        if target_lines:
            examined_files += 1
            examined_lines += len(target_lines)

        for line_no in sorted(target_lines):
            if line_no < 1 or line_no > len(lines):
                continue
            raw = lines[line_no - 1]
            if line_no in tables:
                content = raw.strip()
                reason = table_cell_reason(raw, clause_breaks, clause_min_length)
            else:
                content = line_content(raw)
                reason = classify_line(
                    content, clause_breaks, clause_min_length, marker_min_before
                )
            if reason is not None:
                preview = content if len(content) <= 80 else content[:77] + "..."
                # Moved-content exemption (gha#684): an added line whose
                # text was also deleted somewhere in this same diff is
                # relocated rather than new, so it keeps whatever
                # grandfathering it had. Keyed on the diff's own deletions,
                # never on mere membership in the base tree, so a new line
                # that happens to duplicate untouched base content still
                # flags. The pairing is diff-wide rather than per file-pair,
                # and that is an accepted tradeoff: a deletion in one file
                # exempting an identical addition in another is exactly what
                # a split looks like, and even in the coincidental case the
                # corpus's count of violating lines does not increase.
                # The indent is left out: a list item that becomes a section
                # loses it, and packs no more sentences than before (gha#3175).
                if deleted_contents[raw.lstrip()] > 0:
                    deleted_contents[raw.lstrip()] -= 1
                    exempted_moves += 1
                    continue
                violations.append(Violation(rel_path, line_no, preview, reason))
    scope_label = "committed" if scope_kind == "committed" else "working tree"
    print(
        f"Examined {examined_lines} added line(s) across {examined_files} "
        f"file(s) (scope: {scope_label})."
    )
    if exempted_moves:
        print(
            f"Note: {exempted_moves} added line(s) also appear among this "
            "diff's deleted lines (moved, not new) and were not reported."
        )
    return violations, False


# ── GitLab report ────────────────────────────────────────────────────────

def write_codequality_report(
    violations: List[Violation], report_path: str, blocks=lambda violation: True
) -> None:
    """Write ``violations`` as a GitLab Code Quality report (a JSON array).

    GitLab tells findings apart by fingerprint, so it is built from the
    file, the rule and the text, plus a count for repeats of the same text.
    A finding ``blocks`` rejects gets the lower ``info`` severity.
    """
    seen: "Counter[str]" = Counter()
    report = []
    for v in violations:
        key = "\0".join((v.path, v.reason, v.preview))
        seen[key] += 1
        report.append({
            "description": f"{_REASON_MESSAGES[v.reason]}: {v.preview}",
            "check_name": f"semantic-line-breaks/{v.reason}",
            "fingerprint": hashlib.sha256(
                f"{key}\0{seen[key]}".encode("utf-8", "surrogateescape")).hexdigest(),
            "severity": "minor" if blocks(v) else "info",
            "location": {"path": v.path, "lines": {"begin": v.line}},
        })
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


# ── Main ─────────────────────────────────────────────────────────────────

def _env_flag(name: str, default: bool) -> bool:
    """Read a boolean env var, falling back to ``default`` when unset/empty.

    An unrecognized value warns and falls back to ``default`` rather than
    silently defaulting to false.
    """
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw not in ("true", "false"):
        print(
            f"::warning::{name}={raw!r} is not 'true' or 'false'; "
            f"using default ({default})."
        )
        return default
    return raw == "true"


def _env_int(name: str, default: int) -> int:
    """Read an int env var, falling back to ``default`` when unset or invalid.

    A negative length gate is invalid rather than merely unusual: it would
    admit every line, so it is treated the same as unparseable input.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        print(f"::warning::{name}={raw!r} is not an integer; using {default} instead.")
        return default
    if value < 0:
        print(f"::warning::{name}={raw!r} is negative; using {default} instead.")
        return default
    return value


_SCOPE_CHOICES = ("auto", "worktree", "committed")


def _env_choice(name: str, default: str, choices: Tuple[str, ...]) -> str:
    """Read a string env var restricted to ``choices`` (case-insensitive).

    Falls back to ``default`` when unset, empty, or not a recognized choice,
    warning in the last case the same way ``_env_flag``/``_env_int`` do.
    """
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw not in choices:
        print(
            f"::warning::{name}={raw!r} is not one of {choices}; "
            f"using default ({default!r})."
        )
        return default
    return raw


def _apply_flags(argv: Sequence[str]) -> None:
    """Set the ``NLB_*`` variable behind each command-line flag given.

    A flag wins over the variable it mirrors, and one not given leaves the
    variable alone.
    """
    parser = argparse.ArgumentParser(
        description="Flag added Markdown lines that lack a semantic line break. "
        "Each option overrides the NLB_* variable of the same name.",
        allow_abbrev=False,
    )
    parser.add_argument("--base-ref", help="git ref to diff against")
    parser.add_argument("--globs", help="space-separated git pathspecs")
    parser.add_argument("--paths-ignore", help="comma- or newline-separated globs to skip")
    parser.add_argument("--clause-min-length", type=int, metavar="N")
    parser.add_argument("--clause-marker-min-before", type=int, metavar="N")
    parser.add_argument("--scope", choices=_SCOPE_CHOICES)
    parser.add_argument("--codequality-report", metavar="PATH",
                        help="write a GitLab Code Quality JSON report here")
    for name in ("fail", "clause-breaks", "clause-markers", "table-cells"):
        dest = name.replace("-", "_")
        parser.add_argument(f"--{name}", dest=dest, action="store_const", const="true")
        parser.add_argument(f"--no-{name}", dest=dest, action="store_const", const="false")
    args = parser.parse_args(argv)
    for name in ("clause_min_length", "clause_marker_min_before"):
        if (getattr(args, name) or 0) < 0:
            parser.error(f"--{name.replace('_', '-')} must not be negative")
    for dest, value in vars(args).items():
        if value is not None:
            os.environ[f"NLB_{dest.upper()}"] = str(value)


def main(argv: Sequence[str] = ()) -> int:
    _apply_flags(argv)
    base_ref = os.environ.get("NLB_BASE_REF", "").strip()
    globs = os.environ.get("NLB_GLOBS", "*.md").split() or ["*.md"]
    ignore = diffscope.compile_ignores(diffscope.split_list(os.environ.get("NLB_PATHS_IGNORE", "")))
    fail = _env_flag("NLB_FAIL", default=_DEFAULT_FAIL)
    clause_breaks = _env_flag("NLB_CLAUSE_BREAKS", _DEFAULT_CLAUSE_BREAKS)
    clause_min_length = _env_int("NLB_CLAUSE_MIN_LENGTH", _DEFAULT_CLAUSE_MIN_LENGTH)
    scope_mode = _env_choice("NLB_SCOPE", "auto", _SCOPE_CHOICES)
    table_cells_check = _env_flag("NLB_TABLE_CELLS", _DEFAULT_TABLE_CELLS)
    marker_min_before = None
    if _env_flag("NLB_CLAUSE_MARKERS", _DEFAULT_CLAUSE_MARKERS):
        marker_min_before = _env_int(
            "NLB_CLAUSE_MARKER_MIN_BEFORE", _DEFAULT_CLAUSE_MARKER_MIN_BEFORE
        )

    violations, skipped = find_violations(
        base_ref, globs, ignore, clause_breaks, clause_min_length, scope_mode,
        table_cells_check, marker_min_before,
    )

    def blocks(violation: Violation) -> bool:
        return fail and violation.reason not in _WARN_ONLY_REASONS

    report_path = os.environ.get("NLB_CODEQUALITY_REPORT", "").strip()
    if report_path:
        write_codequality_report(violations, report_path, blocks)

    if skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        # With no base-ref (a push run) the skip is expected, so it is not an annotation.
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the new-line-breaks check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag pre-existing long lines)."
        )
        return 0

    if not violations:
        print("No lines missing semantic breaks.")
        return 0

    blocking = 0
    for violation in violations:
        blocking += blocks(violation)
        severity = "error" if blocks(violation) else "warning"
        print(f"::{severity} file={diffscope.escape_property(violation.path)},line={violation.line}::"
              f"{_REASON_MESSAGES[violation.reason]}: {violation.preview}")

    print(
        f"\n{len(violations)} line(s) need a semantic break. "
        f"Consider a semantic-break pass (one clause/sentence per line)."
    )
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
