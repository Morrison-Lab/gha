"""Tests for check-double-transposes."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-double-transposes.py"
_spec = importlib.util.spec_from_file_location("check_double_transposes", SCRIPT)
cdt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cdt)

# The shared macros' transpose definitions, plus wrappers of both kinds.
MACROS = "\n".join([
    r"\def\'{^{\top}}",
    r"\providecommand{\paren}[1]{\mathopen{}\left(#1\right)\mathclose{}}",
    r"\providecommand{\pt}[1]{{\paren{#1}}^{\top}}",
    r"\providecommand{\tp}[1]{{#1}^{\top}}",
    r"\providecommand{\matr}[1]{\mathbf{#1}}",
    r"\providecommand{\oprod}[2]{#1 \tp{#2}}",
    r"\def\vdesign{\vecf{D}}",
    r"\providecommand{\vecf}[1]{\mathord{\underset{\sim}{#1}}\vphantom{#1}}",
])


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    path = tmp_path_factory.mktemp("macros") / "macros.qmd"
    path.write_text(MACROS, encoding="utf-8")
    known = cdt.te.load_macros([str(path)])
    return cdt.build_context(known)


@pytest.mark.parametrize("math", [
    r"\tp{\vdesign\pt{\vx_1}}",      # the lds case
    r"\tp{\tp{x}}",
    r"\tp{\pt{x}}",
    r"\pt{x}^\top",
    r"{x^\top}^\top",
    r"{x^{\top}}^{\intercal}",
    r"x^\top^\top",
    r"x^{\top\top}",
    r"\tp{\matr{\tp{A}}}",            # a wrapper that prints nothing after it
    r"\tp{\oprod{a}{b}}",             # a macro that ends in a transpose
    r"\tp{a {b {c}^\top}}",           # nested trailing groups
    r"{x^{\mathsf{T}}}^\top",
])
def test_flags_double_transposes(ctx, math):
    assert cdt.double_transposes(math, ctx), math


@pytest.mark.parametrize("math", [
    r"\tp{\vdesign(\vx_1)}",          # the fix
    r"\vdesign\pt{\vx_1}",            # one transpose
    r"\tp{\paren{\tp{x}}}",           # visible parentheses
    r"\paren{x^\top}^\top",
    r"\tp{x}\tp{y}",
    r"\tp{x} y^\top",
    r"\tp{\frac{a}{b^\top}}",         # \frac closes its argument visibly
    r"\sqrt{x^\top}^\top",
    r"x^{T}",                         # a bare T is not read as a transpose
    r"{x^\top}_i",
    r"\tp{x}^{-1}",
])
def test_passes_single_transposes(ctx, math):
    assert not cdt.double_transposes(math, ctx), math


def test_wrappers(ctx):
    assert "\\matr" in ctx.wrappers
    assert "\\paren" not in ctx.wrappers
    # \vecf ends in \vphantom{#1}, which prints nothing, so a superscript after
    # it sits right beside the argument's own.
    assert "\\vecf" in ctx.wrappers


def test_scan_file_skips_code_comments_and_allow(ctx):
    lines = [
        "Text $\\tp{\\tp{x}}$ here.",
        "`$\\tp{\\tp{x}}$` in code.",
        "<!-- $\\tp{\\tp{x}}$ -->",
        "<!-- check-double-transposes: allow: compares notations -->",
        "$\\tp{\\tp{y}}$",
        "$$",
        "\\tp{\\tp{z}}",
        "$$",
    ]
    found, examined = cdt.scan_file(lines, ctx)
    assert [f.line for _, _, f in found] == [1, 6]
    assert examined >= 3


def test_allow_needs_reason(ctx):
    lines = ["<!-- check-double-transposes: allow -->", "$\\tp{\\tp{y}}$"]
    found, _ = cdt.scan_file(lines, ctx)
    assert len(found) == 1


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _run(cwd, **env):
    full = {**os.environ, **{f"CDT_{k}": v for k, v in env.items()}}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=cwd, env=full,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "ci@example.com")  # phi-allow
    _git(tmp_path, "config", "user.name", "ci")
    (tmp_path / "macros.qmd").write_text(MACROS, encoding="utf-8")
    (tmp_path / "old.qmd").write_text("Old $\\tp{\\tp{x}}$.\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def test_diff_scoped_flags_only_added_lines(repo):
    (repo / "new.qmd").write_text("New $\\tp{\\tp{y}}$.\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "add")
    out = _run(repo, BASE_REF="HEAD~1", MACROS_FILE="macros.qmd")
    assert out.returncode == 1, out.stdout
    assert "new.qmd" in out.stdout
    assert "old.qmd" not in out.stdout


def test_whole_tree_flags_old_lines(repo):
    out = _run(repo, WHOLE_TREE="true", MACROS_FILE="macros.qmd")
    assert out.returncode == 1
    assert "old.qmd" in out.stdout


def test_no_base_skips(repo):
    out = _run(repo, MACROS_FILE="macros.qmd")
    assert out.returncode == 0
    assert "Skipping" in out.stdout


def test_missing_macros_file_skips(repo):
    out = _run(repo, WHOLE_TREE="true", MACROS_FILE="absent.qmd")
    assert out.returncode == 0
    assert "::warning::" in out.stdout


def test_warn_only(repo):
    out = _run(repo, WHOLE_TREE="true", MACROS_FILE="macros.qmd", FAIL="false")
    assert out.returncode == 0
    assert "::warning file=old.qmd" in out.stdout
