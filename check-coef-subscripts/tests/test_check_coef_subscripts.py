"""Tests for check-coef-subscripts."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-coef-subscripts.py"

_spec = importlib.util.spec_from_file_location("cnc", SCRIPT)
cnc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cnc)

PATTERN = cnc.term_pattern(cnc.DEFAULT_MACROS.split())


def better(math):
    return [fix for _, fix in cnc.numbered_terms(math, PATTERN)]


@pytest.mark.parametrize("math, fixes", [
    # The request's own example.
    (r"\hcoef{0} + \hcoef{1} w + \hcoef{2} a + \hcoef{3} w a",
     [r"\hcoef{w}", r"\hcoef{a}", r"\hcoef{wa}"]),
    (r"\coef{1} w", [r"\coef{w}"]),
    (r"\Coef{12}W", [r"\Coef{W}"]),
    (r"\coef{ 1 } \cdot w", [r"\coef{w}"]),
    (r"\coef{3} w \cdot a", [r"\coef{wa}"]),
    (r"\coef{3}\, w \times a \\", [r"\coef{wa}"]),
    (r"\coef{1} \text{hp} + 2", [r"\coef{\text{hp}}"]),
    (r"\hcoef{3} \text{hp} \cdot \text{wt}", [r"\hcoef{\text{hp}\text{wt}}"]),
    (r"y = \coef{1} w, \quad", [r"\coef{w}"]),
    (r"\exp{\coef{1} w}", [r"\coef{w}"]),
    (r"\left(\coef{1} w\right)", [r"\coef{w}"]),
    (r"&\coef{1} w & \coef{2} a", [r"\coef{w}", r"\coef{a}"]),
    (r"\int \coef{1} w\, dw", [r"\coef{w}"]),
    # x is one of two named covariates here, not a generic predictor.
    (r"\coef{1} x + \coef{2} z", [r"\coef{x}", r"\coef{z}"]),
])
def test_flags(math, fixes):
    assert better(math) == fixes


@pytest.mark.parametrize("math", [
    r"\coef{0} w",
    r"\coef{w} w",
    r"\coef{1} x_1 + \coef{2} x_2",
    r"\coef{1} w_i",
    r"\coef{1} w a_i",
    r"\coef{1} \predvar_{i1}",
    r"\coef{1} \text{hp}_i",
    r"\coef{2} w^2",
    r"\coef{1} w'",
    r"\coef{1} f(w)",
    r"\coef{1} g\left(w\right)",
    r"\coef{1} f\paren{w}",
    r"\coef{1} \log w",
    r"\coef{1} \mathrm{log}\, w",
    r"\coef{1} w \log a",
    r"\coef{1} = 0",
    r"\coef{1} + w",
    r"\coef{1}, w",
    r"\coef{1} \text{ and } \coef{2}",
    r"\coef{1} \text{and} \coef{2}",
    r"\coef{0} + \coef{1} x",
    r"\coef{1} x + \coef{2} x^2",
    r"\coef{1}",
    r"\vcoef{1} w",
])
def test_passes(math):
    assert better(math) == []


def found(*lines):
    return [(f.line, f.better) for f in cnc.scan_file(list(lines))[0]]


def test_reads_inline_and_display_math():
    assert found(r"Fit $\coef{1} w$.", "$$", r"\coef{2} a", "$$", r"\coef{3} b") == [
        (1, r"\coef{w}"), (3, r"\coef{a}")]


def test_skips_code_comments_and_front_matter():
    math = r"$\coef{1} w$"
    assert found("---", f'title: "{math}"', "---", f"`{math}`", f"<!-- {math} -->", "```", math, "```") == []


ALLOW = "<!-- check-coef-subscripts: allow: the book's numbering -->"


def test_the_allow_comment():
    assert found(ALLOW, r"$\coef{1} w$") == []
    assert found(r"$\coef{1} w$ " + ALLOW) == []
    assert found("<!-- check-coef-subscripts: allow: -->", r"$\coef{1} w$") == [(2, r"\coef{w}")]


def test_the_allow_comment_covers_a_display_and_no_more():
    display = ["$$", r"\coef{1} w", r"+ \coef{2} a", "$$"]
    assert found(ALLOW, *display, "", r"Then $\coef{3} b$.", "", *display) == [
        (7, r"\coef{b}"), (10, r"\coef{w}"), (11, r"\coef{a}")]


def test_the_message_gives_the_coefficient_to_write():
    message = cnc.format_message(cnc.Finding(1, r"\coef{1} w", r"\coef{w}"))
    assert r"Write '\coef{w}'" in message and "check-coef-subscripts: allow" in message


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ,
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


def run_main(cwd, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("CNC_")}
    full.update(env)
    return subprocess.run(["python3", str(SCRIPT)], cwd=cwd, env=full,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text("Old $\\coef{1} w$ here.\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def test_diff_scope_reports_only_added_lines(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\coef{2} a$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CNC_BASE_REF="main", CNC_FAIL="true")
    assert result.returncode == 1
    assert "line=2" in result.stdout and "line=1" not in result.stdout


def test_moved_line_is_not_new(repo):
    page = repo / "page.qmd"
    page.write_text("Intro.\n" + page.read_text())
    git(repo, "commit", "-qam", "move")
    assert run_main(repo, CNC_BASE_REF="main", CNC_FAIL="true").returncode == 0


def test_warns_by_default(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\coef{2} a$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CNC_BASE_REF="main")
    assert result.returncode == 0
    assert "::warning file=page.qmd,line=2" in result.stdout


def test_no_base_skips(repo):
    result = run_main(repo, CNC_FAIL="true")
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_and_macros(repo):
    assert run_main(repo, CNC_WHOLE_TREE="true", CNC_FAIL="true").returncode == 1
    assert run_main(repo, CNC_WHOLE_TREE="true", CNC_FAIL="true", CNC_MACROS=r"\hcoef").returncode == 0
    assert run_main(repo, CNC_WHOLE_TREE="true", CNC_FAIL="true", CNC_MACROS=r"\hcoef, \coef").returncode == 1


def test_defaults_agree():
    """The script, action.yml and the reusable workflow declare one default."""
    root = HERE.parent.parent
    action = (HERE.parent / "action.yml").read_text()
    workflow = (root / ".github" / "workflows" / "check-coef-subscripts.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cnc.DEFAULT_GLOBS}'" in text
        assert f"default: '{cnc.DEFAULT_MACROS}'" in text
    assert cnc._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:", 1)[1]
    assert "default: false" in workflow.split("  fail:", 1)[1]
