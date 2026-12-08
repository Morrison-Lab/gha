"""Tests for check-prose-symbols."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-prose-symbols.py"

_spec = importlib.util.spec_from_file_location("cpsy", SCRIPT)
cpsy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpsy)

PREFIXES = cpsy.DEFAULT_PREFIXES.split()


def in_div(body, div_id="prp-x"):
    return f"::: {{#{div_id}}}\n\n{body}\n\n:::\n"


def nouns_flagged(text):
    found, _ = cpsy.scan_file(text.split("\n"), PREFIXES)
    return [f.noun for f in found]


# The sentence Ezra cited (lds prp-variance-of-prediction, 2026-12-02).
CITED = ("The [variance](#def-variance) of the prediction of the fitted model at $\\predvar$\n"
         "equals the variance of the estimation error of that prediction:\n\n"
         "$$\n\\Var{\\predval} = \\Var{\\erf{\\predval}} .\n$$")


def test_cited_instance_flags_each_unpaired_quantity():
    assert nouns_flagged(in_div(CITED)) == ["variance", "prediction", "fitted model", "error"]


def test_cited_instance_fixed_passes():
    fixed = ("The variance of the prediction $\\predvalf{\\predvar}$ of the fitted model "
             "$\\fitted$ at $\\predvar$\nequals the variance of the estimation error "
             "$\\erf{\\predval}$ of that prediction.")
    assert nouns_flagged(in_div(fixed)) == []


@pytest.mark.parametrize("body", [
    "The fitted model at $x$ is good.",
    "Its bias at $x$ is small.",
    "The risk of the fitted model is low.",
    "The gradient of the loss with respect to $\\vw$ is zero.",
    "The slope equals two.",
])
def test_flags(body):
    assert nouns_flagged(in_div(body))


@pytest.mark.parametrize("body", [
    "The fitted model $\\hat{f}$ is good.",
    "The fitted model, $\\hat{f}$, is good.",
    "The fitted model ($\\hat{f}$) is good.",
    "The prediction at $x$, $\\hat{y}(x)$, is good.",
    "The variance of $X$ is finite.",
    "The variance of the prediction $\\hat{y}$ is finite.",
    "The prediction is $\\hat{y}(x)$.",
    "Here $\\hat{y}(x)$ is the prediction at $x$.",
    "Write $\\hat{f}$, the fitted model, for the result.",
    "The mean function is affine.",
    "The prediction error $e$ is large.",
    "That prediction is close.",
    "The bias $b$ is zero. The bias is small again.",
])
def test_passes(body):
    assert nouns_flagged(in_div(body)) == []


def test_back_reference_inherits_pairing():
    # "that prediction" refers back to the paired prediction, so the error of it
    # is named by its argument, as psw's corrected example writes it.
    body = "The prediction $\\hat{y}$ is close.\nThe error of that prediction is small."
    assert nouns_flagged(in_div(body)) == []
    unpaired = "The prediction at $x$ is close.\nThe error of that prediction is small."
    assert nouns_flagged(in_div(unpaired)) == ["prediction", "error"]


@pytest.mark.parametrize("text", [
    # outside a named div
    "The fitted model at $x$ is good.",
    in_div("The fitted model at $x$ is good.", "exm-x"),
    in_div("#### The variance of a prediction"),
    in_div("> The fitted model at $x$ is good."),
    in_div("`the fitted model at`"),
    in_div("<!-- the fitted model at $x$ -->"),
    in_div("```\nthe fitted model at x\n```"),
    in_div("The fitted model at $x$ is good. <!-- check-prose-symbols: allow: names the word -->"),
    in_div("<!-- check-prose-symbols: allow: names the word -->\nThe fitted model at $x$."),
])
def test_not_examined(text):
    assert nouns_flagged(text) == []


def test_allow_needs_a_reason():
    text = in_div("The fitted model at $x$ is good. <!-- check-prose-symbols: allow -->")
    assert nouns_flagged(text) == ["fitted model"]


def test_one_finding_per_noun_per_div():
    body = "The risk is high.\nThe risk is still high."
    assert nouns_flagged(in_div(body)) == ["risk"]


def test_divs_are_judged_separately():
    text = in_div("The risk $R$ is high.") + "\n" + in_div("The risk is high.", "thm-y")
    assert nouns_flagged(text) == ["risk"]


def test_nested_div_is_part_of_its_parent():
    text = in_div("The risk is high.\n\n::: {.callout-note}\nThe risk $R$.\n:::")
    assert nouns_flagged(text) == []


def test_nested_examined_div_is_judged_on_its_own():
    # a symbol in an inner result div does not pair the outer div's noun
    inner = "::: {#lem-y}\nThe risk $R$ is low.\n:::"
    text = in_div("The risk is high.\n\n" + inner + "\n\nThe risk is still high.")
    assert nouns_flagged(text) == ["risk"]


def test_comment_opened_on_a_fence_line_hides_what_follows():
    text = ("::: {#prp-x} <!-- a note\nThe fitted model at $x$ is good.\n-->\n"
            "The risk is high.\n\n:::\n")
    assert nouns_flagged(text) == ["risk"]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True, text=True)


def run(repo, env_extra):
    env = {**os.environ, **env_extra}
    return subprocess.run(["python3", str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.invalid")  # phi-allow
    (tmp_path / "a.qmd").write_text(in_div("The risk is high."))
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_existing_name_is_not_reported(repo):
    (repo / "a.qmd").write_text(in_div("The risk is high.") + "\nnew prose\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CPSY_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "No quantity" in result.stdout


def test_added_name_warns_by_default(repo):
    (repo / "a.qmd").write_text(in_div("The risk is high.") + "\n"
                                + in_div("The bias is high.", "thm-b"))
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CPSY_BASE_REF": "main"})
    assert result.returncode == 0
    assert "::warning file=a.qmd,line=9::'bias'" in result.stdout


def test_fail_blocks(repo):
    (repo / "a.qmd").write_text(in_div("The risk is high.") + "\n"
                                + in_div("The bias is high.", "thm-b"))
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CPSY_BASE_REF": "main", "CPSY_FAIL": "true"})
    assert result.returncode == 1
    assert "::error file=a.qmd,line=9::" in result.stdout


def test_no_base_ref_skips(repo):
    result = run(repo, {})
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_finds_existing(repo):
    result = run(repo, {"CPSY_WHOLE_TREE": "true", "CPSY_FAIL": "true"})
    assert result.returncode == 1
    assert "line=3" in result.stdout


def test_prefixes_input(repo):
    (repo / "a.qmd").write_text(in_div("The risk is high.", "exm-a"))
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CPSY_WHOLE_TREE": "true", "CPSY_PREFIXES": "exm"})
    assert "::warning file=a.qmd,line=3::'risk'" in result.stdout
