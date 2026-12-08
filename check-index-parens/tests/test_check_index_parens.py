"""Tests for check-index-parens."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-index-parens.py"

_spec = importlib.util.spec_from_file_location("cip", SCRIPT)
cip = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cip)

MACROS = "\n".join([
    r"\providecommand{\modmemf}[1]{{\modmem\paren{#1}}}",
    r"\providecommand{\lossf}[1]{\loss(#1)}",
    r"\providecommand{\foldof}[1]{{\kappa\paren{#1}}}",
    r"\providecommand{\coef}[1]{\regcoef_{#1}}",
    r"\providecommand{\mathbff}[1]{\mathbf{#1}}",
])


@pytest.fixture(scope="module")
def rules(tmp_path_factory):
    path = tmp_path_factory.mktemp("macros") / "macros.qmd"
    path.write_text(MACROS + "\n")
    return cip.build_rules(cip.DEFAULT_INDICES.split(), cip.DEFAULT_SYMBOLS.split(),
                           cip.DEFAULT_FUNCTIONS.split(), str(path))


def kinds(math, rules):
    return [kind for _, kind in cip.index_uses(math, rules)]


@pytest.mark.parametrize("math, kind", [
    # The lds#3405 form.
    (r"y_{(i)}", "subscript"),
    (r"x_{(j)}", "subscript"),
    (r"x_(i)", "subscript"),
    (r"x_{\paren{i}}", "subscript"),
    (r"y_{( i )}", "subscript"),
    (r"x_{(\iobs)}", "subscript"),
    # A data symbol applied to an index.
    (r"y(i)", "applied"),
    (r"\hat{y}(i)", "applied"),
    (r"\hat y(i)", "applied"),
    (r"\outvar(i)", "applied"),
    (r"\eoutvar(j)", "applied"),
    (r"\err_{\text{pred}}(i)", "applied"),
    (r"\varepsilon_{\text{pred}}(i)", "applied"),
    (r"y^*(i)", "applied"),
    (r"\outvar\paren{i}", "applied"),
    (r"y\left(i\right)", "applied"),
    (r"\outvar (i)", "applied"),
    # An f form applied to an index.
    (r"\modmemf{i}", "fform"),
    (r"\lossf{ j }", "fform"),
])
def test_flags(math, kind, rules):
    assert kinds(math, rules) == [kind]


def test_three_subscripts_in_one_equation(rules):
    math = r"\prederr_{(i)} = \eoutvar_{(i)} - \outvar_{(i)}"
    assert kinds(math, rules) == ["subscript"] * 3


@pytest.mark.parametrize("math", [
    # The convention itself.
    r"\prederr_i = \eoutvar_i - \outvar_i",
    r"\outvari = \predvari",
    r"y_i",
    # Parentheses holding a function's input.
    r"\hat{y}(x_i)",
    r"\modmemf{x_i}",
    r"y(i + 1)",
    # Parenthesized superscripts: leave-one-out fits, iterates, layers.
    r"\hat{f}^{(-i)}(x_i)",
    r"x^{(i)}",
    r"\vcoef^{(t)}",
    # Functions of an integer, and function names.
    r"f(i)",
    r"p(j)",
    r"\pi'(i)",
    r"\sigma(i)",
    r"\operatorname{single}(j)",
    r"\foldof{i}",
    # Indices left out by default: order statistics and running times.
    r"x_{(1)} \le x_{(n)}",
    r"p_{(k)}",
    r"T(n)",
    # Not an f form: the argument goes in a subscript.
    r"\coef{j}",
    # Operators and relations before the parentheses.
    r"\sum (i)",
    r"j \in (i)",
    r"\Pr(i)",
    # Text arguments are prose.
    r"\text{for each pair (i)}",
    r"\indicp{\text{$x$ is } i}",
])
def test_passes(math, rules):
    assert kinds(math, rules) == []


def test_only_macros_that_evaluate_their_argument_are_fforms(rules):
    assert "mathbff" not in rules.fforms
    assert "coef" not in rules.fforms
    assert {"modmemf", "lossf"} <= rules.fforms
    assert "foldof" not in rules.fforms


def test_missing_macros_file_turns_the_fform_rule_off(tmp_path):
    rules = cip.build_rules(["i"], ["y"], [], str(tmp_path / "missing.qmd"))
    assert rules.fforms == set()
    assert [k for _, k in cip.index_uses(r"\modmemf{i}", rules)] == []


def test_configured_indices_and_symbols(tmp_path):
    rules = cip.build_rules(["k"], ["p"], [], str(tmp_path / "missing.qmd"))
    assert [k for _, k in cip.index_uses(r"p(k) + p_{(k)} + y(i)", rules)] == [
        "subscript", "applied"]


def scan(text, rules):
    return cip.scan_file(text.splitlines(), rules)[0]


def test_scan_reads_inline_and_display_math(rules):
    found = scan("Each $y_{(i)}$ here.\n\n$$\n\\hat{y}(i)\n$$\n", rules)
    assert [f.line for f in found] == [1, 4]


def test_scan_skips_prose_code_comments_and_front_matter(rules):
    text = (
        "---\ntitle: $y_{(i)}$\n---\n"
        "Part (i) of the exercise, outside math.\n"
        "`$y_{(i)}$`\n"
        "<!-- $y_{(i)}$ -->\n"
        "```\n$y_{(i)}$\n```\n"
    )
    assert scan(text, rules) == []


def test_allow_comment_needs_a_reason(rules):
    with_reason = ("<!-- check-index-parens: allow: order statistic -->\n"
                   "$x_{(i)}$\n")
    assert scan(with_reason, rules) == []
    without = "<!-- check-index-parens: allow -->\n$x_{(i)}$\n"
    assert len(scan(without, rules)) == 1


def test_message_names_the_fix(rules):
    [finding] = scan("$y_{(i)}$\n", rules)
    message = cip.format_message(finding)
    assert "y_{(i)}" in message and "y_i" in message and "allow:" in message


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ,
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


def run_main(cwd, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("CIP_")}
    full.update(env)
    return subprocess.run(["python3", str(SCRIPT)], cwd=cwd, env=full,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text("Old $y_{(i)}$ here.\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def test_diff_scope_reports_only_added_lines(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\hat{y}(i)$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CIP_BASE_REF="main")
    assert result.returncode == 1
    assert "line=2" in result.stdout and "line=1" not in result.stdout


def test_moved_line_is_not_new(repo):
    page = repo / "page.qmd"
    page.write_text("Intro.\n" + page.read_text())
    git(repo, "commit", "-qam", "move")
    assert run_main(repo, CIP_BASE_REF="main").returncode == 0


def test_warn_only(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $x_{(j)}$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CIP_BASE_REF="main", CIP_FAIL="false")
    assert result.returncode == 0
    assert "::warning file=page.qmd,line=2" in result.stdout


def test_indices_input_reaches_the_script(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $x_{(j)}$.\n")
    git(repo, "commit", "-qam", "add")
    assert run_main(repo, CIP_BASE_REF="main", CIP_INDICES="i").returncode == 0


def test_fforms_come_from_the_macros_file(repo):
    (repo / "macros.qmd").write_text(MACROS + "\n")
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\modmemf{i}$.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "add")
    assert run_main(repo, CIP_BASE_REF="main").returncode == 0
    result = run_main(repo, CIP_BASE_REF="main", CIP_MACROS_FILE="macros.qmd")
    assert result.returncode == 1 and "\\modmemf{i}" in result.stdout


def test_no_base_skips(repo):
    result = run_main(repo)
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree(repo):
    result = run_main(repo, CIP_WHOLE_TREE="true")
    assert result.returncode == 1
    assert "line=1" in result.stdout
