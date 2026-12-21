"""Unit tests for check-equation-runs.

The regression case is the solution to the recursion-tracing item of the
prerequisite self-test in Morrison-Lab/csci201 (Ezra, 2026-12-17): five
equations of a chain, written as one sentence of code spans.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_equation_runs", _DIR / "check-equation-runs.py"
)
assert _spec is not None and _spec.loader is not None
cer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cer)


def hits(text: str, min_equations: int = 3):
    return [(f.line, f.count) for f in cer.scan(text.split("\n"), min_equations)]


CSCI201_SOLUTION = (
    "The calls unwind as `p(3, 4) = 3 * p(3, 3)`, `p(3, 3) = 3 * p(3, 2)`,\n"
    "`p(3, 2) = 3 * p(3, 1)`, `p(3, 1) = 3 * p(3, 0)` and `p(3, 0) = 1`,\n"
    "so the result is 81."
)


def test_regression_csci201_solution_is_flagged():
    assert hits(CSCI201_SOLUTION) == [(1, 5)]


def test_math_list_joined_by_commas_and_and_is_flagged():
    assert hits("We have $f(0) = 0$, $f(1) = 1$, and $f(2) = 4$.") == [(1, 3)]


def test_semicolons_and_or_join_a_run():
    assert hits("Either $a = 1$; $b = 2$; or $c = 3$.") == [(1, 3)]


def test_two_equations_are_not_a_run():
    assert hits("We have $f(0) = 0$ and $f(1) = 1$.") == []


def test_min_equations_lowers_the_threshold():
    assert hits("We have $f(0) = 0$ and $f(1) = 1$.", 2) == [(1, 2)]


def test_equations_with_words_between_are_an_argument():
    assert hits("Since $a = 1$ we get $b = 2$, so $c = 3$ and $d = 4$.") == []


def test_a_non_equation_span_breaks_the_run():
    assert hits("Take $a = 1$, $b = 2$, $x$, and $c = 3$.") == []


@pytest.mark.parametrize("op", ["<=", ">=", "!=", ":=", "=="])
def test_comparison_operators_are_not_equals(op):
    text = f"We have $a {op} 1$, $b {op} 2$, and $c {op} 3$."
    assert hits(text) == []


def test_code_without_spaced_equals_is_not_an_equation():
    assert hits("Run `a=1`, `b=2`, and `c=3`.") == []


def test_a_chain_in_one_span_counts_once():
    assert hits("So $a = b = c = d$.") == []


def test_runs_in_separate_sentences_are_not_joined():
    assert hits("Let $a = 1$, $b = 2$. Then $c = 3$, $d = 4$.") == []


def test_a_run_across_line_breaks_reports_its_first_line():
    text = "Intro line.\nWe have $a = 1$,\n$b = 2$,\nand $c = 3$."
    assert hits(text) == [(2, 3)]


def test_list_items_are_read_separately():
    text = "- $a = 1$,\n- $b = 2$,\n- $c = 3$."
    assert hits(text) == []


@pytest.mark.parametrize("wrapper", [
    "```\n{}\n```",
    "~~~~\n{}\n~~~~",
    "<!--\n{}\n-->",
    "| {} |",
    "## {}",
])
def test_skipped_regions(wrapper):
    body = "We have $a = 1$, $b = 2$, and $c = 3$."
    assert hits(wrapper.format(body)) == []


def test_display_math_is_not_read():
    text = "$$\na = 1, b = 2, c = 3\n$$ {#eq-x}"
    assert hits(text) == []


def test_front_matter_is_not_read():
    text = "---\ntitle: $a = 1$, $b = 2$, and $c = 3$\n---\nBody."
    assert hits(text) == []


def test_allow_comment_with_reason_exempts_the_sentence():
    text = ("<!-- check-equation-runs: allow: counter-example -->\n"
            "We have $a = 1$, $b = 2$, and $c = 3$.")
    assert hits(text) == []


def test_allow_comment_on_the_same_line_exempts_the_sentence():
    text = ("We have $a = 1$, $b = 2$, and $c = 3$. "
            "<!-- check-equation-runs: allow: counter-example -->")
    assert hits(text) == []


def test_allow_comment_needs_a_reason():
    text = ("<!-- check-equation-runs: allow: -->\n"
            "We have $a = 1$, $b = 2$, and $c = 3$.")
    assert hits(text) == [(2, 3)]


def test_currency_is_not_math():
    assert hits("It costs $5, $6, and $7 = $18 in total.") == []


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True,
                   stdout=subprocess.DEVNULL)


RUN = "We have $a = 1$, $b = 2$, and $c = 3$.\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.qmd").write_text("A sentence.\n")
    _git(tmp_path, "add", "a.qmd")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for name in ("CER_BASE_REF", "CER_FAIL", "CER_MIN_EQUATIONS",
                 "CER_WHOLE_TREE", "CER_GLOBS", "CER_PATHS_IGNORE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def test_run_check_flags_an_added_run(repo):
    (repo / "a.qmd").write_text("A sentence.\n\n" + RUN)
    report = cer.run_check("HEAD", ["*.qmd"], [], False, 3)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 3)]


def test_run_check_ignores_an_existing_run(repo):
    (repo / "a.qmd").write_text(RUN)
    _git(repo, "commit", "-q", "-am", "old run")
    (repo / "a.qmd").write_text(RUN + "\nA new sentence.\n")
    assert cer.run_check("HEAD", ["*.qmd"], [], False, 3).findings == []


def test_run_check_exempts_a_moved_line(repo):
    (repo / "a.qmd").write_text("A sentence.\n\n" + RUN)
    _git(repo, "commit", "-q", "-am", "run")
    (repo / "a.qmd").write_text(RUN + "\nA sentence.\n")
    assert cer.run_check("HEAD", ["*.qmd"], [], False, 3).findings == []


def test_run_check_whole_tree_reads_every_file(repo):
    (repo / "a.qmd").write_text(RUN)
    _git(repo, "commit", "-q", "-am", "old run")
    report = cer.run_check("", ["*.qmd"], [], True, 3)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 1)]


def test_run_check_skips_an_unresolvable_base(repo):
    assert cer.run_check("no-such-ref", ["*.qmd"], [], False, 3).skipped


def test_run_check_skips_an_empty_base(repo):
    assert cer.run_check("", ["*.qmd"], [], False, 3).skipped


def test_main_fails_by_default_and_warns_with_fail_off(repo, monkeypatch, capsys):
    (repo / "a.qmd").write_text("A sentence.\n\n" + RUN)
    monkeypatch.setenv("CER_BASE_REF", "HEAD")
    assert cer.main() == 1
    assert "::error file=a.qmd,line=3::" in capsys.readouterr().out
    monkeypatch.setenv("CER_FAIL", "false")
    assert cer.main() == 0
    assert "::warning file=a.qmd,line=3::" in capsys.readouterr().out


def test_main_reads_min_equations(repo, monkeypatch, capsys):
    (repo / "a.qmd").write_text("A sentence.\n\n" + RUN)
    monkeypatch.setenv("CER_BASE_REF", "HEAD")
    monkeypatch.setenv("CER_FAIL", "true")
    monkeypatch.setenv("CER_MIN_EQUATIONS", "4")
    assert cer.main() == 0
    assert "No examined sentence" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["two", "1"])
def test_main_rejects_a_bad_min_equations(repo, monkeypatch, value):
    monkeypatch.setenv("CER_BASE_REF", "HEAD")
    monkeypatch.setenv("CER_MIN_EQUATIONS", value)
    assert cer.main() == 2


def test_main_skips_with_no_base(repo, capsys):
    assert cer.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the equation-runs")


def test_defaults_agree_between_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    assert cer._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1]
    assert f"default: '{cer.DEFAULT_MIN_EQUATIONS}'" in action.split("min-equations:")[1]
    assert cer.DEFAULT_GLOBS == "*.qmd"
    assert "default: '*.qmd'" in action.split("globs:")[1]
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-equation-runs.yml").read_text(encoding="utf-8")
    assert "default: true" in workflow.split("      fail:")[1]
    assert f"default: '{cer.DEFAULT_MIN_EQUATIONS}'" in workflow.split("min-equations:")[1]
    assert "default: '*.qmd'" in workflow.split("globs:")[1]
