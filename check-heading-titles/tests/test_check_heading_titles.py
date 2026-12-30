"""Unit tests for check-heading-titles.

Covers the three rules (a question, an interrogative start including after
a colon, a bare prepositional phrase), div and callout titles (checked), what is not counted (code fences,
comments, the allow marker, a link in a div's title, plain headings that merely contain an interrogative later), diff
scoping (an untouched heading is not reflagged, an added one is), the
skip-not-fallback guard, and the defaults the action and script must agree on.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_heading_titles", _DIR / "check-heading-titles.py"
)
assert _spec is not None and _spec.loader is not None
htt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(htt)


def kinds(tmp_path, body):
    path = tmp_path / "page.qmd"
    path.write_text(f'---\ntitle: "T"\n---\n\n{body}')
    return [(f.kind, f.line) for f in htt.scan_file(str(path), str(tmp_path))]


@pytest.mark.parametrize("title", [
    "What the coefficients mean",
    "Where cross-entropy comes from",
    "Why the loss is convex",
    "When the coefficients diverge",
    "Who needs regularization",
    "Which model to choose",
    "How the optimizer works",
    "how lower case starts",
])
def test_interrogative_start_is_flagged(tmp_path, title):
    assert kinds(tmp_path, f"# {title}\n") == [("interrogative", 5)]


def test_phrase_after_colon_is_flagged(tmp_path):
    assert kinds(tmp_path, "# Fitting: where the cost comes from\n") == [
        ("interrogative", 5)]


def test_question_is_flagged(tmp_path):
    assert kinds(tmp_path, "# Is the model calibrated?\n") == [("question", 5)]


def test_question_starting_with_how_gets_both(tmp_path):
    assert kinds(tmp_path, "# How sure are the coefficients?\n") == [
        ("question", 5), ("interrogative", 5)]


def test_attributes_are_ignored(tmp_path):
    assert kinds(tmp_path, "# What it means {#sec-meaning}\n") == [
        ("interrogative", 5)]


@pytest.mark.parametrize("title", [
    "Interpretation of the coefficients",
    "Fitting by maximum likelihood",
    "Uncertainty of the coefficients",
    "Whatever remains",
    "Howell's data",
    "Fitting: the cost function",
    "Estimating how much variance remains",
])
def test_plain_titles_pass(tmp_path, title):
    assert kinds(tmp_path, f"# {title}\n") == []


@pytest.mark.parametrize("title", [
    "From a data table to the design matrix",
    "In code",
    "On real data",
    "Beyond the logit link",
    "About the course",
    "Motivation: beyond the linear predictor",
    "From $x$ to $y$",
    "From $f(x, y)$ to its gradient",
    "In most cases",
    "For most users",
])
def test_bare_prepositional_phrase_is_flagged(tmp_path, title):
    assert kinds(tmp_path, f"# {title}\n") == [("prepositional", 5)]


@pytest.mark.parametrize("title", [
    "Without an intercept, the residuals need not add up to zero",
    "Under a flat prior, the posterior is proportional to the likelihood",
    "For a quadratic form the expansion is exact",
    "At most $k$ values have $k$ or fewer values at least as large",
    "In-sample error",
    "Overfitting the training data",
    "Building the design matrix from a data table",
    "Past hiring decisions",
    "At most one root",
    "At least two clusters",
])
def test_prepositional_sentence_or_compound_passes(tmp_path, title):
    assert kinds(tmp_path, f"# {title}\n") == []


def test_prepositional_div_title_is_flagged(tmp_path):
    body = "::: {#exm-x}\n\n#### From a data table to the design matrix\n\n:::\n"
    assert kinds(tmp_path, body) == [("prepositional", 7)]


@pytest.mark.parametrize("prefix", ["thm", "lem", "prp", "cor", "cnj"])
def test_result_title_skips_prepositional_rule(tmp_path, prefix):
    # A comma-free sentence with an unlisted verb: check-result-titles
    # judges result titles, so this rule leaves them alone.
    body = (f"::: {{#{prefix}-x}}\n\n"
            "#### Under mild conditions the estimator converges\n\n:::\n")
    assert kinds(tmp_path, body) == []


def test_result_title_attribute_skips_prepositional_rule(tmp_path):
    body = '::: {#thm-x title="Without an intercept the residuals vanish"}\n:::\n'
    assert kinds(tmp_path, body) == []


def test_result_title_still_gets_interrogative_rule(tmp_path):
    body = "::: {#thm-x}\n\n#### Why the loss is convex\n\n:::\n"
    assert kinds(tmp_path, body) == [("interrogative", 7)]


def test_exercise_inside_result_div_is_judged_by_its_own_div(tmp_path):
    body = ("::: {#thm-x}\n\n::: {#exr-y}\n\n"
            "#### From one point to all of them\n\n:::\n\n:::\n")
    assert kinds(tmp_path, body) == [("prepositional", 9)]


def test_not_counted_places(tmp_path):
    body = (
        "```\n# What is in a fence\n```\n\n"
        "<!-- # What is in a comment -->\n\n"
        "# Why allowed <!-- check-heading-titles: allow -->\n"
    )
    assert kinds(tmp_path, body) == []


def test_include_headings_are_not_the_pages_own(tmp_path):
    (tmp_path / "_sub.qmd").write_text("# What the include says\n")
    body = "{{< include _sub.qmd >}}\n"
    assert kinds(tmp_path, body) == []
    sub = htt.scan_file(str(tmp_path / "_sub.qmd"), str(tmp_path))
    assert [f.kind for f in sub] == ["interrogative"]


# -- diff scoping --------------------------------------------------------------

def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def init_repo(tmp_path, body):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow
    git(tmp_path, "config", "user.name", "T")
    (tmp_path / "page.qmd").write_text(f'---\ntitle: "T"\n---\n\n{body}')
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")


def test_only_added_headings_are_reported(tmp_path, monkeypatch):
    init_repo(tmp_path, "# What already exists\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text() + "\n# Why this is new\n")
    git(tmp_path, "commit", "-q", "-am", "add")
    monkeypatch.chdir(tmp_path)
    report = htt.run_check("HEAD^1", ["*.qmd"], [], False)
    assert [(f.line, f.kind) for f in report.findings] == [(7, "interrogative")]
    whole = htt.run_check("", ["*.qmd"], [], True)
    assert [f.line for f in whole.findings] == [5, 7]


def test_no_base_skips(tmp_path, monkeypatch):
    init_repo(tmp_path, "# What already exists\n")
    monkeypatch.chdir(tmp_path)
    report = htt.run_check("", ["*.qmd"], [], False)
    assert report.skipped and not report.findings


def input_default(text, name):
    """The ``default:`` of the input ``name`` in an action or workflow file."""
    match = re.search(
        rf"^( +){name}:\n(?:\1 +.*\n)*?\1 +default: *'?([^'\n]*)'?$",
        text, re.MULTILINE)
    assert match, f"no default for input {name}"
    return match.group(2)


def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-heading-titles.yml").read_text()
    assert "HTT_FAIL: ${{ inputs.fail }}" in action
    assert "HTT_GLOBS: ${{ inputs.globs }}" in action
    assert htt._DEFAULT_FAIL is True
    assert htt.DEFAULT_GLOBS == "*.qmd"
    for text in (action, workflow):
        assert input_default(text, "fail") == "true"
        assert input_default(text, "globs") == htt.DEFAULT_GLOBS
        assert input_default(text, "whole-tree") == "false"


def test_div_titles_are_checked(tmp_path):
    body = (
        "::: {#exr-x}\n#### What the logistic function does\n:::\n\n"
        '::: {.callout-note title="Why this works"}\n:::\n\n'
        "::: {#exr-y}\n#### Properties of the logistic function\n:::\n"
    )
    assert kinds(tmp_path, body) == [("interrogative", 6), ("interrogative", 9)]


def test_div_title_allow_marker_and_fences(tmp_path):
    body = (
        "::: {#exr-x}\n"
        "#### Why allowed <!-- check-heading-titles: allow -->\n:::\n\n"
        "::: {#exr-y}\n```\n#### What in a fence\n```\n:::\n"
    )
    assert kinds(tmp_path, body) == []


def test_hyphenated_title_attribute_is_not_a_title(tmp_path):
    body = "::: {.x data-title=\"What is this\"}\n:::\n"
    assert kinds(tmp_path, body) == []


@pytest.mark.parametrize("title", [
    r"The uniform distribution on $[0, \beta]$",
    r"The set $\frac{a}{b}]$ is odd",
    r"The interval \([0, 1]\) is closed",
    r"Its value is $\left[x\right]$",
])
@pytest.mark.parametrize("prefix", ["def", "thm", "exm", "exr", "rem"])
def test_a_bracket_in_a_theorem_title_is_flagged(tmp_path, prefix, title):
    assert kinds(tmp_path, f"::: {{#{prefix}-x}}\n#### {title}\n\nText.\n:::\n") == [("bracket", 6)]


@pytest.mark.parametrize("body", [
    "::: {#def-x}\n#### The uniform distribution on $[0, 1{]}$\n:::\n",
    "::: {#def-x}\n#### The set $\\{x\\} \\sb{0, 1}$\n:::\n",
    "::: {#def-x}\n#### Costs $5 and [x] or $6\n:::\n",
    "::: {#def-x}\n#### The code `$a[1]$` runs\n:::\n",
    "::: {#def-x name=\"The range $x$\"}\nText.\n:::\n",
    "::: {.panel name=\"Values on $[0, 1]$\"}\nText.\n:::\n",
    "::: {.callout-note}\n#### Values on $[0, 1]$\n:::\n",
    "## Values on $[0, 1]$\n",
    "::: {#def-x}\n#### The set $[0, 1]$ <!-- check-heading-titles: allow -->\n:::\n",
])
def test_these_brackets_pass(tmp_path, body):
    assert kinds(tmp_path, body) == []


@pytest.mark.parametrize("body", [
    "::: {#thm-x name=\"Values on $[0, 1]$\"}\nText.\n:::\n",
    "::: {.proof}\n#### Values on $[0, 1]$\n:::\n",
    "::: proof\n#### Values on $[0, 1]$\n:::\n",
])
def test_a_name_attribute_and_a_proof_title_are_flagged(tmp_path, body):
    assert [kind for kind, _ in kinds(tmp_path, body)] == ["bracket"]


@pytest.mark.parametrize("title", [
    "A [linked](https://x.org/a) title",
    "A [linked](#def-y) title",
    "[`lambda`](https://docs.racket-lang.org/reference/lambda.html)",
    "The rule in @thm-chain-rule",
    "The rule in @mcs:thm-chain-rule",
    "The page <https://x.org/a>",
    "Costs $5 at [a shop](#def-y) or $6",
    "The warning in @wrn-x",
    "@Thm-chain-rule applied twice",
])
@pytest.mark.parametrize("attrs", ["#def-x", "#exr-x", "#dat-x", ".proof", ".callout-note", ".videos"])
def test_a_link_in_a_div_title_is_flagged(tmp_path, attrs, title):
    assert kinds(tmp_path, f"::: {{{attrs}}}\n#### {title}\n\nText.\n:::\n") == [("link", 6)]


@pytest.mark.parametrize("name", ["callout-note", "videos", "proof"])
def test_a_class_without_braces_is_a_titled_div(tmp_path, name):
    assert kinds(tmp_path, f"::: {name}\n#### A [linked](a.qmd) title\n:::\n") == [("link", 6)]


@pytest.mark.parametrize("body", [
    '::: {.callout-note title="A [linked](https://x.org/a) title"}\nText.\n:::\n',
    '::: {#def-x name="A [linked](https://x.org/a) title"}\nText.\n:::\n',
])
def test_a_link_in_a_title_attribute_is_flagged(tmp_path, body):
    assert kinds(tmp_path, body) == [("link", 5)]


@pytest.mark.parametrize("body", [
    "::: {#def-x}\n#### `lambda`\n\nA [linked](https://x.org/a) body.\n:::\n",
    "::: {#def-x}\n#### The code `[a](b)` runs\n:::\n",
    "::: {#def-x}\n#### The value ${f[x](y)}$ of a map\n:::\n",
    "::: {#exm-x}\n#### Wage data [@james2021islr, Figure 7.1]\n:::\n",
    "::: {#def-x}\n#### A [linked](https://x.org) title <!-- check-heading-titles: allow -->\n:::\n",
    "::: {.panel-tabset}\n#### [R](https://x.org/a)\n:::\n",
    "## A [linked](https://x.org/a) section\n",
])
def test_these_links_pass(tmp_path, body):
    assert kinds(tmp_path, body) == []


@pytest.mark.parametrize("before, after, found", [
    ("A plain title", "A [plain](a.qmd#x) title", ["link"]),
    ("A [plain](a.qmd#x) title", "A [plain](b.qmd#x) title", []),
    ("A [plain](a.qmd#x) title", "A plain title", []),
    ("A [plain](a.qmd#x) title", "A [plain](a.qmd#x) [title](a.qmd#y)", ["link"]),
])
def test_only_a_gained_link_is_reported(tmp_path, monkeypatch, before, after, found):
    init_repo(tmp_path, f"::: {{#def-x}}\n#### {before}\n:::\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text().replace(before, after))
    git(tmp_path, "commit", "-q", "-am", "edit")
    monkeypatch.chdir(tmp_path)
    report = htt.run_check("HEAD^1", ["*.qmd"], [], False)
    assert [f.kind for f in report.findings] == found


# -- a remark title that joins two topics (gha#3012) ---------------------------

@pytest.mark.parametrize("title", [
    'Notation, and the inclusive "or"',
    "Names for the parts, and other notation",
    r"Two meanings of $\equiv$, and the mod operator",
    "The size counts vertices, and the height measures the drawing",
    "Time follows the whole tree, and memory follows one branch",
])
@pytest.mark.parametrize("opening", ["::: {#rem-x}", "::: {.remark}", "::: remark"])
def test_a_remark_title_that_joins_two_topics_is_flagged(tmp_path, opening, title):
    assert kinds(tmp_path, f"{opening}\n#### {title}\n\nText.\n:::\n") == [("joined-remark", 6)]


@pytest.mark.parametrize("body", [
    # A serial list ends with ", and".
    "::: {#rem-x}\n#### Sets, functions, and relations\n:::\n",
    # No comma before the "and".
    "::: {#rem-x}\n#### `map` and `filter`\n:::\n",
    # The comma is inside math.
    "::: {#rem-x}\n#### The pair $(a, b)$ and its order\n:::\n",
    # The rule judges remarks alone.
    "::: {#exm-x}\n#### Entailment, and its failure\n:::\n",
    "::: {#def-x}\n#### Euler without Hamilton, and Hamilton without Euler\n:::\n",
    "## Notation, and the inclusive or\n",
    # The allow marker.
    "::: {#rem-x}\n#### Notation, and the inclusive or "
    "<!-- check-and-in-titles: allow: one point -->\n:::\n",
])
def test_these_and_titles_pass(tmp_path, body):
    assert [k for k, _ in kinds(tmp_path, body) if k == "joined-remark"] == []


@pytest.mark.parametrize("opening, title", [
    ("::: {#exm-x}", "Numerical example: order statistics"),
    ("::: {#exm-x}", "Example: CHD risk"),
    ("::: {#exm-x}", "Numerical example"),
    ("::: {#exm-x}", "A worked example"),
    ("::: {#exm-x}", "Numerical examples of supremum"),
    ("::: {#exm-x}", "Example 2: two dice"),
    ("::: {#exr-x}", "Exercise: two dice"),
])
def test_a_title_that_repeats_the_label_is_flagged(tmp_path, opening, title):
    assert kinds(tmp_path, f"{opening}\n#### {title}\n\nText.\n:::\n") == [("type-prefix", 6)]


@pytest.mark.parametrize("body", [
    "::: {#exm-x}\n#### Order statistics of five ages\n:::\n",
    "::: {#exm-x}\n#### Exemplary dice\n:::\n",
    # An exercise may ask for examples.
    "::: {#exr-x}\n#### Examples of binary variables\n:::\n",
    "::: {#exr-x}\n#### Exercise and blood pressure\n:::\n",
    # A section heading renders no label of its own.
    "## Example: credit default\n",
    "::: {#exm-x}\n#### A toy example <!-- check-heading-titles: allow -->\n:::\n",
])
def test_these_example_titles_pass(tmp_path, body):
    assert [k for k, _ in kinds(tmp_path, body) if k == "type-prefix"] == []


def test_only_an_added_remark_title_is_reported(tmp_path, monkeypatch):
    init_repo(tmp_path, "::: {#rem-x}\n#### Old, and kept\n:::\n\nText.\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text() + "\n::: {#rem-y}\n#### New, and flagged\n:::\n")
    git(tmp_path, "commit", "-q", "-am", "edit")
    monkeypatch.chdir(tmp_path)
    report = htt.run_check("HEAD^1", ["*.qmd"], [], False)
    assert [(f.kind, f.line) for f in report.findings] == [("joined-remark", 12)]


# -- the review list of titles that hold "and" ---------------------------------

@pytest.mark.parametrize("title, why", [
    ("Entailment, and its failure", "comma"),
    ("In papers and in talks", "and in"),
    ("A hazard per week AND per year", "and per"),
    ("Say what changed and why", "and why"),
    ("Fitting and scoring models", "and scoring"),
    ("At rest and during exercise", "and during"),
    ("The bias as a mean and as integrals", "and as"),
    ("Samples of 1,000 rows, and their summary", "comma"),
])
def test_strong_and_titles(title, why):
    strength, reason = htt.and_titles.classify(title)
    assert strength == "strong" and why in reason


@pytest.mark.parametrize("title", [
    "Terms and evidence",
    "Samples, splits, and results",
    "Means, medians and modes",
    "Chapters 1,2, and 3",
    "Fitting and results",
    "Results and scoring",
    "King and using",
    "Inner products and informal proofs",
    "The union and",
])
def test_weak_and_titles(title):
    assert htt.and_titles.classify(title)[0] == "weak"


@pytest.mark.parametrize("title", [
    "Random variables",
    "Understanding the operands",
])
def test_titles_with_no_and(title):
    assert htt.and_titles.classify(title) is None


@pytest.mark.parametrize("title, listed", [
    ("The operator `x and y`", False),
    (r"The event $A \text{ and } B$", False),
    (r"The event \(A \text{ and } B\)", False),
    ("The [guide](#terms-and-evidence)", False),
    ("Costs of $5 and $10", True),
    ("Terms and [evidence](#def-x)", True),
])
def test_and_list_reads_only_prose(tmp_path, title, listed):
    assert bool(with_and(tmp_path, f"# {title}\n")) is listed


def test_a_comma_in_math_is_not_a_comma_in_the_title(tmp_path):
    (tmp_path / "page.qmd").write_text("# The map $f(x, y)$ and how it bends\n")
    [found] = htt.titles_with_and(str(tmp_path / "page.qmd"), str(tmp_path))
    assert found.strength == "strong"


def with_and(tmp_path, body):
    page = tmp_path / "page.qmd"
    page.write_text(f'---\ntitle: "T"\n---\n\n{body}')
    return [(t.line, t.title) for t in htt.titles_with_and(str(page), str(tmp_path))]


def test_and_list_reads_headings_and_div_titles(tmp_path):
    body = ("# Terms and evidence {#sec-a}\n\n"
            "::: {#exm-x}\n#### Entailment, and its failure\n:::\n\n"
            '::: {.callout-note title="Means and medians"}\n:::\n\n'
            '::: {#thm-x name="Bias and variance"}\n:::\n')
    assert with_and(tmp_path, body) == [
        (5, "Terms and evidence"), (8, "Entailment, and its failure"),
        (11, "Means and medians"), (14, "Bias and variance")]


def test_and_list_skips_what_the_check_does_not_count(tmp_path):
    (tmp_path / "_sub.qmd").write_text("# Rows and columns\n")
    body = ("```\n# Terms and evidence\n```\n\n<!-- # Terms and evidence -->\n\n"
            "# Terms and evidence <!-- check-heading-titles: allow -->\n\n"
            "# Terms and evidence <!-- check-and-in-titles: allow: one unit -->\n\n"
            "{{< include _sub.qmd >}}\n\nProse with an and.\n")
    assert with_and(tmp_path, body) == []


def test_the_list_only_mute_keeps_the_other_rules(tmp_path):
    body = "# What terms and evidence are <!-- check-and-in-titles: allow: one unit -->\n"
    assert with_and(tmp_path, body) == []
    assert kinds(tmp_path, body) == [("interrogative", 5)]


def run_main(tmp_path, monkeypatch, capsys):
    """(exit code, log, job summary) of a run on the diff since ``HEAD^1``."""
    summary = tmp_path / "summary.md"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HTT_BASE_REF", "HEAD^1")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    code = htt.main()
    return code, capsys.readouterr().out, summary.read_text() if summary.exists() else ""


def test_and_list_is_diff_scoped_and_never_fails_or_annotates(tmp_path, monkeypatch, capsys):
    init_repo(tmp_path, "# Old terms and evidence\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text() + "\n# Rows and columns\n\n# Sets | maps, and how they meet\n")
    git(tmp_path, "commit", "-q", "-am", "add")
    code, log, summary = run_main(tmp_path, monkeypatch, capsys)
    assert code == 0
    assert "::" not in log
    assert "Old terms" not in log + summary
    assert log.index("strong: page.qmd:9") < log.index("weak: page.qmd:7")
    assert "- strong, `page.qmd:9`: Sets | maps, and how they meet (a comma" in summary
    assert "- weak, `page.qmd:7`: Rows and columns (" in summary


def test_no_and_title_writes_no_summary(tmp_path, monkeypatch, capsys):
    init_repo(tmp_path, "# Old terms and evidence\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text() + "\n# Random variables\n")
    git(tmp_path, "commit", "-q", "-am", "add")
    code, log, summary = run_main(tmp_path, monkeypatch, capsys)
    assert code == 0 and summary == "" and "to review" not in log
