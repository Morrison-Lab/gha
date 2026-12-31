r"""Unit tests for check-estimand-definitions.

The definitions are the ones of the notes sites that the check was written for
(gha#3310), shortened. The div reader and the diff scoping are
check-definition-equations', which has its own tests.
"""

import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

DIR = Path(__file__).resolve().parents[1]
SCRIPT = DIR / "check-estimand-definitions.py"
WORKFLOWS = DIR.parent / ".github" / "workflows"
ced = runpy.run_path(str(SCRIPT))

MACROS = r"""
\def\est{\hat}
\providecommand{\Est}[1]{{\widehat{#1}}}
\def\param{\theta}
\def\eparam{\est{\param}}
\providecommand{\ese}[1]{{\Est{\SE}\paren{#1}}}
\def\esdpar{{\eparam}^{1/2}}
\def\eoutvar{\est{\outvar}}
"""
NAMES = ced["mark_names"](MACROS)

MIXED = "no estimate mark is set equal"
UNNAMED = "links no definition of what it estimates"


def definition(math, prose="The **balanced accuracy** is its [recall](#def-recall):",
               title="Balanced accuracy", ident="def-a"):
    return f"::: {{#{ident}}}\n\n#### {title}\n\n{prose}\n\n$$\n{math}\n$$\n\n:::\n"


def found(text):
    """The kinds of fault in a page, for its one definition."""
    messages = ced["scan_file"](text.split("\n"), NAMES)
    return [kind for kind in (MIXED, UNNAMED) if any(kind in m for m in messages)]


def test_mark_names_follow_macros_and_leave_predictions_out():
    assert {"est", "Est", "hat", "widehat", "eparam", "ese", "esdpar"} <= NAMES.estimates
    assert not {"param", "eoutvar"} & NAMES.estimates
    assert "eoutvar" in NAMES.hats and "param" not in NAMES.hats


@pytest.mark.parametrize("math", [
    r"\mathrm{BAcc} \eqdef \Est{\TPR}_{\mathrm{macro}}",
    r"\mathrm{BAcc} = \Est{\TPR}_{\mathrm{macro}}",
    "\\begin{aligned}\n\\mathrm{BAcc}\n&= \\Est{\\TPR}_{\\mathrm{macro}} \\\\\n"
    "&= \\avgto{c}{C} \\frac{\\ntpof{c}}{\\ntpof{c} + \\nfnof{c}}.\n\\end{aligned}",
    r"F_1 \eqdef \frac{2 \Est{\PPV} \Est{\TPR}}{\Est{\PPV} + \Est{\TPR}}.",
    r"\mathrm{A} \eqdef \widehat{p}",
    r"\mathrm{A} \eqdef 1 - \eparam",
    # The mark is on a later row, which goes on with the equation above it.
    "\\ba\n\\mathrm{A} &\\eqdef B \\\\\n&= \\eparam\n\\ea",
    # The second equation of the display is the faulty one.
    r"\mathrm{A} \eqdef B, \qquad C \eqdef \est{\param}",
    # A mark beside a probability, not in it.
    r"\mathrm{A} \eqdef \Prf{X = 1} \cdot \est{\param}",
])
def test_a_population_symbol_set_equal_to_an_estimate_is_flagged(math):
    assert found(definition(math)) == [MIXED]


@pytest.mark.parametrize("math", [
    r"\TPR \eqdef \condPr{\est{\Outvar} = \posclass}{\Outvar = \posclass}",
    r"\mathrm{Acc} \eqdef \Prf{\hat{Y} = Y}",
    r"\mathrm{MSE} \eqdef \E{\sqf{\est{\param} - \param}}",
    r"\mathrm{V}_n \eqdef \Var\paren{\est{\param}}",
    r"\mathrm{C} \eqdef \condPr{A}{\est{\param} = 1}",
    r"D \eqdef \avgto{i}{n} \indicp{\eoutvar_i = \outvar_i}",
    r"\resid_i \eqdef \outvar_i - \hat y_i",
    r"\mathrm{A} \eqdef \mathrm{B}",
])
def test_a_population_quantity_or_a_prediction_passes(math):
    assert found(definition(math)) == []


@pytest.mark.parametrize("math", [
    r"\hat{x}_i \eqdef \frac{x_i - \Est{\mu}}{\Est{\sigma}}",
    r"g(\est{\param}) \eqdef \est{\param}^2",
    # A prediction has a hat of its own, through a macro too.
    r"\eoutvar(\vx) \eqdef \argmax_k \est{\delta}_k(\vx)",
])
def test_a_mark_anywhere_on_the_left_passes(math):
    assert found(definition(math)) == []


def test_only_a_marked_symbol_needs_its_estimand_named():
    assert found(definition(r"g(\est{\param}) \eqdef 1", "The **gap** is:", "Gap")) == []
    # A prediction is not an estimate of a named quantity.
    assert found(definition(r"\eoutvar \eqdef g(\vx)", "The **guess** is:", "Guess")) == []


def test_an_estimate_on_both_sides_passes_when_its_estimand_is_named():
    assert found(definition(
        r"\Est{\mathrm{Acc}} \eqdef \frac{\est{k}}{n}",
        "The [estimate](#def-estimate) of a detector's [accuracy](#def-accuracy) is "
        "its **estimated accuracy**:")) == []


@pytest.mark.parametrize("title,prose", [
    ("Wald test", "The **Wald test** uses $Z$:"),
    ("Woolf's test of homogeneity", "**Woolf's test** uses $Z$:"),
    ("Test error", "The **test error** of a model is:"),
    ("Moment", "The **moment** of the sample mean is:"),
    ("Pearson residual", "The **Pearson residual** of a pattern is:"),
    ("Likelihood ratio statistic", "The **likelihood ratio statistic** is:"),
    ("Pearson residual", "Its symbol is $r$:"),
    ("Pearson residual", "**Pearson's $r$** is:"),
    ("Mallows", "**Mallows' criterion** of the [fitted model](#def-a) is:"),
])
def test_a_term_computed_from_data_passes(title, prose):
    assert found(definition(r"Z \eqdef \frac{\eparam}{\ese{\eparam}}", prose, title)) == []


@pytest.mark.parametrize("prose", [
    # The data word is in a link target, in another sentence, or inside another word.
    "The **balanced accuracy** is its [recall](test-statistic.qmd#def-recall):",
    "Take a test set. The **balanced accuracy** is its [recall](#def-recall):",
    "The **balanced accuracy** is its [recall](#def-recall). It needs a test set:",
    "The **balanced accuracy** is its [recall](#def-recall) in unobserved classes:",
])
def test_a_data_word_elsewhere_does_not_excuse_the_mix(prose):
    assert found(definition(r"\mathrm{BAcc} \eqdef \Est{\TPR}", prose)) == [MIXED]


@pytest.mark.parametrize("title,prose", [
    ("Sensitivity", "The **sensitivity** of a test is:"),
    ("Sensitivity of a test", "The **sensitivity** is:"),
    ("Precision", "The **precision**, or positive predictive value, is:"),
    ("Balanced accuracy", "The **balanced accuracy** of a trained classifier's predictions is:"),
    ("Risk", "The **risk** on a sample space is:"),
])
def test_a_word_that_describes_a_population_quantity_too_does_not_excuse_the_mix(title, prose):
    assert found(definition(r"\mathrm{A} \eqdef \Est{\TPR}", prose, title)) == [MIXED]


def test_the_definition_of_an_estimate_names_no_one_estimand():
    math, prose = r"\est{\param} \eqdef g(x)", "An **estimate** is a value of an [estimator](#def-estimator):"
    assert found(definition(math, prose, "Estimate", "def-estimate")) == []
    assert found(definition(math, prose, "Estimate", "def-other")) == [UNNAMED]


@pytest.mark.parametrize("math", [
    r"\hat{p} \eqdef \frac{k}{n}",
    r"\eparam = \frac{k}{n}",
    "\\ba\n\\Est{\\PPV} &\\eqdef \\frac{a}{a + b}\n\\ea",
])
@pytest.mark.parametrize("prose", [
    "The **sample proportion** is:",
    "The **sample proportion** is an [estimate](@sds:def-estimate):",
    "The **sample proportion** is:\n\n$$1$$\n\nIt estimates the [risk](#def-risk).",
    "The @def-a, the **sample proportion**, is:",
])
def test_an_estimate_that_names_no_estimand_is_flagged(math, prose):
    assert found(definition(math, prose, "Sample proportion")) == [UNNAMED]


@pytest.mark.parametrize("link", [
    "[risk](#def-risk)", "[risk](risk.qmd#def-risk)", "[risk](@pds:def-risk)", "@def-risk"])
def test_a_link_to_the_estimand_names_it(link):
    for term in ("The **sample proportion**", "It"):
        prose = f"{term} estimates the {link}:"
        assert found(definition(r"\hat{p} \eqdef \frac{k}{n}", prose)) == []


def test_a_prediction_is_no_estimate_that_needs_an_estimand():
    assert found(definition(r"\hat{y} \eqdef \vx", "A **prediction** is:")) == []


def test_both_faults_make_one_finding():
    text = definition(r"\hat{p} \eqdef \frac{k}{n}, \quad A \eqdef \hat{p}",
                      "The **share** is:", "Share")
    assert found(text) == [MIXED, UNNAMED]
    assert len(ced["scan_file"](text.split("\n"), NAMES)) == 1


@pytest.mark.parametrize("comment,passes", [
    ("<!-- estimand-ok: a harmonic mean of two estimates by custom -->", True),
    ("<!-- estimand-ok: -->", False),
    ("<!-- estimand-ok -->", False),
])
def test_an_exemption_needs_a_reason(comment, passes):
    text = definition(r"F_1 \eqdef \Est{\PPV}", f"{comment}\nThe **F1 score** is:")
    assert (found(text) == []) is passes


@pytest.mark.parametrize("text", [
    definition(r"A \eqdef \hat{p}", ident="thm-a"),
    "```\n" + definition(r"A \eqdef \hat{p}") + "```\n",
    "<!--\n" + definition(r"A \eqdef \hat{p}") + "-->\n",
], ids=["theorem", "fence", "comment"])
def test_only_a_visible_definition_is_read(text):
    assert found(text) == []


BAD = definition(r"\mathrm{BAcc} \eqdef \Est{\TPR}")


@pytest.fixture
def check(tmp_path):
    """Return a function that commits one page, writes another, and runs the check."""

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                        *args], cwd=tmp_path, check=True, capture_output=True)

    def run(text, before="", macros=None, **settings):
        git("init", "-q")
        if macros is not None:
            (tmp_path / "latex-macros").mkdir()
            (tmp_path / "latex-macros" / "macros.qmd").write_text(macros, encoding="utf-8")
        # The default globs leave notes.md out.
        pages = [tmp_path / "page.qmd", tmp_path / "notes.md"]
        for page in pages:
            page.write_text(before, encoding="utf-8")
        git("add", "page.qmd", "notes.md")
        git("commit", "-q", "--allow-empty", "-m", "base")
        for page in pages:
            page.write_text(text, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("ESTIMAND_DEFINITIONS_")}
        env.update({f"ESTIMAND_DEFINITIONS_{k}": v
                    for k, v in {"BASE_REF": "HEAD", "FAIL": "true", **settings}.items()})
        done = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, env=env, text=True,
                              capture_output=True, check=False)
        assert "Traceback" not in done.stderr, done.stderr
        return done

    return run


def test_an_added_definition_is_reported_at_its_opening_line(check):
    done = check("Text.\n\n" + BAD)
    assert done.returncode == 1
    assert "::error file=page.qmd,line=3::#def-a: " in done.stdout
    assert "notes.md" not in done.stdout


def test_a_macro_counts_only_when_the_repository_defines_it(check):
    page = definition(r"A \eqdef \eparam")
    alone = check(page)
    assert alone.returncode == 0
    assert "No latex-macros/macros.qmd here" in alone.stdout
    assert check(page, macros=MACROS).returncode == 1


def test_an_old_definition_is_read_when_a_line_in_it_changes(check):
    beside = BAD + "\nMore.\n"
    inside = BAD.replace("is its", "is their")
    assert check(beside, before=BAD).returncode == 0
    assert check(inside, before=BAD).returncode == 1
    assert check(beside, before=BAD, WHOLE_TREE="true").returncode == 1


def test_a_moved_definition_is_not_reported(check):
    # More lines than the definition has, so that git shows it as the text that moved.
    filler = "".join(f"Sentence {n}.\n" for n in range(40)) + "\n"
    assert check(filler + BAD, before=BAD + "\n" + filler).returncode == 0


@pytest.mark.parametrize("setting", [
    {"FAIL": "false"}, {"PATHS_IGNORE": "page.qmd"}, {"GLOBS": "other/*.qmd"}, {"BASE_REF": ""},
], ids=lambda setting: "=".join(*setting.items()))
def test_a_setting_that_lets_the_definition_pass(check, setting):
    done = check(BAD, **setting)
    assert done.returncode == 0, done.stdout
    assert ("::warning file=page.qmd,line=1::" in done.stdout) == ("FAIL" in setting)


def test_a_base_that_git_cannot_read_skips_with_a_warning(check):
    done = check(BAD, BASE_REF="no-such-ref")
    assert done.returncode == 0
    assert "::warning::Skipping" in done.stdout


def test_the_action_the_workflow_and_the_script_agree():
    if (WORKFLOWS / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = yaml.safe_load((DIR / "action.yml").read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    workflow = yaml.safe_load(
        (WORKFLOWS / "check-estimand-definitions.yml").read_text(encoding="utf-8"))[True]
    of_action = {name: spec["default"] for name, spec in action["inputs"].items()}
    of_workflow = {name: spec["default"]
                   for name, spec in workflow["workflow_call"]["inputs"].items()}
    assert set(of_action) - {"base-ref"} == set(of_workflow) - {"runs-on"}
    for name in set(of_action) & set(of_workflow):
        value = of_workflow[name]
        assert of_action[name] == (str(value).lower() if isinstance(value, bool) else value), name
    assert ced["DEFAULT_GLOBS"] == of_workflow["globs"]
    assert ced["_DEFAULT_FAIL"] == of_workflow["fail"]
