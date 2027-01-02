#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Flag a technical term whose first use in a passage is not linked to its definition.

The rule this enforces (Ezra, 2026-10-16; ai-config#4553, psw#223, psw#227): every
technical term is hyperlinked to its formal definition the first time it appears
in each div, or in the prose outside divs between one heading and the next
(gha#1283), and a term with no formal
definition gets one (gha#1078).

Which words are terms: the check learns them from the corpus itself.
1. Each `::: {#def-...}` div contributes its title (any heading inside it) and its
   bold terms, with parenthetical aliases ("also called" glosses) split out.
2. Each link whose target ends in `#def-...`, or is the short form `@site:def-...`,
   contributes its link text, so a term
   defined on another site (`[risk](https://example.com/ch.html#def-risk)`) is known once
   anyone links it. Only the text before a comma or a semicolon is the term, and a
   parenthetical counts only as an acronym: "[The power set, in the course notes](...)"
   teaches "power set" (gha#2392).
3. `--terms-file` adds terms by hand, one per line.
4. `--terms-dirs` names directories (space-separated) of prerequisite sites, such as
   checkouts of mds, pds and sds. Their `.qmd` files are read for the same def-div
   titles and bold terms, so a term defined there is known here, and its first use
   in each div must be linked (gha#1462). Those directories are never scanned for
   findings.
5. `--phrases-dirs` names directories of sites whose one-word terms are ordinary English
   here, such as lads, where "mean" is the mean of a vector's entries. Only their terms of
   two or more words are learned, without one that stops at a preposition because its
   title went on in math, as "matrix of $A$" does (gha#2397), or that opens with a
   function word, as the link text "on average" does (gha#3259).

Findings:
- `unlinked-first-use`: the first occurrence of a known term in a passage is plain
  text, not inside a link or an `@def-...` cross-reference. The term's own def div
  is skipped, and so is any other passage in a div of a file that holds that def div.
- `unlinked-first-use-in-touched-div`: the same on a line the diff does not add, with
  `--touched-divs true`, when the diff adds another line of the same div, or of the
  same section outside divs (gha#1991).
- `partial-link`: a link covers only part of a longer defined phrase, such as
  "logistic [regression](#def-regression)" when "logistic regression" is defined.
  The whole phrase is the link (Ezra, 2026-10-24, lds#1375; gha#1219).
  A link whose text is part of its target's title also fires when the next word,
  or the word before it, is another title word: "[marginal] density" (gha#1787),
  and "10-fold [cross-validation]" for "$k$-fold cross-validation", where a count
  stands in for the title's symbol (Ezra, 2026-11-26).
- `trailing-crossref`: the first occurrence is followed by `(@def-...)`, as in
  "affine map (@def-affine-map)". The term itself is the link (Ezra, 2026-11-02
  and 2026-11-23); this form was counted as linked before.
- `unlinked-macro`: the first use of a macro in a file, when a prerequisite site in
  `--terms-dirs` defines the macro and the file links that definition nowhere, such as
  `\\aug{x}` with no link to mds's `#def-augmented-vector` (gha#2141). A macro is learned
  when it and its arguments are the whole left side of the first display, before
  `\\eqdef` or `:=`, of exactly one `#def-` div there. TeX's own commands, and a macro this
  repository defines too, are not learned, and a `\\name` line in the allow file leaves
  one out. Reported only with `--macros true`.
- `canonical-for-alias`: a link to a definition's main id whose text names an alias id of
  the same div, such as "[natural numbers](#def-nonnegative-integers)" when that div has
  `aliases="def-natural-numbers"` (gha#2581). Link the alias id. It never fails the check.
- `kind-only-link`: a link whose text is only the name of a kind of object, "estimate",
  "estimator", "probability" or "model", and whose target defines a narrower term, as in
  "[model](#def-logistic-regression)" (gha#3360). Write that term in the link. A
  link to the definition of the kind itself is not reported. It never fails the check.
- `no-definition`: a bold term in a passage that is not a def div, and that
  matches no known term, so it is introduced as technical with no definition
  anywhere in the corpus. Give it a `#def-` div. A recall div (`::: {.recall}`)
  restates a definition made elsewhere, so it is not asked for there (gha#3339).

- `stale-allow`: a `check-term-links: allow` pragma on an added line that suppresses
  no finding. Delete it (gha#1771).
- `bare-allow`: an opt-out pragma on an added line with no reason. Write
  `<!-- check-term-links: allow: why this line is exempt -->` (gha#1772).
- `undefined-phrase`: an opt-out pragma on an added line whose reason is "part of the
  phrase X", when no definition covers X. If X is a technical term, the pragma hides
  that it has no definition: define X, or make it an alias, and link it. If X is
  ordinary English, list it in the allow file and delete the pragma (gha#3015).

Skipped: code fences and spans, math, HTML comments, YAML front matter, include
shortcodes, headings, images, and the `(...)` of a link.

Opt-outs: `<!-- check-term-links: allow: reason -->` on a line skips that line
(a pragma with no reason still skips it but is reported as `bare-allow`);
`<!-- check-term-links: ignore-file -->` skips a file; `--allow-file` names terms
that are ordinary English in this corpus.

Scope: only a finding on a line a diff adds is reported (`--base-ref`, `--diff`),
or, for first uses with `--touched-divs true`, in a div or section it adds a line to,
so adopting the check does not reflag the corpus. An added line whose exact text
the same diff also deletes is moved, not new, so splitting a file reflags nothing;
so is a line, ignoring indentation and a list marker, that an unchanged line of
another file in the same directory holds, for a split that keeps the original.
`--whole-tree` reports every
finding, to measure a corpus. With no base and no `--whole-tree`, the check
skips with a warning rather than widening to the whole tree.
"""

import argparse
import importlib.util
import itertools
import os
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
DEFAULT_PATHS_IGNORE = ""
# Deleting the flagged word quiets this check and loses the term (Ezra, 2026-11-20).
KEEP_TERM = (
    "Never delete or replace the term to quiet this check; "
    "if no definition exists, write one and link to it."
)

# A code fence, also inside a blockquote (`> ```` `), which CommonMark allows (gha#1905).
# Each quote marker is one ">" and the spaces after it; no two parts can match the same
# character, so the pattern cannot backtrack exponentially.
FENCE_RE = re.compile(r"^(?P<quote>[ \t]*(?:>[ \t]*)*)(?P<fence>`{3,}|~{3,})")
QUOTE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]*)*")
DIV_OPEN_RE = re.compile(r"^(?P<fence>:{3,})\s*(?P<attrs>\{[^}]*\}|\S.*)?$")
DIV_CLOSE_RE = re.compile(r"^(?P<fence>:{3,})\s*$")
DEF_ID_RE = re.compile(r"#(?P<id>def-[A-Za-z0-9_-]+)")
# What a link to a definition ends in: `#def-x`, or the short form `@site:def-x`
# that qwx's cross-site-xrefs.lua turns into an address (gha#2764).
DEF_TARGET_RE = re.compile(r"(?:#|@[a-z][a-z0-9]*:)(def-[A-Za-z0-9_-]+)$")
PANEL_TABSET_RE = re.compile(r"(?<![\w-])\.panel-tabset(?![\w-])")
HEADING_RE = re.compile(r"^#{1,6}\s+(?P<title>.+?)\s*(?:\{[^}]*\})?\s*$")
# A setext heading's underline (at most three spaces of indentation), and a list item,
# whose next-line `---` is a thematic break rather than an underline.
SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
FILE_OPT_OUT_RE = re.compile(r"<!--\s*check-term-links:\s*ignore-file(?:\s*:.*?)?\s*-->", re.I)
LINE_OPT_OUT_RE = re.compile(
    r"<!--\s*check-term-links:\s*(?:allow|ignore)(?:\s*:(?:(?!-->).)*)?\s*-->", re.I
)
# The same pragma with nothing after `allow`: it gives no reason (gha#1772).
BARE_OPT_OUT_RE = re.compile(r"<!--\s*check-term-links:\s*(?:allow|ignore)(?:\s*:)?\s*-->", re.I)
# A pragma whose reason names a longer phrase that holds the flagged word (gha#3015).
PHRASE_OPT_OUT_RE = re.compile(
    r"<!--\s*check-term-links:\s*(?:allow|ignore)\s*:(?:(?!-->).)*?\bpart\s+of\s+the\s+phrase\s+"
    r"(?P<phrase>(?:(?!-->)[^,;.:()])+)", re.I
)
# Where the phrase ends when the reason goes on, unless the whole text is a known term.
PHRASE_END_RE = re.compile(r"\s+(?:and|or|which|that|not|here)\b|\s+-", re.I)

DISPLAY_MATH_RE = re.compile(r"\$\$.*?\$\$", re.S)
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?!\s)(?:[^$\\\n]|\\.)+?(?<!\s)\$(?![\d$])")
# `INLINE_MATH_RE` over a line whose code spans are held as `HELD`, not blanked (gha#1143).
# Inline R prints a number, so a `$` right before held code may be a currency
# dollar, as knitr's `$12` is: pandoc never closes math at a `$` followed by a digit.
# A span that opens on held code (`$`r fee` ...`) therefore does not close before held
# code either, while a span that opens on anything else (`$x$` then `` `r y` ``) may.
HELD = "\0"
HELD_INLINE_MATH_RE = re.compile(
    r"(?<![\\$])\$(?:"
    r"(?![\s\0])(?:[^$\\\n]|\\.)+?(?<!\s)\$(?![\d$])"
    r"|(?=\0)(?:[^$\\\n]|\\.)+?(?<!\s)\$(?![\d$\0])"
    r")"
)
# What held code inside inline math becomes: not a space, so the math still
# matches `INLINE_MATH_RE` in `mask_inline`, which then blanks it.
HELD_IN_MATH = "0"
SHORTCODE_RE = re.compile(r"\{\{<.*?>\}\}", re.S)
IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)(?:\{[^}]*\})?")
ATTR_RE = re.compile(r"\{[^{}\n]*\}")
# The attributes straight after an image or a link, which may run over several lines
# and hold braces inside quotes (a long `fig-alt`). A blank line ends them, as in Pandoc.
ATTR_BLOCK_RE = re.compile(
    r"(?<=[\])])\{(?:"
    r"[^{}\"'\n]"
    r"|\n(?![ \t]*\n)"
    r"|\"(?:[^\"\\\n]|\\.|\n(?![ \t]*\n))*\""
    r"|'(?:[^'\\\n]|\\.|\n(?![ \t]*\n))*'"
    r")*\}"
)
CITATION_RE = re.compile(r"\[[^\[\]]*@[^\[\]]*\]")
# A bare URL, not the target of a `[text](url)` link, which the scan blanks after it finds the links.
URL_RE = re.compile(r"<https?://[^>]+>|(?<![(\[])https?://[^\s)]+")
LINK_TARGET_RE = re.compile(r"(?<=\])(?:\([^)]*\)|\[[^\]]*\])")
# [text](url) and [text][ref]; group "text" is what a reader clicks.
LINK_RE = re.compile(r"\[(?P<text>[^\[\]]+)\](?:\((?P<url>[^)\s]*)[^)]*\)|\[[^\]]*\])")
CROSSREF_RE = re.compile(r"@(?:def|thm|lem|cor|prp|cnj|exm|rem|sec)-[A-Za-z0-9_-]+")
FOLLOWING_CROSSREF_RE = re.compile(r"(?:\*\*|__)?\s*\(\s*@def-[A-Za-z0-9_-]+\s*\)")
BOLD_RE =re.compile(r"\*\*(?P<term>[^*\n]+?)\*\*|__(?P<term2>[^_\n]+?)__")

COMMON_LABELS = frozenset({
    "note", "warning", "caution", "tip", "important", "example", "remark",
    "definition", "step", "case", "proof", "solution", "answer", "question",
    "summary", "recap", "prerequisite", "prerequisites", "todo", "fixme",
    "exercise", "hint", "why", "how", "what", "when", "where", "goal",
    "source", "sources", "reference", "references",
})
# Bold used for emphasis on a function word, which no definition div would cover.
EMPHASIS_WORDS = frozenset({
    "not", "once", "and", "or", "if", "then", "all", "any", "each", "every", "only",
    "both", "either", "neither", "never", "always", "must", "cannot", "can", "does",
    "same", "different", "before", "after", "twice", "exactly", "nothing", "none",
    "before", "without", "with", "than", "more", "less", "most", "least", "one",
    "two", "three", "first", "second", "third", "last", "next", "also", "too",
})
# Words that are never a term to link, however a prerequisite site tags them
# (gha#1488): logic definitions carry aliases such as "and" and "not", and
# `#def-` links wrap words such as "number".  A project adds more through
# `allow-file`.
FUNCTION_WORDS = frozenset({
    "the", "an", "and", "but", "nor", "for", "yet", "not", "that", "this", "these",
    "those", "there", "here", "when", "where", "while", "which", "who", "whom",
    "what", "why", "how", "from", "into", "onto", "upon", "over", "under", "than",
    "such", "some", "other", "another", "are", "was", "were", "been", "being", "has",
    "have", "had", "did", "will", "would", "should", "could", "may", "might", "its",
    "their", "them", "they", "our", "you", "your", "his", "her", "she", "also", "just",
    # Connectives and task verbs that a prerequisite site may tag as an alias (gha#1498).
    "therefore", "thus", "hence", "because", "since", "so", "let", "compute", "computes",
    "computed", "computing", "use", "uses", "used", "using", "given", "gives", "give",
})
GENERIC_NOUNS = frozenset({
    "number", "numbers", "value", "values",
    # A site may tag these as short names for a matrix product or matrix equality, but
    # "the product $ab$" is arithmetic (gha#2238).
    "product", "products", "equal", "equals",
})
# Phrases with their own meaning, whose first word alone is a term of another topic:
# "data" is a data set in statistics, and "function" is a map in mathematics (gha#2492).
# A project adds more by listing the whole phrase in `allow-file`.
COMPOUNDS = frozenset({
    "data frame", "data type", "data structure",
    "function call", "function body", "function signature", "function definition",
})
# Short words that sit before a link without belonging to its term ("the class of
# [variance](#def-variance)"), beyond FUNCTION_WORDS.
PREPOSITIONS = frozenset({
    "a", "of", "in", "on", "at", "by", "to", "as", "or", "is", "be", "with", "per", "via",
})
# Words that cannot open or close a phrase learned from ``--phrases-dirs``. "about" and
# "every" are only here, since a link before them can still stop short of its term.
PHRASE_EDGE_WORDS = FUNCTION_WORDS | PREPOSITIONS | {"about", "every"}
# Counts that replace a title's symbol in front of its word ("ten-fold" for "$k$-fold").
NUMBER_WORDS = frozenset({
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "twenty", "thirty", "forty", "fifty", "hundred", "n", "k",
})
# The token right before a link: letters, digits and hyphens, after blanked math
# ("$K$-fold" reads "   -fold"), separated from the link by spaces only.
PRECEDING_TOKEN_RE = re.compile(r"(?<![\w\-])(?P<tok>[\w\-]+)[ \t]+\Z")
# Ordinary English words that a link to a `#def-` anchor often wraps inside a sentence
# ("a [linear](...) map").  As a one-word term learned only from such a link they flag
# every ordinary use, so they count as terms only when a def-div title or bold term
# names them (gha#1773).
LINK_ONLY_COMMON_WORDS = frozenset({
    "even", "exists", "approximate", "ranges", "labels", "uniform", "sum", "average",
    "memory", "linear", "random", "negative", "positive", "steps", "length", "function",
    "term", "terms", "mean", "fit", "fits", "set", "sets", "input", "inputs", "output",
    "outputs", "direction", "square", "score", "weight", "weights", "class", "cost",
    "costs", "loss", "filter", "constant", "deep", "diagonal", "identity", "binary",
    "fraction", "degrees", "gates", "model", "models", "estimate", "feature", "features",
    "correct", "size", "sizes", "image", "images", "largest", "smallest",
})
LINK_ASIDE_RE = re.compile(r"\(([^)]*)\)")
CAPITAL_ACRONYM_RE = re.compile(r"[\w-]*[A-Z][\w-]*[A-Z][\w-]*(?:\s\w+)?")  # "MSE", "k-NN", "ROC curve"
LEADING_ARTICLE_RE =re.compile(r"^(?:the|a|an)\s+", re.I)
DIV_ALIASES_RE = re.compile(r"""\baliases=(["'])(?P<ids>[^"']*)\1""")
TITLE_END_RE = re.compile(r"[,;(]|\b(?:or|also called|known as)\b")
MIN_TERM_LEN = 3
MAX_TERM_WORDS = 5
# Rules that are always a warning, whatever `--fail` says.
WARN_ONLY_RULES = frozenset({"canonical-for-alias", "kind-only-link"})
# The kinds of object that a link must name in full (psw: say which estimate, probability,
# or model you mean). "Definition" is left out: "([definition](#def-x))" says what it links.
KIND_NOUNS = frozenset({"estimate", "estimator", "probability", "model"})
# The fuller names of a kind itself: "[model](#def-statistical-model)" explains the noun.
KIND_NAMES = KIND_NOUNS | {"statistical model", "probability measure", "probability function"}
DETERMINER_RE = re.compile(r"^(?:an?|the|this|that|these|those|its|our|each|every)\s+", re.I)


@dataclass(frozen=True)
class Finding:
    file: Path
    line: int
    rule: str
    term: str
    message: str


@dataclass
class Passage:
    """Consecutive prose lines; the passages with one `scope` share their first uses."""

    div_id: Optional[str]
    in_div: bool
    lines: List[Tuple[int, str]]  # (1-based line number, masked text)
    attrs: str = ""  # the attributes of every div the passage sits in
    section: int = 0  # headings outside divs above the passage; prose outside divs shares one scope per section
    div_no: int = 0  # the innermost open div, numbered in file order; 0 outside divs
    scope: Tuple[int, int] = (0, 0)  # (div, tab in it), or (0, section) outside divs
    outer: Tuple[Tuple[int, int], ...] = ()  # for a tab, the scopes a reader has read around it
    in_recall: bool = False  # the passage sits in a recall div, at any depth

    @property
    def scope_name(self) -> str:
        """What a message calls the scope."""
        if not self.in_div:
            return "section"
        return "tab" if self.scope[1] and not self.outer else "div"


# A div that carries its own argument: an exercise, a solution, a result or a proof reads on its own,
# so a term it uses is linked in it even when its file also holds the term's definition (gha#1316, gha#1539).
WORKED_DIV_RE = re.compile(
    r"#(?:exm|exr|sol|thm|lem|cor|prp|cnj|prf|rem(?!-source))-|\.(?:sol|solution|proof|exercise)\b"
)


def is_worked_div(attrs: str) -> bool:
    """True for an exercise, solution, result, proof or remark div, not a source callout."""
    return WORKED_DIV_RE.search(attrs) is not None


def term_key(term: str) -> str:
    """Normalize a term for lookup: lowercase, articles dropped, runs of space and hyphen folded."""
    t = LEADING_ARTICLE_RE.sub("", term.strip().strip("*_\"'“”‘’").strip())
    t = re.sub(r"[\s\-\u2010-\u2015]+", " ", t).lower()
    return t


def plural_forms(word: str) -> Set[str]:
    """The singular `word` and the plural and possessive forms a reader meets (gha#1630).

    Covers regular `s`/`es`, `y` -> `ies` (entropy, entropies), `ix`/`ex` -> `ices`
    (matrix, matrices), `is` -> `es` (hypothesis, hypotheses), `um`/`on` -> `a`
    (maximum, maxima; criterion, criteria) and `f`/`fe` -> `ves` (half, halves).
    """
    forms = {word, word + "s", word + "es"}
    if word.endswith("y") and len(word) > 2 and word[-2] not in "aeiou":
        forms.add(word[:-1] + "ies")
    if word.endswith(("ix", "ex")):
        forms.add(word[:-2] + "ices")
    if word.endswith("is"):
        forms.add(word[:-2] + "es")
    if word.endswith(("um", "on")):
        forms.add(word[:-2] + "a")
    if word.endswith("fe"):
        forms.add(word[:-2] + "ves")
    elif word.endswith("f"):
        forms.add(word[:-1] + "ves")
    return forms


def singular_candidates(word: str) -> List[str]:
    """Every singular `word` could be the plural of, for a dictionary lookup."""
    out = [word]
    if word.endswith("ies"):
        out.append(word[:-3] + "y")
    if word.endswith("ices"):
        out += [word[:-4] + "ix", word[:-4] + "ex"]
    if word.endswith("ves"):
        out += [word[:-3] + "f", word[:-3] + "fe"]
    if word.endswith("es"):
        out += [word[:-2], word[:-2] + "is"]
    if word.endswith("a"):
        out += [word[:-1] + "um", word[:-1] + "on"]
    if word.endswith("s"):
        out.append(word[:-1])
    return out


def lookup(text: str, terms: Dict[str, Set[str]]) -> Optional[str]:
    """The key of the known term `text` names, allowing an inflected last word, or None."""
    key = term_key(text)
    head, _, last = key.rpartition(" ")
    # The singular wins over a plural that a link text also made a term, so a
    # linked "probability" covers "probabilities" in the same div.
    for cand in [*singular_candidates(last)[1:], last]:
        full = f"{head} {cand}" if head else cand
        if full in terms:
            return full
    return None


def verb_stem(word: str) -> str:
    """A rough stem that "estimate", "estimated" and "estimating" share."""
    return re.sub(r"(?:e|ed|ing)$", "", word) if len(word) > 5 else word


def is_inflection_of_met(key: str, terms: Dict[str, Set[str]], met: Set[str]) -> bool:
    """True when `met` holds another inflection of `key` with the same definition (gha#2238).

    The definition ids must agree, so "weighted" of a weighted mean is not "weight".
    """
    head, _, last = key.rpartition(" ")
    for other in met:
        other_head, _, other_last = other.rpartition(" ")
        if (other_head == head and verb_stem(other_last) == verb_stem(last)
                and terms.get(other, set()) & terms[key]):
            return True
    return False


def is_allowed_out(key: str, allowed_out: Set[str]) -> bool:
    """Whether the allow file names this term in the singular or the plural (gha#1928)."""
    head, space, last = key.rpartition(" ")
    forms = plural_forms(last).union(singular_candidates(last))
    return any(head + space + form in allowed_out for form in forms)


BLOCK_LABEL_BEFORE_RE = re.compile(r"(?:^|\n)[ \t>]*[*_]*\Z")
BLOCK_LABEL_AFTER_RE = re.compile(r"[*_]*(?:[.:]|[ \t]*(?:\n|\Z))")


def is_block_label(prose: str, start: int, end: int) -> bool:
    """Whether the word at `start:end` opens its line and ends in "." or ":", as a block label does."""
    return (BLOCK_LABEL_BEFORE_RE.search(prose[:start]) is not None
            and BLOCK_LABEL_AFTER_RE.match(prose, end) is not None)


def usable_term(term: str, allowed_out: Set[str], allow_labels: bool = False) -> bool:
    """Whether `term` can be a term; `allow_labels` admits a COMMON_LABELS word a def div names (gha#3241)."""
    key = term_key(term)
    if len(key) < MIN_TERM_LEN or len(key.split()) > MAX_TERM_WORDS:
        return False
    if key in COMMON_LABELS and not allow_labels:
        return False
    if key in FUNCTION_WORDS or key in EMPHASIS_WORDS:
        return False
    if key in GENERIC_NOUNS or is_allowed_out(key, allowed_out):
        return False
    # Words only: a term with math, a colon or other markup is not a prose term.
    return re.fullmatch(r"[^\W\d_][\w' ]*", key) is not None


def blank(m: "re.Match[str]") -> str:
    """Spaces in place of a match, keeping its newlines."""
    return re.sub(r"[^\n]", " ", m.group(0))


def mask_attr_blocks(text: str) -> str:
    """Blank the attributes of images and links, over several lines too (gha#3281)."""
    return ATTR_BLOCK_RE.sub(blank, text)


def mask_inline(text: str) -> str:
    """Blank spans that are not prose, keeping every offset and newline in place."""
    # First, because `IMAGE_RE` would stop at a brace inside the alt text.
    text = mask_attr_blocks(text)
    # Comments and code spans are already blank: `preprocess` masks them.
    for rx in (DISPLAY_MATH_RE, INLINE_MATH_RE,
               SHORTCODE_RE, IMAGE_RE, URL_RE):
        text = rx.sub(blank, text)
    # `ATTR_RE` last: `{...}` after a link or a header is markup, never prose.
    return ATTR_RE.sub(blank, text)


def release_held_code(line: str) -> str:
    """Turn held code spans into spaces, except inside inline math.

    Blanking ``$p = `r 0.5`$``'s code span with spaces left a space before the
    closing `$`, which `INLINE_MATH_RE` refuses, so the math read as prose
    (gha#1143).  Code inside math is filled with `HELD_IN_MATH` instead, so
    `mask_inline` still finds the math and blanks it.
    """
    line = HELD_INLINE_MATH_RE.sub(lambda m: m.group(0).replace(HELD, HELD_IN_MATH), line)
    return line.replace(HELD, " ")


def preprocess(lines: Sequence[str]) -> Tuple[List[str], Set[int]]:
    """Return each line with front matter, code fences and comments blanked, and the opted-out line numbers."""
    out: List[str] = []
    opted: Set[int] = set()
    in_yaml = False
    fence = ""
    fence_depth = 0
    in_comment = False
    for idx, raw in enumerate(lines, start=1):
        if idx == 1 and raw.strip() == "---":
            in_yaml = True
            out.append("")
            continue
        if in_yaml:
            in_yaml = raw.strip() not in ("---", "...")
            out.append("")
            continue
        m = FENCE_RE.match(raw)
        depth = m.group("quote").count(">") if m else 0
        quote = QUOTE_PREFIX_RE.match(raw).group(0)
        if (fence and fence_depth and not raw[len(quote):].strip()
                and quote.count(">") < fence_depth):
            # A line blank inside a shallower quote (a blank line, or ">" under a ">>"
            # fence) ends the opener's blockquote, and with it the fence, so the lines after
            # it are prose; a non-blank shallower line is a lazy continuation.
            # Known limit: Pandoc reads an unclosed quoted fence's lines before that blank
            # line as a paragraph, but they stay masked here, as malformed input.
            fence = ""
            fence_depth = 0
        if fence:
            # A closing fence may sit at the opener's quote depth or shallower, as Pandoc
            # reads it, but not deeper: `> ```` inside an unquoted block is code (gha#1905).
            if (m and m.group("fence")[0] == fence[0] and len(m.group("fence")) >= len(fence)
                    and depth <= fence_depth):
                fence = ""
                fence_depth = 0
            out.append("")
            continue
        if m and not in_comment:
            fence = m.group("fence")
            fence_depth = depth
            out.append("")
            continue
        if LINE_OPT_OUT_RE.search(raw):
            opted.add(idx)
        # Blank comments and code spans; a comment left open runs on to later lines.
        line, in_comment = mdmask.mask_markdown_line(raw, in_comment, code_fill=HELD)
        out.append(release_held_code(line))
    return out, opted


def split_passages(masked: Sequence[str]) -> List[Passage]:
    """Cut a file into passages: one per div (between div fences), one per paragraph outside divs.

    Each passage records its section (the headings outside divs above it), so the
    paragraphs outside divs between one heading and the next share one first-use scope
    (gha#1283), while each div keeps its own.  A heading or a nested div does not end a
    div's scope.  A `.panel-tabset` is layout, so each of its tabs continues the scope of
    the div around it, and no tab continues another, since a reader opens one (gha#2238).
    """
    passages: List[Passage] = []
    stack: List[Tuple[int, Optional[str]]] = []  # (fence length, def id or None)
    attrs_stack: List[str] = []
    recall_stack: List[bool] = []
    open_divs: List[int] = []
    # Parallel to open_divs: for a tabset, [its tabs so far, the heading level of a tab].
    tabs: List[Optional[List[int]]] = []
    div_count = 0
    cur: List[Tuple[int, str]] = []
    section = 0

    def flush() -> None:
        nonlocal cur
        if cur:
            div_id = next((d for _, d in reversed(stack) if d), None) if stack else None
            scopes = [(n, t[0] if t else 0) for n, t in zip(open_divs, tabs)]
            depth = len(scopes) - 1
            while depth > 0 and tabs[depth]:
                depth -= 1
            passages.append(Passage(
                div_id=div_id, in_div=bool(stack), lines=cur, attrs=" ".join(attrs_stack),
                section=section, div_no=open_divs[-1] if open_divs else 0,
                scope=scopes[-1] if scopes else (0, section),
                outer=tuple(scopes[max(depth, 0):-1]),
                in_recall=any(recall_stack),
            ))
        cur = []

    def start_tab(level: int) -> None:
        """Count a tab when a heading sits straight inside a tabset, at its tabs' level."""
        if tabs and tabs[-1]:
            count, tab_level = tabs[-1]
            if not count or level <= tab_level:
                tabs[-1] = [count + 1, level]

    for idx, line in enumerate(masked, start=1):
        s = line.strip()
        m_close = DIV_CLOSE_RE.match(s)
        m_open = None if m_close else DIV_OPEN_RE.match(s)
        if m_open:
            flush()
            attrs = m_open.group("attrs") or ""
            d = DEF_ID_RE.search(attrs)
            stack.append((len(m_open.group("fence")), d.group("id") if d else None))
            attrs_stack.append(attrs)
            recall_stack.append(mdmask.RECALL_DIV_RE.match(s) is not None)
            div_count += 1
            open_divs.append(div_count)
            tabs.append([0, 0] if PANEL_TABSET_RE.search(attrs) else None)
            continue
        if m_close:
            flush()
            if stack and len(m_close.group("fence")) >= stack[-1][0]:
                stack.pop()
                attrs_stack.pop()
                recall_stack.pop()
                open_divs.pop()
                tabs.pop()
            continue
        # A setext heading: a `===` or `---` underline straight after a one-line block.
        # Pandoc reads one only after a blank line (or a fence, or the file start), so the
        # last line of a longer paragraph is not a title.  Its title line is a heading,
        # not prose (gha#1283 review).
        setext = (
            SETEXT_UNDERLINE_RE.match(line) is not None
            and bool(cur) and cur[-1][0] == idx - 1
            and (
                idx < 3 or not masked[idx - 3].strip()
                or DIV_OPEN_RE.match(masked[idx - 3].strip()) is not None
                or HEADING_RE.match(masked[idx - 3].strip()) is not None
            )
            and not LIST_ITEM_RE.match(cur[-1][1]) and "|" not in cur[-1][1]
        )
        if setext:
            cur.pop()
        if setext or HEADING_RE.match(s):
            flush()
            if not stack:
                section += 1
            start_tab((1 if "=" in s else 2) if setext else len(s) - len(s.lstrip("#")))
            continue
        if not s and not stack:
            flush()
            continue
        if s:
            cur.append((idx, line))
    flush()
    return passages


def with_seen(passages: Sequence[Passage]) -> Iterator[Tuple[Passage, Set[str]]]:
    """Each passage with the terms already met in its scope, which the caller adds to as it reads."""
    met: Dict[Tuple[int, int], Set[str]] = {}
    for passage in passages:
        if passage.scope not in met:
            met[passage.scope] = set().union(*(met.get(o, set()) for o in passage.outer))
        yield passage, met[passage.scope]


def is_acronym(text: str, before: str) -> bool:
    """Whether `text`, in parentheses after `before`, shortens it: "MSE", "pmf" from its words' initials, or "cov" from one of them."""
    if CAPITAL_ACRONYM_RE.fullmatch(text):
        return True
    letters = re.sub(r"[.-]", "", text).lower()
    if len(letters) < 2 or not letters.isalpha():
        return False
    words = [word.lower() for word in re.findall(r"[^\W\d_]+", before)]
    if len(letters) >= MIN_TERM_LEN and any(w.startswith(letters) and w != letters for w in words):
        return True
    initials = iter(word[0] for word in words)
    return all(letter in initials for letter in letters)  # in this order; words may be skipped


def linked_term(text: str) -> str:
    """The part of a link's text that names the term, without a trailing phrase."""

    def keep_acronym(aside: "re.Match[str]") -> str:
        return aside[0] if is_acronym(aside[1].strip(), text[:aside.start()]) else ""

    return re.split(r"[,;]", LINK_ASIDE_RE.sub(keep_acronym, text))[0]


def harvest_terms(
    masked: Sequence[str], allowed_out: Set[str]
) -> Dict[str, Set[str]]:
    """Map term key -> def ids it defines, from def-div titles and bold terms, and from links to `#def-` anchors."""
    terms: Dict[str, Set[str]] = {}

    # Words of the multi-word terms each def div defines.  A one-word alias made of one of
    # them, such as "positive" for "positive classification", is an ordinary adjective
    # elsewhere, so it is not learned (gha#1635).
    multiword: Dict[str, Set[str]] = {}

    def add(term: str, def_id: str, from_link: bool = False) -> None:
        parts = re.split(r"\s*(,|;|\bor\b|\balso called\b|\bknown as\b)\s*", term)
        for i in range(0, len(parts), 2):
            piece = parts[i]
            listed = i > 0 and parts[i - 1] in {",", ";", "or"}  # a plainly listed alias
            aliases = re.findall(r"\(([^)]*)\)", piece)
            piece = re.sub(r"\([^)]*\)", "", piece).strip()
            for candidate in [piece, *aliases]:
                # A label word such as "proof" is a term when a def div's title or bold
                # term names it, as mcs's def-proof does; a link alone does not teach it (gha#3241).
                if not usable_term(candidate, allowed_out, allow_labels=not from_link):
                    continue
                key = term_key(candidate)
                if from_link and key in LINK_ONLY_COMMON_WORDS:
                    continue
                if " " in key:
                    multiword.setdefault(def_id, set()).update(key.split())
                elif not (from_link or listed) and key in multiword.get(def_id, ()):
                    continue
                terms.setdefault(key, set()).add(def_id)

    stack: List[Tuple[int, Optional[str]]] = []
    tabs: List[bool] = []  # parallel to stack: is the div a .panel-tabset
    for line in masked:
        s = line.strip()
        m_close = DIV_CLOSE_RE.match(s)
        m_open = None if m_close else DIV_OPEN_RE.match(s)
        if m_open:
            d = DEF_ID_RE.search(m_open.group("attrs") or "")
            stack.append((len(m_open.group("fence")), d.group("id") if d else None))
            tabs.append(PANEL_TABSET_RE.search(m_open.group("attrs") or "") is not None)
            continue
        if m_close:
            if stack and len(m_close.group("fence")) >= stack[-1][0]:
                stack.pop()
                tabs.pop()
            continue
        def_id = next((d for _, d in reversed(stack) if d), None)
        if def_id:
            h = HEADING_RE.match(s)
            if h and any(tabs):
                pass  # a tab label names a tab, not a term (gha: panel-tabset headings)
            elif h:
                add(mask_inline(h.group("title")), def_id)
            else:
                ml = mask_inline(line)
                for b in BOLD_RE.finditer(ml):
                    bold = b.group("term") or b.group("term2")
                    # "**Source**:" opening a line labels a part of the div; it defines nothing.
                    if term_key(bold) in COMMON_LABELS and is_block_label(ml, b.start(), b.end()):
                        continue
                    add(bold, def_id)
        for lm in LINK_RE.finditer(mask_inline(line)):
            url = lm.group("url") or ""
            frag = DEF_TARGET_RE.search(url)
            if frag:
                add(linked_term(lm.group("text")), frag.group(1), from_link=True)
    return terms


def terms_new_links_teach(
    masked: Sequence[str], added: Set[int], allowed_out: Set[str]
) -> Tuple[Set[str], Dict[str, int]]:
    """The terms a file teaches without the links on its added lines, and term -> line for those links."""
    without = [LINK_RE.sub(" ", line) if n in added else line for n, line in enumerate(masked, start=1)]
    taught: Dict[str, int] = {}
    for n in sorted(added):
        for key in harvest_terms(masked[n - 1:n], allowed_out):
            taught.setdefault(key, n)
    return set(harvest_terms(without, allowed_out)), taught


def harvest_def_words(masked: Sequence[str]) -> Dict[str, Set[str]]:
    """Map def id -> the words of that div's title and bold terms (gha#1787).

    A link whose text is part of these words, followed by another of them, links only
    part of the defined phrase: "[marginal](#def-marginal-density) density".
    """
    words: Dict[str, Set[str]] = {}

    def add(text: str, def_id: str) -> None:
        for w in term_key(re.sub(r"[(),;]", " ", text)).split():
            words.setdefault(def_id, set()).add(w)

    stack: List[Tuple[int, Optional[str]]] = []
    tabs: List[bool] = []  # parallel to stack: is the div a .panel-tabset
    for line in masked:
        s = line.strip()
        m_close = DIV_CLOSE_RE.match(s)
        m_open = None if m_close else DIV_OPEN_RE.match(s)
        if m_open:
            d = DEF_ID_RE.search(m_open.group("attrs") or "")
            stack.append((len(m_open.group("fence")), d.group("id") if d else None))
            tabs.append(PANEL_TABSET_RE.search(m_open.group("attrs") or "") is not None)
            continue
        if m_close:
            if stack and len(m_close.group("fence")) >= stack[-1][0]:
                stack.pop()
                tabs.pop()
            continue
        def_id = next((d for _, d in reversed(stack) if d), None)
        if not def_id:
            continue
        h = HEADING_RE.match(s)
        if h and any(tabs):
            continue
        if h:
            add(mask_inline(h.group("title")), def_id)
        else:
            for b in BOLD_RE.finditer(mask_inline(line)):
                add(b.group("term") or b.group("term2"), def_id)
    return words


def same_term(one: str, other: str) -> bool:
    """Whether two term keys differ at most in the number of their last word."""
    (head, _, last), (other_head, _, other_last) = one.rpartition(" "), other.rpartition(" ")
    return head == other_head and (
        last in plural_forms(other_last) or other_last in plural_forms(last))


def alias_term(alias_id: str) -> str:
    """The term key an alias id spells: "natural numbers" for `def-natural-numbers`."""
    return term_key(alias_id[len("def-"):])


def alias_named(text: str, aliases: Set[str]) -> Optional[str]:
    """The alias id whose words are the term `text` names, or None."""
    key = term_key(linked_term(text))
    return next((a for a in sorted(aliases) if same_term(key, alias_term(a))), None)


def harvest_aliases(masked: Sequence[str]) -> Dict[str, Set[str]]:
    """Map def id -> the ids in its div's `aliases` attribute, other than old spellings of its main name.

    `{#def-cov aliases="def-covariance"}` titled "Covariance" renames an id, so a link whose
    text is "covariance" rightly uses `#def-cov`. The main name is the heading, the first
    bold term, or the id itself.
    """
    aliases: Dict[str, Set[str]] = {}
    for i, line in enumerate(masked):
        opened = DIV_OPEN_RE.match(line.strip())
        attrs = (opened.group("attrs") or "") if opened else ""
        def_id, named = DEF_ID_RE.search(attrs), DIV_ALIASES_RE.search(attrs)
        if not def_id or not named:
            continue
        body = list(itertools.takewhile(lambda s: not DIV_OPEN_RE.match(s.strip()), masked[i + 1:]))
        heading = next(filter(None, map(HEADING_RE.match, map(str.strip, body))), None)
        bold = BOLD_RE.search("\n".join(body))
        main_names = {alias_term(def_id.group("id"))}
        if heading:
            main_names.add(term_key(TITLE_END_RE.split(heading.group("title"))[0]))
        if bold:
            main_names.add(term_key(bold.group("term") or bold.group("term2")))
        aliases.setdefault(def_id.group("id"), set()).update(
            a for a in named.group("ids").split()
            if a.startswith("def-") and not any(same_term(alias_term(a), name) for name in main_names))
    return aliases


def harvest_def_names(masked: Sequence[str]) -> Dict[str, Set[str]]:
    """Map def id -> the names its own div gives it: its title, bold terms, and id.

    Link texts are left out, since "[model](#def-logistic-regression)" would name the
    definition "model" and so excuse itself. The allow-file is not read: it excuses a
    term's unlinked uses, and the term is still the definition's name.
    """
    names: Dict[str, Set[str]] = {}
    unlinked = [LINK_RE.sub(lambda m: m["text"], line) for line in masked]
    for key, def_ids in harvest_terms(unlinked, set()).items():
        for def_id in def_ids:
            names.setdefault(def_id, {alias_term(def_id)}).add(key)
    return names


def term_regex(keys: Sequence[str]) -> "re.Pattern[str]":
    """One alternation, longest term first, matching a term's inflected last word and flexible spacing."""
    parts = []
    for key in sorted(keys, key=len, reverse=True):
        words = key.split()
        escaped = [re.escape(w) for w in words[:-1]]
        forms = sorted(plural_forms(words[-1]), key=len, reverse=True)
        escaped.append("(?:" + "|".join(re.escape(f) for f in forms) + ")")
        parts.append(r"[\s\-\u2010-\u2015]+".join(escaped))
    return re.compile(
        r"(?<![\w\-])(?:" + "|".join(parts) + r")(?![\w\-])", re.I
    )


def scan_regex(terms: Dict[str, Set[str]], allowed_out: Set[str]) -> Optional["re.Pattern[str]"]:
    """The pattern of the uses to look at: the terms, and the compounds that hide one.

    A compound matches whole, and `lookup` then finds no term of that name, so the scan
    passes over it instead of reading its first word as a term.
    """
    if not terms:
        return None
    compounds = COMPOUNDS | {t for t in allowed_out if " " in t}
    return term_regex([*terms, *sorted(compounds - terms.keys())])


def other_sense_note(key: str) -> str:
    """What to do when a one-word term is used in another sense (gha#2492)."""
    if " " in key:
        return ""
    return (
        "If the word belongs to a phrase that means something else, as 'data' does in "
        "'data frame', link the whole phrase to a section that teaches it, or list the "
        "phrase in the allow file. "
    )


def new_link_note(key: str, file: Path, line: int, root: Path) -> str:
    """Which link of this change made a word a term, for a word no other line teaches."""
    where = str(file.relative_to(root)).replace("\\", "/")
    return (
        f" The link this change adds at {where}:{line} is what makes '{key}' a term; "
        "if its text is only part of the term's name, link the whole name there instead."
    )


def title_prefix(
    text: str, raw: str, pos: int, title_words: Set[str], own_words: Set[str]
) -> Optional[Tuple[int, str]]:
    """The token before `pos` that completes a definition's title, as (start, raw text), or None.

    The token's last word must be a title word that `own_words` lacks; anything before
    it in the token must be a count ("10-fold", "ten-fold" for "$k$-fold").  `text` has
    math blanked, so "$K$-fold" reads "-fold"; the raw text returned widens back over it.
    """
    # A bounded window: the token sits right before `pos`, and a search from the start
    # of a long passage for every link grows with the square of its length.
    prev = PRECEDING_TOKEN_RE.search(text, max(0, pos - 200), pos)
    if not prev:
        return None
    before = term_key(prev.group("tok")).split()
    last = before[-1] if before else ""
    if not last.isalpha() or last in FUNCTION_WORDS or last in PREPOSITIONS:
        return None
    # "in-sample" before a link to "sample mean squared error" is another word, not a count.
    if not all(w.isdigit() or w in NUMBER_WORDS for w in before[:-1]):
        return None
    if last not in title_words or last in own_words:
        return None
    # Widen back over masked math only ("$K$" in "$K$-fold"), never over punctuation
    # such as the "(" of "(10-fold".
    start = prev.start("tok")
    while start > 0 and text[start - 1] == " " and not raw[start - 1].isspace():
        start -= 1
    return start, raw[start:prev.end("tok")]


def scan_passage(
    path: Path,
    passage: Passage,
    terms: Dict[str, Set[str]],
    rx: Optional["re.Pattern[str]"],
    opted: Set[int],
    added: Optional[Set[int]],
    own_defs: Optional[Set[str]] = None,
    used_optouts: Optional[Set[int]] = None,
    def_words: Optional[Dict[str, Set[str]]] = None,
    seen: Optional[Set[str]] = None,
    touched: bool = False,
    old_uses: Optional[Dict[str, int]] = None,
) -> List[Finding]:
    """Findings for one passage; `seen` holds the terms already met earlier in the same scope.

    With `touched`, a first use on a line the diff does not add is reported too, under its
    own rule name, because the diff edits another line of the same scope (gha#1991).
    `old_uses` holds the line of each term's unlinked first use on such a line: it does not
    hide an unlinked use that the diff adds after it (gha#3441).
    """
    findings: List[Finding] = []
    line_of: List[int] = []  # offset -> 1-based line number
    chunks: List[str] = []
    for n, text in passage.lines:
        chunks.append(text + "\n")
        line_of.extend([n] * (len(text) + 1))
    raw = "".join(chunks)
    text = mask_inline(raw)

    def line_at(offset: int) -> int:
        return line_of[min(offset, len(line_of) - 1)]

    # A citation `[@key]` and a crossref are not prose; the crossref also counts as a link.
    link_spans = [m.span() for m in LINK_RE.finditer(text)]
    link_spans += [m.span() for m in CROSSREF_RE.finditer(text)]
    prose = CITATION_RE.sub(lambda m: " " * len(m.group(0)), text)
    prose = LINK_TARGET_RE.sub(lambda m: " " * len(m.group(0)), prose)
    # Blank a link's brackets (keeping offsets) so a phrase split by a link still matches whole.
    chars = list(prose)
    for lm in LINK_RE.finditer(text):
        chars[lm.start()] = " "
        chars[lm.start() + 1 + len(lm.group("text"))] = " "
    prose = "".join(chars)

    def reportable(n: int) -> bool:
        if n in opted:
            # The pragma on this line suppressed a finding, so it is not stale.
            if used_optouts is not None:
                used_optouts.add(n)
            return False
        return added is None or n in added

    # A link over a sub-phrase of its target's title, then the next word of that title (gha#1787).
    for lm in LINK_RE.finditer(text):
        frag = DEF_TARGET_RE.search(lm.group("url") or "")
        title_words = (def_words or {}).get(frag.group(1), set()) if frag else set()
        nxt = re.match(r"\s+([A-Za-z][A-Za-z-]*)", text[lm.end():])
        if not nxt or not title_words:
            continue
        link_words = set(term_key(lm.group("text")).split())
        word = term_key(nxt.group(1))
        whole = term_key(f"{lm.group('text')} {nxt.group(1)}")
        if whole in terms:
            continue  # a defined phrase: the check below reports it
        # "[lasso](#def-lasso) and ridge": "and" is in the title "least absolute
        # shrinkage and selection operator", but a connective never extends a term.
        if word in FUNCTION_WORDS or word in PREPOSITIONS:
            continue
        if link_words <= title_words and word in title_words and word not in link_words:
            n = line_at(lm.start())
            if reportable(n):
                findings.append(Finding(
                    file=path, line=n, rule="partial-link", term=term_key(lm.group("text")),
                    message=(
                        f"'{lm.group('text')}' links part of a defined phrase; "
                        f"link the whole phrase '{lm.group('text')} {nxt.group(1)}' to its definition."
                    ),
                ))

    # The same, with the missing word before the link: "10-fold [cross-validation](#def-cross-validation)"
    # when the title is "$k$-fold cross-validation" (Ezra, 2026-11-26).
    for lm in LINK_RE.finditer(text):
        frag = DEF_TARGET_RE.search(lm.group("url") or "")
        title_words = (def_words or {}).get(frag.group(1), set()) if frag else set()
        link_words = set(term_key(lm.group("text")).split())
        # A link over math only ("[$\bar x$](#def-sample-mean)") has no words to extend.
        if not title_words or not link_words or not link_words <= title_words:
            continue
        found = title_prefix(text, raw, lm.start(), title_words, link_words)
        if found is None:
            continue
        pstart, shown = found
        if lookup(f"{shown} {lm.group('text')}", terms) is not None:
            continue  # a defined phrase: the term scan below reports it
        n = line_at(pstart)
        # One report per link: the forward scan above may already name it.
        if reportable(n) and not any(f.rule == "partial-link" and f.line == n for f in findings):
            findings.append(Finding(
                file=path, line=n, rule="partial-link", term=term_key(lm.group("text")),
                message=(
                    f"'{lm.group('text')}' links part of a defined phrase; link the whole "
                    f"phrase '{shown} {lm.group('text')}' to its definition, number or symbol included."
                ),
            ))

    if seen is None:
        seen = set()
    if old_uses is None:
        old_uses = {}
    if rx is not None:
        for m in rx.finditer(prose):
            key = lookup(m.group(0), terms)
            if key is None:
                continue
            # "*Proof.*" or "Solution:" opening a line labels a block; it is not a use (gha#3241).
            if key in COMMON_LABELS and is_block_label(prose, m.start(), m.end()):
                continue
            if key in seen or is_inflection_of_met(key, terms, seen):
                continue
            seen.add(key)
            if passage.div_id and passage.div_id in terms[key]:
                continue
            # A div beside the def div in the same file (a source callout) is part of that definition; prose outside divs is still checked.
            if passage.in_div and own_defs and terms[key] & own_defs and not is_worked_div(passage.attrs):
                continue
            start = m.start()
            if any(a <= start and m.end() <= b for a, b in link_spans):
                continue
            # A link over only part of a longer defined term: the whole phrase is the link.
            if any(a < m.end() and start < b for a, b in link_spans):
                n = line_at(start)
                if reportable(n):
                    findings.append(Finding(
                        file=path, line=n, rule="partial-link", term=key,
                        message=(
                            f"'{m.group(0)}' is a defined phrase; link the whole "
                            "phrase to its definition, not a shorter term inside it."
                        ),
                    ))
                continue
            n = line_at(start)
            # "term (@def-term)" points at the definition but leaves the term
            # itself unlinked: link the term (Ezra, 2026-11-02 and 2026-11-23).
            if FOLLOWING_CROSSREF_RE.match(prose, m.end()):
                if reportable(n):
                    findings.append(Finding(
                        file=path, line=n, rule="trailing-crossref", term=key,
                        message=(
                            f"'{m.group(0)}' is followed by a crossref to its "
                            "definition; link the term itself, as "
                            f"[{m.group(0)}](#def-...), and drop the "
                            "parenthetical, which renders as \"(Definition N)\"."
                        ),
                    ))
                continue
            old_line = not reportable(n)
            if n in opted:
                # An opted-out use is exempt, not a first use: the next use is (gha#1283 review).
                seen.discard(key)
                continue
            if old_line and not touched:
                seen.discard(key)
                old_uses.setdefault(key, n)
                continue
            # Name the whole phrase when a count before the term completes its title
            # ("5-fold cross-validation"), so the link covers all of it (Ezra, 2026-11-26).
            title_words = set().union(*((def_words or {}).get(d, set()) for d in terms[key]))
            ahead = title_prefix(text, raw, start, title_words, set(key.split()))
            phrase = f"{ahead[1]} {m.group(0)}" if ahead else m.group(0)
            scope = passage.scope_name
            earlier = ""
            if key in old_uses:
                earlier = f"Line {old_uses[key]} used it first, with no link: link it there or here. "
            findings.append(Finding(
                file=path, line=n, term=key,
                rule="unlinked-first-use-in-touched-div" if old_line else "unlinked-first-use",
                message=(
                    f"'{phrase}' is a defined term; link its first use in this "
                    f"{scope} to its definition"
                    f"{', the whole phrase' if ahead else ''}. "
                    f"{f'The line is old, but this change edits its {scope}. ' if old_line else ''}"
                    f"{earlier}"
                    f"{other_sense_note(key)}{KEEP_TERM}"
                ),
            ))

    # A bold term in a non-def passage that no def anywhere covers. A recall div
    # restates a definition, so a def div there would be a second one (gha#3339).
    defines = passage.in_recall or (passage.div_id or "").startswith("def-")
    if not defines:
        for b in BOLD_RE.finditer(prose):
            term = b.group("term") or b.group("term2")
            end = b.end()
            if prose[end:end + 1] == ":" or not usable_term(term, EMPHASIS_WORDS):
                continue
            key = term_key(term)
            if lookup(term, terms) is not None:
                continue
            n = line_at(b.start())
            if not reportable(n):
                continue
            findings.append(Finding(
                file=path, line=n, rule="no-definition", term=key,
                message=(
                    f"Bold term '{term.strip()}' has no definition div anywhere in "
                    "the corpus; give it a `#def-` div and link to it. "
                    f"{KEEP_TERM}"
                ),
            ))
    return findings


MACRO_HEAD_RE = re.compile(r"(?:\\begin\{\w+\*?\}|[\s&])*\\([A-Za-z]+)")
# Not a bare `=`: a display that starts with one often states a property of another concept.
RELATION_RE = re.compile(
    r"(?:[\s&]|\\[,;:!])*(?:\\(?:eqdef|coloneqq|defeq|triangleq)(?![A-Za-z])|:=)")


def macro_left_side(display: str) -> Optional[str]:
    """The macro that, with its braced arguments, is the whole left side of a display."""
    head = MACRO_HEAD_RE.match(display)
    if not head:
        return None
    end = head.end()
    while display[end:end + 1] == "{":
        depth = 0
        for end in range(end, len(display)):
            depth += {"{": 1, "}": -1}.get(display[end], 0)
            if depth == 0:
                break
        end += 1
    return head.group(1) if RELATION_RE.match(display, end) else None


def tex_commands() -> Set[str]:
    """TeX's own command names, which no definition introduces."""
    path = Path(__file__).resolve().parent.parent / "check-undefined-notation/check-undefined-notation.py"
    spec = importlib.util.spec_from_file_location("check_undefined_notation", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.TEX_COMMANDS)


def defined_macros(masked: Sequence[str]) -> Dict[str, Set[str]]:
    """Each macro that opens the first display of a definition div, with the div's id."""
    displays: Dict[str, str] = {}
    for passage in split_passages(masked):
        if not (passage.div_id or "").startswith("def-") or passage.div_id in displays:
            continue
        found = DISPLAY_MATH_RE.search("\n".join(text for _, text in passage.lines))
        if found:
            displays[passage.div_id] = found.group(0).strip("$ \n")
    out: Dict[str, Set[str]] = {}
    for div_id, body in displays.items():
        macro = macro_left_side(body)
        if macro:
            out.setdefault(macro, set()).add(div_id)
    return out


def allowed_macros(path: str) -> Set[str]:
    """The macros an allow file names, one `\\name` per line; case matters (`\\vX`, `\\vx`)."""
    if not path.strip() or not Path(path).is_file():
        return set()
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return set(re.findall(r"^[ \t]*\\([A-Za-z]+)[ \t]*(?:#.*)?$", text, re.MULTILINE))


def harvest_macros(dirs: Sequence[str], own: Set[str]) -> Dict[str, str]:
    """Macro -> the one definition that introduces it in the prerequisite sites."""
    found: Dict[str, Set[str]] = {}
    for d in dirs:
        for f in sorted(Path(d).rglob("*.qmd")):
            masked, _ = preprocess(f.read_text(encoding="utf-8", errors="replace").splitlines())
            for macro, ids in defined_macros(masked).items():
                found.setdefault(macro, set()).update(ids)
    skipped = own | tex_commands() if found else set()
    return {macro: ids.pop() for macro, ids in found.items() if len(ids) == 1 and macro not in skipped}


def unlinked_macros(
    path: Path, masked: Sequence[str], macros: Dict[str, str],
    opted: Set[int], added: Optional[Set[int]], used_optouts: Set[int],
) -> List[Finding]:
    """The first use of each macro whose prerequisite definition the file never links."""
    findings: List[Finding] = []
    text = "\n".join(masked)
    seen: Set[str] = set()
    for n, line in enumerate(masked, start=1):
        for m in re.finditer(r"(?<!\\)(?:\\\\)*\\([A-Za-z]+)", line):
            macro = m.group(1)
            if macro not in macros or macro in seen:
                continue
            if re.search(rf"[#:@]{re.escape(macros[macro])}(?![\w-])", text):
                continue
            if n in opted:
                used_optouts.add(n)
                continue
            seen.add(macro)
            if not (added is None or n in added):
                continue
            findings.append(Finding(
                file=path, line=n, rule="unlinked-macro", term=macro,
                message=(
                    f"A prerequisite site defines '\\{macro}' in #{macros[macro]}, and this file does "
                    "not link that definition; name the quantity here and link the words to it."
                ),
            ))
    return findings


def canonical_alias_links(
    path: Path, masked: Sequence[str], aliases: Dict[str, Set[str]],
    opted: Set[int], added: Optional[Set[int]], used_optouts: Set[int],
) -> List[Finding]:
    """Each link to a definition's main id whose text names one of its alias ids."""
    findings: List[Finding] = []
    text = mask_inline("\n".join(masked))
    for link in LINK_RE.finditer(text):
        target = re.search(r"[#:@](def-[A-Za-z0-9_-]+)$", link.group("url") or "")
        alias = alias_named(link.group("text"), aliases.get(target.group(1), set())) if target else None
        if not target or not alias:
            continue
        n = text.count("\n", 0, link.start()) + 1
        if n in opted:
            used_optouts.add(n)
        elif added is None or n in added:
            shown = " ".join(link.group("text").split())
            findings.append(Finding(
                file=path, line=n, rule="canonical-for-alias", term=alias_term(alias),
                message=(
                    f"'{shown}' is the definition's other name; link it to '{alias}' "
                    f"instead of '{target.group(1)}', so the link names the term it shows."
                ),
            ))
    return findings


def kind_only_links(
    path: Path, masked: Sequence[str], def_names: Dict[str, Set[str]],
    opted: Set[int], added: Optional[Set[int]], used_optouts: Set[int],
) -> List[Finding]:
    """Each link whose text names only a kind of object, to the definition of one such object."""
    findings: List[Finding] = []
    text = mask_inline("\n".join(masked))
    for link in LINK_RE.finditer(text):
        target = DEF_TARGET_RE.search(link.group("url") or "")
        # A definition on a site that is not scanned is known only by its id.
        names = def_names.get(target.group(1), {alias_term(target.group(1))}) if target else set()
        shown = " ".join(link.group("text").split())
        key = term_key(DETERMINER_RE.sub("", shown))
        if not target or not any(same_term(key, noun) for noun in KIND_NOUNS):
            continue
        if any(same_term(name, kind) for name in names for kind in KIND_NAMES):
            continue
        n = text.count("\n", 0, link.start()) + 1
        if n in opted:
            used_optouts.add(n)
        elif added is None or n in added:
            findings.append(Finding(
                file=path, line=n, rule="kind-only-link", term=key,
                message=(
                    f"The link text '{shown}' names only a kind of object, but "
                    f"'{target.group(1)}' defines something more specific; write that term in "
                    "the link, so a reader need not follow it to learn what is meant."
                ),
            ))
    return findings


def scan_file(
    path: Path,
    lines: Sequence[str],
    terms: Dict[str, Set[str]],
    rx: Optional["re.Pattern[str]"],
    added: Optional[Set[int]],
    def_words: Optional[Dict[str, Set[str]]] = None,
    touched_divs: bool = False,
    macros: Optional[Dict[str, str]] = None,
    aliases: Optional[Dict[str, Set[str]]] = None,
    allowed_out: Optional[Set[str]] = None,
    def_names: Optional[Dict[str, Set[str]]] = None,
) -> List[Finding]:
    """Findings for one file; `touched_divs` also reads the old lines of each div or section the diff edits."""
    if FILE_OPT_OUT_RE.search("\n".join(lines)):
        return []
    masked, opted = preprocess(lines)
    findings: List[Finding] = []
    passages = split_passages(masked)
    own_defs = {p.div_id for p in passages if p.div_id}
    used_optouts: Set[int] = set()
    # A nested div or a heading splits a div into passages, so an edit is judged by the
    # innermost div (or the section, outside divs), not by the passage.
    edited = {
        (p.div_no, 0 if p.in_div else p.section) for p in passages
        if touched_divs and added and any(n in added for n, _ in p.lines)
    }
    old_uses: Dict[Tuple[int, int], Dict[str, int]] = {}
    for passage, seen in with_seen(passages):
        if passage.scope not in old_uses:
            # A tab continues the scope of the div around its tabset, as in `with_seen`.
            old_uses[passage.scope] = {
                key: n for outer in passage.outer for key, n in old_uses.get(outer, {}).items()}
        findings.extend(scan_passage(
            path, passage, terms, rx, opted, added, own_defs, used_optouts, def_words, seen,
            touched=(passage.div_no, 0 if passage.in_div else passage.section) in edited,
            old_uses=old_uses[passage.scope],
        ))
    if macros:
        findings.extend(unlinked_macros(path, masked, macros, opted, added, used_optouts))
    if aliases:
        findings.extend(canonical_alias_links(path, masked, aliases, opted, added, used_optouts))
    if def_names is not None:
        findings.extend(kind_only_links(path, masked, def_names, opted, added, used_optouts))
    for n in sorted(opted):
        if (added is None or n in added) and BARE_OPT_OUT_RE.search(lines[n - 1]):
            findings.append(Finding(
                file=path, line=n, rule="bare-allow", term="",
                message=(
                    "This check-term-links opt-out pragma gives no reason; write "
                    "`<!-- check-term-links: allow: <why this line is exempt> -->`."
                ),
            ))
        phrase = PHRASE_OPT_OUT_RE.search(lines[n - 1])
        # "part of the phrase risk minimizer and not the loss" names "risk minimizer".
        names = [phrase["phrase"], PHRASE_END_RE.split(phrase["phrase"])[0]] if phrase else []
        if names and (added is None or n in added) and not any(
                lookup(x, terms) or is_allowed_out(term_key(x), allowed_out or set()) for x in names):
            name = term_key(names[-1])
            findings.append(Finding(
                file=path, line=n, rule="undefined-phrase", term=name,
                message=(
                    f"This opt-out says the word is part of the phrase '{name}', which no definition "
                    f"covers. If '{name}' is a technical term, define it (or make it an alias of an "
                    "existing definition) and link it here. If it is ordinary English, list it in "
                    "the allow file and delete this pragma."
                ),
            ))
    # A pragma that suppresses nothing is dead weight, and being line-wide it would hide
    # the next finding on that line (gha#1771).
    for n in sorted(opted - used_optouts):
        if added is None or n in added:
            findings.append(Finding(
                file=path, line=n, rule="stale-allow", term="",
                message="This check-term-links opt-out pragma suppresses no finding on its line; delete it.",
            ))
    return sorted(findings, key=lambda f: (f.line, f.rule, f.term))


def parse_added_lines(diff_text: str, repo_root: Path) -> Dict[Path, Set[int]]:
    """Added line numbers per file from a `git diff -U0` text.

    An added line whose exact text (ignoring surrounding whitespace) the same
    diff also deletes is moved, not new, and is left out, so splitting a file
    does not reflag the first uses it already carried.
    """
    added, deleted_raw = diffscope.parse_diff(diff_text)
    deleted = diffscope.DeletedTexts(text.strip() for text in deleted_raw)
    return {
        repo_root / path: {
            n for n, text in lines.items()
            if not text.strip() or text.strip() not in deleted
        }
        for path, lines in added.items()
    }


def diff_added_lines(
    base_ref: str, repo_root: Path, globs: Sequence[str]
) -> Optional[Dict[Path, Set[int]]]:
    """Lines added between the merge base with `base_ref` and the working tree, or None if git cannot say."""
    mb = diffscope.run_git(["-C", str(repo_root), "merge-base", base_ref, "HEAD"])
    if mb is None or not mb.strip():
        return None
    diff = diffscope.run_git(["-C", str(repo_root), "diff", "-U0", mb.strip(), "--", *globs])
    if diff is None:
        return None
    return drop_sibling_moves(parse_added_lines(diff, repo_root))


LIST_MARKER_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")


def moved_key(text: str) -> str:
    """A line's text with surrounding whitespace and a list marker removed."""
    return LIST_MARKER_RE.sub("", text.strip())


def file_lines(path: Path) -> List[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return []


def drop_sibling_moves(added: Dict[Path, Set[int]]) -> Dict[Path, Set[int]]:
    """Drop an added line whose text an unchanged line of a sibling file holds.

    A split that keeps the original file deletes nothing, so the exact-deletion
    test misses it (gha#1792). A line counts as moved when, with its list
    marker and indentation removed, it equals a line of another file in the same
    directory that the diff does not add; lines the deletion test already
    dropped count as not added here too.
    """
    unchanged: Dict[Path, Set[str]] = {}
    for path in added:
        for sib in path.parent.glob("*" + path.suffix):
            if sib not in unchanged:
                skip = added.get(sib, set())
                unchanged[sib] = {
                    moved_key(t) for n, t in enumerate(file_lines(sib), start=1)
                    if n not in skip and t.strip()
                }
    out: Dict[Path, Set[int]] = {}
    for path, numbers in added.items():
        lines = file_lines(path)
        others: Set[str] = set()
        for sib, keys in unchanged.items():
            if sib != path and sib.parent == path.parent and sib.suffix == path.suffix:
                others |= keys
        out[path] = {
            n for n in numbers
            if not (0 < n <= len(lines) and lines[n - 1].strip()
                    and moved_key(lines[n - 1]) in others)
        }
    return out


def ignore_regexes(value: str) -> List["re.Pattern[str]"]:
    """Regexes for ``paths-ignore``; every pattern also ignores what is under it.

    That reach is wider than ``diffscope.compile_ignores``, which extends only a
    bare directory: here ``docs/*`` ignores ``docs/a/b.qmd`` too, as it always has.
    """
    out: List["re.Pattern[str]"] = []
    for pat in diffscope.split_list(value):
        pat = pat.strip("/")
        out += [diffscope.glob_to_regex(pat), diffscope.glob_to_regex(pat + "/**")]
    return out


def read_term_list(path: str) -> Set[str]:
    """Keys from a one-term-per-line file; blank lines and `#` comments are skipped."""
    if not path:
        return set()
    p = Path(path)
    if not p.is_file():
        print(f"::warning::check-term-links: terms/allow file '{path}' not found.", file=sys.stderr)
        return set()
    keys = set()
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        t = raw.split("#", 1)[0].strip()
        if t:
            keys.add(term_key(t))
    return keys


def harvest_dirs(
    dirs: Sequence[str], allowed_out: Set[str], aliases: Optional[Dict[str, Set[str]]] = None,
    def_names: Optional[Dict[str, Set[str]]] = None,
) -> Dict[str, Set[str]]:
    """Terms defined by the `.qmd` files under each directory of a prerequisite site.

    The def ids are dropped: they name divs in another repository, so they must
    not exempt a passage here (the own-def exemption compares ids).
    `aliases`, when given, gains each def div's alias ids, and `def_names` its names.
    """
    terms: Dict[str, Set[str]] = {}
    for d in dirs:
        base = Path(d)
        if not base.is_dir():
            print(f"::warning::check-term-links: terms directory '{d}' not found.", file=sys.stderr)
            continue
        for f in sorted(base.rglob("*.qmd")):
            if ".git" in f.parts or ".quarto" in f.parts:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            if FILE_OPT_OUT_RE.search(text):
                continue
            masked, _ = preprocess(text.splitlines())
            for k in harvest_terms(masked, allowed_out):
                terms.setdefault(k, set())
            if aliases is not None:
                for did, names in harvest_aliases(masked).items():
                    aliases.setdefault(did, set()).update(names)
            if def_names is not None:
                for did, names in harvest_def_names(masked).items():
                    def_names.setdefault(did, set()).update(names)
    return terms


def is_whole_phrase(key: str) -> bool:
    """Whether a term has two or more words, and neither its first nor its last is a function word.

    The last word is one when a title went on in math, as in "entropy given $X$".
    The first is one in ordinary English that a site links to a definition, as in
    "[on average](#def-expectation)".
    """
    words = key.split()
    return len(words) > 1 and PHRASE_EDGE_WORDS.isdisjoint({words[0], words[-1]})


def tracked_files(root: Path, globs: Sequence[str]) -> List[Path]:
    # ``main`` passes the working directory as ``root``, where git runs.
    listed = diffscope.git_paths(["ls-files", "--", *globs])
    if listed is not None:
        return [(root / p).resolve() for p in listed]
    return [p.resolve() for g in globs for p in root.rglob(g) if p.is_file()]


def truthy(value: str) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes")


def main() -> int:
    env = os.environ.get
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--globs", default=env("TERM_LINKS_GLOBS", DEFAULT_GLOBS))
    ap.add_argument("--paths-ignore", default=env("TERM_LINKS_PATHS_IGNORE", DEFAULT_PATHS_IGNORE))
    ap.add_argument("--terms-file", default=env("TERM_LINKS_TERMS_FILE", ""))
    ap.add_argument("--terms-dirs", default=env("TERM_LINKS_TERMS_DIRS", ""))
    ap.add_argument("--phrases-dirs", default=env("TERM_LINKS_PHRASES_DIRS", ""))
    ap.add_argument("--allow-file", default=env("TERM_LINKS_ALLOW_FILE", ""))
    ap.add_argument("--base-ref", default=env("TERM_LINKS_BASE_REF", ""))
    ap.add_argument("--diff", default=env("TERM_LINKS_DIFF_FILE", ""))
    ap.add_argument("--whole-tree", default=env("TERM_LINKS_WHOLE_TREE", "false"))
    ap.add_argument("--touched-divs", default=env("TERM_LINKS_TOUCHED_DIVS", "false"))
    ap.add_argument("--macros", default=env("TERM_LINKS_MACROS", "false"))
    ap.add_argument("--fail", default=env("TERM_LINKS_FAIL", "true"))
    args = ap.parse_args()

    root = Path.cwd()
    globs = args.globs.split()
    ignores = ignore_regexes(args.paths_ignore)
    should_fail = truthy(args.fail)

    files = [
        f for f in sorted(set(tracked_files(root, globs)))
        if not any(rx.match(str(f.relative_to(root)).replace("\\", "/")) for rx in ignores)
    ]

    added_map: Optional[Dict[Path, Set[int]]] = None
    if not truthy(args.whole_tree):
        if args.diff.strip() and Path(args.diff).is_file():
            added_map = parse_added_lines(
                Path(args.diff).read_text(encoding="utf-8", errors="replace"), root
            )
        elif args.base_ref.strip():
            added_map = diff_added_lines(args.base_ref.strip(), root, globs)
        if added_map is None:
            print(
                "::warning::check-term-links: no base-ref or diff to scope to (or git "
                "could not compute it); skipping rather than reflagging the whole tree. "
                "Pass whole-tree: true to scan everything.",
                file=sys.stderr,
            )
            return 0

    allowed_out = read_term_list(args.allow_file)
    contents: Dict[Path, List[str]] = {}
    terms: Dict[str, Set[str]] = {}
    def_words: Dict[str, Set[str]] = {}
    own_macros: Set[str] = set()
    aliases: Dict[str, Set[str]] = {}
    def_names: Dict[str, Set[str]] = {}
    known_before: Set[str] = set()  # the terms known without the links this diff adds
    taught: Dict[str, Tuple[Path, int]] = {}  # term -> an added link that teaches it
    for f in files:
        try:
            contents[f] = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            print(f"Warning: could not read {f}: {exc}", file=sys.stderr)
            continue
        masked, _ = preprocess(contents[f])
        own_macros |= defined_macros(masked).keys()
        if FILE_OPT_OUT_RE.search("\n".join(contents[f])):
            continue
        learned = harvest_terms(masked, allowed_out)
        for k, ids in learned.items():
            terms.setdefault(k, set()).update(ids)
        before, by_link = set(learned), {}
        if added_map and added_map.get(f):
            before, by_link = terms_new_links_teach(masked, added_map[f], allowed_out)
        known_before |= before
        for k, n in by_link.items():
            taught.setdefault(k, (f, n))
        for did, names in harvest_aliases(masked).items():
            aliases.setdefault(did, set()).update(names)
        for did, names in harvest_def_names(masked).items():
            def_names.setdefault(did, set()).update(names)
        for did, ws in harvest_def_words(masked).items():
            def_words.setdefault(did, set()).update(ws)
    own_macros |= allowed_macros(args.allow_file)
    macros = harvest_macros(args.terms_dirs.split(), own_macros) if truthy(args.macros) else {}
    if truthy(args.macros) and not macros:
        print("::warning::check-term-links: macros is on, but the prerequisite sites define "
              "no macro to look for; set terms-from to a site that does.", file=sys.stderr)
    for k in read_term_list(args.terms_file):
        if usable_term(k, allowed_out):
            terms.setdefault(k, set())
            known_before.add(k)
    elsewhere = set(harvest_dirs(args.terms_dirs.split(), allowed_out, aliases, def_names))
    elsewhere.update(filter(
        is_whole_phrase, harvest_dirs(args.phrases_dirs.split(), allowed_out, aliases, def_names)))
    for k in elsewhere:
        terms.setdefault(k, set())
    known_before |= elsewhere
    rx = scan_regex(terms, allowed_out)

    findings: List[Finding] = []
    for f, lines in contents.items():
        added = added_map.get(f) if added_map is not None else None
        if added_map is not None and not added:
            continue
        findings.extend(scan_file(
            f, lines, terms, rx, added, def_words, truthy(args.touched_divs), macros, aliases,
            allowed_out, def_names,
        ))
    # One new link can make a word a term everywhere, so name that link (gha#2581).
    findings = [
        replace(fd, message=fd.message + new_link_note(fd.term, *taught[fd.term], root))
        if fd.rule.startswith("unlinked-first-use") and fd.term in taught and fd.term not in known_before
        else fd for fd in findings
    ]

    blocking = should_fail and any(fd.rule not in WARN_ONLY_RULES for fd in findings)
    if findings:
        print(f"check-term-links: {len(findings)} finding(s); {len(terms)} known term(s).\n")
        for fd in findings:
            rel = str(fd.file.relative_to(root)).replace("\\", "/")
            print(f"  {rel}:{fd.line}: [{fd.rule}] {fd.message}")
            severity = "error" if should_fail and fd.rule not in WARN_ONLY_RULES else "warning"
            print(f"::{severity} file={diffscope.escape_property(rel)},line={fd.line},title=Term link::[{fd.rule}] {fd.message}")
    else:
        print(f"check-term-links: Clean ({len(terms)} known term(s), {len(files)} file(s)).")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
