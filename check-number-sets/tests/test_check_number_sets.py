"""Tests for check-number-sets."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-number-sets.py"

_spec = importlib.util.spec_from_file_location("cns", SCRIPT)
cns = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cns)

NAT = "\u2115"
INT = "\u2124"


@pytest.mark.parametrize("math, text", [
    (r"n \in \mathbb{N}", r"\mathbb{N}"),
    (r"n \in \mathbb N", r"\mathbb N"),
    (r"n \in \mathbb{ N }", r"\mathbb{ N }"),
    (r"n \in \Nat", r"\Nat"),
    (r"n \in \bbN", r"\bbN"),
    (r"n \in \N", r"\N"),
    (r"n \in \naturals", r"\naturals"),
    (r"n \in \mathbb{N}_0", r"\mathbb{N}_0"),
    (r"n \in \mathbb{N}_{1}", r"\mathbb{N}_{1}"),
    (r"n \in \mathbb{N}^*", r"\mathbb{N}^*"),
    (r"n \in \Nat^{+}", r"\Nat^{+}"),
    (r"\mathbb{N}\cup\set{0}", r"\mathbb{N}"),
    (r"k \in \mathbb{Z}^+", r"\mathbb{Z}^+"),
    (r"k \in \mathbb{Z}_{+}", r"\mathbb{Z}_{+}"),
    (r"k \in \bbZ^{ + }", r"\bbZ^{ + }"),
    (r"k \in \Z_+", r"\Z_+"),
    (r"k \in \integers^+", r"\integers^+"),
])
def test_flags(math, text):
    assert cns.number_sets(math) == [text]


@pytest.mark.parametrize("math", [
    r"n \in \posints",
    r"k \in \nonnegints",
    r"k \in \bbZ",
    r"k \in \mathbb{Z}",
    r"k \in \mathbb{Z}_{\geq 0}",
    r"x \in \mathbb{R}^+",
    r"\Nu + \Nabla + \Natural",
    r"\bbZ^n",
    r"N + Z^+",
])
def test_passes(math):
    assert cns.number_sets(math) == []


def test_two_in_one_span_keep_their_order():
    assert cns.number_sets(r"\mathbb{Z}^+ \subset \mathbb{N}") == [
        r"\mathbb{Z}^+", r"\mathbb{N}"]


def test_scan_reads_inline_and_display_math():
    lines = ["Inline $n \\in \\mathbb{N}$.", "$$", "k \\in \\mathbb{Z}^+", "$$"]
    found, examined = cns.scan_file(lines)
    assert [f.line for f in found] == [1, 3]
    assert examined == 4


def test_scan_flags_unicode_outside_math():
    found, _ = cns.scan_file([f"for every n in {NAT}", f"k in {INT}\u207a", f"k in {INT}"])
    assert [(f.line, f.text) for f in found] == [(1, NAT), (2, INT + "\u207a")]


def test_scan_skips_prose_code_comments_and_front_matter():
    lines = [
        "---",
        "title: \"$\\mathbb{N}$\"",
        "---",
        "The natural numbers in words.",
        "`\\mathbb{N}` in a code span.",
        "<!-- $\\mathbb{N}$ -->",
        "```",
        "$\\mathbb{N}$",
        "```",
        "\\mathbb{N} outside math.",
    ]
    assert cns.scan_file(lines)[0] == []


def test_allow_comment_needs_a_reason():
    allowed = ["<!-- check-number-sets: allow: compares notations -->",
               "Some write $\\mathbb{N}_0$."]
    assert cns.scan_file(allowed)[0] == []
    bare = ["<!-- check-number-sets: allow: -->", "Some write $\\mathbb{N}_0$."]
    assert len(cns.scan_file(bare)[0]) == 1


def test_message_names_the_fix():
    message = cns.format_message(cns.Finding(1, r"\mathbb{N}"))
    assert "\\nonnegints" in message and "\\posints" in message
    assert "check-number-sets: allow" in message


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ,
                        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


def run_main(cwd, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("CNS_")}
    full.update(env)
    return subprocess.run(["python3", str(SCRIPT)], cwd=cwd, env=full,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text("Old $n \\in \\mathbb{N}$ here.\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def test_diff_scope_reports_only_added_lines(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $k \\in \\mathbb{Z}^+$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CNS_BASE_REF="main")
    assert result.returncode == 1
    assert "line=2" in result.stdout and "line=1" not in result.stdout


def test_moved_line_is_not_new(repo):
    page = repo / "page.qmd"
    page.write_text("Intro.\n" + page.read_text())
    git(repo, "commit", "-qam", "move")
    assert run_main(repo, CNS_BASE_REF="main").returncode == 0


def test_added_macro_passes(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $n \\in \\posints$.\n")
    git(repo, "commit", "-qam", "add")
    assert run_main(repo, CNS_BASE_REF="main").returncode == 0


def test_warn_only(repo):
    page = repo / "page.qmd"
    page.write_text(page.read_text() + "New $\\Nat_0$.\n")
    git(repo, "commit", "-qam", "add")
    result = run_main(repo, CNS_BASE_REF="main", CNS_FAIL="false")
    assert result.returncode == 0
    assert "::warning file=page.qmd,line=2" in result.stdout


def test_no_base_skips(repo):
    result = run_main(repo)
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree(repo):
    result = run_main(repo, CNS_WHOLE_TREE="true")
    assert result.returncode == 1
    assert "line=1" in result.stdout
