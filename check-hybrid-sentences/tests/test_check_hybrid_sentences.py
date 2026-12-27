"""Unit tests for check-hybrid-sentences.

Covers what counts as a hybrid sentence, what is not flagged, the exemption
comment, and diff scoping.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_hybrid_sentences", _DIR / "check-hybrid-sentences.py"
)
assert _spec is not None and _spec.loader is not None
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)


def msgs(text: str, touched=None):
    return [f.message for f in hs.check_file("p.qmd", text.split("\n"), touched)]


def test_words_then_math_condition_is_flagged():
    text = ("The reducible risk is zero if and only if "
            "$\\P(\\predfnf{\\Predvar} = \\E{\\Outvar \\mid \\Predvar}) = 1$.")
    out = msgs(text)
    assert len(out) == 1 and "hybrid" in out[0]


def test_comma_before_connective_is_flagged():
    assert msgs("The risk is zero, and $x = 1$.")
    assert msgs("The risk is zero, if and only if $x = 1$.")


def test_relation_inside_escaped_braces_is_not_flagged():
    assert not msgs(r"The set is nonempty if and only if $\{x : x = 1\}$ is nonempty.")


def test_math_condition_then_words_is_flagged():
    assert len(msgs("We have $f = g$ and the risk is zero everywhere.")) == 1


def test_or_connective_is_flagged():
    assert len(msgs("The sample is not empty or $n \\ge 1$ holds here.")) == 1


def test_two_sentences_pass():
    text = ("The reducible risk is zero if and only if the prediction function "
            "equals the conditional mean with probability 1.\n\n"
            "$$\nR = 0 \\iff \\P(f = g) = 1\n$$")
    assert msgs(text) == []


def test_single_inline_symbol_in_words_passes():
    text = "The prediction function $\\predfn$ equals the conditional mean and is unique."
    assert msgs(text) == []


def test_two_relations_joined_by_and_pass():
    assert msgs("Take a sample with $a = 1$ and $b = 2$ for the example.") == []


def test_relation_inside_brackets_is_not_a_relation():
    text = "The estimate is stable and $\\Var{\\epsilon \\mid X = x}$ is constant."
    assert msgs(text) == []


def test_command_prefix_is_not_a_relation():
    text = "The sample is nonempty and $\\left( a \\right)$ is large here."
    assert msgs(text) == []


def test_counter_example_mark_is_skipped():
    text = "> ❌ The risk is zero if and only if $f = g$."
    assert msgs(text) == []


def test_allow_comment_exempts():
    text = ("The risk is zero if and only if $f = g$. "
            "<!-- hybrid-ok: quoted from the source -->")
    assert msgs(text) == []


def test_code_fence_is_skipped():
    text = "```\nThe risk is zero if and only if $f = g$.\n```"
    assert msgs(text) == []


def test_only_touched_paragraphs_are_checked():
    text = ("Intro line one.\n\n"
            "The risk is zero if and only if $f = g$.\n\n"
            "Closing line.")
    assert len(msgs(text)) == 1
    assert msgs(text, touched={1}) == []
    assert len(msgs(text, touched={3})) == 1


def test_finding_reports_paragraph_start_line():
    text = "Intro.\n\nThe risk is zero if and only if $f = g$."
    findings = hs.check_file("p.qmd", text.split("\n"), None)
    assert [f.line for f in findings] == [3]


def test_membership_declaration_is_not_a_condition():
    text = "Let the sample be nonempty and $x \\in S$ for the example here."
    assert msgs(text) == []


def test_fails_by_default():
    assert hs._DEFAULT_FAIL is True
    root = Path(__file__).resolve().parent.parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github" / "workflows" / "check-hybrid-sentences.yml").read_text()
    assert "default: 'true'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("      fail:")[1].split("jobs:")[0]


def test_link_only_change_is_moved_not_new():
    # A page split repoints a link; the paragraph's prose is unchanged.
    diff = (
        "--- a/a.qmd\n+++ b/a.qmd\n@@ -1,1 +1,2 @@\n"
        "-Let [x](old.html#def-x) be an integer.\n"
        "+Let [x](new.html#def-x) be an integer.\n"
        "+A new line.\n"
    )
    assert hs.added_nonblank(diff) == {"a.qmd": {2}}


def test_words_condition_then_display_condition_is_flagged():
    # vcods#26: the sentence runs into a display and out again, with blank
    # lines around the display.
    text = ("A point $\\vbasept$ at which the gradient exists and\n\n"
            "$$\n\\evalAt{\\deriv{\\vx} \\optfnf{\\vx}}{\\vx = \\vbasept} = \\vzero\n"
            "$$ {#eq-stationary-point}\n\n"
            "is a **stationary point** of $\\optfn$.")
    out = msgs(text)
    assert len(out) == 1 and "hybrid" in out[0]


def test_display_without_blank_lines_is_read():
    text = ("The risk is zero everywhere and\n$$\nf = g\n$$\nholds here.")
    assert len(msgs(text)) == 1


def test_display_after_finished_sentence_stays_separate():
    text = ("The gradient exists and equals the zero vector.\n\n"
            "$$\n\\nabla f(z) = 0\n$$\n\n"
            "This point is stationary and flat.")
    assert msgs(text) == []


def test_lead_in_colon_then_display_passes():
    text = ("A stationary point has zero gradient. In symbols:\n\n"
            "$$\n\\nabla f(z) = 0.\n$$")
    assert msgs(text) == []


def test_two_displays_joined_by_and_pass():
    text = ("With $a = 2$ and $b = 3$,\n\n$$\n\\begin{aligned} a + b &= 5. \\end{aligned}\n$$\n\n"
            "and\n\n$$\n\\begin{aligned} a b &= 6. \\end{aligned}\n$$")
    assert msgs(text) == []


def test_display_ending_sentence_does_not_join_next_line():
    text = ("Let $x$ be given and\n\n$$\nx = 1.\n$$\n\n"
            "and the risk is zero for every sample here.")
    # the display closes the sentence; the lowercase line starts a new paragraph
    paras = hs.paragraphs(text.split("\n"))
    assert len(paras) == 2


def test_touched_display_line_checks_its_sentence():
    text = ("A point at which the gradient exists and\n\n"
            "$$\nf'(z) = 0\n$$\n\n"
            "is a stationary point.")
    assert len(msgs(text, touched={4})) == 1


def test_more_relations_are_read():
    for math in (r"x \lt 1", r"x \gt 1", r"A \preceq B", r"A \succeq B", r"p \propto q",
                 r"X \perp Y", r"X \sim_{iid} F"):
        assert msgs(f"The sample is large and ${math}$."), math


def test_membership_conditioning_and_maps_are_not_relations():
    for math in (r"i \in S", r"Y \mid X", r"f: A \to B", r"\top",
                 r"V^\perp", r"V^ \perp", r"V^{\perp}", r"x_\perp"):
        assert msgs(f"The sample is large and ${math}$.") == [], math


def test_citations_and_addresses_are_not_words():
    for unread in ("[see @smith2020, p. 3; @lee21]", "[-@lee21, ch. 2]",
                   "https://a.org/one-two/three", "<https://a.org/b>"):
        assert msgs(f"We have $f = g$ and {unread} too.") == [], unread
    assert msgs("We have $f = g$ and [the risk](https://a.org) is zero.")
    assert msgs("We have $f = g$ and @smith2020 shows more.")


def test_a_period_inside_a_citation_ends_no_sentence():
    assert msgs("The risk is zero [@smith2020, p. 3] and $x = 1$.")


def test_words_in_other_alphabets_count():
    assert msgs("Риск равен нулю and $x = 1$.")


def lines_of(text: str):
    return [f.line for f in hs.check_file("p.qmd", text.split("\n"), None)]


def test_finding_names_the_line_of_its_sentence():
    assert lines_of("The model is linear.\nThe risk\nis zero and $x = 1$.\n"
                    "The risk\nis zero and $y = 1$.") == [2, 4]


def test_displays_comments_and_citations_keep_the_line_count():
    display = "The model exists and\n\n$$\nf = g.\n$$ {#eq-a}\n\n"
    assert lines_of("Text.\n\n" + display + "so on.\nThe risk is zero and $x = 1$.") == [3, 10]
    assert lines_of("One <!-- a\nb --> two.\nThree [@a, p. 1;\n@b].\n"
                    "The risk is zero and $x = 1$.") == [5]
    assert lines_of("Take the limit of\n\n$$\nh\n$$\n\nand stop.\n"
                    "The risk is zero and $x = 1$.") == [8]


def test_message_quotes_the_source():
    text = "The risk [@a, p. 3] at https://a.org/b is zero and $x = 1$."
    assert text in msgs(text)[0]
