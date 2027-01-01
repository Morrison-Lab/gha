"""Unit tests for check-exercise-question-paragraph.

Covers what is flagged (a paragraph of an exercise that mixes scenario
sentences with a question or an imperative task), what is not (separate
paragraphs, a task-only or scenario-only paragraph, solutions, hints, code,
display math, lists, comments, abbreviations, math and inline code), the
opt-out comment, and diff scoping.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_exercise_question_paragraph", _DIR / "check-exercise-question-paragraph.py"
)
assert _spec is not None and _spec.loader is not None
eqp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eqp)


def exercise(body: str, attrs: str = "{#exr-a}") -> str:
    return f"::: {attrs}\n#### Title\n\n{body}\n:::"


def lines_flagged(text: str):
    return [f.line for f in eqp.exercises(text.split("\n"))]


def test_scenario_and_question_in_one_paragraph_is_flagged():
    text = exercise("A clinic records 40 visits.\nHow many were new patients?")
    assert lines_flagged(text) == [4]


def test_scenario_and_instruction_in_one_paragraph_is_flagged():
    text = exercise("Let $p = 0.3$.\nShow that the odds equal $3/7$.")
    assert lines_flagged(text) == [4]


def test_separate_paragraphs_pass():
    text = exercise("A clinic records 40 visits.\n\nHow many were new patients?")
    assert lines_flagged(text) == []


@pytest.mark.parametrize("body", [
    "Show that the odds equal $3/7$.\nThen find the log odds.",
    "A clinic records 40 visits.\nThe visits are independent.",
    "How many were new?",
])
def test_a_paragraph_of_only_tasks_or_only_scenario_passes(body):
    assert lines_flagged(exercise(body)) == []


def test_a_sentence_broken_across_lines_counts_once():
    text = exercise("Show that the odds,\nwritten as a ratio,\nequal $3/7$.")
    assert lines_flagged(text) == []


def test_abbreviations_and_math_do_not_end_a_sentence():
    text = exercise("Estimate the odds, e.g. for $x = 1.5$. Use `glm` too?")
    assert lines_flagged(text) == []


def test_inline_code_with_a_dollar_sign_is_not_math():
    text = exercise("Of the `r a$b` messages, `r c$d` are spam.\n\nHow many are email?")
    assert lines_flagged(text) == []


def test_display_math_ends_a_paragraph_and_the_next_one_is_checked():
    text = exercise("We fit the model:\n\n$$\ny = x\n$$\n\nThe fit is good. Why?")
    assert lines_flagged(text) == [10]


@pytest.mark.parametrize("body", [
    "::: {.callout-tip}\n#### Hint\nThe data are small. Try a table.\n:::",
    "::: {#sol-a}\nThe data are small. Show a table.\n:::",
    "```r\n# The data are small. Show a table.\n```",
    "<!-- The data are small. Show a table. -->",
    "- The data are small. Show a table.",
])
def test_hints_solutions_code_comments_and_lists_are_not_examined(body):
    assert lines_flagged(exercise(body)) == []


def test_text_outside_an_exercise_is_not_examined():
    text = "A clinic records 40 visits. How many were new?\n\n" + exercise("Show it.")
    assert lines_flagged(text) == []


def test_opt_out_comment_exempts_the_exercise():
    body = "<!-- question-paragraph-ok: one-line prompt -->\nLet $p = 0.3$. Show that $q = 0.7$."
    assert lines_flagged(exercise(body)) == []


def test_added_lines_reads_a_zero_context_diff():
    diff = "+++ b/a.qmd\n@@ -1,0 +4,2 @@\n+x\n+y\n"
    assert eqp.added_lines(diff) == {"a.qmd": {4, 5}}


def test_added_lines_skips_a_link_only_edit():
    diff = ("--- a/a.qmd\n+++ b/a.qmd\n@@ -4 +4 @@\n"
            "-Use the [data](https://x.org/p.html#def-d) here.\n"
            "+Use the [data](#def-d) here.\n")
    assert eqp.added_lines(diff) == {"a.qmd": set()}


def test_a_finding_is_kept_only_when_the_diff_adds_a_line_of_its_paragraph():
    text = exercise("A clinic records 40 visits.\nHow many were new patients?")
    lines = text.split("\n")
    (item,) = eqp.exercises(lines)
    assert eqp.touched(item, {5})
    assert not eqp.touched(item, {1})
    assert not eqp.touched(item, {8})


@pytest.mark.parametrize("sentence", [
    "Count data are overdispersed.",
    "Test scores were recorded.",
    "Fit was poor.",
    "Match rates differ.",
])
def test_a_scenario_sentence_that_starts_with_a_task_verb_is_not_a_task(sentence):
    assert not eqp.is_task(sentence)


@pytest.mark.parametrize("sentence", [
    "Pick the columns named in the vector, and number the rows from 1.",
    "Then repeat the resampling without a loop.",
    "Make a truth table for $P$.",
    "Use the score equation to show that $a = 0$.",
    "Use the Auto data, and then fit a model.",
    "Use the drop from the first row to the last to estimate the slope.",
    "Load the data and count the rows.",
    "Use the table to **find** the risk.",
    "For each group, find the mean.",
    "Take the logarithm and simplify.",
    "Read the file, and print its first rows.",
    "Set the score to zero and solve for $p$.",
    "Drop the missing rows, and count the rest.",
    "Replace $x$ by $2x$ and simplify.",
    "Split the rows at random, and fit the model.",
    "In the residual plot, split the cars into thirds, and compute the spread.",
    "For independent data, use the theorem to write the likelihood.",
    "At each step, say which two clusters merge.",
    "**(d)** Compute the second derivative.",
    "(d) Compute the second derivative.",
    "(ii) Compute the second derivative.",
    "(2) Compute the second derivative.",
    "**(b)** For each group, find the mean.",
    "Look at the definition and say what goes wrong.",
    "Use the gradient from Exercise 3, computed at the starting value of the search, to find the new weights.",
])
def test_an_instruction_is_a_task(sentence):
    assert eqp.is_task(sentence)


@pytest.mark.parametrize("verb", """
    add approximate combine conclude confirm convert deduce design differentiate expand
    exponentiate extract flatten get graph linearize locate make maximize minimize multiply pick
    print propose prune put recognize recompute recover refit repeat run simulate standardize substitute
    subtract suggest sum summarize tabulate tally
""".split())
def test_each_verb_taken_from_the_notes_repositories_starts_a_task(verb):
    assert eqp.is_task(f"{verb.capitalize()} the result.")


@pytest.mark.parametrize("lead_in", """
    after assuming at before by each for from if in on under using when with without
""".split())
def test_an_instruction_after_a_lead_in_is_a_task(lead_in):
    assert eqp.is_task(f"{lead_in.capitalize()} that condition, find the mean.")


@pytest.mark.parametrize("sentence", [
    "Use the setup of Exercise 3.",
    "Use the fit to the training rows.",
    "Use the Auto data, with Python or R.",
    "Make the assumptions of Exercise 3.",
    "For each car, the line has an error.",
    "\u03b2 \u2265 0.",
    "In a group of women, 67% report a recent mammogram.",
    "For each car, count data are recorded.",
    "In the trial, 40 patients took the drug.",
    "Make the same assumptions as in Exercise 3, and suppose $a > 0$.",
    "Suppose the claim holds for $k$.",
    "**(a)** Suppose the claim holds for $k$.",
    "Look at the figure.",
    "Split the observations into batches, where $B$ divides $n$.",
])
def test_a_setup_sentence_in_the_imperative_is_not_a_task(sentence):
    assert not eqp.is_task(sentence)


@pytest.mark.parametrize("step", [
    "Randomly assign the players to ten folds.",
    "Assign the players to ten folds.",
    "Keep a state of two numbers.",
    "Leave out the youngest workers.",
    "**(a)** Look at the figure.",
    "Then loop over the columns.",
    "Start from the score contribution.",
    "Work down the column of the figure.",
])
def test_a_step_that_fits_setup_and_task_alike_makes_no_paragraph_mixed(step):
    assert lines_flagged(exercise(f"{step} Find the mean.")) == []
    assert lines_flagged(exercise(f"The data describe cars. {step}")) == []
    assert lines_flagged(exercise(f"The data describe cars. {step} Find the mean.")) == [4]


@pytest.mark.parametrize("scenario", [
    "Work hours are recorded for each employee.",
    "Leave policies differ across firms.",
])
def test_a_noun_that_looks_like_a_step_verb_is_scenario(scenario):
    assert lines_flagged(exercise(f"{scenario} Find the mean.")) == [4]


def test_a_step_with_a_task_verb_after_it_still_mixes_with_scenario():
    assert lines_flagged(exercise("Look at the plot and describe its shape. The points are cars.")) == [4]


def test_the_motivating_exercise_is_flagged_before_the_split_and_not_after():
    before = ("Let $\\vq$ be the distribution.\n"
              "Show that the cross-entropy equals the loss.")
    after = ("Let $\\vq$ be the distribution.\n\n"
             "Show that the cross-entropy equals the loss.")
    assert lines_flagged(exercise(before)) == [4]
    assert lines_flagged(exercise(after)) == []
