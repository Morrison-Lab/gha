"""Tests for check-bare-mid."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-bare-mid.py"

_spec = importlib.util.spec_from_file_location("cbm", SCRIPT)
cbm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cbm)


def lines_flagged(text):
    found, _ = cbm.scan_file(text.split("\n"))
    return [f.line for f in found]


@pytest.mark.parametrize("text", [
    r"$\E{Y \mid X}$",
    r"$\Pr[A \mid B]$",
    r"$\set{x \mid x > 0}$",
    "$$\nP(y \\mid x)\n$$",
    r"$a \mid b$ and $c \mid d$",
])
def test_flags(text):
    assert lines_flagged(text)


def test_two_on_one_line_are_two_findings():
    assert lines_flagged(r"$a \mid b$ and $c \mid d$") == [1, 1]


@pytest.mark.parametrize("text", [
    r"$\condE{Y}{X}$",
    r"$\p(y \given x)$",
    r"$\setbuild{x}{x > 0}$",
    r"$3 \divides 12$",
    r"$x \midpoint y$",
    r"A \mid outside math",
    r"`$a \mid b$`",
    "```\n$a \\mid b$\n```",
    r"<!-- $a \mid b$ -->",
    r"\def\given{\mid}",
    r"\newcommand{\g}{\mid}",
    "---\ntitle: $a \\mid b$\n---",
    r"$a \mid b$ <!-- check-bare-mid: allow: a symbol table row -->",
    "<!-- check-bare-mid: allow: a symbol table row -->\n$a \\mid b$",
])
def test_passes(text):
    assert not lines_flagged(text)


def test_allow_needs_a_reason():
    assert lines_flagged(r"$a \mid b$ <!-- check-bare-mid: allow -->")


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
    (tmp_path / "a.qmd").write_text("old $a \\mid b$\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_existing_mid_never_blocks(repo):
    (repo / "a.qmd").write_text("old $a \\mid b$\nnew prose\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CBM_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "No bare" in result.stdout


def test_added_mid_blocks(repo):
    (repo / "a.qmd").write_text("old $a \\mid b$\nnew $c \\mid d$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CBM_BASE_REF": "main"})
    assert result.returncode == 1
    assert "::error file=a.qmd,line=2::" in result.stdout


def test_warn_only(repo):
    (repo / "a.qmd").write_text("old $a \\mid b$\nnew $c \\mid d$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CBM_BASE_REF": "main", "CBM_FAIL": "false"})
    assert result.returncode == 0
    assert "::warning file=a.qmd,line=2::" in result.stdout


def test_no_base_ref_skips(repo):
    result = run(repo, {})
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_finds_existing(repo):
    result = run(repo, {"CBM_WHOLE_TREE": "true"})
    assert result.returncode == 1
    assert "line=1" in result.stdout


SUGGESTED_MACROS = [
    r"\condE", r"\condVar", r"\condCov", r"\condPr",
    r"\condpmf", r"\condpdf", r"\condcdf", r"\given", r"\setbuild", r"\divides",
]
ROOT = HERE.parents[1]


@pytest.mark.parametrize("path", [
    "check-bare-mid/check-bare-mid.py",
    "check-bare-mid/action.yml",
    "examples/check-bare-mid.yml",
    "website/reference/check-bare-mid.qmd",
    "changelog.d/check-bare-mid.added.md",
    "README.md",
    "check-bare-mid/NOTES.md",
])
def test_each_list_names_every_suggested_macro(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    if path == "README.md":
        text = "\n".join(line for line in text.splitlines() if "check-bare-mid" in line)
    # Wrapped comment lines put a macro first on a line, so join the lines.
    flat = " ".join(text.replace("#", " ").split())
    missing = [m for m in SUGGESTED_MACROS if m not in flat]
    assert not missing, f"{path} does not name {missing}"
