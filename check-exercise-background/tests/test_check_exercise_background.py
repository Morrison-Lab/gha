"""Unit tests for check-exercise-background.

Covers what is flagged (a title word the body never mentions), what is not
(a word the body repeats or shares a stem with, generic task verbs, math in the
title, text outside an exercise, code, comments), and diff scoping.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_exercise_background", _DIR / "check-exercise-background.py"
)
assert _spec is not None and _spec.loader is not None
exb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(exb)


def exercise(title: str, body: str, attrs: str = "{#exr-a}") -> str:
    return f"::: {attrs}\n#### {title}\n\n{body}\n:::"


def found(text: str):
    return [(f.line, f.missing) for f in exb.exercises(text.split("\n"))]


def test_title_word_missing_from_the_body_is_flagged():
    text = exercise("Maximizing a gamma-family kernel",
                    "Find the maximum value of $f(x) = x^4 e^{-x}$.")
    assert found(text) == [(2, ["gamma", "family", "kernel"])]


def test_background_in_the_body_clears_the_finding():
    body = ("The gamma distributions form a family. Its kernel is the part "
            "that depends on $x$. Find the maximum.")
    assert found(exercise("Maximizing a gamma-family kernel", body)) == []


@pytest.mark.parametrize("title, body", [
    ("Maximizing a function", "Find the maximum of the function."),
    ("Classifying a point", "Classify the point."),
    ("Plot the data", "Show the data."),
])
def test_a_word_sharing_five_letters_with_the_body_counts_as_present(title, body):
    assert found(exercise(title, body)) == []


@pytest.mark.parametrize("title", [
    "Find it", "Compute and check", "Differentiate", "Show that",
])
def test_generic_task_titles_are_not_flagged(title):
    assert found(exercise(title, "Do the thing.")) == []


def test_only_defined_terms_are_reported():
    text = exercise("Maximizing a gamma-family kernel", "Find the maximum.")
    defined = exb.defined_stems(["::: {#def-kernel}", "#### Kernel", ":::"])
    out = [(f.line, f.missing) for f in exb.exercises(text.split("\n"), defined)]
    assert out == [(2, ["kernel"])]


def test_defined_stems_reads_a_title_attribute():
    assert exb.defined_stems(['::: {#def-g title="Gamma family"}']) == {"gamma family"}


def test_a_plural_title_word_matches_its_singular_in_the_body():
    assert found(exercise("Slope for the means", "The slope uses the mean of $x$.")) == []


def test_a_part_that_reuses_an_earlier_setup_is_not_flagged():
    body = "Use the setup of @exr-a.\nFind the kernel."
    assert found(exercise("The kernel (part 2)", body)) == []


def test_math_in_the_title_is_ignored():
    assert found(exercise("Slope at $w = 1$ of the curve", "The slope of the curve.")) == []


def test_a_link_target_is_not_body_text():
    assert found(exercise("Kernel", "See [x](kernel.qmd).")) == [(2, ["kernel"])]


def test_text_outside_an_exercise_is_not_checked():
    assert found("::: {#exm-a}\n#### Gamma kernel\n\nNothing.\n:::") == []


def test_solution_div_is_not_the_exercise_body():
    text = exercise("Gamma kernel", "Nothing.") + "\n\n::: {#sol-a}\nGamma kernel.\n:::"
    assert found(text) == [(2, ["gamma", "kernel"])]


def test_nested_div_counts_as_body():
    text = ("::: {#exr-a}\n#### Gamma kernel\n\nText.\n\n"
            "::: {.callout-note}\nA gamma kernel.\n:::\n:::")
    assert found(text) == []


def test_a_nested_solution_does_not_supply_the_background():
    text = ("::: {#exr-a}\n#### Gamma kernel\n\nFind it.\n\n"
            "::: {#sol-a}\nThe gamma kernel.\n:::\n:::")
    assert found(text) == [(2, ["gamma", "kernel"])]


def test_a_title_attribute_is_read():
    text = '::: {#exr-a title="Gamma kernel"}\nFind the maximum.\n:::'
    assert found(text) == [(1, ["gamma", "kernel"])]
    assert found('::: {#exr-a title="Gamma kernel"}\nThe gamma kernel.\n:::') == []


def test_code_and_comments_are_skipped():
    text = ("::: {#exr-a}\n#### Gamma kernel\n\n```r\ngamma kernel\n```\n"
            "<!-- gamma kernel -->\nNothing.\n:::")
    assert found(text) == [(2, ["gamma", "kernel"])]


def test_an_exercise_without_a_heading_is_not_flagged():
    assert found("::: {#exr-a}\nFind the maximum.\n:::") == []


def test_added_lines_scopes_the_diff():
    diff = "+++ b/a.qmd\n@@ -1,0 +5,2 @@\n+x\n+y\n+++ /dev/null\n"
    assert exb.added_lines(diff) == {"a.qmd": {5, 6}}


def test_added_lines_skips_a_link_only_edit():
    diff = ("--- a/a.qmd\n+++ b/a.qmd\n@@ -5 +5 @@\n"
            "-The [gradient](https://x.org/p.html#def-g) of it.\n"
            "+The [gradient](#def-g) of it.\n")
    assert exb.added_lines(diff) == {"a.qmd": set()}


def test_a_finding_needs_an_added_line_inside_the_exercise():
    finding = exb.Finding(line=3, title="t", missing=["x"], start=2, end=8)
    assert exb.touched(finding, {5}) is True
    assert exb.touched(finding, {20}) is False
    assert exb.touched(finding, None) is True


def test_defaults_agree_across_script_action_and_workflow():
    def input_block(text: str, name: str) -> str:
        start = text.index(f"\n      {name}:" if "workflow_call" in text else f"\n  {name}:")
        return text[start:].split("\n\n")[0]

    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github/workflows/check-exercise-background.yml").read_text()
    fail = str(exb.DEFAULT_FAIL).lower()  # what main() uses with EXB_FAIL unset
    assert f"default: '{fail}'" in input_block(action, "fail")
    assert f"default: {fail}" in input_block(workflow, "fail")
    assert "default: '*.qmd'" in input_block(action, "globs")
    assert "default: '*.qmd'" in input_block(workflow, "globs")


def test_corpus_reads_tracked_files_and_is_empty_without_defs(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "a.qmd").write_text("::: {#def-g}\n#### Gamma kernel\n:::\n")
    (tmp_path / "b.qmd").write_text("Nothing defined here.\n")
    subprocess.run(["git", "add", "a.qmd", "b.qmd"], check=True)
    assert exb.corpus(["*.qmd"])[0] == {"gamma kernel"}
    assert exb.corpus(["b.qmd"])[0] == set()


def test_main_notes_when_no_definitions_exist(tmp_path, monkeypatch, capsys):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "a.qmd").write_text(exercise("Gamma kernel", "Find it."))
    subprocess.run(["git", "add", "a.qmd"], check=True)
    monkeypatch.setenv("EXB_WHOLE_TREE", "true")
    assert exb.main() == 0
    out = capsys.readouterr().out
    # Logged, not annotated: an annotation gate counting notices would fail
    # on it (Morrison-Lab/dsa#16).
    assert "No #def- titles" in out
    assert "::notice::" not in out


def test_main_is_silent_when_no_scanned_line_changed(tmp_path, monkeypatch, capsys):
    # A repository with no definitions, on a PR that touches no scanned file,
    # gets no notice: an annotation gate counting notices would fail on it
    # every run (Morrison-Lab/dsa#15).
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], check=True)  # phi-allow
    subprocess.run(["git", "config", "user.name", "t"], check=True)
    (tmp_path / "a.qmd").write_text(exercise("Gamma kernel", "Find it."))
    subprocess.run(["git", "add", "a.qmd"], check=True)
    subprocess.run(["git", "commit", "-qm", "base"], check=True)
    (tmp_path / "ci.yml").write_text("on: push\n")
    subprocess.run(["git", "add", "ci.yml"], check=True)
    subprocess.run(["git", "commit", "-qm", "ci only"], check=True)
    monkeypatch.setenv("EXB_BASE_REF", "HEAD~1")
    assert exb.main() == 0
    assert "::notice::" not in capsys.readouterr().out


# False-positive classes found by the whole-tree runs on lds, mds, pds, sds
# and psw (gha#1481). Each case passes only through the rule named.

def defs(*titles):
    lines = []
    for i, t in enumerate(titles):
        lines += [f"::: {{#def-t{i}}}", f"#### {t}", ":::"]
    return exb.defined_stems(lines)


def found_with(text, defined):
    lines = text.split("\n")
    return [f.missing for f in exb.exercises(lines, defined, exb.div_texts(lines))]


def test_a_macro_says_the_title_word():
    d = defs("Gradient")
    assert found_with(exercise("The gradient", "Find $\\grad f$."), d) == []
    assert found_with(exercise("The gradient", "Find $f'$."), d) == [["gradient"]]


def test_a_short_macro_says_its_listed_word():
    d = defs("Expectation")
    assert found_with(exercise("An expectation", "Find $\\E{X}$."), d) == []


def test_text_inside_math_counts_as_body_text():
    d = defs("Softmax")
    body = "Find $\\operatorname{softmax}(z)$."
    assert found_with(exercise("The softmax", body), d) == []


def test_a_cited_exercise_supplies_background_transitively():
    d = defs("Kernel")
    first = exercise("A start", "Here is the kernel.", "{#exr-one}")
    second = exercise("Next", "Continue @exr-one.", "{#exr-two}")
    third = exercise("The kernel", "Use @exr-two.", "{#exr-three}")
    text = "\n".join([first, second, third])
    assert found_with(text, d) == []


def test_an_unknown_cited_exercise_skips_the_exercise():
    d = defs("Kernel")
    assert found_with(exercise("The kernel", "Use @exr-elsewhere."), d) == []


def test_a_linked_definition_supplies_background():
    d = defs("Kernel")
    text = ("::: {#def-kernel}\n#### Kernel\nA kernel is ...\n:::\n"
            + exercise("The kernel", "See [this](#def-kernel)."))
    assert found_with(text, d) == []


def test_a_solution_counts_only_when_cited():
    d = defs("Kernel")
    sol = "::: {#sol-k}\nThe kernel.\n:::"
    uncited = exercise("The kernel", "Find it.") + "\n" + sol
    cited = exercise("The kernel", "Use @sol-k.") + "\n" + sol
    assert found_with(uncited, d) == [["kernel"]]
    assert found_with(cited, d) == []


def test_only_a_whole_defined_phrase_is_judged():
    d = defs("Kernel trick")
    assert found_with(exercise("A tricky kernel", "Do it."), d) == []
    assert found_with(exercise("The kernel trick", "Do it."), d) == [["kernel", "trick"]]


def test_a_title_naming_aliases_defines_each():
    d = defs("Gradient (also called the del)")
    assert {"gradient", "del"} <= d


def test_expand_is_a_task_verb():
    d = defs("Expand")
    assert found_with(exercise("Expand it", "Do it."), d) == []


def test_a_cited_exercise_lends_its_text_but_not_its_solution():
    d = defs("Kernel")
    first = ("::: {#exr-one}\n#### A start\n\nFind it.\n\n"
             "::: {#sol-one}\nThe kernel.\n:::\n:::")
    second = exercise("The kernel", "Continue @exr-one.", "{#exr-two}")
    assert found_with(first + "\n" + second, d) == [["kernel"]]


def test_corpus_returns_the_div_texts_of_every_file(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "a.qmd").write_text("::: {#def-g}\n#### Gamma kernel\nA kernel.\n:::\n")
    subprocess.run(["git", "add", "a.qmd"], check=True)
    assert "kernel" in exb.corpus(["*.qmd"])[1]["def-g"]


def test_a_definition_cited_from_another_file_supplies_background(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    (tmp_path / "a.qmd").write_text("::: {#def-k}\n#### Kernel\nA kernel is ...\n:::\n")
    (tmp_path / "b.qmd").write_text(exercise("The kernel", "Use @def-k."))
    subprocess.run(["git", "add", "a.qmd", "b.qmd"], check=True)
    defined, index = exb.corpus(["*.qmd"])
    lines = (tmp_path / "b.qmd").read_text().split("\n")
    assert [f.missing for f in exb.exercises(lines, defined, index)] == []
    assert [f.missing for f in exb.exercises(lines, defined)] == [["kernel"]]


def test_a_citation_cycle_terminates():
    d = defs("Kernel")
    first = exercise("The kernel", "Continue @exr-two.", "{#exr-one}")
    second = exercise("Next", "Continue @exr-one.", "{#exr-two}")
    assert found_with(first + "\n" + second, d) == [["kernel"]]


def test_a_title_case_alias_marker_splits_the_phrase():
    d = defs("Gradient (Also Called Del)")
    assert {"gradient", "del"} <= d


def test_an_adverb_before_an_alias_marker_is_not_a_term():
    d = defs("Random variable, often called variate")
    assert "variate" in d
    assert not any("often" in phrase for phrase in d)


@pytest.mark.parametrize("plural, singular", [
    ("processes", "process"),
    ("probabilities", "probability"),
    ("boxes", "box"),
    ("kernels", "kernel"),
    ("class", "class"),
    ("basis", "basis"),
])
def test_singular_handles_common_plurals(plural, singular):
    assert exb._singular(plural) == singular


def test_a_possessive_is_read_as_its_noun():
    d = defs("Student t distribution")
    assert found_with(exercise("Student's t distribution", "Do it."), d) == [
        ["student", "distribution"]]


def test_a_three_letter_defined_alias_is_judged():
    d = defs("Gradient (also called the del)")
    assert found_with(exercise("The del operator", "Do it."), d) == [["del"]]
    assert found_with(exercise("The del operator", "Use the del here."), d) == []


@pytest.mark.parametrize("title, body", [
    ("Summation", "Find $\\sum_i x_i$."),
    ("Maximum", "Find $\\max_i x_i$."),
    ("Fraction", "Simplify $\\frac{a}{b}$."),
    ("Logs", "Find $\\log x$."),
])
def test_a_short_macro_says_its_word(title, body):
    d = defs(title)
    assert found_with(exercise(title, body), d) == []


def test_a_three_letter_macro_does_not_say_a_longer_word():
    d = defs("Expectation")
    assert found_with(exercise("The expectation", "Find $\\exp(x)$."),
                      d) == [["expectation"]]


def test_a_format_macro_says_no_word():
    d = defs("Text classification")
    assert found_with(exercise("Text classification", "Find $\\text{x}$ by classification."),
                      d) == [["text"]]


def test_a_three_letter_macro_listed_in_macro_words_still_counts():
    d = defs("Variance")
    assert found_with(exercise("The variance", "Find $\\Var{X}$."), d) == []


@pytest.mark.parametrize("definition, title, body, missing", [
    ("Normal distribution", "Normal distribution tail",
     "Find the distribution tail of $\\norm{x}$.", ["normal"]),
    ("Partition function", "A partition function",
     "Find the function $\\partial f$.", ["partition"]),
    ("Vertex", "Degree of a vertex", "Find $\\vert v \\vert$.", ["vertex"]),
])
def test_a_macro_name_does_not_stand_in_for_a_longer_word(definition, title,
                                                          body, missing):
    d = defs(definition)
    assert found_with(exercise(title, body), d) == [missing]


@pytest.mark.parametrize("definition, body", [
    ("Exponential family", "Write $p(x) = \\expf{x}$ as a family."),
    ("Exponential family", "Write $p(x) = \\expt(x)$ as a family."),
    ("Gradient", "Compute $\\textbf{gradient}$ of $f$."),
    ("Softmax", "Apply $\\operatorname*{softmax}(z)$."),
    ("Gradient", "Find $\\grad f$."),
])
def test_math_that_prints_the_word_counts(definition, body):
    d = defs(definition)
    assert found_with(exercise(definition, body), d) == []


@pytest.mark.parametrize("definition, body", [
    ("Gradient", "Find $\\gradients f$."),
    ("Logistic function", "Apply the function $\\logisticfn(z)$."),
    ("Expected value", "Find the value $\\expectation{X}$."),
    ("Biased estimator", "Is the estimator $\\bias$ zero?"),
])
def test_a_longer_or_listed_macro_says_the_title_word(definition, body):
    d = defs(definition)
    assert found_with(exercise(definition, body), d) == []


@pytest.mark.parametrize("definition, title, macro", [
    ("Right triangle", "Right triangle area", "rightarrow"),
    ("Triangle inequality", "Triangle inequality bound", "triangleq"),
    ("Normal distribution", "Normal distribution tail", "normalsize"),
])
def test_a_longer_macro_with_another_suffix_says_nothing(definition, title,
                                                         macro):
    d = defs(definition)
    body = "Find $a \\" + macro + " b$ for the " + " ".join(
        title.lower().split()[1:]) + "."
    assert found_with(exercise(title, body), d) == [[title.split()[0].lower()]]


@pytest.mark.parametrize("macro,term", [
    ("$\\Var{X}$", "Random variable"),
    ("$\\int f$", "Integer program"),
    ("$\\sum x$", "Summary statistic"),
])
def test_a_listed_macro_word_matches_only_whole(macro, term):
    d = defs(term)
    last = term.split()[-1].lower()
    first = term.split()[0].lower()
    body = f"Find the {last} of a draw: {macro}."
    assert found_with(exercise(term, body), d) == [[first]]


@pytest.mark.parametrize("macro, term", [
    ("\\paren{x}", "Parent"),
    ("\\set{x}", "Set"),
])
def test_a_grouping_macro_says_nothing(macro, term):
    # Each title word is one the macro name would say if it were not a
    # grouping macro: the name itself, or a word it starts. Two-letter
    # names such as sb and cb are below the three-letter floor anyway.
    d = defs(f"{term} node")
    title = f"{term} node"
    word = term.lower()
    assert found_with(exercise(title, f"Find the node ${macro}$."), d) == [[word]]


@pytest.mark.parametrize("definition, title, body", [
    ("Process", "Process count", "Count the $\\processes$."),
    ("Logistic", "Logistic curve", "Draw the curve $\\logisticf$."),
    ("Derivative", "Derivative size", "Find $\\deriv{f}{x}$ in size."),
])
def test_each_macro_suffix_and_the_prefix_rule_say_the_word(definition,
                                                          title, body):
    assert found_with(exercise(title, body), defs(definition)) == []


@pytest.mark.parametrize("definition, title, body", [
    ("Log", "Log scale", "Use $\\logs$ on the scale."),
    ("Alphabet", "Alphabet size", "Let $\\alpha$ be the size."),
    ("Binomial", "Binomial size", "Let $\\binom{n}{k}$ be the size."),
])
def test_a_short_or_symbol_macro_does_not_say_a_longer_word(definition,
                                                           title, body):
    word = title.split()[0].lower()
    assert found_with(exercise(title, body), defs(definition)) == [[word]]


def test_a_long_macro_name_says_a_longer_word_it_starts():
    assert exb._macro_says("noise", ("noiseless",))
    body = "Find $\\noise$ in size."
    assert found_with(exercise("Noiseless size", body),
                      defs("Noiseless")) == []


@pytest.mark.parametrize("word, body", [
    ("coloring", "$\\color{red} x$"),
    ("large", "$\\large x$"),
    ("sigmoidal", "$\\sigmoid(x)$"),
])
def test_layout_and_listed_macros_say_no_longer_word(word, body):
    assert word in exb.missing_words(word.capitalize() + " numbers", body)


# Findings from the cross-harness read of gha#1915 at d264018.

@pytest.mark.parametrize("plural, singular", [
    ("series", "series"),
    ("species", "species"),
    ("bias", "bias"),
    ("biases", "bias"),
    ("aliases", "alias"),
    ("subspecies", "subspecies"),
])
def test_singular_keeps_series_and_words_ending_in_as(plural, singular):
    assert exb._singular(plural) == singular


def test_a_plural_title_matches_a_defined_term_ending_in_as():
    d = defs("Inductive bias")
    assert d == {"inductive bias"}
    assert found_with(exercise("Inductive biases", "Do it."), d) == [
        ["inductive", "biases"]]


def test_a_defined_series_term_stays_whole():
    d = defs("Time series")
    assert d == {"time series"}
    # "time" is a generic word, so only "series" is reported.
    assert found_with(exercise("A time series", "Do it."), d) == [["series"]]


def test_or_at_the_edge_of_a_title_is_part_of_the_term():
    assert defs("Exclusive or") == {"exclusive or"}
    assert defs("Loss or cost") == {"loss", "cost"}


# Findings from the cross-harness read of gha#1933 at 72514ee.

@pytest.mark.parametrize("title, terms", [
    ("Gradient (or del)", {"gradient", "del"}),
    ("Loss, or cost", {"loss", "cost"}),
    ("Loss, cost, or risk", {"loss", "cost", "risk"}),
])
def test_an_or_alias_after_a_parenthesis_or_comma_drops_the_or(title, terms):
    assert defs(title) == terms


def test_math_in_a_definition_title_is_removed_before_splitting():
    assert defs("Covariance $(X, Y)$") == {"covariance"}


@pytest.mark.parametrize("macro, word", [
    ("sim", "similarity"),
    ("int", "intensity"),
    ("exp", "expectation"),
    ("text{a}", "text"),
    ("operatorname{a}", "operator"),
])
def test_a_short_or_typesetting_macro_does_not_say_a_longer_word(macro, word):
    d = defs(word.capitalize())
    body = "Find $X " + chr(92) + macro + " Y$."
    assert found_with(exercise(word.capitalize(), body), d) == [[word]]


def test_a_short_listed_macro_still_says_its_word():
    d = defs("Exponential", "Variance")
    body = "Find $" + chr(92) + "exp{x}$ and $" + chr(92) + "var{X}$."
    assert found_with(exercise("Exponential variance", body), d) == []
    d = defs("Determinant", "Limit")
    body = "Find $" + chr(92) + "det A$ and $" + chr(92) + "lim_n a_n$."
    assert found_with(exercise("Determinant limit", body), d) == []
