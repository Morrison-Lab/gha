"""Tests for commentary_rules: terms and rules an example or remark introduces."""

import subprocess
import sys
from pathlib import Path

import pytest

CHECK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CHECK_DIR))
from commentary_rules import find_commentary_rules  # noqa: E402

RULE = """::: {#exm-implies-variable}
#### Implications about a variable

Let $x$ be a [real number](#def-real-numbers). <!-- some-check: allow: reason -->
An [implication](#def-implication) about $x$ is false
when at least one value of $x$ makes its premise true
and its conclusion false,
and true otherwise
[@hammack2018book, Section 2.8]:

- $(x > 2) \\Rightarrow (x > 1)$ is true.

:::
"""
TERM = """::: {#rem-reading-implies}
#### Reading an implication

An implication with a false premise, as in @exr-false-premise,
is sometimes called *vacuously true*.

:::
"""


def rules(text, added=None):
    return [(line, rule) for line, rule, _ in find_commentary_rules(text.splitlines(), added)]


def div(kind, body):
    return f"::: {{#{kind}-x}}\n#### Title\n\n{body}\n\n:::\n"


def test_the_two_cases_from_mcs_562():
    assert rules(RULE) == [(5, "rule-in-commentary")]
    assert rules(TERM) == [(5, "term-in-commentary")]


@pytest.mark.parametrize("kind", ["exm", "exr", "sol", "rem"])
def test_each_commentary_div(kind):
    assert rules(div(kind, "It is known as the **handshake lemma**.")) == [(4, "term-in-commentary")]


@pytest.mark.parametrize("kind", ["thm", "lem", "cor", "prp"])
def test_a_result_may_state_a_rule_but_not_introduce_a_term(kind):
    assert rules(div(kind, "Such a number is called *even*.")) == [(4, "term-in-result")]
    assert rules(div(kind, "A number is **perfect** if it is the sum of its divisors.")) == [
        (4, "term-in-result")]
    assert rules(div(kind, "A number is even exactly when its square is even.")) == []


def test_a_result_may_name_itself():
    assert rules(div("thm", "This result is called the **handshake lemma**.")) == []


def test_a_bold_name_with_its_condition_is_a_term():
    assert rules(div("exm", "The number is **perfect** when it is 6.")) == [(4, "term-in-commentary")]


@pytest.mark.parametrize("kind", ["def", "rem-source"])
def test_other_divs_are_not_read(kind):
    assert rules(div(kind, "It is known as the **handshake lemma**.")) == []


def test_prose_outside_a_div_is_not_read():
    assert rules("It is known as the **handshake lemma**.\n") == []


@pytest.mark.parametrize("body", [
    "It is called [*vacuously true*](#def-vacuous-truth).",
    "It is called *[vacuously true](#def-vacuous-truth)*.",
    "The function is called twice, *never* three times.",
    "$P(3)$ is false when $x = 3$, and true otherwise.",
    "This implication is false when the alarm is silent, and true otherwise.",
    "A number is even when we double it.",
])
def test_not_flagged(body):
    assert rules(div("exm", body)) == []


def test_exactly_when_is_a_rule():
    body = "A function is [surjective](#def-surjective) exactly when\nits image is its codomain."
    assert rules(div("exm", body)) == [(4, "rule-in-commentary")]


RULE_BODY = "Any set is small if it is empty, and big otherwise."


@pytest.mark.parametrize("kind", ["exm", "rem"])
def test_an_example_or_remark_states_no_rule(kind):
    assert rules(div(kind, RULE_BODY)) == [(4, "rule-in-commentary")]


@pytest.mark.parametrize("kind", ["exr", "sol"])
def test_an_exercise_or_solution_may_lead_up_to_a_rule(kind):
    assert rules(div(kind, RULE_BODY)) == []


def test_the_rule_may_follow_another_sentence_on_its_line():
    assert rules(div("rem", "Look. Any set is small if it is empty, and big otherwise.")) == [
        (4, "rule-in-commentary")]


def test_a_code_block_is_not_read():
    assert rules(div("exm", "```\nit is called *x-ray*\n```")) == []


def test_a_comment_over_several_lines_is_not_read():
    body = "<!-- A set is finite when it is empty,\n:::\nand infinite otherwise. -->\n"
    assert rules(div("exm", body + "It is sometimes called *finite*.")) == [(7, "term-in-commentary")]


def test_a_nested_div_is_read_with_its_parent():
    body = "::: {.callout-note}\nIt is called *memoization*.\n:::"
    assert rules(div("rem", body)) == [(5, "term-in-commentary")]


def test_opt_out_covers_its_div_only():
    allow = "<!-- check-informal-definitions: allow: recalls @def-x -->\n\nIt is called *memoization*."
    assert rules(div("rem", allow)) == []
    assert rules(div("rem", allow) + "\n" + div("rem", "It is called *memoization*.")) == [
        (13, "term-in-commentary")]


def test_opt_out_after_the_text_covers_the_whole_div():
    allow = "<!-- check-informal-definitions: allow: reason -->"
    body = f"It is called *memoization*.\n\n{allow}"
    assert rules(div("rem", body)) == []


def test_only_paragraphs_with_an_added_line():
    assert rules(RULE, {11}) == []
    assert rules(RULE, {7}) == [(5, "rule-in-commentary")]


def test_the_command_reports_both(tmp_path):
    (tmp_path / "page.qmd").write_text(RULE + "\n" + TERM)
    run = subprocess.run(
        [sys.executable, str(CHECK_DIR / "check-informal-definitions.py"), "--path", ".",
         "--paths-ignore", "_site", "--fail", "true"],
        cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode == 1
    assert "[rule-in-commentary]" in run.stdout
    assert "[term-in-commentary]" in run.stdout


@pytest.mark.parametrize("outer", ["#exm-a", "#exr-a", "#rem-a", "#thm-a"])
def test_a_recall_div_may_name_its_term(outer):
    body = "This is called *vacuously true*."
    bare = [f":::: {{{outer}}}", body, "::::"]
    assert len(find_commentary_rules(bare)) == 1
    recall = [f":::: {{{outer}}}", "::: {.recall}", body, ":::", "::::"]
    assert find_commentary_rules(recall) == []
    assert len(find_commentary_rules([*recall[:-1], "", body, "::::"])) == 1


def test_an_allow_comment_inside_a_nested_recall_div_exempts_the_example():
    allow = "<!-- check-informal-definitions: allow: reason -->"
    lines = [":::: {#exm-a}", "This is called *vacuously true*.", "", "::: {.recall}", allow, ":::", "::::"]
    assert find_commentary_rules(lines) == []
    assert len(find_commentary_rules([line for line in lines if line != allow])) == 1


@pytest.mark.parametrize("div", ["#exm-a", "#sol-a", "#thm-a"])
def test_a_title_with_braces_may_come_before_the_id(div):
    lines = [f'::: {{title="$x_{{1}}$" {div}}}', "This is called *vacuously true*.", ":::"]
    assert len(find_commentary_rules(lines)) == 1
