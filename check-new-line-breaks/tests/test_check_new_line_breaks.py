"""Unit tests for check-new-line-breaks.

Covers the pure sentence-splitting/block-detection logic directly, plus the
diff-scoping behavior (the check's core differentiator: it must flag lines a
diff adds, and must NOT reflag pre-existing drift in an untouched line) via
small throwaway git repos.

check-new-line-breaks.py isn't an importable module name (the hyphen), so
load it by path -- same pattern as check-phi/tests/test_detectors.py.
"""

import importlib.util
import subprocess
import time
from pathlib import Path

import pytest

_MOD_PATH = Path(__file__).resolve().parent.parent / "check-new-line-breaks.py"
_spec = importlib.util.spec_from_file_location("check_new_line_breaks", _MOD_PATH)
assert _spec is not None and _spec.loader is not None, f"Could not load {_MOD_PATH}"
nlb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nlb)


# ── split_sentences ──────────────────────────────────────────────────────────

def test_splits_two_plain_sentences():
    assert nlb.split_sentences("First one. Second one.") == ["First one.", "Second one."]


def test_single_sentence_is_not_split():
    assert nlb.split_sentences("Just one sentence here.") == ["Just one sentence here."]


def test_abbreviation_period_does_not_split():
    result = nlb.split_sentences("See e.g. the manual for details.")
    assert len(result) == 1


def test_period_inside_inline_code_does_not_split():
    result = nlb.split_sentences("Run `python3 -m pytest .` to test it.")
    assert len(result) == 1


# ── Sentence boundaries at a Markdown emphasis close (gha#397) ───────────────
#
# A sentence ending in emphasis puts the closing `**` between the period and
# the whitespace, so a closing-char class that omits `*`/`_` never sees the
# boundary, and a `**Claim.** Explanation.` line reads as one sentence.
# Measured 2026-08-03: adding the two characters raises the multi-sentence
# lines detected across Morrison-Lab/ai-config's Markdown from 2837 to 3398,
# so 561 lines -- about one in six of what the fixed check finds -- were
# invisible to it. Ported from ai-config's own test_slb.py (Bug 7/7b/7c/7d),
# whose sibling regex had the same defect.

def test_bold_close_is_a_sentence_boundary():
    result = nlb.split_sentences(
        "**Ending the head poll does not end the PR watch.** "
        "The two run at different frequencies."
    )
    assert result == [
        "**Ending the head poll does not end the PR watch.**",
        "The two run at different frequencies.",
    ]


def test_italic_close_is_a_sentence_boundary():
    result = nlb.split_sentences("See the note.* Then continue with the next point.")
    assert result == ["See the note.*", "Then continue with the next point."]


def test_underscore_emphasis_close_is_a_sentence_boundary():
    result = nlb.split_sentences(
        "__Ending the head poll does not end the PR watch.__ "
        "The two run at different rates."
    )
    assert result == [
        "__Ending the head poll does not end the PR watch.__",
        "The two run at different rates.",
    ]


def test_emphasis_close_before_lowercase_does_not_split():
    """Adding `*`/`_` to the closing class must not over-split.

    A bold close followed by a lowercase word is a continuing clause, not a
    sentence boundary; the uppercase-or-markup lookahead keeps it on one line.
    """
    text = "It is **critical.** yet often skipped on the first pass."
    assert nlb.split_sentences(text) == [text]


def test_bold_close_line_is_flagged_end_to_end():
    """The detector, not just the splitter: this line must be reported."""
    flagged = nlb.classify_line(
        "**Ending the head poll does not end the PR watch.** "
        "The two run at different frequencies."
    )
    assert flagged == "sentence"


# ── numbering / list markers with emphasis and ed. abbrev (gha#947) ──────

@pytest.mark.parametrize(
    "line",
    [
        "**1.** Only the sign constraint.",
        "**2.** $2N/C$.",
        "*1.* Only the sign constraint.",
        "__1.__ Only the sign constraint.",
        "_1._ Only the sign constraint.",
        "**1.1.** Sub-section point.",
        "**1.2.3.** Multi-level section point.",
        "**a.** An alphabetic marker.",
        "**A.** Uppercase marker.",
        "**i.** Roman numeral marker.",
        "**iv.** Roman numeral iv marker.",
        "**vi.** Roman numeral vi marker.",
        "**ix.** Roman numeral ix marker.",
        "**x.** Roman numeral x marker.",
        "**xii.** Roman numeral xii marker.",
        "**I.** Uppercase Roman numeral marker.",
        "**IV.** Uppercase Roman numeral iv marker.",
        "**(1).** Parenthesized digit marker.",
        "**(a).** Parenthesized letter marker.",
    ],
)
def test_bold_numbering_marker_not_split(line):
    assert nlb.split_sentences(line) == [line]
    assert nlb.classify_line(line) is None


@pytest.mark.parametrize(
    "line",
    [
        "**2. Used up.**",
        "*2. Used up.*",
        "__2. Used up.__",
        "**1.2. Sub-case label.**",
        "**b. Lettered label.**",
        "- **2. Used up.**",
    ],
)
def test_bold_numbered_label_not_split(line):
    # gha#1001: the number opens a longer emphasized label, so the emphasis
    # does not close right after it the way `**2.** text` does.
    assert nlb.split_sentences(line) == [line]
    assert nlb.classify_line(line) is None


def test_bold_numbered_label_followed_by_sentence_splits():
    # Only the number's dot is protected; the label's own closing still ends
    # a sentence.
    line = "**2. Used up.** The budget is gone."
    assert nlb.split_sentences(line) == ["**2. Used up.**", "The budget is gone."]
    assert nlb.classify_line(line) == "sentence"


def test_bold_label_with_two_sentences_still_splits():
    # A number protects only itself: two sentences inside one label are still two.
    line = "**2. Used up. Nothing left.**"
    assert nlb.split_sentences(line) == ["**2. Used up.", "Nothing left.**"]


def test_bold_numbering_marker_with_multiple_sentences_splits():
    line = "**1.** First sentence. Second sentence."
    assert nlb.split_sentences(line) == [
        "**1.** First sentence.",
        "Second sentence.",
    ]
    assert nlb.classify_line(line) == "sentence"


def test_bold_word_is_still_a_sentence_boundary():
    line = "**Claim.** Explanation follows here."
    assert nlb.split_sentences(line) == [
        "**Claim.**",
        "Explanation follows here.",
    ]
    assert nlb.classify_line(line) == "sentence"

    recipe = "**Mix.** Stir until combined."
    assert nlb.split_sentences(recipe) == [
        "**Mix.**",
        "Stir until combined.",
    ]
    assert nlb.classify_line(recipe) == "sentence"


def test_abbreviation_ed_before_bracket_citation():
    line = "- *An Introduction to Statistical Learning* (2nd ed.) [@james2021islr]."
    assert nlb.split_sentences(line) == [line]
    assert nlb.classify_line(line) is None


# ── lowercase-opening second sentence (#389) ─────────────────────────────────

def test_lowercase_sentence_start_is_split():
    """A sentence opening with a bare lowercase identifier is a boundary.

    Our prose routinely starts a sentence with a package or repo name
    (`renv`, `serodynamics`); the check was silent on exactly those lines.
    """
    assert nlb.split_sentences(
        "agent disabled in both. serodynamics needed the /review path built."
    ) == [
        "agent disabled in both.",
        "serodynamics needed the /review path built.",
    ]
    assert nlb.split_sentences("it went red. renv restored the lockfile.") == [
        "it went red.",
        "renv restored the lockfile.",
    ]


def test_lowercase_start_line_is_flagged_end_to_end():
    """The detector, not just the splitter: a lowercase-continuation line reports."""
    flagged = nlb.classify_line("it went red. renv restored the lockfile.")
    assert flagged == "sentence"


# These first two pin the pre-existing `\s+`-after-terminator requirement (a
# decimal's `.` sits between digits with no following space), NOT the new
# lowercase-branch lookbehind -- deleting the lookbehind leaves both passing.
# `test_digit_ending_token_...` below is the one that exercises the lookbehind
# for a numeric-looking token.
def test_decimal_between_digits_does_not_split():
    text = "The lockfile drifted to 0.9012 in the diff."
    assert nlb.split_sentences(text) == [text]


def test_version_between_digits_does_not_split():
    text = "We pinned it to v2.1 for the release."
    assert nlb.split_sentences(text) == [text]


def test_version_at_clause_end_does_not_split():
    """`v2.1. renv`: unlike the internal-dot cases above, the trailing `.` here
    IS followed by whitespace, so `\\s+` matches -- the lookbehind is the sole
    guard (the char before the `.` is a digit). Mutation-verified: removing the
    lookbehind turns this into a false split."""
    text = "We shipped v2.1. renv restored it after."
    assert nlb.split_sentences(text) == [text]


def test_ellipsis_before_lowercase_does_not_split():
    """`wait... foo`: the only dot with a following space is the third, and the
    two characters immediately before it are both dots, so the `(?<=[a-z][a-z])`
    lookbehind fails there. The lookbehind -- not the immediate-whitespace guard
    -- is what blocks this one (mutation-verified: removing the lookbehind lets
    `wait...` split off)."""
    text = "wait... foo comes next here now."
    assert nlb.split_sentences(text) == [text]


def test_digit_ending_token_before_lowercase_does_not_split():
    """`plan9. really`: a token ending in a digit IS followed by whitespace and a
    lowercase word, so `\\s+` matches; the two-lowercase-letter lookbehind
    (`n9` is not two letters) is what refuses this split. Deleting the lookbehind
    turns this into a false split."""
    text = "It ships as plan9. really soon now here."
    assert nlb.split_sentences(text) == [text]


def test_single_letter_initial_before_lowercase_does_not_split():
    """`U.S. economy`: the terminal period follows a single uppercase letter,
    so the two-lowercase-letter lookbehind refuses the split."""
    text = "It is used across the U.S. economy at large."
    assert nlb.split_sentences(text) == [text]


@pytest.mark.parametrize(
    "text",
    [
        "It reached the U.S. Supreme Court in the end.",
        "She worked at the U.K. Dept of Health for years.",
        "Maps from the U.S. Geological Survey were used.",
    ],
)
def test_initialism_before_proper_noun_follower_does_not_split(text):
    """An initialism followed by a listed institution word continues the noun
    phrase, so its final dot is protected from the uppercase branch (gha#1927).
    Removing the `_protect_initialisms` call from `split_sentences` splits each."""
    assert nlb.split_sentences(text) == [text]


@pytest.mark.parametrize("text", [
    "Robert C. Martin described five principles for dividing a program.",
    "The book by David J. C. MacKay covers this.",
    "See [Daniel D. Sjoberg](https://example.org/) for the package.",
    "Robert C. Martin's *Clean Code* covers this.",
    "The paper by Conan B. O'Brien covers this.",
])
def test_a_middle_initial_does_not_split(text):
    """A middle initial continues a person's name (gha#3445)."""
    assert nlb.split_sentences(text) == [text]


@pytest.mark.parametrize("text,first", [
    # Lowercase before the letter: a point or a variable, not a name.
    ("Arrows run from A to Y. Arrows also run from U to L.", "Arrows run from A to Y."),
    ("It follows plan B. Changes come later.", "It follows plan B."),
    # A capitalized word that takes a letter as its label.
    ("He is Type A. Type B people are calm.", "He is Type A."),
    ("Take Vitamin C. Doctors advise it.", "Take Vitamin C."),
    ("Draw from Urn A. Replace the ball.", "Draw from Urn A."),
    ("This is Base R. Packages add more.", "This is Base R."),
    ("Predict Y. Hence the error is zero.", "Predict Y."),
    # A sentence opener after the letter.
    ("He met Robert C. The talk went well.", "He met Robert C."),
    ("He met Robert C. There was a talk.", "He met Robert C."),
    # A one-letter word after the letter opens a sentence or names a point.
    ("He met Robert C. A talk followed.", "He met Robert C."),
])
def test_a_letter_that_is_no_middle_initial_still_splits(text, first):
    """Each case loses its break when one guard of the rule is dropped."""
    assert nlb.split_sentences(text)[0] == first


def test_an_opener_is_matched_as_a_whole_word():
    text = "The book by Ada B. Thelen covers this."
    assert nlb.split_sentences(text) == [text]


def test_initialism_before_other_capital_still_splits():
    """A capitalized word that is not a listed follower starts a new sentence."""
    text = "It moved to the U.S. Then it grew quickly."
    assert nlb.split_sentences(text) == [
        "It moved to the U.S.",
        "Then it grew quickly.",
    ]


@pytest.mark.parametrize(
    "text, first",
    [
        ("Prices rose in the U.S. First, wages fell.", "Prices rose in the U.S."),
        ("We met at 5 p.m. First, we reviewed the logs.", "We met at 5 p.m."),
        ("The hearing began at 9 a.m. Court reporters were present.", "The hearing began at 9 a.m."),
        ("He flew back to the U.K. Court records show he lied.", "He flew back to the U.K."),
        ("Our office is in the U.S. Congress has not acted yet.", "Our office is in the U.S."),
        ("It reached the U.S. Deptford is next on the list.", "It reached the U.S."),
    ],
)
def test_initialism_before_a_sentence_opener_still_splits(text, first):
    """A word that often opens a sentence is not a follower, a follower must
    end at a word boundary (`Deptford`), and a lowercase initialism is never
    protected, so each of these still splits (gha#1927)."""
    assert nlb.split_sentences(text)[0] == first


@pytest.mark.parametrize(
    "text",
    [
        'See <img src="fig.png" alt="Fig. 1. The model"> for the layout.',
        'Click <a href="x.html" title="Done! Next step">here</a> to go on.',
        "Read <?php echo 'A. B'; ?> carefully before use.",
        "See <abbr title='Fig. 1. The'>this</abbr> for the layout.",
        'See <IMG ALT="Fig. 1. The model"> for the layout.',
        'See <my-widget title="Fig. 1. The model"> for the layout.',
        'Draw <circle r="1" title="Fig. 1. A circle"/> for the layout.',
    ],
)
def test_punctuation_inside_inline_html_tag_does_not_split(text):
    """A dot, `!` or `?` inside a tag or attribute is markup, not a sentence
    end (gha#1927, ported from gla). Removing the `_INLINE_HTML_TAG_RE` line
    from `split_sentences` splits each of these."""
    assert nlb.split_sentences(text) == [text]


def test_sentence_end_outside_inline_html_tag_still_splits():
    """Protecting a tag's punctuation leaves the prose around it alone."""
    text = 'It ends <span class="x">here</span>. Then more follows.'
    assert nlb.split_sentences(text) == [
        'It ends <span class="x">here</span>.',
        "Then more follows.",
    ]


@pytest.mark.parametrize(
    "markup",
    [
        "<https://example.com/a.b>",
        "<http://x.org>",
        "a < b. Then c > d",
        "n<k holds. Then m>k",
        "i<p holds. Then q>i",
        "<!DOCTYPE x. Y>",
        "<![CDATA[A. B]]>",
    ],
)
def test_autolink_and_comparison_are_not_inline_html_tags(markup):
    """An autolink has `:` after its name, a comparison has a space after `<`
    or a dotted word Pandoc rejects as an attribute name, and Pandoc reads a
    declaration or CDATA section as text, so none of these is a tag."""
    assert nlb._INLINE_HTML_TAG_RE.search(markup) is None


def test_semicolon_inside_inline_html_attribute_is_not_a_clause_break():
    """A `;` in a `style` attribute is markup, so strip_inline_markup drops the
    tag and a long line carrying only that `;` is not flagged."""
    text = (
        '<span style="color: red; margin: 0">This sentence is long enough '
        "to pass the length gate on its own words.</span>"
    )
    assert ";" not in nlb.strip_inline_markup(text)
    assert not nlb.has_late_semicolon(text)


def test_semicolon_after_inline_html_tag_is_still_a_clause_break():
    """Stripping a tag keeps the prose `;` that follows it."""
    text = (
        'Read the <abbr title="a.k.a.">notes</abbr> first; then run every '
        "check the guide lists before you push anything."
    )
    assert "first; then" in nlb.strip_inline_markup(text)
    assert nlb.has_late_semicolon(text)


@pytest.mark.parametrize(
    "text, first",
    [
        ("We assume n<k holds. Then m>k is false.", "We assume n<k holds."),
        ("We assume i<p holds. Then q>i is false.", "We assume i<p holds."),
        ("Read <!DOCTYPE x. Y> before use.", "Read <!DOCTYPE x."),
        ("Read <![CDATA[A. B]]> before use.", "Read <![CDATA[A."),
    ],
)
def test_text_pandoc_does_not_read_as_html_still_splits(text, first):
    """Pandoc's markdown reader renders each of these as text (a dotted word
    is not an attribute name, and it has no declarations or CDATA), so the
    check must still see the sentence break inside it."""
    assert nlb.split_sentences(text)[0] == first


def test_inline_html_tags_do_not_count_toward_the_length_gate():
    """Tags are markup (rule 13), so they do not count toward the length gate.
    The prose is under the gate, and keeping the closing tag alone would put
    it over, so this also pins the closing-tag alternative."""
    text = (
        "Read the <span>guide</span> first; then run every check that it "
        "lists before you push."
    )
    prose = (
        "Read the guide first; then run every check that it lists before "
        "you push."
    )
    assert nlb.strip_inline_markup(text) == prose
    assert len(prose) < nlb._DEFAULT_CLAUSE_MIN_LENGTH
    assert len(prose) + len("</span>") >= nlb._DEFAULT_CLAUSE_MIN_LENGTH
    assert not nlb.has_late_semicolon(text)


@pytest.mark.parametrize(
    "text",
    [
        'See [the guide](https://x.org/a.html "Fig. 1. The guide") for it.',
        "See [the guide](https://x.org/a.html 'Fig. 1. The guide') for it.",
        "See [the guide](https://x.org/a.html (Fig. 1. The guide)) for it.",
        "See [the guide](<https://x.org/a b.html?Q. R>) for details.",
        "See [the page](https://x.org/A_(b. C)) for it.",
        "See [the page](https://x.org/O'Brien. Then) for details.",
        "See [the page](https://x.org/a. B) for details.",
        "See [x](u\\) b. C) for details.",
        'See [x](u "a) b. C") for details.',
        "See [x](u 'a. B' ) for details.",
        'See [x](u "a \\"b. C\\" d") for details.',
        "See [x](<a)b. C>) for details.",
        'See [x](<a b> "T. U") for details.',
        "See [x](<a\\>b. C>) for details.",
        "See [a [b] c](u. C) for details.",
        "See [`x]`](u. C) for details.",
    ],
)
def test_punctuation_inside_link_target_does_not_split(text):
    """A link target is URL or title text, never a sentence boundary
    (gha#1927, ported from gla). Each case is one Pandoc link: a title with
    `. `, an angle-bracket destination, balanced parentheses, an apostrophe
    with no space before it, an escaped `)`, and a `)` inside a title."""
    assert nlb.split_sentences(text) == [text]


@pytest.mark.parametrize(
    "text, spans",
    [
        ("See [x](u. Then go.", []),
        ('See [x](u "a. B) c. D ok.', []),
        ('See [x](u "a" b) c. D ok.', []),
        ("[a](b) one. Two [c](d \"T. U\") three.", ["](b)", '](d "T. U")']),
        ("See [x]( u ) ok.", ["]( u )"]),
        # A quote inside nested parentheses is destination text, not a title.
        ('See [x](u_(a "b) c. D) ok.', ['](u_(a "b) c. D)']),
        # A backslash escapes a quote inside a title.
        ('See [x](u "a \\"b. C\\" d") ok.', ['](u "a \\"b. C\\" d")']),
        # An angle-bracket destination runs to its `>`.
        ("See [x](<a)b. C>) ok.", ["](<a)b. C>)"]),
        ('See [x](<a b> "T. U") ok.', ['](<a b> "T. U")']),
        ("See [x](<a b>c) ok.", []),
        ("See [x](<a b ok.", []),
        # An escaped `]` closes no link text.
        ("See [x\\](u. C) ok.", []),
        # An escaped `>` does not end an angle-bracket destination.
        ("See [x](<a\\>b. C>) ok.", ["](<a\\>b. C>)"]),
        # Link text may hold balanced brackets, and a code span holding `]`.
        ("See [a [b] c](u. C) ok.", ["](u. C)"]),
        ("See [`x]`](u. C) ok.", ["](u. C)"]),
        # A `]` that closes no `[` ends link text wrapped from the line before,
        # unless a `[` comes earlier on the line. Reading a half-open interval
        # such as `(a, b](c. D)` as a link is the accepted cost.
        ("continued](u. C) here.", ["](u. C)"]),
        ("The pair (a, b](c. Then d) is half-open.", ["](c. Then d)"]),
        ("See x](u. Then y) more.", ["](u. Then y)"]),
        ("See \\[x](u. Then y) more.", []),
        # A `]` that closes a footnote reference ends no link.
        ("See [a](b](u. C) ok.", []),
        ("See [^1](u. C) ok.", []),
        # Pandoc reads `^[a note](u)` as a `^` and then a link.
        ("See ^[a note](here. There) ok.", ["](here. There)"]),
        # A quote followed by a letter or digit opens a nested quotation,
        # which must close before the title can.
        ('See [a](u "a "b" c. D") ok.', ['](u "a "b" c. D")']),
        ('See [a](u "t."x") ok.', []),
        ('See [a](u "t" ) ok.', ['](u "t" )']),
        # An escaped quote before a space does not close the title.
        ('See [x](u "a\\" b. C") ok.', ['](u "a\\" b. C")']),
        # An angle destination needs no space before its title.
        ('See [x](<u>"t. T") ok.', ['](<u>"t. T")']),
        # A reference link followed by text: Pandoc reads no link.
        ("See [x][r](u. B) ok.", []),
        ("See [x][](u. B) ok.", []),
        # An unmatched `]` before the `[` does not make a reference link.
        ("[a]][b](u. B)", ["](u. B)"]),
        # A `[` inside a code span does not block a wrapped link target.
        ("the `a[0]` value continued](u. Then y) ok.", ["](u. Then y)"]),
        # Only a well-formed note label makes a footnote reference.
        ("See [^1](u. C) ok.", []),
        ("See [^x-y](u. C) ok.", []),
        ("See [^a b](u. C) ok.", ["](u. C)"]),
        ("See [^](u. C) ok.", ["](u. C)"]),
        ("See [^x^](u. C) ok.", ["](u. C)"]),
        # An unclosed `<` is ordinary destination text.
        ("See [x](<a b. C) ok.", ["](<a b. C)"]),
        ('See [x](<a b. C "t") ok.', ['](<a b. C "t")']),
    ],
)
def test_link_target_spans_match_pandoc(text, spans):
    """Each expected span is what `quarto pandoc -t json` (Pandoc 3.10)
    reads as a link, except the rows marked as wrapped links.
    Those record the one-line heuristic for link text wrapped from the
    line before, where Pandoc, given the line alone, reads no link.
    An unclosed `](`, an unclosed title, and a title followed by more
    text are not links, so their text stays prose."""
    skip = nlb._LINK_SKIP
    assert [text[a:b] for a, b in nlb.link_target_spans(text, skip)] == spans


@pytest.mark.parametrize(
    "text, first",
    [
        ('See [x](u "a. B) c. D ok.', 'See [x](u "a.'),
        ('See [x](u "a" b) c. D ok.', 'See [x](u "a" b) c.'),
        ("Read [it](x.html). Then go.", "Read [it](x.html)."),
        ("See [x](<a b>c) ok. Then go.", "See [x](<a b>c) ok."),
        # A `](` inside a code span, an HTML tag or comment, or math
        # opens no link, so it cannot hide the sentence end after it.
        ("See `[x](y` now. Then z) more.", "See `[x](y` now."),
        ('Use <a href="[x](y">here</a> now. Then z) more.',
         'Use <a href="[x](y">here</a> now.'),
        ("Map $[f](x$ now. Then z) more.", "Map $[f](x$ now."),
        ("A <!-- [x](y --> b. C) d ok.", "A <!-- [x](y --> b."),
        ("See \\[x](u. Then y) more.", "See \\[x](u."),
        ("See [a](b](u. C) ok.", "See [a](b](u."),
        ("See [^1](u. C) ok.", "See [^1](u."),
    ],
)
def test_sentence_end_outside_link_target_still_splits(text, first):
    """Prose around a link, and text that only looks like a link, still
    splits at its sentence ends."""
    assert nlb.split_sentences(text)[0] == first


def test_wrapped_link_target_is_stripped():
    """A link whose text began on the line before still has its target
    stripped, so a long relative path is not a clause or length finding
    (gha#1927 review)."""
    text = ("continued](../chapters/a-very-long/relative/path/name.qmd"
            "#sec-a-long-anchor) holds here; then more.")
    assert nlb.strip_inline_markup(text) == "continued] holds here; then more."


def test_markup_holding_link_opener_keeps_its_clause_break():
    """strip_inline_markup reads no link from a `](` inside an HTML tag or
    comment, or math, so a `;` after it is still a clause break."""
    for opener in ('<a href="[x](y">', "<!-- [x](y -->", "$[f](x$"):
        text = "Use " + opener + " here; then z) goes on for a long while."
        assert ";" in nlb.strip_inline_markup(text)


@pytest.mark.parametrize(
    "text",
    ["[x](" * 8000, "[x](a(" * 8000 + ")", "[x](a " * 8000,
     "[x](" + "(" * 8000 + ")" * 8000,
     "[x](<a" * 8000 + ">" + " " * 32000 + "x",
     "[" * 8000 + "x](" * 8000,
     '[x](u "a"b' * 8000, "[x](u 'a'b" * 8000],
)
def test_link_target_scan_is_linear(text):
    """A line of many `](` openers is scanned quickly; the first port took
    seconds on such lines (gha#1927 review). Each opens its link text with
    `[`, or the scan would skip it before walking anything."""
    start = time.perf_counter()
    nlb.split_sentences(text)
    nlb.strip_inline_markup(text)
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize(
    "text",
    ["<!--" * 8000, "<!--" * 8000 + "[x](u)",
     "`" * 8000 + "[x](u)", "` `` " * 3000 + "[x](u)"],
)
def test_link_skip_spans_are_linear(text):
    """The skip spans are found only on a line with a `](`, and by scans
    that read the line once, so an unclosed `<!--` or a long backtick run
    stays fast (gha#1927 review)."""
    start = time.perf_counter()
    nlb.split_sentences(text)
    nlb.link_target_spans(text, nlb._LINK_SKIP)
    assert time.perf_counter() - start < 1.0


def test_skip_spans_keep_the_two_callers_in_step():
    """split_sentences keeps code spans and strip_inline_markup drops them,
    but both read the same wrapped link target past a `[` in code."""
    text = "the `a[0]` value continued](u. Then y) ok."
    assert nlb.split_sentences(text) == [text]
    assert nlb.strip_inline_markup(text) == "the  value continued] ok."


def test_link_target_with_parentheses_and_title_is_stripped_whole():
    """strip_inline_markup drops the whole target, so a `;` inside a
    parenthesized destination or a quoted title is not a clause break."""
    for target in ('(https://x.org/a_(b;c).html)',
                   '(https://x.org/a.html "Step 1; then step 2")'):
        text = "Open [the setup guide]" + target + " before you edit it."
        assert nlb.strip_inline_markup(text) == (
            "Open [the setup guide] before you edit it."
        )


def test_dotted_abbreviation_before_lowercase_does_not_split():
    """`a.m.`: the terminal period follows `.m`, not two lowercase letters."""
    text = "The build starts at 9 a.m. sharp every day."
    assert nlb.split_sentences(text) == [text]


def test_single_letter_word_before_lowercase_does_not_split():
    """A one-letter token like `a.` is not a genuine word ending."""
    text = "Option a. really works well in practice here."
    assert nlb.split_sentences(text) == [text]


def test_quoted_fragment_before_lowercase_does_not_split():
    """A mid-sentence quoted or parenthesized fragment ending in `.` followed by
    a lowercase word must NOT split: the lowercase branch has no closing-char
    class, so the `"` between the `.` and the space blocks `\\s+`. (The uppercase
    branch safely carries closers -- #397 added `*`/`_` to catch `**bold.**` --
    because its uppercase-follower lookahead refuses this mid-construct case; a
    lowercase follower does not, so a closer here would over-split.)"""
    text = 'He said "stop that." and then walked away.'
    assert nlb.split_sentences(text) == [text]


def test_lowercase_abbreviation_before_lowercase_does_not_split():
    """A lowercase `sec.` before a lowercase word is mid-sentence, so it must not
    split. Its lowercase form is protected only on the lowercase branch (via
    `_ABBREV_LOWER_RE`, applied after the uppercase branch runs)."""
    text = "Set the timeout to 3 sec. then wait a while."
    assert nlb.split_sentences(text) == [text]


def test_lowercase_abbreviation_before_uppercase_does_split():
    """The mirror of the previous test: the same lowercase unit abbreviation
    before an UPPERCASE follower IS a genuine sentence boundary and must split.
    This is why the lowercase-form protection is scoped to the lowercase branch
    only -- registering it on both branches (an earlier attempt) silently
    un-split `... ms. The next ...`. Regression guard for round-3 finding."""
    assert nlb.split_sentences(
        "It took 300 ms. The next run was faster."
    ) == ["It took 300 ms.", "The next run was faster."]
    assert nlb.split_sentences(
        "Refer to sec. The details are listed there."
    ) == ["Refer to sec.", "The details are listed there."]


def test_added_time_unit_before_lowercase_does_not_split():
    """`min` is added to the lowercase-only list because bare time units are
    common in this repo's timeout/duration prose; it must not false-split
    before a lowercase word."""
    text = "Set the retry backoff to 5 min. and then give up."
    assert nlb.split_sentences(text) == [text]


def test_incidental_lowercase_abbrev_before_lowercase_does_not_split():
    """`ms.` lands in the lowercase-only list incidentally -- as the lowercased
    form of the `Ms` title abbreviation, not a deliberate unit addition like
    `min` -- but it falls in the same duration prose, so pin its
    lowercase-follower behavior. (Its uppercase-follower case, which must still
    split, is covered by test_lowercase_abbreviation_before_uppercase_does_split
    above.)"""
    text = "It took 300 ms. then it retried the request."
    assert nlb.split_sentences(text) == [text]


def test_no_as_a_word_before_lowercase_does_split():
    """A lowercase `no.` is the English word ending a sentence, so it should
    split: `No` is protected only in its listed (title) case, not lowercase."""
    assert nlb.split_sentences("The answer is no. renv handles it fine.") == [
        "The answer is no.",
        "renv handles it fine.",
    ]


def test_number_abbreviation_before_uppercase_does_not_split():
    """`Item No. Three`: `No.` (the "number" abbreviation) must stay protected on
    the pre-existing uppercase branch. `_ABBREV_RE` runs before both branches, so
    the abbreviation list has to keep `No` for this case even though a lowercase
    `no.` splits (previous test). Regression guard for round-2 finding."""
    text = "Item No. Three is the failing one here."
    assert nlb.split_sentences(text) == [text]


def test_all_caps_abbreviation_lookalike_still_splits():
    """An ALL-CAPS abbreviation-lookalike (`SEC.`) is deliberately not protected,
    so a genuine sentence boundary after it still splits -- a blanket IGNORECASE
    would have added a false negative here."""
    assert nlb.split_sentences(
        "It was filed with the SEC. The case dragged on for years."
    ) == [
        "It was filed with the SEC.",
        "The case dragged on for years.",
    ]


# ── Sentence boundary before digit, paren, or underscore opener (#878) ────────

def test_digit_sentence_start_is_split():
    """A sentence opening with a digit is a sentence boundary (#878).

    Prose in this corpus routinely opens sentences with counts or numbers,
    e.g. '19 sites across 18 hooks...'.
    """
    assert nlb.split_sentences(
        "The blast radius is the whole tree, not one guard. "
        "19 sites across 18 hooks computed a path from file this way."
    ) == [
        "The blast radius is the whole tree, not one guard.",
        "19 sites across 18 hooks computed a path from file this way.",
    ]
    assert nlb.split_sentences(
        "The test suites carry a second half. 15 suites used the same spelling."
    ) == [
        "The test suites carry a second half.",
        "15 suites used the same spelling.",
    ]


def test_open_paren_sentence_start_is_split():
    """A sentence opening with an open parenthesis is a boundary (#878).

    Prose often opens a follow-on parenthetical sentence, e.g. '(Measured ...)'.
    """
    assert nlb.split_sentences(
        "The test suite passed. (Measured on 2026-09-13.)"
    ) == [
        "The test suite passed.",
        "(Measured on 2026-09-13.)",
    ]
    assert nlb.split_sentences(
        "Completed the initial phase (v1). (Measured on 2026-09-13.)"
    ) == [
        "Completed the initial phase (v1).",
        "(Measured on 2026-09-13.)",
    ]


def test_underscore_emphasis_sentence_start_is_split():
    """A sentence opening with markdown underscore emphasis is a boundary (#878)."""
    assert nlb.split_sentences(
        "First claim was established. _Explanation follows in italic._"
    ) == [
        "First claim was established.",
        "_Explanation follows in italic._",
    ]


def test_abbreviation_before_digit_does_not_split():
    """Standard abbreviations before numbers must remain protected."""
    assert nlb.split_sentences("See Fig. 1 for details.") == [
        "See Fig. 1 for details."
    ]
    assert nlb.split_sentences("Item No. 2 is ready.") == [
        "Item No. 2 is ready."
    ]
    assert nlb.split_sentences("Refer to Sec. 4 of the manual.") == [
        "Refer to Sec. 4 of the manual."
    ]
    assert nlb.split_sentences("Wait ca. 10 minutes before retrying.") == [
        "Wait ca. 10 minutes before retrying."
    ]


def test_page_locator_before_digit_does_not_split():
    """A citation's `p. N` locator is not a sentence end (gha#998)."""
    assert nlb.split_sentences("The book says so [@h, p. 331].") == [
        "The book says so [@h, p. 331]."
    ]
    assert nlb.split_sentences("See [@h, Chapter 7, p. 194] for it.") == [
        "See [@h, Chapter 7, p. 194] for it."
    ]


def test_page_locator_protection_needs_a_digit_follower():
    """`p.` before an uppercase word still splits, so `p` stays out of _ABBREVS."""
    assert nlb.split_sentences("Plot variable p. Then fit it.") == [
        "Plot variable p.",
        "Then fit it.",
    ]
    assert nlb.split_sentences("Step one ends at p. 2 more steps follow.") == [
        "Step one ends at p. 2 more steps follow."
    ]


@pytest.mark.parametrize("word", ["sec", "ch", "eq", "fig", "vol", "no"])
def test_lowercase_locator_before_digit_does_not_split(word):
    """A citation's `sec. 4.2` locator is not a sentence end (gha#2042)."""
    line = f"A different line gives different predictions [@h, {word}. 4.2]."
    assert nlb.split_sentences(line) == [line]


@pytest.mark.parametrize("word", ["sec", "ch", "eq", "fig", "vol", "no"])
def test_lowercase_locator_word_before_a_capital_still_splits(word):
    line = f"The last word is {word}. Then more text follows."
    assert nlb.split_sentences(line) == [
        f"The last word is {word}.", "Then more text follows."
    ]


@pytest.mark.parametrize("word", [
    "chap", "chaps", "Chap", "secs", "Secs", "eqs", "figs", "vols", "nos", "para", "paras", "bk",
])
def test_other_locator_forms_before_digit_do_not_split(word):
    """The locator that failed on lds#3613, and its family (gha#2303)."""
    line = f"[@barocas2023fairness, {word}. 3]:"
    assert nlb.split_sentences(line) == [line]
    assert nlb.split_sentences(f"The word is {word}. Then more.") == [f"The word is {word}.", "Then more."]


PRAGMA = "<!-- check-term-links: allow: the verb, not the term; linked earlier -->"


def test_punctuation_in_a_comment_is_not_a_break():
    """A comment never renders, so a pragma's reason is not prose (gha#2324)."""
    prose = "The forward path adds one predictor at a time and keeps the best one."
    assert nlb.classify_line(f"{prose} {PRAGMA}") is None
    assert nlb.classify_line(f"{prose[:-1]} <!-- why. Because it does. -->") is None


def test_a_comment_hides_only_itself():
    prose = "The forward path adds one predictor at a time"
    late = f"{prose}; the backward path drops one at a time instead {PRAGMA}"
    assert nlb.classify_line(late) == "clause"
    assert nlb.classify_line(f"{prose}. Then it stops. {PRAGMA}") == "sentence"
    # Unclosed, escaped, or shown in a code span: not a comment.
    assert nlb.classify_line("Type \\<!-- to begin. Then type --> to end.") == "sentence"
    assert nlb.classify_line(f"{prose} <!-- open; {prose}") == "clause"
    assert nlb.classify_line(
        f"{prose} `<!--`; the backward path drops one at a time `-->`"
    ) == "clause"


def test_a_comment_opener_in_a_code_span_does_not_hide_the_next_comment():
    line = ("Write `<!--` to open a comment, and this line runs on past the "
            "limit <!-- why; because -->")
    assert nlb.classify_line(line) is None


def test_a_backtick_in_one_comment_does_not_hide_the_next_comment():
    line = ("<!-- a ` tick --> This line runs on well past the limit so that "
            "only its length matters here <!-- why; see `x` -->")
    assert nlb.classify_line(line) is None


def test_many_comments_on_one_line_scan_in_linear_time():
    line = "`a` <!-- b; c --> " * 20000
    begin = time.perf_counter()
    nlb._sub_comments(line, lambda comment: "")
    assert time.perf_counter() - begin < 5


@pytest.mark.parametrize("line", [
    "The answer is no. 2 of the cases still fail.",
    "Each step takes 3 sec. 10 steps are needed.",
])
def test_locator_word_before_a_digit_is_the_accepted_cost(line):
    assert nlb.split_sentences(line) == [line]


def test_digit_start_line_is_flagged_end_to_end():
    """The detector, not just the splitter: a line with a digit-led sentence reports."""
    flagged = nlb.classify_line(
        "The blast radius is the whole tree, not one guard. "
        "19 sites across 18 hooks computed a path."
    )
    assert flagged == "sentence"


def test_open_paren_line_is_flagged_end_to_end():
    """The detector flags a line whose second sentence opens with a paren."""
    flagged = nlb.classify_line(
        "The test suite passed. (Measured on 2026-09-13.)"
    )
    assert flagged == "sentence"


# ── prose_line_numbers ───────────────────────────────────────────────────────

def test_frontmatter_and_heading_excluded():
    text = "---\ntitle: x\n---\n# Heading\nPara line.\n"
    assert nlb.prose_line_numbers(text) == {5}


def test_fenced_code_excluded():
    text = "Intro line.\n```\ncode with a period. not prose.\n```\nOutro line.\n"
    assert nlb.prose_line_numbers(text) == {1, 5}


def test_table_and_hr_excluded():
    text = "| a | b. two sentences. |\n| - | - |\n---\nParagraph text.\n"
    assert nlb.prose_line_numbers(text) == {4}


def test_multiline_html_comment_excluded():
    text = (
        "<!--\n"
        "Interior comment line. Two sentences here.\n"
        "-->\n"
        "Real prose line.\n"
    )
    assert nlb.prose_line_numbers(text) == {4}


def test_single_line_html_comment_excluded():
    text = "<!-- one-line comment -->\nReal prose line.\n"
    assert nlb.prose_line_numbers(text) == {2}


def test_blockquote_prose_is_checked():
    text = "> First sentence. Second sentence.\n"
    assert nlb.prose_line_numbers(text) == {1}


def test_blockquote_bullet_and_blank_excluded():
    text = "> - a bullet\n>\n> prose line\n"
    assert nlb.prose_line_numbers(text) == {3}


def test_blockquote_nested_fence_excluded():
    text = "> ```\n> code with a period. not prose.\n> ```\n> prose line\n"
    assert nlb.prose_line_numbers(text) == {4}


# ── line_content ─────────────────────────────────────────────────────────────

def test_bullet_marker_is_stripped():
    assert nlb.line_content("- some text here") == "some text here"


def test_lettered_list_marker_is_stripped():
    assert nlb.line_content("a. Compute the loss.") == "Compute the loss."
    assert nlb.line_content("   B.  Explain why.") == "Explain why."


def test_initial_is_not_a_list_marker():
    # Pandoc needs two spaces after an uppercase marker, so "J. Smith" is prose.
    assert nlb.line_content("J. Smith wrote X.") == "J. Smith wrote X."
    assert nlb.line_content("- J. Smith wrote X.") == "J. Smith wrote X."


def test_blockquote_initial_is_checked():
    text = "> J. Smith argued X. He also argued Y.\n"
    assert nlb.prose_line_numbers(text) == {1}


def test_blockquote_uppercase_list_marker_excluded():
    text = "> B.  Explain why.\n"
    assert nlb.prose_line_numbers(text) == set()


def test_blockquote_prefix_is_stripped():
    assert nlb.line_content("> some text here") == "some text here"


def test_plain_line_is_returned_stripped():
    assert nlb.line_content("  plain text  ") == "plain text"


def test_emphasized_bullet_marker_is_stripped():
    assert (
        nlb.line_content("**1.** Only the sign constraint.")
        == "Only the sign constraint."
    )
    assert (
        nlb.line_content("- **1.** Only the sign constraint.")
        == "Only the sign constraint."
    )
    assert (
        nlb.line_content("> **1.** Only the sign constraint.")
        == "Only the sign constraint."
    )
    assert (
        nlb.line_content("> - **1.** Only the sign constraint.")
        == "Only the sign constraint."
    )


# ── diff-scoping (find_violations), against small throwaway git repos ───────

def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True)
    return tmp_path


def _commit(tmp_path: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=tmp_path, check=True)


def _find(tmp_path: Path, base_ref: str = "", globs=("*.md",), scope_mode: str = "auto"):
    import os
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        return nlb.find_violations(
            base_ref, list(globs), [],
            nlb._DEFAULT_CLAUSE_BREAKS, nlb._DEFAULT_CLAUSE_MIN_LENGTH,
            scope_mode,
        )
    finally:
        os.chdir(cwd)


def _checkout(tmp_path: Path, *args: str) -> None:
    subprocess.run(["git", "checkout", "-q", *args], cwd=tmp_path, check=True)


def _current_branch(tmp_path: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=tmp_path, check=True, capture_output=True, encoding="utf-8",
    ).stdout.strip()


def _find_naive(tmp_path: Path, base_ref: str, globs=("*.md",)):
    """Same as `_find`, but with `_merge_base` monkeypatched to return
    `base_ref`'s own SHA -- simulating a regression that diffs directly
    against `base_ref` instead of the true (possibly older) merge base.
    Used as the control that proves a merge-base-anchoring test would
    actually catch such a regression, rather than passing on a diff that
    would have been empty either way.
    """
    sha = subprocess.run(
        ["git", "rev-parse", base_ref], cwd=tmp_path, check=True,
        capture_output=True, encoding="utf-8",
    ).stdout.strip()
    orig_merge_base = nlb._merge_base
    nlb._merge_base = lambda ref: sha
    try:
        return _find(tmp_path, base_ref=base_ref, globs=globs)
    finally:
        nlb._merge_base = orig_merge_base


def test_diff_scope_flags_newly_added_violation(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- Two sentences. On one line.\n"
    )
    _commit(tmp_path, "add violation")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("notes.md", 4)]
    assert [v.reason for v in violations] == ["sentence"]


def test_diff_scope_does_not_reflag_pre_existing_drift(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("- Fine as-is. Two sentences here.\n")
    _commit(tmp_path, "base with pre-existing drift")
    (tmp_path / "notes.md").write_text(
        "- Fine as-is. Two sentences here.\n- A brand-new short bullet.\n"
    )
    _commit(tmp_path, "unrelated addition")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []


# -- gha#684: moved (relocated) content is not new content ------------------
#
# A PR that moves an existing block into a brand-new file shows every moved
# line as added -- there is no deletion of the source to pair against, since
# the source file still exists (modified, not deleted) -- so without the
# base-tree membership check, every previously-grandfathered line in the new
# file reflags. These four pin both directions: a verbatim move stays exempt,
# and anything actually new (a new line, or a line edited during the move)
# still flags.

def test_moved_block_to_new_file_is_not_flagged(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with pre-existing drift")
    (tmp_path / "notes.md").write_text("# Notes\n")
    (tmp_path / "moved.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "split the drift into a new file")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []


def test_new_violation_in_new_file_is_still_flagged(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "fresh.md").write_text("- Genuinely new. Two sentences.\n")
    _commit(tmp_path, "new file with a new violation")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("fresh.md", 1)]


def test_mixed_moved_and_new_lines_flags_only_the_new_one(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with pre-existing drift")
    (tmp_path / "notes.md").write_text("# Notes\n")
    (tmp_path / "moved.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
        "- Genuinely new. Two sentences.\n"
    )
    _commit(tmp_path, "split plus a new violation")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("moved.md", 2)]


def test_line_edited_during_move_is_flagged(tmp_path):
    # The exemption is verbatim-only: editing the line while relocating it is
    # new writing, so it must flag even though most of the text pre-exists.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with pre-existing drift")
    (tmp_path / "notes.md").write_text("# Notes\n")
    (tmp_path / "moved.md").write_text(
        "- Grandfathered drift, reworded in transit. Two sentences on one line.\n"
    )
    _commit(tmp_path, "move with an edit")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("moved.md", 1)]


def test_duplicate_of_untouched_base_line_is_still_flagged(tmp_path):
    # The exemption is keyed on the diff's own deleted lines, never on mere
    # membership in the base tree: a genuinely new line that happens to
    # duplicate a pre-existing line in a file this PR never touched is new
    # writing, and exempting it would hand authors a silent bypass (write any
    # known-grandfathered line verbatim and the check waves it through).
    _init_repo(tmp_path)
    (tmp_path / "untouched.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with pre-existing drift elsewhere")
    (tmp_path / "fresh.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "new file duplicating an untouched line")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("fresh.md", 1)]


def test_one_deletion_exempts_at_most_one_addition(tmp_path):
    # The deleted-lines record is a multiset: deleting a violating line once
    # while adding its exact text three times exempts only one of the three,
    # so a single legitimate deletion cannot launder unlimited duplicates.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with pre-existing drift")
    (tmp_path / "notes.md").write_text("# Notes\n")
    (tmp_path / "a.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    (tmp_path / "b.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    (tmp_path / "c.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "one deletion, three identical additions")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert len(violations) == 2


def test_two_deletions_exempt_two_additions(tmp_path):
    # The legitimate mirror of the case above: a base file carrying two
    # identical grandfathered lines that both move keeps both exemptions.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- Grandfathered drift. Two sentences on one line.\n"
        "\n## Later\n\n- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with the same drift twice")
    (tmp_path / "notes.md").write_text("# Notes\n\n## Later\n")
    (tmp_path / "a.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    (tmp_path / "b.md").write_text(
        "- Grandfathered drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "two deletions, two identical additions")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []


def test_moved_line_starting_with_two_dashes_is_exempt(tmp_path):
    # In the raw diff a deleted line whose content starts with "--" renders
    # as "---<content>", which prefix-sniffing mistook for a file header and
    # dropped from the deleted set, denying a real move its exemption. The
    # parser now decides header-vs-body by hunk position instead.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n-- Dashed drift, yes. Two sentences on one line.\n"
    )
    _commit(tmp_path, "base with dashed drift")
    (tmp_path / "notes.md").write_text("# Notes\n")
    (tmp_path / "moved.md").write_text(
        "-- Dashed drift, yes. Two sentences on one line.\n"
    )
    _commit(tmp_path, "move the dashed line")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []


def test_added_line_starting_with_two_pluses_is_still_flagged(tmp_path):
    # The added-line mirror: "++<content>" renders as "+++<content>", which
    # prefix-sniffing mistook for a file header -- skipping the line AND
    # desynchronizing the line counter for everything after it. Both the
    # dashed line and the ordinary one after it must be flagged, at the
    # right line numbers.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n++ Plussed drift, yes. Two sentences on one line.\n"
        "- Ordinary new drift. Two sentences on one line.\n"
    )
    _commit(tmp_path, "add a plussed line and an ordinary one")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [
        ("notes.md", 3), ("notes.md", 4)]


def test_unresolvable_base_ref_skips_rather_than_scanning_whole_tree(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("- Long-standing violation. Two sentences.\n")
    _commit(tmp_path, "only commit")

    violations, skipped = _find(tmp_path, base_ref="deadbeefdeadbeef")
    assert skipped
    assert violations == []


def test_empty_base_ref_skips_rather_than_scanning_whole_tree(tmp_path):
    # No base to diff against (e.g. a push run) must never fall back to a
    # whole-tree scan -- that would defeat the entire point of diff-scoping,
    # reflagging every pre-existing long line the corpus already carries.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("- A violation. Right here.\n")
    _commit(tmp_path, "only commit")

    violations, skipped = _find(tmp_path, base_ref="")
    assert skipped
    assert violations == []


# -- working-tree-aware scope (gha#825) --------------------------------------
#
# `_added_line_numbers` used to diff `<base>...HEAD` -- committed only -- then
# read line *content* from the working tree, so a local run before committing
# reported "No lines missing semantic breaks" about lines it never examined.
# These pin the fix: "auto" scope widens to the working tree when it carries
# a change to a matched file, a committed run is unaffected (the control),
# a clean run of either scope reports how many lines it actually examined,
# and the merge-base anchor a stale base once relied on is unchanged.

def test_uncommitted_violation_is_flagged_in_auto_scope(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    # Add a violating line WITHOUT committing it.
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- Two sentences. On one line.\n"
    )

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("notes.md", 4)]
    assert [v.reason for v in violations] == ["sentence"]


def test_same_violation_committed_is_the_control(tmp_path):
    # Same bytes as the case above, committed instead of left uncommitted --
    # this is what already worked before gha#825, and must keep working.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- Two sentences. On one line.\n"
    )
    _commit(tmp_path, "commit the violation")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("notes.md", 4)]
    assert [v.reason for v in violations] == ["sentence"]


# -- C-quoted and unusual file names (gha#1927) --------------------------------
#
# git C-quotes a name holding a quote, backslash or tab even under
# core.quotepath=false, and ends a diff header with a tab when the name holds
# a space. Before gha#1927 the diff parser sliced the raw header, so such a
# file was recorded under a garbage path whose content could not be read, and
# its violations were never reported.

@pytest.mark.parametrize("name", [
    'say "hi".md',
    "back\\slash.md",
    "with space.md",
    "tab\there.md",
    "caf\u00e9.md",
])
@pytest.mark.parametrize("committed", [True, False])
def test_unusual_file_name_is_flagged_under_its_real_path(tmp_path, name, committed):
    _init_repo(tmp_path)
    (tmp_path / "base.md").write_text("# Base\n")
    _commit(tmp_path, "base")
    (tmp_path / name).write_text("# Notes\n\n- Two sentences. On one line.\n")
    subprocess.run(["git", "add", "--", name], cwd=tmp_path, check=True)
    if committed:
        _commit(tmp_path, "add the violation")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1" if committed else "HEAD")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [(name, 3)]


def test_status_path_decodes_a_quoted_name():
    assert nlb._status_path(' M "say \\"hi\\".md"') == 'say "hi".md'
    assert nlb._status_path('R  old.md -> "back\\\\slash.md"') == "back\\slash.md"
    assert nlb._status_path(" M plain.md") == "plain.md"
    assert nlb._status_path(' M "tab\\there.md"') == "tab\there.md"
    # git 2.43 C-quotes a name with a space in porcelain status even under
    # core.quotepath=false; a non-ASCII name is left bare.
    assert nlb._status_path(' M "with space.md"') == "with space.md"
    assert nlb._status_path(" M café.md") == "café.md"


@pytest.mark.parametrize("name", ['say "hi".md', "with space.md"])
def test_an_ignored_quoted_name_does_not_widen_scope(tmp_path, monkeypatch, name):
    # `git status` quotes these names, so the ignore glob matches only if
    # _status_path decodes them; undecoded, the edit would widen the scope.
    _init_repo(tmp_path)
    (tmp_path / name).write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / name).write_text("# Notes\n\nEdited.\n")
    monkeypatch.chdir(tmp_path)

    ignores = nlb.diffscope.compile_ignores([name])
    assert not nlb._has_uncommitted_changes(["*.md"], ignores)
    assert nlb._has_uncommitted_changes(["*.md"], [])


@pytest.mark.parametrize("name", ['say "hi".md', "with space.md", "café.md"])
def test_unstaged_edit_to_an_unusual_name_is_flagged(tmp_path, name):
    # A tracked file edited but not staged is read from the working-tree
    # diff, whose header names the path the same way the committed one does.
    _init_repo(tmp_path)
    (tmp_path / name).write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / name).write_text("# Notes\n\n- Two sentences. On one line.\n")

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [(name, 3)]


def test_clean_dirty_tree_reports_examined_count(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    # Uncommitted, but clean: no violation, so the old code's silent "clean"
    # message would look identical to having examined nothing at all.
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- A second, equally short bullet.\n"
    )

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    assert "Examined 1 added line(s) across 1 file(s) (scope: working tree)." in out


def test_clean_committed_tree_reports_examined_count(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- A second, equally short bullet.\n"
    )
    _commit(tmp_path, "clean addition")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    assert "Examined 1 added line(s) across 1 file(s) (scope: committed)." in out


def test_committed_scope_ignores_uncommitted_content(tmp_path, capsys):
    # Explicit override: even with a dirty tree, "committed" scope must not
    # widen -- this is CI's own behavior, made available on purpose. The
    # base is a prior commit that itself added one clean line, so the two
    # scopes actually disagree here: "committed" sees only that clean line
    # (1 examined, 0 violations), while "worktree"/"auto" would also pick up
    # the uncommitted violation below. Using base_ref=HEAD with nothing
    # committed would make every scope look identical and prove nothing.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short clean bullet.\n")
    _commit(tmp_path, "clean, committed addition")
    # Uncommitted on top: a real violation that "committed" scope must miss.
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short clean bullet.\n- Two sentences. On one line.\n"
    )

    violations, skipped = _find(tmp_path, base_ref="HEAD~1", scope_mode="committed")
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    assert "Examined 1 added line(s) across 1 file(s) (scope: committed)." in out


def test_committed_scope_missing_violation_is_caught_by_auto(tmp_path):
    # The direct control for the test above: the same tree, same base,
    # under "auto" (which resolves to "worktree" since the tree is dirty)
    # DOES catch the uncommitted violation "committed" scope just missed.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short clean bullet.\n")
    _commit(tmp_path, "clean, committed addition")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short clean bullet.\n- Two sentences. On one line.\n"
    )

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("notes.md", 4)]


def test_staged_but_uncommitted_violation_is_flagged(tmp_path):
    # `git add` without a commit: content lives in the index, not just the
    # working tree. A plain `git diff <merge_base>` (no `--cached`) folds
    # both staged and unstaged changes into one diff against the working
    # tree, so this must be caught exactly like the fully-unstaged case.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n- A short bullet.\n- Two sentences. On one line.\n"
    )
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("notes.md", 4)]


def test_untracked_file_does_not_widen_scope_and_warns(tmp_path, capsys):
    # A brand-new untracked file must NOT flip "auto" to "worktree" on its
    # own -- plain `git diff` cannot show it either way, so widening would
    # promise an examination that never happens. It should instead be named
    # in an explicit warning, and the tracked tree stays clean/committed.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "untracked.md").write_text("- A violation. Right here.\n")

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    assert "Examined 0 added line(s) across 0 file(s) (scope: committed)." in out
    assert "untracked.md" in out
    assert "not examined" in out


def test_base_branch_advancing_is_not_flagged_via_merge_base(tmp_path):
    # A naive `git diff trunk` from the feature branch can never see a line
    # that trunk ADDS after divergence -- it shows up as a deletion from
    # trunk's side, never an addition -- so a test where trunk merely adds a
    # violation proves nothing about whether the merge-base anchor is really
    # in use versus a regression that diffs against `trunk` directly. Here
    # the violation instead starts in the SHARED base commit (present on
    # both branches); trunk then rewrites it clean, while feature leaves it
    # untouched. That makes the violating line look like a fresh ADDITION
    # to any diff anchored at trunk's later commit -- so the merge-base
    # anchor (the shared base, not trunk's rewrite) is what has to exclude
    # it, and the naive-anchor control below proves it actually does.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(f"# Notes\n\n- {_LONG_SEMICOLON}\n")
    _commit(tmp_path, "base carries a pre-existing violation")
    trunk = _current_branch(tmp_path)

    _checkout(tmp_path, "-b", "feature")
    (tmp_path / "feature.md").write_text("- A clean addition here.\n")
    _commit(tmp_path, "feature work; violating line left untouched")

    _checkout(tmp_path, trunk)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A clean rewrite instead.\n")
    _commit(tmp_path, "trunk rewrites the violation away")

    _checkout(tmp_path, "feature")
    violations, skipped = _find(tmp_path, base_ref=trunk)
    assert not skipped
    assert violations == []

    # The control: the identical diff, anchored at `trunk` directly instead
    # of the resolved merge base, DOES surface the untouched violating
    # line -- proving the assertion above is exercising real anchor logic
    # rather than passing on a diff that would have been empty regardless.
    naive_violations, naive_skipped = _find_naive(tmp_path, base_ref=trunk)
    assert not naive_skipped
    assert [(v.path, v.line) for v in naive_violations] == [("notes.md", 3)]


def test_base_branch_advancing_is_not_flagged_via_merge_base_worktree_scope(
    tmp_path, capsys
):
    # The dirty-tree companion to
    # `test_base_branch_advancing_is_not_flagged_via_merge_base` directly
    # above: same shared-base-carries-the-violation/trunk-rewrites-it-clean
    # setup, but the feature branch's own addition is left UNCOMMITTED, so
    # "auto" resolves to "worktree" scope instead of "committed". All branch
    # switching happens on a CLEAN tree; the uncommitted edit is made last,
    # since git refuses to switch branches out from under a dirty file.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text(f"# Notes\n\n- {_LONG_SEMICOLON}\n")
    _commit(tmp_path, "base carries a pre-existing violation")
    trunk = _current_branch(tmp_path)

    _checkout(tmp_path, "-b", "feature2")
    (tmp_path / "feature.md").write_text("- A clean addition here.\n")
    _commit(tmp_path, "feature work; violating line left untouched")

    _checkout(tmp_path, trunk)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A clean rewrite instead.\n")
    _commit(tmp_path, "trunk rewrites the violation away")

    _checkout(tmp_path, "feature2")
    # Leave an UNCOMMITTED clean addition, so "auto" resolves to "worktree".
    (tmp_path / "feature.md").write_text(
        "- A clean addition here.\n- Another clean one.\n"
    )
    violations, skipped = _find(tmp_path, base_ref=trunk)
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    # Asserting the count/scope line rules out a silent fall-through to
    # "committed" scope (which would also report no violations here, but
    # for the wrong reason -- it would just be diffing an unrelated file).
    assert "Examined 2 added line(s) across 1 file(s) (scope: working tree)." in out

    # The control: the same diff, anchored at `trunk` directly, DOES
    # surface the untouched violating line (see the committed-scope test's
    # control above for why this proves the anchor is doing real work).
    naive_violations, naive_skipped = _find_naive(tmp_path, base_ref=trunk)
    assert not naive_skipped
    assert ("notes.md", 3) in [(v.path, v.line) for v in naive_violations]


def test_merge_ref_first_parent_scopes_to_the_pr_when_base_sha_is_stale(tmp_path):
    # On pull_request, the reusable workflow checks out GitHub's merge ref:
    # a merge commit of the PR head INTO the base branch's current tip. The
    # payload's pull_request.base.sha can name an older base commit, and the
    # merge base of that older commit and the merge ref is the older commit
    # itself, so every line the base branch gained since then reads as added
    # by the PR (gha#1007, Morrison-Lab/lds#184). HEAD^1, the merge's first
    # parent, is the tip the merge was built on, so only the PR's own lines
    # remain.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "shared base")
    trunk = _current_branch(tmp_path)
    stale_base_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, encoding="utf-8",
    ).stdout.strip()

    _checkout(tmp_path, "-b", "pr")
    (tmp_path / "pr.md").write_text("- The PR adds this. On one line.\n")
    _commit(tmp_path, "PR's own violation")

    _checkout(tmp_path, trunk)
    (tmp_path / "trunk.md").write_text("- Trunk added this. After the PR forked.\n")
    _commit(tmp_path, "trunk advances past the payload's base.sha")

    # Build the merge ref the way GitHub does: the head merged into the
    # base's current tip, with that tip as the first parent.
    _checkout(tmp_path, "--detach", trunk)
    subprocess.run(
        ["git", "merge", "-q", "--no-ff", "--no-edit", "pr"],
        cwd=tmp_path, check=True,
    )

    violations, skipped = _find(tmp_path, base_ref="HEAD^1")
    assert not skipped
    assert [(v.path, v.line) for v in violations] == [("pr.md", 1)]

    # The control: the payload's stale base.sha also scans trunk's newer
    # line, which is the defect the HEAD^1 base exists to avoid.
    stale_violations, stale_skipped = _find(tmp_path, base_ref=stale_base_sha)
    assert not stale_skipped
    assert sorted((v.path, v.line) for v in stale_violations) == [
        ("pr.md", 1), ("trunk.md", 1),
    ]


def test_empty_diff_reports_zero_and_passes(tmp_path, capsys):
    # No changes at all, committed or otherwise: the reported count must
    # read zero rather than being silently indistinguishable from a pass
    # over real content.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")

    violations, skipped = _find(tmp_path, base_ref="HEAD")
    assert not skipped
    assert violations == []
    out = capsys.readouterr().out
    assert "Examined 0 added line(s) across 0 file(s) (scope: committed)." in out


# ── clause breaks (SemBr rule 5) ─────────────────────────────────────────────

# Long enough to clear the 80-char gate, with the semicolon mid-line.
_LONG_SEMICOLON = (
    "The first clause carries the main point of the sentence; "
    "the second one stands entirely on its own."
)


def test_strip_inline_markup_drops_code_spans_and_link_targets():
    assert nlb.strip_inline_markup("run `a; b` now") == "run  now"
    assert nlb.strip_inline_markup("see [docs](http://x.com/a;b)") == "see [docs]"


def test_long_line_with_midline_semicolon_is_a_clause_break():
    assert len(_LONG_SEMICOLON) > 80
    assert nlb.has_late_semicolon(_LONG_SEMICOLON)


def test_short_line_with_semicolon_is_not_flagged():
    # Same construction, under the length gate: a semicolon alone is not
    # enough, which is the whole point of gating on length.
    assert not nlb.has_late_semicolon("Do this; then that.")


def test_trailing_semicolon_is_not_a_clause_break():
    text = "A clause that is quite long indeed and already ends where it should;"
    assert not nlb.has_late_semicolon(text, min_length=10)


def test_semicolon_only_inside_code_span_is_not_a_clause_break():
    text = "Invoke the helper with `for x in xs; do thing; done` and read its output."
    assert not nlb.has_late_semicolon(text, min_length=10)


def test_semicolon_inside_inline_math_is_not_a_clause_break():
    """A `;` separating math arguments ends no clause (gha#998)."""
    text = (
        "The general model is $\\E{Y \\mid A, L} = A \\gamma(L; \\beta)$, "
        "with the function gamma known and equal to zero at zero."
    )
    assert len(text) > 80
    assert ";" not in nlb.strip_inline_markup(text)
    assert not nlb.has_late_semicolon(text)


def test_semicolon_in_prose_beside_inline_math_is_still_a_clause_break():
    """Stripping math must leave a prose `;` next to it in place."""
    text = (
        "The estimate is $\\hat\\theta = 0.3$ in the first sample; "
        "the second sample gives a noticeably larger value for it."
    )
    assert len(text) > 80
    assert nlb.has_late_semicolon(text)


def test_escaped_dollar_is_not_a_math_delimiter():
    """`\\$5; \\$6` is currency, so its `;` stays visible to the check."""
    text = "It costs \\$5; the other one costs \\$6, so pick the cheaper option today."
    assert ";" in nlb.strip_inline_markup(text)


def test_escaped_dollar_cannot_open_inline_math():
    """An escaped `\\$` opens no math even when a later `$` could close it.

    The case above is decided at its closing `\\$6` by the digit rule, so it
    pins neither escape guard; here only the opening `(?<!\\\\)` decides.
    """
    text = "It costs \\$5; see the term x$ in the appendix for what it means."
    assert ";" in nlb.strip_inline_markup(text)


def test_escaped_dollar_cannot_close_inline_math():
    """An escaped `\\$` closes no math either, so the `;` before it is prose.

    Only the closing side's `(?<![\\s\\\\])` decides this one.
    """
    text = "The term $x; y is shown, and \\$ signs follow here in prose."
    assert ";" in nlb.strip_inline_markup(text)


def test_hyphenated_price_range_is_not_inline_math():
    """`$5-$10` is currency: Pandoc does not close math on a `$` before a digit."""
    text = "The price range is $5-$10; that is too expensive for a casual reader to justify."
    assert "$5-$10;" in nlb.strip_inline_markup(text)


def test_display_math_block_lines_are_not_prose():
    """Lines inside a multi-line `$$` block are TeX, not prose (gha#998)."""
    text = "Intro sentence.\n$$\nf(Y; \\theta) = g(A; \\alpha). B. C.\n$$\nAfter it."
    prose = nlb.prose_line_numbers(text)
    assert 3 not in prose
    assert {1, 5} <= prose


def test_display_math_opened_after_text_does_not_hide_later_prose():
    """A `$$` opener that does not start its line must still be tracked."""
    text = "Text before: $$\nx\n$$\nProse one. Prose two.\nMore prose.\n"
    prose = nlb.prose_line_numbers(text)
    assert 2 not in prose
    assert {1, 4, 5} <= prose


def test_display_math_closer_with_label_ends_the_block():
    text = "$$\nx = 1\n$$ {#eq-x}\nProse after the block.\n"
    prose = nlb.prose_line_numbers(text)
    assert {1, 2, 3}.isdisjoint(prose)
    assert 4 in prose


def test_one_line_display_math_keeps_its_prose():
    """Balanced `$$...$$` on one line is math inside a prose line."""
    text = "$$x = 1$$ is the formula. And another sentence follows it here.\n"
    assert 1 in nlb.prose_line_numbers(text)


def test_unclosed_display_math_ends_at_a_blank_line():
    """A stray `$$` must not hide everything after it."""
    text = "$$\nx\n\nAfter. Two.\n"
    prose = nlb.prose_line_numbers(text)
    assert 2 not in prose
    assert 4 in prose


def test_prose_after_a_display_math_closer_is_still_prose():
    text = "$$\nx\n$$ and prose here. More prose.\n"
    assert 3 in nlb.prose_line_numbers(text)


def test_tex_math_environment_lines_are_not_prose():
    text = (
        "Prose before.\n"
        "\\begin{align*}\n"
        "x &= y && \\text{(a; b)} \\\\\n"
        "\\end{align*}\n"
        "Prose after. More prose.\n"
    )
    assert nlb.prose_line_numbers(text) == {1, 5}


def test_unclosed_tex_math_environment_ends_at_a_blank_line():
    text = "\\begin{equation}\nx = y\n\nProse here. More prose.\n"
    assert nlb.prose_line_numbers(text) == {4}


def test_tex_math_environment_after_a_list_marker_is_not_prose():
    text = "- \\begin{align}\n  x &= y; z \\\\\n  \\end{align}\n"
    assert nlb.prose_line_numbers(text) == set()


def test_tex_math_environment_after_prose_on_its_line():
    text = (
        "Explanation: \\begin{align}\n"
        "x &= y; z \\\\\n"
        "\\end{align}\n"
        "Prose. More.\n"
    )
    assert nlb.prose_line_numbers(text) == {1, 4}


@pytest.mark.parametrize(
    "first",
    [
        "Use `\\begin{align}`",
        "See \\begin{align} in the LaTeX docs.",
    ],
)
def test_tex_environment_named_in_prose_opens_nothing(first):
    text = first + "\nNext prose. Two; here.\nMore prose.\n"
    assert nlb.prose_line_numbers(text) == {1, 2, 3}


def test_display_math_wrapping_a_tex_environment_keeps_later_prose():
    text = "$$\\begin{align}\na;b\n\\end{align}$$\nAfter prose. Two.\nMore.\n"
    assert nlb.prose_line_numbers(text) == {4, 5}


def test_tex_opener_inside_display_math_opens_nothing():
    text = "$$\nx = \\begin{align}\n$$\nAfter prose. Two.\n"
    assert nlb.prose_line_numbers(text) == {4}


def test_starred_environment_needs_its_starred_end():
    text = "\\begin{align*}\nx\n\\end{align}\ny\n\\end{align*}\nProse. More.\n"
    assert nlb.prose_line_numbers(text) == {6}


def test_semicolon_in_tex_math_environment_is_not_flagged(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        "# Notes\n\n\\begin{align}\n"
        "x &= y && \\text{(exchangeability at } k = 0\\text{; positivity: }"
        " \\Pr[A_0 = a_0] > 0\\text{)} \\\\\n"
        "\\end{align}\n"
    )
    _commit(tmp_path, "add math")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert violations == []


def test_non_math_tex_environment_stays_prose():
    text = "\\begin{itemize} is how LaTeX opens a list. It is not math.\n"
    assert 1 in nlb.prose_line_numbers(text)


def test_semicolon_inside_a_multi_backtick_code_span_is_not_a_clause_break():
    # #337 review round 3: `[^`]*` matched the empty span formed by the two
    # opening backticks of a ``...``, so an N-backtick span -- CommonMark's
    # form for a span containing a backtick -- kept its contents, semicolons
    # and all. That is the exact construct the stripping exists to remove.
    text = (
        "Invoke the helper with ``for x in xs; do thing; done`` "
        "and then read all of its output carefully."
    )
    assert len(text) > 80
    assert ";" not in nlb.strip_inline_markup(text)
    assert not nlb.has_late_semicolon(text)


def test_a_backtick_inside_a_multi_backtick_span_does_not_end_it():
    assert nlb.strip_inline_markup("use ``a `b` c`` here") == "use  here"


def test_code_span_removal_is_linear():
    """A line of thousands of backticks is stripped quickly; the old
    backreferencing regex took over ten seconds on 8000 (gha#1944 review)."""
    start = time.perf_counter()
    nlb.strip_inline_markup("`" * 8000)
    assert time.perf_counter() - start < 1.0


@pytest.mark.parametrize("unit", ["<?", "<?x](", "A.", ".A"])
def test_a_line_of_repeated_openers_is_read_quickly(unit):
    """Each of these took time that grew with the square of the line's
    length, over fifteen seconds at this size (gha#1942)."""
    line = unit * (60000 // len(unit))
    start = time.perf_counter()
    nlb.split_sentences(line)
    nlb.strip_inline_markup(line)
    assert time.perf_counter() - start < 3.0


def test_a_processing_instruction_is_found_among_unclosed_openers():
    assert nlb.strip_inline_markup("a <?x; <?y?> b <?z; c") == "a  b <?z; c"
    assert nlb.strip_inline_markup("a <?z; <b>c</b>") == "a <?z; c"
    assert nlb.strip_inline_markup("a <?> b") == "a <?> b"


def test_an_initialism_of_any_length_before_a_listed_word_does_not_split():
    for name in ("U.S.", "A.B.C.D.E."):
        text = f"The {name} Supreme Court met."
        assert nlb.split_sentences(text) == [text]


def test_an_unclosed_backtick_run_is_literal_text():
    # CommonMark: a run with no later run of its own length opens nothing,
    # so no span starts partway through it.
    assert nlb.strip_inline_markup("``a` b") == "``a` b"


def test_a_leading_semicolon_does_not_mask_a_later_interior_one():
    # Self-caught while reviewing the fix above: rejecting index 0 after a
    # plain find(';') threw away the whole line, so a leading semicolon hid a
    # genuine boundary further along. The search skips position 0 instead.
    text = (
        "`cfg`; a first clause that runs on for quite a while here; "
        "and a second one after it."
    )
    assert nlb.strip_inline_markup(text).lstrip().startswith(";")
    assert nlb.has_late_semicolon(text, min_length=10)


def test_leading_semicolon_is_not_a_clause_break():
    # A semicolon in the first position ends nothing, so there is no clause to
    # break after. Reachable once stripping removes what preceded it.
    text = "`configure`; " + "the remaining prose runs on for a while and is long indeed."
    assert nlb.strip_inline_markup(text).lstrip().startswith(";")
    assert not nlb.has_late_semicolon(text, min_length=10)


def test_long_line_without_semicolon_is_not_flagged():
    text = "A single long clause that simply runs on for a good while without any break."
    assert not nlb.has_late_semicolon(text, min_length=10)


def test_clause_min_length_is_configurable():
    text = "Short; line."
    assert not nlb.has_late_semicolon(text)
    assert nlb.has_late_semicolon(text, min_length=5)


def test_length_gate_measures_visible_prose_not_raw_markdown():
    # Regression (#337 review): the gate used to read len(text) while the
    # semicolon search read the stripped text, so a short line inflated past
    # the gate by a long link target was flagged. That also contradicts the
    # URL-inflation exception in ai-config's semantic-line-breaks guidance.
    text = "See [x](https://example.com/" + "a" * 90 + "); ok now."
    assert len(text) > 80, "raw line must clear the gate for this to test anything"
    assert len(nlb.strip_inline_markup(text)) < 80
    assert not nlb.has_late_semicolon(text)


def test_a_long_code_span_does_not_inflate_a_short_line_past_the_gate():
    text = "Run `" + "x" * 90 + "` first; then stop."
    assert len(text) > 80
    assert not nlb.has_late_semicolon(text)


@pytest.mark.parametrize(
    "label,text",
    [
        # #337 round 2: a bare URL has no `](` to anchor on, so it used to
        # bypass stripping entirely -- reintroducing the round-1 bug for
        # unbracketed links, and treating a `;` in a query string as a clause.
        ("bare URL with a semicolon in its query string",
         "Open https://example.com/search?a=1;b=2 in a browser for details, please, and read on"),
        ("bare URL inflating an otherwise short line",
         "See https://example.com/docs/some/quite/long/path/page.html; it explains the rest."),
        ("autolink",
         "See <https://example.com/docs/some/quite/long/path/page.html>; it explains the rest."),
        # An HTML entity also ends in `;`, and renders as a single glyph.
        ("HTML entity",
         "This sentence uses fish &amp; chips as an example of a common food pairing today"),
    ],
)
def test_markup_carrying_a_semicolon_is_not_a_clause_break(label, text):
    assert not nlb.has_late_semicolon(text), label


def test_clause_boundary_after_a_bare_url_survives_stripping():
    # #337 review round 3: `https?://\S+` ran to the next whitespace, so a `;`
    # sitting immediately after a URL was eaten along with it and a genuine
    # rule 5 break went unreported. Stripping must remove the URL and keep the
    # punctuation next to it.
    text = (
        "The full derivation is written up at https://example.com/paper.pdf; "
        "the second clause stands entirely on its own."
    )
    assert nlb.strip_inline_markup(text).rstrip() == (
        "The full derivation is written up at ; "
        "the second clause stands entirely on its own."
    )
    assert nlb.has_late_semicolon(text)


def test_identical_prose_does_not_flip_verdict_on_link_syntax():
    # The sharpest form of the round-2 finding: the same sentence, written two
    # ways, must get the same answer.
    bare = "Open https://example.com/search?a=1;b=2 in a browser for details, please, and read on"
    bracketed = (
        "Open [the search page](https://example.com/search?a=1;b=2) in a browser "
        "for details, please, and read on"
    )
    assert nlb.has_late_semicolon(bare) == nlb.has_late_semicolon(bracketed)


def test_min_length_is_inclusive():
    # #337 review, third finding: the input is named a *minimum*, so a line of
    # exactly that many visible characters is checked rather than skipped.
    text = "a" * 68 + "; " + "b" * 10
    assert len(text) == 80
    assert nlb.has_late_semicolon(text, min_length=80)
    assert not nlb.has_late_semicolon(text, min_length=81)


def test_sentence_reason_wins_over_clause_reason():
    # A line that breaks both rules is reported once, against rule 4.
    text = _LONG_SEMICOLON + " And a second sentence follows it."
    assert nlb.classify_line(text) == "sentence"


def test_clause_check_can_be_disabled():
    assert nlb.classify_line(_LONG_SEMICOLON) == "clause"
    assert nlb.classify_line(_LONG_SEMICOLON, clause_breaks=False) is None


def test_clause_break_is_on_by_default_in_diff_scope(tmp_path):
    # The opt-out half of #336: a newly-added clause-joined long line is
    # flagged without any caller opting in.
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        f"# Notes\n\n- A short bullet.\n- {_LONG_SEMICOLON}\n"
    )
    _commit(tmp_path, "add clause-joined line")

    violations, skipped = _find(tmp_path, base_ref="HEAD~1")
    assert not skipped
    assert [(v.path, v.line, v.reason) for v in violations] == [
        ("notes.md", 4, "clause")
    ]


# ── defaults declared in two places must agree ───────────────────────────────

# The script's fallbacks and action.yml's declared defaults are independent
# copies of the same two values, so a test pins them together rather than a
# comment asking the next editor to remember (the gha#303 precedent).

# Parsed with a regex rather than a YAML library on purpose: the selftest job
# installs only pytest, so importing yaml here would fail in CI.
_ACTION_YML = _MOD_PATH.parent / "action.yml"
_WORKFLOW_YML = (
    _MOD_PATH.parent.parent / ".github" / "workflows" / "check-new-line-breaks.yml"
)


def _declared_default(path: Path, input_name: str) -> str:
    """Read an input's declared `default:` out of a YAML file, textually.

    Scans forward from the input's own key to the first `default:` line,
    which is how both files are laid out.
    """
    lines = path.read_text().split("\n")
    starts = [i for i, line in enumerate(lines) if line.strip() == f"{input_name}:"]
    assert starts, f"input {input_name!r} not found in {path.name}"
    for line in lines[starts[0] + 1:]:
        stripped = line.strip()
        if stripped.startswith("default:"):
            return stripped.split(":", 1)[1].strip().strip("'\"")
    raise AssertionError(f"no default declared for {input_name!r} in {path.name}")


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
def test_declared_clause_breaks_default_matches_script_default(path):
    assert (_declared_default(path, "clause-breaks") == "true") is (
        nlb._DEFAULT_CLAUSE_BREAKS
    )


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
def test_declared_clause_min_length_default_matches_script_default(path):
    assert int(_declared_default(path, "clause-min-length")) == (
        nlb._DEFAULT_CLAUSE_MIN_LENGTH
    )


# ── the env var -> main() -> exit code path ──────────────────────────────────

# #337 round 2: `_selftest.yml` calls the composite with `clause-breaks:
# 'false'`, which proves `action.yml` parses and the opt-out path runs. These
# cases are what actually prove the plumbing, by making the exit code depend on it.

def _main_exit_code(tmp_path, monkeypatch, **env) -> int:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.setenv("NLB_FAIL", "true")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return nlb.main()


def _repo_with_added_clause_line(tmp_path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "notes.md").write_text("# Notes\n\n- A short bullet.\n")
    _commit(tmp_path, "base")
    (tmp_path / "notes.md").write_text(
        f"# Notes\n\n- A short bullet.\n- {_LONG_SEMICOLON}\n"
    )
    _commit(tmp_path, "add clause-joined line")


def test_clause_check_on_by_default_reaches_main_and_fails(tmp_path, monkeypatch):
    _repo_with_added_clause_line(tmp_path)
    assert _main_exit_code(tmp_path, monkeypatch) == 1


def test_clause_breaks_false_reaches_main_and_passes(tmp_path, monkeypatch):
    _repo_with_added_clause_line(tmp_path)
    assert _main_exit_code(tmp_path, monkeypatch, NLB_CLAUSE_BREAKS="false") == 0


def test_clause_min_length_env_var_reaches_main(tmp_path, monkeypatch):
    _repo_with_added_clause_line(tmp_path)
    # Raising the gate above the line's length silences it, which proves the
    # second env var is read too, not just the boolean.
    assert _main_exit_code(tmp_path, monkeypatch, NLB_CLAUSE_MIN_LENGTH="500") == 0


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
def test_declared_fail_default_matches_script_default(path):
    assert (_declared_default(path, "fail") == "true") is nlb._DEFAULT_FAIL


def test_violations_emit_warning_annotations_when_fail_false(tmp_path, monkeypatch, capsys):
    _repo_with_added_clause_line(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.setenv("NLB_FAIL", "false")
    exit_code = nlb.main()
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "::warning file=notes.md,line=4::" in out
    assert "::error file=" not in out


def test_violations_emit_error_annotations_when_fail_unset(tmp_path, monkeypatch, capsys):
    _repo_with_added_clause_line(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.delenv("NLB_FAIL", raising=False)
    exit_code = nlb.main()
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "::error file=notes.md,line=4::" in out
    assert "::warning file=" not in out


def test_violations_emit_error_annotations_when_fail_true(tmp_path, monkeypatch, capsys):
    _repo_with_added_clause_line(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.setenv("NLB_FAIL", "true")
    exit_code = nlb.main()
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "::error file=notes.md,line=4::" in out
    assert "::warning file=" not in out


# ── malformed env values ─────────────────────────────────────────────────────

# #337 review round 3: both readers fell back silently. Falling back is right;
# doing it without a word is what hides a caller's typo.

def test_unrecognized_flag_value_falls_back_to_default_and_warns(monkeypatch, capsys):
    monkeypatch.setenv("NLB_CLAUSE_BREAKS", "yes")
    assert nlb._env_flag("NLB_CLAUSE_BREAKS", True) is True
    assert nlb._env_flag("NLB_CLAUSE_BREAKS", False) is False
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["true", "TRUE", "false", ""])
def test_recognized_flag_values_do_not_warn(monkeypatch, capsys, value):
    monkeypatch.setenv("NLB_CLAUSE_BREAKS", value)
    nlb._env_flag("NLB_CLAUSE_BREAKS", True)
    assert capsys.readouterr().out == ""


def test_non_numeric_min_length_falls_back_to_the_default_and_warns(monkeypatch, capsys):
    """Round 3 fixed the negative branch but not this one.

    The section comment above says "both readers fell back silently", which
    was only made true for `_env_flag` and for `_env_int`'s *negative* input.
    An unparseable value -- the likelier typo, since `8o` and `80` differ by
    one keystroke -- still took the silent path (#337 review round 5).
    """
    monkeypatch.setenv("NLB_CLAUSE_MIN_LENGTH", "8o")
    assert nlb._env_int("NLB_CLAUSE_MIN_LENGTH", 80) == 80
    assert "::warning::" in capsys.readouterr().out


def test_unset_min_length_falls_back_silently(monkeypatch, capsys):
    """The warning must not fire when the caller simply did not set it.

    Guards the fix above from over-correcting: an unset variable is the
    normal case, and warning on it would make every default run noisy.
    """
    monkeypatch.delenv("NLB_CLAUSE_MIN_LENGTH", raising=False)
    assert nlb._env_int("NLB_CLAUSE_MIN_LENGTH", 80) == 80
    assert capsys.readouterr().out == ""


def test_negative_min_length_falls_back_to_the_default_and_warns(monkeypatch, capsys):
    # A negative gate admits every line, so it is invalid rather than merely
    # unusual -- and turning the check into a firehose is exactly the
    # failure a silent fallback would hide.
    monkeypatch.setenv("NLB_CLAUSE_MIN_LENGTH", "-5")
    assert nlb._env_int("NLB_CLAUSE_MIN_LENGTH", 80) == 80
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["0", "80", "500"])
def test_non_negative_min_lengths_are_taken_as_given(monkeypatch, capsys, value):
    monkeypatch.setenv("NLB_CLAUSE_MIN_LENGTH", value)
    assert nlb._env_int("NLB_CLAUSE_MIN_LENGTH", 80) == int(value)
    assert capsys.readouterr().out == ""


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))


# ── stripping must not manufacture an interior semicolon ─────────────────────

# #337 review round 5: `strip_inline_markup(...).rstrip()` never left-trimmed,
# so whitespace left behind by a stripped construct could sit between the line
# start and a semicolon -- turning a semicolon that ends nothing into an
# "interior" one. The two cases below differ only by that space, so they are
# asserted together: either both are clause breaks or neither is, and the
# no-space form was already correctly ignored.

_PADDING = "word " * 20


def test_leading_semicolon_after_a_stripped_span_is_not_a_clause_break():
    text = "`code` ; " + _PADDING
    assert nlb.has_late_semicolon(text) is False


def test_leading_semicolon_with_and_without_a_space_agree():
    spaced = "`code` ; " + _PADDING
    tight = "`code`; " + _PADDING
    assert nlb.has_late_semicolon(spaced) == nlb.has_late_semicolon(tight)


# ── table cells (opt-in, NLB_TABLE_CELLS) ───────────────────────────────────

def test_table_cells_split_on_unescaped_pipes_outside_code():
    assert nlb.table_cells("| a | `x | y` | b |") == [" a ", " `x | y` ", " b "]


def test_table_cell_with_two_sentences_is_flagged():
    row = "| `f.qmd` | Practice exam. It was posted on Monday. |"
    assert nlb.table_cell_reason(row) == "table-cell"


def test_table_row_with_one_sentence_per_cell_passes():
    row = "| `f.qmd` | Practice exam for Midterm 3. | Posted Monday. |"
    assert nlb.table_cell_reason(row) is None


def test_table_delimiter_row_passes():
    assert nlb.table_cell_reason("|---|:---:|--:|") is None


def _find_tables(tmp_path: Path, table_cells_check: bool):
    import os
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        return nlb.find_violations(
            "HEAD~1", ["*.md"], [],
            nlb._DEFAULT_CLAUSE_BREAKS, nlb._DEFAULT_CLAUSE_MIN_LENGTH,
            "auto", table_cells_check,
        )
    finally:
        os.chdir(cwd)


def test_added_table_row_flagged_only_when_opted_in(tmp_path):
    _init_repo(tmp_path)
    base = "| File | About |\n|---|---|\n| `a.qmd` | One sentence. |\n"
    (tmp_path / "README.md").write_text(base)
    _commit(tmp_path, "base")
    (tmp_path / "README.md").write_text(
        base + "| `b.qmd` | First sentence. Second sentence. |\n"
    )
    _commit(tmp_path, "add packed row")

    violations, skipped = _find_tables(tmp_path, True)
    assert not skipped
    assert [(v.line, v.reason) for v in violations] == [(4, "table-cell")]

    # Control: the default (off) leaves table rows alone, as before.
    violations, skipped = _find_tables(tmp_path, False)
    assert not skipped
    assert violations == []


def test_pre_existing_packed_table_row_not_reflagged(tmp_path):
    _init_repo(tmp_path)
    base = "| File | About |\n|---|---|\n| `a.qmd` | Old. Packed. |\n"
    (tmp_path / "README.md").write_text(base)
    _commit(tmp_path, "base")
    (tmp_path / "README.md").write_text(base + "| `b.qmd` | One sentence. |\n")
    _commit(tmp_path, "add clean row")

    violations, _ = _find_tables(tmp_path, True)
    assert violations == []


def test_table_cells_default_agrees_across_yaml():
    root = Path(__file__).resolve().parents[2]
    # The review job swaps in the default branch's workflows and drops this
    # marker (gha#765); that copy predates any input a PR adds.
    if (root / ".github/workflows/.restored-from-default-branch").is_file():
        pytest.skip("workflows restored from the default branch")
    for rel in ("check-new-line-breaks/action.yml",
                ".github/workflows/check-new-line-breaks.yml"):
        text = (root / rel).read_text()
        idx = text.index("table-cells:")
        default_line = next(
            ln for ln in text[idx:].splitlines() if ln.strip().startswith("default:")
        )
        value = default_line.split(":", 1)[1].strip().strip("'\"").lower()
        assert value == str(nlb._DEFAULT_TABLE_CELLS).lower(), rel


# ── clause markers (opt-in, NLB_CLAUSE_MARKERS, gha#2203) ──────────────────

@pytest.mark.parametrize("line, marker", [
    ("The loss is never negative, so its mean is not either.", "so"),
    ("The estimate is biased because the sample is small.", "because"),
    ("The bound is loose, since it holds for every rule.", "since"),
    ("The matrix is singular when two columns are equal.", "when"),
    ("The product is zero exactly when a factor is zero.", "exactly when"),
    ("The product is zero only if some factor is zero.", "only if"),
    ("The degree-one fit wins, though its training error is high.", "though"),
    ("Compare it with a rule whose errors are independent.", "whose"),
    ("The curve is rescaled so that its area is one.", "so that"),
    ("The third point is the one at which the slope is zero.", "at which"),
    ("The matrix is symmetric, as its entries show.", "as"),
    ("The matrix is symmetric, as @thm-hat says.", "as"),
    ("The first vector is the mean, which is known.", "which"),
    ("The marked point is the minimum, where the slope is zero.", "where"),
    ("The rule is due to Bayes, who never published it.", "who"),
    ("The rule is due to Bayes, whom Price edited.", "whom"),
    # The line in gha#2320.
    ("and they disadvantage that group, whose members are misclassified far more often.", "whose"),
    ("The denominator is small, and it does not grow.", "and it"),
    ("The first claim is a theorem, but it needs a proof.", "but it"),
])
def test_clause_marker_found(line, marker):
    assert nlb.clause_marker(line) == marker


@pytest.mark.parametrize("line", [
    # The clause already starts the line, or the lead-in is short.
    "because the sample is small and the noise is large.",
    "Then, when the loop ends, return the list.",
    # The marker ends the line, so the clause is on the next one.
    "The estimate is biased in small samples because",
    # Phrases, not clauses.
    "The data come from agencies such as the CDC, WHO, and NIH.",
    "The estimate is biased because of the small sample.",
    "The course has used this textbook since 2020.",
    "The rule has not changed in any release since then.",
    "The course covers trees and graphs, as well as relations.",
    "The loss is convex in the slope, as in @exm-loss.",
    "No release has changed the default, so far.",
    "The page covers the mean, the median, and the mode.",
    # A comma-only marker with no comma.
    "Use the same scale for each one so the plots line up.",
    "Ask the students who missed the second exam.",
    # Markup is not prose: a div fence, a code span, math and a comment.
    '::: {.content-visible .only-here when-format="html"}',
    "Run the whole example with `x if y else z` instead.",
    r"The indicator is $\text{one if } x > 0$ and zero elsewhere.",
    "The whole paragraph stays here <!-- because it is short -->",
])
def test_clause_marker_not_found(line):
    assert nlb.clause_marker(line) is None


def test_clause_marker_min_before_is_inclusive():
    line = "The sum is odd when n is odd."
    before = line.index("when")
    assert nlb.clause_marker(line, before) == "when"
    assert nlb.clause_marker(line, before + 1) is None


def _run_marker_main(tmp_path, monkeypatch, line, **env):
    _init_repo(tmp_path)
    (tmp_path / "a.md").write_text("Base.\n")
    _commit(tmp_path, "base")
    (tmp_path / "a.md").write_text(f"Base.\n{line}\n")
    _commit(tmp_path, "add line")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.setenv("NLB_FAIL", "true")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return nlb.main()


_MARKER_LINE = "The estimate is biased because the sample is small."


def test_clause_marker_warns_without_failing(tmp_path, monkeypatch, capsys):
    rc = _run_marker_main(
        tmp_path, monkeypatch, _MARKER_LINE, NLB_CLAUSE_MARKERS="true"
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "::warning file=a.md,line=2::" in out
    assert "::error" not in out


def test_clause_marker_does_not_mask_a_failing_reason(tmp_path, monkeypatch, capsys):
    rc = _run_marker_main(
        tmp_path, monkeypatch, _MARKER_LINE + "\nOne sentence. Two sentences.",
        NLB_CLAUSE_MARKERS="true",
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "::warning file=a.md,line=2::" in out
    assert "::error file=a.md,line=3::" in out


@pytest.mark.parametrize("env", [
    {},
    {"NLB_CLAUSE_MARKERS": "true", "NLB_CLAUSE_MARKER_MIN_BEFORE": "60"},
])
def test_clause_marker_silent_when_off_or_gated(tmp_path, monkeypatch, capsys, env):
    assert _run_marker_main(tmp_path, monkeypatch, _MARKER_LINE, **env) == 0
    assert "No lines missing semantic breaks." in capsys.readouterr().out


@pytest.mark.parametrize("key, constant", [
    ("clause-markers", "_DEFAULT_CLAUSE_MARKERS"),
    ("clause-marker-min-before", "_DEFAULT_CLAUSE_MARKER_MIN_BEFORE"),
])
def test_clause_marker_defaults_agree_across_yaml(key, constant):
    root = Path(__file__).resolve().parents[2]
    # Same skip as test_table_cells_default_agrees_across_yaml (gha#765).
    if (root / ".github/workflows/.restored-from-default-branch").is_file():
        pytest.skip("workflows restored from the default branch")
    for rel in ("check-new-line-breaks/action.yml",
                ".github/workflows/check-new-line-breaks.yml"):
        text = (root / rel).read_text()
        idx = text.index(f"\n{' ' * (2 if rel.endswith('action.yml') else 6)}{key}:")
        default_line = next(
            ln for ln in text[idx:].splitlines() if ln.strip().startswith("default:")
        )
        value = default_line.split(":", 1)[1].strip().strip("'\"").lower()
        assert value == str(getattr(nlb, constant)).lower(), rel
