"""Tests for check-mixed-macro-forms."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-mixed-macro-forms.py"

_spec = importlib.util.spec_from_file_location("cmmf", SCRIPT)
cmmf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cmmf)

FORMS_CSV = (
    '"quantity","form","macros","why_equal"\n'
    '"average fit","mean","\\avgfit \\avgfitf","by definition"\n'
    '"average fit","expectation","\\Epredval \\Epredvalf","by definition"\n'
)
FORMS = [
    cmmf.Form("average fit", "mean", (r"\avgfit", r"\avgfitf")),
    cmmf.Form("average fit", "expectation", (r"\Epredval", r"\Epredvalf")),
]


def flagged(text, keep=None):
    return [f.line for f in cmmf.scan_file(text.split("\n"), FORMS, keep)]


@pytest.mark.parametrize("text", [
    "$\\avgfitf{x}$ here.\nThen $\\Epredvalf{x}$ there.",
    "::: {#thm-a}\n$\\avgfit$\n\n$\\Epredval$\n:::",
    "$\\avgfitf{x}$\n\n$$\n\\Epredvalf{x}\n$$",
    "::: {#thm-a}\n$\\avgfitf{x}$\n::: {.inner}\n$\\Epredvalf{x}$\n:::\n:::",
])
def test_flags_two_forms_in_one_unit(text):
    assert flagged(text)


@pytest.mark.parametrize("text", [
    # The same form throughout, with and without the argument.
    "$\\avgfitf{x}$ and later $\\avgfit$.",
    # A line with both forms states the identity.
    "$\\Epredvalf{x}$ is $\\avgfitf{x}$.\nThen $\\avgfitf{x}$ again.",
    # A display equation holding both forms is a derivation step between them.
    "$\\avgfitf{x}$\n$$\n\\begin{aligned}\nb &= \\Epredvalf{x} \\\\\n&= \\avgfitf{x}\n\\end{aligned}\n$$",
    # Different divs are different units.
    "::: {#thm-a}\n$\\avgfitf{x}$\n:::\n\n::: {.proof}\n$\\Epredvalf{x}$\n:::",
    # A heading ends a passage.
    "$\\avgfitf{x}$\n\n## Next\n\n$\\Epredvalf{x}$",
    # Code, comments, prose and front matter are skipped.
    "$\\avgfitf{x}$\n`$\\Epredvalf{x}$`",
    "$\\avgfitf{x}$\n<!-- $\\Epredvalf{x}$ -->",
    "$\\avgfitf{x}$\n```\n$\\Epredvalf{x}$\n```",
    "$\\avgfitf{x}$ and \\Epredvalf outside math",
    "---\ntitle: $\\Epredvalf{x}$\n---\n$\\avgfitf{x}$",
    # A longer macro name is a different macro.
    "$\\avgfitf{x}$\n$\\Epredvalfoo{x}$",
    # The allow comment, on the line or the line before.
    "$\\avgfitf{x}$\n$\\Epredvalf{x}$ <!-- check-mixed-macro-forms: allow: notation table -->",
    "$\\avgfitf{x}$\n<!-- check-mixed-macro-forms: allow: notation table -->\n$\\Epredvalf{x}$",
])
def test_passes(text):
    assert not flagged(text)


def test_allow_needs_a_reason():
    assert flagged("$\\avgfitf{x}$\n$\\Epredvalf{x}$ <!-- check-mixed-macro-forms: allow -->")


def test_only_units_an_added_line_touches():
    text = "$\\avgfitf{x}$\n$\\Epredvalf{x}$\n\n## B\n\nnew prose"
    assert not flagged(text, keep={6})
    assert flagged(text, keep={2}) == [2]


def test_added_line_inside_a_one_form_display_flags():
    text = "$\\avgfitf{x}$\n\n$$\nb\n= \\Epredvalf{x}\n$$"
    assert flagged(text, keep={5}) == [5]


def test_added_line_without_a_form_does_not_flag_the_unit():
    text = "$\\avgfitf{x}$\nnew prose\n$\\Epredvalf{x}$"
    assert not flagged(text, keep={2})


def test_message_names_both_forms_and_lines():
    finding = cmmf.scan_file(["$\\avgfitf{x}$", "$\\Epredvalf{x}$"], FORMS)[0]
    message = cmmf.format_message(finding, FORMS)
    assert "\\avgfit or \\avgfitf (mean; line 1)" in message
    assert "\\Epredval or \\Epredvalf (expectation; line 2)" in message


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
    (tmp_path / "latex-macros" / "data").mkdir(parents=True)
    (tmp_path / "latex-macros" / "data" / "equivalent-forms.csv").write_text(FORMS_CSV)
    (tmp_path / "a.qmd").write_text("old $\\avgfitf{x}$\n\n## B\n\nold\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_added_second_form_blocks(repo):
    (repo / "a.qmd").write_text("old $\\avgfitf{x}$\nnew $\\Epredvalf{x}$\n\n## B\n\nold\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CMMF_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "::error file=a.qmd,line=2::" in result.stdout


def test_second_form_in_another_passage_passes(repo):
    (repo / "a.qmd").write_text("old $\\avgfitf{x}$\n\n## B\n\nnew $\\Epredvalf{x}$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CMMF_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "No div or passage mixes" in result.stdout


def test_warn_only(repo):
    (repo / "a.qmd").write_text("old $\\avgfitf{x}$\nnew $\\Epredvalf{x}$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CMMF_BASE_REF": "main", "CMMF_FAIL": "false"})
    assert result.returncode == 0
    assert "::warning file=a.qmd,line=2::" in result.stdout


def test_no_base_ref_skips(repo):
    result = run(repo, {})
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_missing_forms_file_skips_with_warning(repo):
    result = run(repo, {"CMMF_BASE_REF": "main", "CMMF_FORMS_FILE": "nope.csv"})
    assert result.returncode == 0
    assert "::warning::" in result.stdout and "nope.csv" in result.stdout


def test_whole_tree_finds_existing(repo):
    (repo / "b.qmd").write_text("$\\avgfitf{x}$\n$\\Epredval$\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "b")
    result = run(repo, {"CMMF_WHOLE_TREE": "true"})
    assert result.returncode == 1
    assert "file=b.qmd,line=1" in result.stdout
