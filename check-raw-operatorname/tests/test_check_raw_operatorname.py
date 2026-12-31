"""Tests for check-raw-operatorname."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-raw-operatorname.py"

_spec = importlib.util.spec_from_file_location("cro", SCRIPT)
cro = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cro)


@pytest.mark.parametrize("math, text, name", [
    # The motivating case from dsc#82.
    (r"\operatorname{len}(xs)", r"\operatorname{len}", "len"),
    (r"\operatorname {len}(xs)", r"\operatorname {len}", "len"),
    (r"\operatorname*{argmax}_x f(x)", r"\operatorname*{argmax}", "argmax"),
    (r"\operatorname{ node }", r"\operatorname{ node }", "node"),
    (r"\operatorname{in\text{-}deg}(v)", r"\operatorname{in\text{-}deg}", r"in\text{-}deg"),
    (r"1 + \operatorname{single}", r"\operatorname{single}", "single"),
])
def test_flags(math, text, name):
    assert cro.operatorname_hits(math) == [(text, name)]


MACROS = [
    r"\providecommand{\Var}[1]{\operatorname{Var}\paren{#1}}",
    r"\def\rss{\operatorname{RSS}}",
    r"\def\logf{\operatorname{log}}",
    r"\providecommand{\E}[1]{\mathbb{E}\sb{#1}}",
    r"\def\naturals{\mathbb{N}}",
    r"\def\reals{\mathbb{R}}",
    r"\providecommand{\wald}[1]{\text{Wald}_{#1}}",
    r"\providecommand{\tp}[1]{{#1}^{\top}}",
    r"\providecommand{\pt}[1]{{\paren{#1}}^\top}",
    r"\providecommand{\gram}[1]{{#1}^{\top}{#1}}",
    r"\def\vxt{\vx^{\top}}",
    r"\def\erate{\est{\rate}}",
    r"\def\eATE{{\Est{\ATE}}}",
    r"\def\hrate{\hat{\rate}}",
    r"\def\decfn{\hat{\logodds}}",
    r"\providecommand{\eodds}[1]{\est{\odds}}",
]


@pytest.fixture
def operators(tmp_path):
    path = tmp_path / "macros.qmd"
    path.write_text("\n".join(MACROS) + "\n")
    return cro.load_operators(str(path))


@pytest.mark.parametrize("math, text, macro", [
    (r"\text{Var}(Y)", r"\text{Var}", r"\Var{...}"),
    (r"\mathrm{Var}", r"\mathrm{Var}", r"\Var{...}"),
    (r"\textrm{RSS} / n", r"\textrm{RSS}", r"\rss"),
    (r"\text{log}(y)", r"\text{log}", r"\logf"),
    (r"\text{log}_2\left(y\right)", r"\text{log}", r"\logf"),
    (r"\mathit{log}(y)", r"\mathit{log}", r"\logf"),
    (r"x \in \mathbb{R}", r"\mathbb{R}", r"\reals"),
    (r"\mathbb{E}[Y]", r"\mathbb{E}", r"\E{...}"),
    (r"\mathbb E[Y]", r"\mathbb E", r"\E{...}"),
])
def test_a_name_in_a_font_is_flagged_with_its_macro(operators, math, text, macro):
    assert [(hit[0], hit[2]) for hit in cro.font_hits(math, operators)] == [(text, (macro,))]


@pytest.mark.parametrize("math, text", [
    (r"\design^\top \design", r"^\top"),
    (r"\design^{\top}\vx", r"^{\top}"),
    (r"(1, 2) ^ { \top }", r"^ { \top }"),
    (r"\vx^\top_i", r"^\top"),
])
def test_a_transpose_is_flagged_with_the_macros_that_print_it(operators, math, text):
    # Neither \gram, which prints a product, nor \vxt, which takes no argument.
    macros = (r"\tp{...}", r"\pt{...}")
    assert cro.font_hits(math, operators) == [(text, r"\top", macros)]


@pytest.mark.parametrize("math", [
    r"\sum_{t=1}^T x_t",        # the last time step
    r"\mX^{-\top}",             # no macro prints an inverse transpose
    r"\mX^{\!\top}",            # a spacing the macro would change
    r"p \land \top",            # the logical constant
    r"x^\topple",               # another command
    r"\tp{\design} \design",
])
def test_these_transpose_lookalikes_pass(operators, math):
    assert cro.font_hits(math, operators) == []


def test_a_transpose_passes_when_no_macro_prints_one():
    assert cro.font_hits(r"\vx^\top", cro.NO_OPERATORS) == []


@pytest.mark.parametrize("math, text, name, macro", [
    (r"\hat{\rate}_i", r"\hat{\rate}", r"\hat", r"\erate"),
    (r"\hat\rate + 1", r"\hat\rate", r"\hat", r"\erate"),
    (r"\hat { \rate }", r"\hat { \rate }", r"\hat", r"\erate"),
    (r"\widehat{\ATE}", r"\widehat{\ATE}", r"\widehat", r"\eATE"),
])
def test_a_hat_on_a_symbol_with_an_estimate_macro_is_flagged(operators, math, text, name, macro):
    assert cro.font_hits(math, operators) == [(text, name, (macro,))]


@pytest.mark.parametrize("math", [
    r"\erate",
    r"\est{\rate}",             # already goes through the library's estimator mark
    r"\hat{\logodds}",          # \decfn prints it, and means the decision function
    r"\hat{\odds}",             # \eodds takes an argument
    r"\widehat{\rate}",         # \erate prints the narrow hat
    r"\hat{\ATE}",              # \eATE prints the wide one
    r"\hat{\rate_1}",           # a hat over more than the symbol
    r"\hat{\rate + 1}",
    r"\hat\rateratio",          # another command
    r"\hat{y}",                 # check-literal-math-letters flags the letter
])
def test_these_hats_pass(operators, math):
    assert cro.font_hits(math, operators) == []


@pytest.mark.parametrize("math", [
    r"\text{ log }",            # a lowercase word with no argument
    r"\sigma_{\text{RSS}}",     # a label
    r"x^\text{RSS}",
    r"\text{Cov}(X, Y)",        # no macro prints it
    r"\text{Wald}",             # its macro prints more than the name
    r"\mathbb{N}",              # check-number-sets
    r"\mathbb{Q}",
    r"\Var{Y}",
])
def test_these_font_uses_pass(operators, math):
    assert cro.font_hits(math, operators) == []


def test_two_in_one_span_keep_their_order():
    hits = cro.operatorname_hits(r"\operatorname{len}(\operatorname{rev}(xs))")
    assert [name for _, name in hits] == ["len", "rev"]


@pytest.mark.parametrize("math", [
    r"\lenf{xs}",
    r"\len",
    r"\mathrm{len}",
    r"\operatornamewithlimits{argmax}",
    r"\log n",
    r"operatorname{len}",
])
def test_passes(math):
    assert cro.operatorname_hits(math) == []


def test_definition_lines_pass():
    lines = [r"\def\len{\operatorname{len}}",
             r"$\providecommand{\lenf}[1]{{\operatorname{len}\paren{#1}}}$",
             r"\DeclareMathOperator{\rev}{rev}"]
    assert cro.scan_file(lines)[0] == []


def test_scan_reads_inline_and_display_math():
    lines = ["Inline $\\operatorname{len}(xs)$.", "$$",
             "\\operatorname{rev}(xs)", "$$"]
    found, examined = cro.scan_file(lines)
    assert [(f.line, f.name) for f in found] == [(1, "len"), (3, "rev")]
    assert examined == 4


def test_scan_skips_prose_code_comments_and_front_matter():
    lines = [
        "---",
        "title: \"$\\operatorname{len}$\"",
        "---",
        "\\operatorname{len} outside math.",
        "`$\\operatorname{len}$` in a code span.",
        "<!-- $\\operatorname{len}$ -->",
        "```",
        "$\\operatorname{len}$",
        "```",
    ]
    assert cro.scan_file(lines)[0] == []


def test_allow_comment_needs_a_reason():
    allowed = ["<!-- check-raw-operatorname: allow: shows the raw form -->",
               "Write $\\operatorname{len}$ by hand."]
    assert cro.scan_file(allowed)[0] == []
    bare = ["<!-- check-raw-operatorname: allow: -->",
            "Write $\\operatorname{len}$ by hand."]
    assert len(cro.scan_file(bare)[0]) == 1


def test_message_names_the_fix():
    message = cro.format_message(cro.Finding(1, r"\operatorname{len}", "len"))
    assert "'len'" in message and "Morrison-Lab/macros" in message
    assert "check-raw-operatorname: allow" in message


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ,
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


def run_main(cwd, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("CRO_")}
    full.update(env)
    return subprocess.run(["python3", str(SCRIPT)], cwd=cwd, env=full,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text("Old $\\operatorname{len}(xs)$ here.\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def test_diff_scope_reports_only_added_lines(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\operatorname{rev}(xs)$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CRO_BASE_REF="main")
    assert result.returncode == 1
    assert "line=2" in result.stdout and "line=1" not in result.stdout


def test_moved_line_is_not_new(repo):
    page = repo / "page.qmd"
    page.write_text("Intro.\n" + page.read_text())
    git(repo, "commit", "-qam", "move")
    assert run_main(repo, CRO_BASE_REF="main").returncode == 0


def test_added_macro_passes(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\lenf{xs}$.\n")
    git(repo, "commit", "-qam", "add")
    assert run_main(repo, CRO_BASE_REF="main").returncode == 0


def test_warn_only(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\operatorname{rev}(xs)$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CRO_BASE_REF="main", CRO_FAIL="false")
    assert result.returncode == 0
    assert "::warning file=page.qmd,line=2" in result.stdout


def test_no_base_skips(repo):
    result = run_main(repo)
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree(repo):
    result = run_main(repo, CRO_WHOLE_TREE="true")
    assert result.returncode == 1
    assert "line=1" in result.stdout


@pytest.mark.parametrize("macros_file, warns", [(None, False), ("other/macros.qmd", True)])
def test_a_missing_macros_file_checks_operatorname_only(repo, macros_file, warns):
    env = {} if macros_file is None else {"CRO_MACROS_FILE": macros_file}
    result = run_main(repo, CRO_WHOLE_TREE="true", **env)
    assert "only \\operatorname is checked" in result.stdout
    assert ("::warning::No macros file" in result.stdout) is warns


def test_the_macros_file_reaches_the_scan(repo):
    (repo / "latex-macros").mkdir()
    (repo / "latex-macros" / "macros.qmd").write_text("\n".join(MACROS) + "\n")
    (repo / "fonts.qmd").write_text("The spread $\\text{Var}(Y)$.\n")
    subprocess.run(["git", "add", "fonts.qmd"], cwd=repo, check=True)
    result = run_main(repo, CRO_WHOLE_TREE="true", CRO_GLOBS="fonts.qmd")
    assert result.returncode == 1
    assert r"from Morrison-Lab/macros that prints it: \Var{...}." in result.stdout


def test_a_transpose_on_an_added_line_blocks(repo):
    (repo / "latex-macros").mkdir()
    (repo / "latex-macros" / "macros.qmd").write_text("\n".join(MACROS) + "\n")
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\vx^\\top \\vx$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CRO_BASE_REF="main")
    assert result.returncode == 1
    assert (r"line=2::'^\top' types '\top' by hand. Use a macro from Morrison-Lab/macros "
            r"that prints it: \tp{...}, \pt{...}.") in result.stdout


def test_a_hat_on_an_added_line_blocks(repo):
    (repo / "latex-macros").mkdir()
    (repo / "latex-macros" / "macros.qmd").write_text("\n".join(MACROS) + "\n")
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\hat{\\rate}$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CRO_BASE_REF="main")
    assert result.returncode == 1
    assert (r"line=2::'\hat{\rate}' types '\hat' by hand. Use a macro from Morrison-Lab/macros "
            r"that prints it: \erate.") in result.stdout


def test_defaults_agree():
    """The script, action.yml and the reusable workflow declare one default."""
    root = HERE.parent.parent
    action = (HERE.parent / "action.yml").read_text()
    workflow = (root / ".github" / "workflows" / "check-raw-operatorname.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cro.DEFAULT_GLOBS}'" in text
        assert f"default: '{cro.DEFAULT_MACROS_FILE}'" in text
    assert cro._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("fail:", 1)[1]
    assert "default: true" in workflow.split("fail:", 1)[1]
