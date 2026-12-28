r"""Unit tests for check-avoided-words.

Covers what counts as a finding (position, effort and time-relative words),
what is not ("above the threshold", "just before"), what is skipped (code
fences and spans, comments, front matter), main()'s exit codes under the
CAW_ prefix, and the defaults the action, the reusable workflow and the
script must agree on. The diff model is the shared engine in
check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_avoided_words", _DIR / "check-avoided-words.py"
)
assert _spec is not None and _spec.loader is not None
wi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wi)


def found(text: str):
    """{line number: (rule, phrase)} for a document given as one string."""
    hits, _ = wi.scan_file(text.split("\n"))
    return {h.line: (h.rule, h.phrase.lower()) for h in hits}


# -- findings ----------------------------------------------------------------

@pytest.mark.parametrize("text, rule, phrase", [
    ("The fits behind the table above.", "position", "the table above"),
    ("See the derivation below.", "position", "the derivation below"),
    ("As shown below, the result holds.", "position", "shown below"),
    ("This was derived above.", "position", "derived above"),
    ("It follows from the lemma, above.", "position", ", above."),
    ("This is easy.", "effort", "easy"),
    ("Compute it easily.", "effort", "easily"),
    ("Just add the terms.", "effort", "just"),
    ("The sum is just the mean.", "effort", "just"),
    ("We recently studied Bayes' rule.", "time", "recently"),
    ("It currently holds.", "time", "currently"),
    ("Nowadays this is routine.", "time", "nowadays"),
    ("At present the bound is loose.", "time", "at present"),
    ("The mode is a point in domain A.", "generic", "domain a"),
    ("Let the range B be finite.", "generic", "range b"),
    ("Take some domain and a map.", "generic", "some domain"),
    ("Domain A is finite.", "generic", "domain a"),
    ("Some domain works.", "generic", "some domain"),
    ("Let the sample  space S be finite.", "generic", "sample  space s"),
    ("Use the setup of @exr-wcgs.", "backref", "the setup of"),
    ("Keep the same setup as @exr-wcgs.", "backref", "same setup as"),
    ("$f$ is not differentiable at $c$ (@def-differentiable).", "parenref",
     "$ (@def-differentiable)"),
    ("The application is the value (@mcs:def-value) of f.", "parenref",
     "e (@mcs:def-value)"),
    ("By @thm-cross-entropy-minimum, the difference is zero only when equal.",
     "parenref", "by @thm-cross-entropy-minimum,"),
    ("It holds. By [@lem-bound], the sum is finite.", "parenref", ". by [@lem-bound],"),
    ("Take an @mcs:def-affine-map here.", "nounref", "an @mcs:def-affine-map"),
    ("A kernel has the same mode as its density ([why](https://x.org/a#thm-k)),",
     "parenref", "y ([why](https://x.org/a#thm-k))"),
    ("The bound ([proof](page.qmd#thm-b)) holds.", "parenref",
     "d ([proof](page.qmd#thm-b))"),
    ("Fit by gradient descent ([Gradient Descent](gd.qmd#def-gd)) here.", "parenref",
     "t ([gradient descent](gd.qmd#def-gd))"),
    ("which is @def-affine-map with $b = 0$.", "nounref", "is @def-affine-map"),
    ("Take an @def-affine-map here.", "nounref", "an @def-affine-map"),
    ("The @def-risk is large.", "nounref", "the @def-risk"),
    ("Some authors call it improbability.", "vague", "some authors"),
    ("Some people call it improbability.", "vague", "some people call"),
    ("Many statistical researchers disagree.", "vague", "many statistical researchers"),
    ("Studies have shown that it helps.", "vague", "studies have shown"),
    ("It is well known that the mean is sensitive.", "vague", "it is well known"),
    ("Experts agree on the choice.", "vague", "experts agree"),
    ("The errors have a normal distribution.", "gaussian", "normal distribution"),
    ("Draw from a standard normal sample.", "gaussian", "standard normal"),
    ("A multivariate normal prior.", "gaussian", "multivariate normal"),
    ("The data are normally distributed.", "gaussian", "normally distributed"),
    ("Let X be a normal random variable.", "gaussian", "normal random variable"),
    ("Draw a normal random vector.", "gaussian", "normal random vector"),
    ("A bivariate normal model.", "gaussian", "bivariate normal"),
    ("Name two things that this argument omits.", "thing", "things"),
    ("The main thing to check is the residuals.", "thing", "thing"),
    ("At the score $\\eta$, the slope is 0.25.", "linpred", "score"),
    ("The sigmoid function turns any score into a probability.", "linpred", "score"),
    ("A log-odds of 0 is a score of zero.", "linpred", "score"),
    ("The scores are the linear predictor of each class.", "linpred",
     "scores"),
])
def test_flagged_forms(text, rule, phrase):
    assert found(text) == {1: (rule, phrase)}


def test_gaussian_passes_other_senses_of_normal():
    assert found("Solve the normal equations.") == {}
    assert found("Take a normal vector to the plane.") == {}
    assert found("The kernel is a normal subgroup.") == {}
    assert found("The standard normal equations are solved.") == {}
    assert found("Use the Gaussian distribution.") == {}
    assert found("A <!-- check-avoided-words: allow --> normal distribution.") == {}


def test_gaussian_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nThe errors have a normal distribution.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


@pytest.mark.parametrize("text, phrase", [
    ("In another language, use a port of the package.", "in another language"),
    ("- In other languages, draw your own data.", "in other languages"),
    ("> In other languages, skip it.", "in other languages"),
    ("1. Optionally, add a legend.", "optionally,"),
    ("Fit the model. Optionally, plot the residuals.", "optionally,"),
    ("Plot the residuals (optional).", "(optional)"),
    ("## Bonus exercise (Optional)", "(optional)"),
])
def test_optional_step_forms(text, phrase):
    assert found(text) == {1: ("optional", phrase)}


def test_optional_step_passes_conditions_and_mid_sentence_uses():
    assert found("If you use another language, use a port.") == {}
    assert found("In another sense, the bound is tight.") == {}
    assert found("The step is optionally weighted.") == {}
    assert found("Otherwise, the second case holds.") == {}
    assert found("Use `(optional)` in code.") == {}
    assert found("A <!-- check-avoided-words: allow --> step (optional).") == {}


@pytest.mark.parametrize("text, phrase", [
    ("The intercept is the mean outcome at age 40.", "intercept"),
    ("Center age so the intercept means something.", "intercept"),
    ("Both models share one intercept.", "intercept"),
    ("Random intercepts vary by school.", "intercepts"),
    ("The intercept, $\\beta_0$, is 2.", "intercept"),
    ("- Intercept: 3.1", "intercept"),
])
def test_bare_intercept_forms(text, phrase):
    assert found(text) == {1: ("intercept", phrase)}


@pytest.mark.parametrize("text", [
    "The intercept term $\\beta_0$ is the mean outcome at age 40.",
    "Both lines have intercept terms of 1.",
    "The intercept of $f$ is $f(0)$.",
    "The intercepts of the two lines differ.",
    "The y-intercept is 3.",
    "The y intercept is 3.",
    "Fit an intercept-only model.",
    "By @exr-rss-deriv-intercept, the gradient is zero.",
    "See [the intercept](https://x.org/mds/algebra.html#def-intercept).",
    "Its [intercept](algebra.qmd#def-intercept-term) is $\\beta_0$.",
    "Its [intercept](@mds:def-intercept) is $\\beta_0$.",
    "Set `fit_intercept=False` in scikit-learn.",
    "R labels it `(Intercept)`.",
    "Use $\\text{intercept}$ as the label.",
    "> The intercept is 2.",
    'R prints "intercept" in its output.',
    "Its *intercept* is a number.",
    "The intercept <!-- check-avoided-words: allow --> is 2.",
])
def test_bare_intercept_passes_qualified_uses(text):
    assert found(text) == {}


def test_bare_intercept_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nThe intercept is 2.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=2::" in out
    assert "intercept term" in out


@pytest.mark.parametrize("text, phrase", [
    ("&= Y_i - \\mu_i + \\mu_i && \\text{(add and subtract } \\mu_i\\text{)}", "add and subtract"),
    ("Adding and subtracting the average fit splits the error.", "adding and subtracting"),
    ("We subtract and then add $\\mu$.", "subtract and then add"),
    ("Add zero in the form $\\mu - \\mu$.", "add zero in the form"),
])
def test_add_subtract_forms(text, phrase):
    assert found(text) == {1: ("add-subtract", phrase)}


@pytest.mark.parametrize("text", [
    "Add $\\mu_i$ to both sides of the equation.",
    "Subtract the mean, then divide by the standard deviation.",
    "Adding zero changes nothing.",
    "Students add and subtract <!-- check-avoided-words: allow --> fractions.",
])
def test_add_subtract_passes_other_uses(text):
    assert found(text) == {}


def test_add_subtract_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nAdding and subtracting the mean gives the split.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=2::" in out
    assert "Start from the side that simplifies" in out


def test_optional_step_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nOptionally, plot the fit.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


@pytest.mark.parametrize("text, phrase", [
    ("Write $L$ for that number.", "write $l$ for"),
    ("- write $b$ for the intercept term,", "write $b$ for"),
    ("ISL writes $w$ for the weights.", "writes $w$ for"),
    ("such as writing $d_i$ for the deviation,", "writing $d_i$ for"),
    ("We write $S$ to denote the sum.", "write $s$ to denote"),
    ("Write $q$ to stand for the quantile.", "write $q$ to stand for"),
    ("and we write the following for it:", "write the following for it"),
    ("The average fit at $x$ is written $f(x)$.", "is written $"),
    ("The two sums are written as $A$ and $B$.", "are written as $"),
])
def test_notation_write_forms(text, phrase):
    assert found(text) == {1: ("notation-write", phrase)}


def test_notation_write_passes_express_typing_and_denote():
    assert found("Write the sum as $S$.") == {}
    assert found("Write the following for each patient:") == {}
    assert found("Write the following for loop:") == {}
    assert found("the marginal survival is written recursively:") == {}
    assert found("Write $X$ in terms of $Y$.") == {}
    assert found("Never write the mean as $m$ for an observed value.") == {}
    assert found("Let $L$ denote that number.") == {}
    assert found("Write `$L$ for` in code.") == {}
    assert found("A rewrite $L$ for the record.") == {}
    assert found("A <!-- check-avoided-words: allow --> Write $L$ for it.") == {}


def test_notation_write_fails_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nWrite $L$ for that number.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 1
    assert "::error file=page.qmd,line=2::" in capsys.readouterr().out


def test_thing_passes_compounds_code_and_allow_comment():
    assert found("Something, anything and nothing are fine.") == {}
    assert found("Use `things` in code.") == {}
    assert found("A <!-- check-avoided-words: allow --> thing here.") == {}


def test_vague_passes_named_sources_code_and_allow_comment():
    assert found("@james2021islr2 [p. 18] call it the irreducible error.") == {}
    assert found("Use `some authors` in code.") == {}
    assert found("How many people tested positive?") == {}
    assert found("There are many sources of variation.") == {}
    assert found("Several infected people were enrolled.") == {}
    assert found("Several open sources agree with the data.") == {}
    assert found("Some <!-- check-avoided-words: allow --> authors here.") == {}


@pytest.mark.parametrize("text", [
    "Fit by gradient descent (see [Gradient Descent](gd.qmd#def-gd)) here.",
    "Fit by **gradient descent** (see [gradient descent](gd.qmd)).",
    "Take two eigenvalues (see [eigenvalue](la.qmd#def-eigenvalue)).",
    "Each random variable (see also [random variables](p.qmd)) has one.",
    "It is a kernel (see [the kernel](k.qmd)).",
    "Fit by gradient descent, (see [gradient descent](gd.qmd){.external}).",
])
def test_parenref_flags_a_see_link_that_repeats_the_term(text):
    assert [rule for rule, _ in found(text).values()] == ["parenref"]


@pytest.mark.parametrize("text", [
    "The bound holds (see [the proof](page.qmd#thm-b)).",
    "Fit by gradient descent (see [why it converges](gd.qmd#thm-c)).",
    "Use descent (see [gradient descent](gd.qmd)).",
    "Use subgradient (see [gradient](gd.qmd)).",
    "Fit the model (see [Section 2](#sec-x)).",
])
def test_parenref_passes_a_see_link_that_adds_something(text):
    assert found(text) == {}


@pytest.mark.parametrize("text, line", [
    ("The padding is not a convention, it is an identity.", 1),
    ("A dendrogram is not a clustering; it is every clustering at once.", 1),
    ("The padding is not a convention but an identity.", 1),
    ("The padding is not a convention,\nit is an identity.", 2),
    ("Such rows are not errors,\nthey are missing values.", 2),
    ("Not a convention, but an identity.", 1),
    ("The padding is not a [convention](a.qmd#def-x), it is an identity.", 1),
    ("The value is not $f(x)$, it is $f(0)$.", 1),
    ("The sum is one. The padding is not a convention, it is an identity.", 1),
])
def test_denial_flags_a_denial_before_its_claim(text, line):
    assert found(text) == {line: ("denial", found(text)[line][1])}


@pytest.mark.parametrize("text", [
    "The padding is an identity, not a convention.",
    "The bound is not tight, but it needs no independence.",
    "This is not a list but can be passed on.",
    "The sum is not zero.\nIt is one.",
    "The sum is not zero,\n\nit is one.",
    "When the matrix is not invertible, it is singular.",
    "Because $X$ is not observed, it is treated as latent.",
    "If $f$ is not convex,\nthis is harder.",
    "A matrix that is not square, it is said, has no inverse.",
    "# Rows that are not errors,\nthey are missing values.",
    "The rows are not errors,\n- they are missing values.",
    "> \u274c The padding is not a convention, it is an identity.",
    "The padding is not a convention, it is an identity. <!-- check-avoided-words: allow -->",
])
def test_denial_passes(text):
    assert found(text) == {}


@pytest.mark.parametrize("text", [
    "The sigmoid turns any number into a probability.",
    "Apply the [softmax](mc.qmd#def-softmax), then take the log.",
    "Compare it with the ReLU.",
    "This is the logistic.",
    "Apply the [expit](x.qmd){.a}.",
])
def test_funcname_flags_a_function_named_alone(text):
    assert [rule for rule, _ in found(text).values()] == ["funcname"]


@pytest.mark.parametrize("text", [
    "The sigmoid function turns any number into a probability.",
    "The logit of $p$ is large.",
    "The softmax output sums to one.",
    "The **log-odds**, also called the **logit**, of an event is large.",
    "The [sigmoid function](f.qmd#def-s) is smooth.",
    "A sigmoid-shaped curve.",
    "Compare the sigmoid and tanh functions.",
    "> \u274c The logit is the inverse of the logistic.",
])
def test_funcname_passes(text):
    assert found(text) == {}


# The first six are the lines psw#889 and psw#893 fixed by hand (gha#2693).
@pytest.mark.parametrize("text, phrase", [
    (r"$\est$ is a minimizer of the loss $\loss$.", "minimizer of the loss"),
    ("because the loss has elliptical contours", "the loss has elliptical contours"),
    ("and the penalty has circular contours centered at the origin.",
     "the penalty has circular contours"),
    ("The density is defined for every real $k > 0$;",
     "the density is defined for every real"),
    ("a definition of the ridge estimator that links to the penalty, and",
     "links to the penalty"),
    ("which lets a later chapter link to the penalty alone,", "link to the penalty"),
    ("Take the derivative of the [loss](a.qmd#def-loss) with respect to $w$.",
     "derivative of the loss"),
    ("Integrate the density over that set.", "integrate the density"),
    ("The objective is strictly convex.", "the objective is strictly convex"),
    ("The cost $C(w)$ is not [convex](a.qmd#def-convex).", "the cost m is not convex"),
    ("The **penalty** is a convex function.", "the **penalty** is a convex"),
    ("The loss is therefore convex.", "the loss is therefore convex"),
    ("the gradient of the loss and the domain of the function", "gradient of the loss"),
    ("The loss is non-convex.", "the loss is non-convex"),
    ("The cost is a quadratic form in the error.", "the cost is a quadratic"),
    ("The Hessian of the objective of @thm-x is constant.", "hessian of the objective"),
    ("The gradient of the loss vanishes there.", "gradient of the loss"),
    ('The word "smooth" fits because the loss is convex.', "the loss is convex"),
])
def test_clipped_flags_a_function_named_by_its_noun(text, phrase):
    assert found(text) == {1: ("clipped", phrase)}


@pytest.mark.parametrize("text", [
    "The loss of 0.3 is small.",
    "a minimizer of the loss function $f$",
    "the gradient of the penalty term",
    "The gradient of the loss of one observation is a vector.",
    "The derivative of the loss's first term is zero.",
    "is false for that loss",
    "The penalty shrinks every coefficient.",
    "The penalty for a late submission is one point.",
    "The cost of the initial parameter vector is 4.2.",
    "The cost is quadratic in the number of layers.",
    "The cost is quadratic when the network has one pass per weight.",
    "The density at $x$ is 0.2.",
    "The minimum of the losses is 0.",
    "The minimum of the loss over the 5 runs is 0.2.",
    "The maximum of the penalty is 10 points.",
    "The loss has reached its minimum.",
    "The penalty has a maximum of 10 percent.",
    "The cost is quadratic in $n$.",
    "The cost is quadratic in both time and memory.",
    "The definition of the penalty for late work is in the syllabus.",
    "A link to the penalty for late work is in the syllabus.",
    "The penalty is defined for each day late.",
    "The cost is defined over a fiscal year.",
    "We integrated the cost and benefit into one number.",
    "The integral of the density or mass function over its support is 1.",
    "The gradients of the loss and penalty functions are equal there.",
    "The gradients of the loss, cost, and penalty functions are equal there.",
    "The definition of the [loss](a.qmd#x) or [cost](a.qmd#y) function is new.",
    "The cost is quadratic\nin the number of parameters.",
    "The cost is quadratic as $n$ grows.",
    "The cost is quadratic.",
    "The cost is quadratic, so stop early.",
    "The cost is a continuous variable.",
    '"The cost is convex,\nand so on" is a quotation over two lines.',
    '"The gradient of the loss is zero" clips the name.',
    "\u201cWe found that the cost is convex\u201d clips it.",
    "> \u274c Take one step.\n> The loss is convex.",
    "- \u274c Take one step.\n  The loss is convex.",
    r'"the cost is convex" names the function by one noun',
    "`the loss is convex`",
    "> \u274c The loss is convex.",
    "The loss is convex. <!-- check-avoided-words: allow: quoted title -->",
])
def test_clipped_passes(text):
    assert found(text) == {}


@pytest.mark.parametrize("text, line", [
    ("> \u274c Take one step.\n>\n> The loss is convex.", 3),
    ("> \u274c Take one step.\n> \u2705 The loss is convex.", 2),
    ("- \u274c Take one step.\n- The loss is convex.", 2),
    ("The \u274c version takes one step.\nThe loss is convex.", 2),
])
def test_counterexample_ends_with_its_paragraph(text, line):
    assert found(text) == {line: ("clipped", "the loss is convex")}


def test_counterexample_paragraph_covers_only_the_wording_rules():
    start = "> \u274c Take one step.\n> "
    assert found(start + "The padding is not a convention, it is an identity.") == {}
    assert found(start + "The sigmoid turns it into a probability.") == {}
    assert found(start + "It is an easy step.") == {2: ("effort", "easy")}


def test_counterexample_ends_at_a_code_fence():
    text = "\u274c Take one step.\n```\ncode\n```\nThe loss is convex."
    assert found(text) == {5: ("clipped", "the loss is convex")}


def test_clipped_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nThe loss is convex.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=2::" in out
    assert "the loss function" in out


def test_clipped_stays_fast_on_a_long_line():
    start = time.monotonic()
    assert found("the loss has " * 5000) == {}
    assert found("gradient of the loss " * 5000 + "function") == {}
    assert time.monotonic() - start < 5


def test_random_data_only_warns():
    assert "random-data" in wi.WARN_ONLY and "random-data" not in wi.ALWAYS_FAIL


def test_denial_fails_and_funcname_only_warns():
    assert "denial" not in wi.WARN_ONLY
    assert "funcname" in wi.WARN_ONLY


def test_denial_stays_fast_on_a_long_line():
    start = time.monotonic()
    assert found("the sum is not " * 5000) == {}
    assert found("a. b " * 5000 + "is not") == {}
    assert time.monotonic() - start < 5


def test_parenref_stays_fast_on_a_long_line():
    text = "word " * 20000 + "(see [other](x.qmd))"
    start = time.monotonic()
    assert found(text) == {}
    assert time.monotonic() - start < 5


def test_parenref_passes_linked_term_and_see():
    assert found("$f$ is not [differentiable at](calculus.qmd#def-differentiable) $c$.") == {}
    assert found("[A kernel has the same mode as its density](https://x.org/a#thm-k),") == {}
    assert found("The bound holds (see @thm-b).") == {}
    assert found("The bound follows by @thm-b, as shown.") == {}
    assert found("The difference is [zero only when equal](#thm-b).") == {}
    assert found("By @def-x, $f$ is affine.") == {}
    assert found("(@def-x) opens the line.") == {}
    assert found("The bound holds (see [the proof](page.qmd#thm-b)).") == {}
    assert found("Hold <!-- check-avoided-words: allow --> it (@def-x).") == {}


def test_nounref_passes_a_crossref_naming_the_definition():
    assert found("Write $f(x)$ as in @def-affine-map.") == {}
    assert found("By @def-affine-map, $f$ is affine.") == {}
    assert found("This uses @def-x and @thm-y.") == {}
    assert found("Its offset is @eq-offset.") == {}
    assert found("It is [affine](#def-affine-map).") == {}
    assert found("It <!-- check-avoided-words: allow --> is @def-x.") == {}


@pytest.mark.parametrize("text, phrase", [
    ("The error on a random dataset is a random variable.", "random dataset"),
    ("Each random training set gives another fit.", "random training set"),
    ("Take a random sample, then fit the model.", "random sample"),
    ("The random data are noisy.", "random data"),
    ("We average over random data sets.", "random data sets"),
    ("- A [random dataset](a.qmd) has $n$ rows. Random test sets vary.", "random dataset"),
])
def test_a_dataset_called_random(text, phrase):
    assert found(text) == {1: ("random-data", phrase)}


@pytest.mark.parametrize("text", [
    "A random sample of 100 patients from the clinic.",
    "Let $X_1$ and $X_2$ be a random sample.",
    "Take a random sample with replacement from the data.",
    "Take a random sample from the population.",
    "Take a random sample, drawn from the population.",
    "A random dataset is one sampled from a data-generating process.",
    # The source may open the next line.
    "Take a random sample\nfrom the population.",
    "Each random data point has its own error.",
    "The random data-generating process is unknown.",
    "A random variable is a function.",
    "This nonrandom sample is biased.",
    'Do not write "random dataset".',
    "> \u274c The error on a random dataset is large.",
    "The error on a random dataset is large. <!-- check-avoided-words: allow -->",
])
def test_a_random_dataset_with_a_source_or_another_meaning(text):
    assert found(text) == {}


def test_random_data_is_read_in_linear_time():
    # The ratio, and processor time, do not depend on how fast the runner is (gha#3050).
    def seconds(size):
        text = "random sample of " * size + "drawn " * size
        runs = []
        for _ in range(3):
            start = time.process_time()
            wi.RANDOM_DATA_RE.search(text)
            runs.append(time.process_time() - start)
        return min(runs)
    # Eight times the text takes about 8 times as long, or 64 if the time is quadratic.
    assert seconds(16000) < 24 * seconds(2000)


@pytest.mark.parametrize("text, flagged", [
    ("We chose it; the error on a random dataset is large.", True),
    ("Units are drawn by hand; the error on a random dataset is large.", True),
    ("Units are drawn, then drawn again, from a list, so a random dataset is large.", False),
    ("It ends. The points are taken from a list, so a random dataset is large.", False),
])
def test_a_source_counts_only_in_the_clause_of_its_verb(text, flagged):
    assert bool(found(text)) == flagged


def test_nounref_only_warns_even_when_fail_is_on(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nwhich is @def-affine-map here.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


def test_backref_passes_unrelated_setup():
    assert found("Set up the model, then fit it.") == {}
    assert found("An experiment's setup is simple.") == {}
    assert found("Consider the setting in which data are missing.") == {}
    assert found("Adjust the setting of the dial.") == {}


def test_backref_message_suggests_continuation():
    message = dict((r[0], r[2]) for r in wi.RULES)["backref"]
    assert "(Continuation of @exr-x.)" in message
    assert found("(Continuation of @exr-wcgs.)") == {}


@pytest.mark.parametrize("text", [
    "A value above the threshold is large.",
    "The curve falls below zero.",
    "Items above and below the median are counted.",
    "The error just before the end is small.",
    "Just as before, the sum is finite.",
    "We justify the step.",
    "The new observation is held out.",
    "Now we compute the mean.",
    "Uneasy about the bound.",
    "The mode is a point in the range of X.",
    "The range of values is wide.",
    "The domain $A$ is finite.",
    "The domain Alpha is finite.",
])
def test_unflagged_forms(text):
    assert found(text) == {}


def test_each_line_is_found_with_its_number():
    text = "fine\nthe table above\nfine\nThis is easy."
    assert found(text) == {2: ("position", "the table above"),
                           4: ("effort", "easy")}


def test_one_finding_per_rule_per_line():
    hits, _ = wi.scan_file(["It is easy and it is easily done, currently."])
    assert [h.rule for h in hits] == ["effort", "time"]


def test_message_names_the_alternative_and_the_source():
    hits, _ = wi.scan_file(["the table above"])
    message = wi.format_message(hits[0])
    assert "label" in message
    assert "Google style guide" in message
    assert "psw#418" in message


@pytest.mark.parametrize("line", [
    "The code below finds the eigenvalues.",
    "Run the chunk above first.",
    "The output below shows the fit.",
])
def test_code_position_message_says_how_to_label_the_listing(line):
    hits, _ = wi.scan_file([line])
    assert [h.rule for h in hits] == ["position"]
    message = wi.format_message(hits[0])
    assert "lst-label" in message
    assert "@lst-" in message


def test_non_code_position_message_has_no_listing_hint():
    hits, _ = wi.scan_file(["See the table above."])
    assert "lst-label" not in wi.format_message(hits[0])


# -- skips -------------------------------------------------------------------

def test_code_fence_is_skipped():
    assert found("```r\n# the table above\n```") == {}


def test_tilde_fence_is_skipped_and_text_after_is_scanned():
    assert found("~~~\nthe table above\n~~~\nthe table above") == {
        4: ("position", "the table above")}


def test_code_span_is_skipped():
    assert found("Use `the table above` literally.") == {}


def test_html_comment_is_skipped():
    assert found("<!-- the table above -->") == {}


def test_multiline_html_comment_is_skipped():
    assert found("<!--\nthe table above\n-->\nplain") == {}


def test_front_matter_is_skipped():
    assert found("---\ntitle: it is easy\n---\nplain") == {}


def test_allow_comment_on_the_line_or_the_line_before():
    allow = "<!-- check-avoided-words: allow -->"
    assert found(f"the table above {allow}") == {}
    assert found(f"{allow}\nthe table above") == {}
    assert found(f"{allow}\n\nthe table above") == {
        3: ("position", "the table above")}


# -- main(): the shared engine under this check's prefix and wording ---------

def _repo(tmp_path):
    """A git repo with one commit; returns its path and a git runner."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "README.md").write_text("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return tmp_path, git


def _main_env(monkeypatch, repo, **extra):
    monkeypatch.chdir(repo)
    for key in ("CAW_BASE_REF", "CAW_GLOBS", "CAW_PATHS_IGNORE", "CAW_FAIL",
                "CAW_WHOLE_TREE", "CAW_PARAGRAPHS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CAW_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_fails_by_default_and_warns_when_fail_is_off(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nSee the table above.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert wi.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=2::" in out
    assert "(psw#418;" in out
    monkeypatch.setenv("CAW_FAIL", "false")
    assert wi.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


def test_parenref_fails_with_fail_off_while_other_rules_warn(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nSee the table above.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="false")
    assert wi.main() == 0
    (repo / "page.qmd").write_text(
        "prose\nSee the table above.\n$f$ is not differentiable at $c$ (@def-differentiable).\n")
    git("add", "-A")
    assert wi.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=3::" in out
    assert "::warning file=page.qmd,line=2::" in out


def test_main_passes_comparisons_and_temporal_just(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(
        "A value above the threshold.\nJust before the end.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true")
    assert wi.main() == 0
    assert "No avoided word or trailing parenthetical link" in capsys.readouterr().out


def test_main_without_base_skips_under_its_own_name(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("See the table above.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="true", CAW_BASE_REF="")
    assert wi.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the avoided-words check")


def test_write_idiom_prefix_is_not_read(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("See the table above.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CAW_FAIL="false")
    monkeypatch.setenv("CWI_FAIL", "true")
    assert wi.main() == 0


# -- unchanged lines of a paragraph the diff edits (gha#2269) ----------------

OLD = "The first thing is here.\nIt stands.\n\nAnother thing, elsewhere.\n"


def _edited_page(tmp_path, monkeypatch, old, new, **env):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(old)
    git("add", "-A")
    git("commit", "-q", "-m", "page")
    (repo / "page.qmd").write_text(new)
    git("add", "-A")
    _main_env(monkeypatch, repo, **env)


@pytest.mark.parametrize("mode, code, severity", [
    ("", 0, None), ("off", 0, None), ("warn", 0, "warning"), ("fail", 1, "error"),
])
def test_paragraph_modes(tmp_path, monkeypatch, capsys, mode, code, severity):
    _edited_page(tmp_path, monkeypatch, OLD, OLD.replace("It stands.", "It stays."),
                 CAW_PARAGRAPHS=mode)
    assert wi.main() == code
    out = capsys.readouterr().out
    if severity is None:
        assert "::" not in out
    else:
        assert f"::{severity} file=page.qmd,line=1::" in out
        assert "This line is not new" in out
    assert "line=4" not in out


def test_paragraph_warn_still_fails_an_added_line(tmp_path, monkeypatch, capsys):
    _edited_page(tmp_path, monkeypatch, OLD, OLD.replace("It stands.", "It is a thing."),
                 CAW_PARAGRAPHS="warn")
    assert wi.main() == 1
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=1::" in out
    added = next(x for x in out.splitlines() if "::error file=page.qmd,line=2::" in x)
    assert "This line is not new" not in added


def test_paragraph_fail_respects_fail_off_and_warn_only_rules(tmp_path, monkeypatch, capsys):
    old = "See the table above.\nThe normal distribution.\nIt stands.\n"
    _edited_page(tmp_path, monkeypatch, old, old.replace("stands", "stays"),
                 CAW_PARAGRAPHS="fail", CAW_FAIL="false")
    assert wi.main() == 0
    monkeypatch.setenv("CAW_FAIL", "true")
    capsys.readouterr()
    assert wi.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=1::" in out
    assert "::warning file=page.qmd,line=2::" in out


def test_paragraph_mode_ignores_a_moved_paragraph(tmp_path, monkeypatch, capsys):
    first, second = OLD.split("\n\n")
    _edited_page(tmp_path, monkeypatch, OLD, second + "\n" + first + "\n",
                 CAW_PARAGRAPHS="fail")
    assert wi.main() == 0


def test_unknown_paragraph_mode_is_an_error(tmp_path, monkeypatch, capsys):
    _edited_page(tmp_path, monkeypatch, OLD, OLD, CAW_PARAGRAPHS="yes")
    assert wi.main() == 2
    assert "CAW_PARAGRAPHS must be one of" in capsys.readouterr().out


@pytest.mark.parametrize("text, line, expected", [
    ("a\nb\n\nc", 1, {1, 2}),
    ("a\n  \nb", 1, {1}),
    ("# H\na\nb", 3, {2, 3}),
    ("a\n# H\nb", 2, {2}),
    ("- a\n  b\n- c", 2, {1, 2}),
    ("- a\n  b\n- c", 3, {3}),
    ("1. a\n2. b", 1, {1}),
    ("(a) x\n(b) y", 1, {1}),
    ("intro:\n- a", 1, {1}),
    ("::: {#def-x}\na\nb\n:::\nc", 2, {2, 3}),
    ("a\n```r\nx\n```\nb", 1, {1}),
    ("| a |\n| b |", 1, {1}),
    ("> a\n> b\n>\n> c", 1, {1, 2}),
    ("**a** b\nc", 2, {1, 2}),
    ("a\nb", 9, set()),
])
def test_edited_paragraphs(text, line, expected):
    assert wi.engine.edited_paragraphs(text.split("\n"), {line}) == expected


# -- the action, the workflow and the script agree ---------------------------

def test_defaults_agree_across_action_workflow_and_script():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github/workflows/check-avoided-words.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{wi.DEFAULT_GLOBS}'" in text
    assert wi._DEFAULT_FAIL is True
    assert "default: 'true'" in action
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for text in (action, workflow):
        assert re.search(r" paragraphs:\n(?: {4,}.*\n)*? +default: 'off'", text)


def test_action_passes_every_input_to_the_script_under_the_caw_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL", "PARAGRAPHS"):
        assert f"CAW_{var}:" in action


@pytest.mark.parametrize("text", [
    "The score function of the logistic regression is a gradient.",
    "The score equations set the sigmoid residuals to zero.",
    "A score test of the log-odds ratio.",
    "The Brier score of the logit model is 0.2.",
    "The z-score of a logit is large.",
    "The F1 score at the sigmoid threshold.",
    "The [score](https://x.org/intro-MLEs.html#def-score) of the logit model.",
    "The score of the logit model is #def-score here.",
    "The log-odds are the linear predictor.",
    "The score of a held-out set measures the model.",
])
def test_linpred_score_passes_the_statistical_score(text):
    assert found(text) == {}


def test_linpred_score_takes_the_allow_comment():
    assert found("The sigmoid of a score <!-- check-avoided-words: allow -->") == {}


# -- British spellings (gha#2095) ---------------------------------------------

@pytest.mark.parametrize("text, phrase", [
    ("Points are coloured by class.", "coloured"),
    ("The colour shows the label.", "colour"),
    ("Its behaviour is stable.", "behaviour"),
    ("The k nearest neighbours vote.", "neighbours"),
    ("Normalise the inputs first.", "normalise"),
    ("We optimised the loss.", "optimised"),
    ("Regularisation shrinks the weights.", "regularisation"),
    ("Analyse the residuals.", "analyse"),
    ("The data are centred.", "centred"),
    ("The centre of the ellipse.", "centre"),
    ("Statistical modelling is hard.", "modelling"),
    ("A labelled data set.", "labelled"),
    ("Terms cancelled out.", "cancelled"),
    ("The grey arrow is the gradient.", "grey"),
    ("Use your judgement.", "judgement"),
    ("It holds, whilst the other fails.", "whilst"),
    ("A speed in metres per second.", "metres"),
    ("* The colour is *new*.", "colour"),
])
def test_british_forms(text, phrase):
    assert found(text) == {1: ("british", phrase)}


@pytest.mark.parametrize("text", [
    "Points are colored by class.",
    "Otherwise the noise is precise; exercise it.",
    "Two analyses agree.",
    "The emphasis is on the parameter.",
    "A characteristic of the organism.",
    "Use `colour = class` in the call.",
    'The book "The Colour of Data" is long.',
    "See *Statistical Modelling* by Davison.",
    "Read [the book](https://example.org/colour-guide).",
    "See @fig-colour-map.",
    "The plot {#fig-colour} is shown.",
    "> The colour of the sky, as quoted.",
    "Every tour has four stops.",
])
def test_british_passes_american_code_quotes_titles_and_links(text):
    hits = {line: hit for line, hit in found(text).items()
            if hit[0] == "british"}
    assert hits == {}


def test_british_takes_the_allow_comment():
    assert found("A colour <!-- check-avoided-words: allow -->") == {}


def test_british_is_not_warn_only():
    hits, _ = wi.scan_file(["The colour is red."])
    assert [h.rule for h in hits] == ["british"]
    assert "british" not in wi.WARN_ONLY
    assert "American spelling" in wi.format_message(hits[0])


@pytest.mark.parametrize("text, phrase", [
    ("The hypothesis class is the set of lines.", "hypothesis class"),
    ("A larger hypothesis space overfits.", "hypothesis space"),
    ("Two hypothesis sets differ in size.", "hypothesis sets"),
    ("Each model hypothesis gives a prediction.", "model hypothesis"),
    ("Hypothesis functions map inputs to outputs.", "hypothesis functions"),
    ("We search the [hypothesis class](a.qmd#def-x) for a minimum.", "hypothesis class"),
])
def test_hypothesis_for_a_model(text, phrase):
    assert found(text) == {1: ("ml-hypothesis", phrase)}


@pytest.mark.parametrize("text", [
    "The null hypothesis is that the means are equal.",
    "A hypothesis test compares two means.",
    "It is also called the hypothesis class.",
    "The family is known as the hypothesis space in learning theory.",
    'Some books write "hypothesis class" for it.',
    "The hypotheses set the direction of the test.",
    "`hypothesis_class` is a variable.",
    "The null hypothesis sets the mean to zero.",
    "The null hypothesis functions as a default.",
    "The alternative hypothesis set the direction.",
    "This hypothesis sets the mean to zero.",
    "Each hypothesis functions as a guess.",
])
def test_these_uses_of_hypothesis_pass(text):
    assert found(text) == {}


def test_the_hypothesis_rule_only_warns():
    assert "ml-hypothesis" in wi.WARN_ONLY and "ml-hypothesis" not in wi.ALWAYS_FAIL
