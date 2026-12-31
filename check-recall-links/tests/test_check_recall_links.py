"""Tests for check-recall-links."""

import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-recall-links.py"

_spec = importlib.util.spec_from_file_location("crl", SCRIPT)
crl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(crl)


def lines_flagged(text):
    found, _ = crl.scan_file(text.split("\n"))
    return [f.line for f, _, _ in found]


@pytest.mark.parametrize("text", [
    "::: {.recall}\nA hyperplane is a set.\n:::",
    "::: recall\nA hyperplane is a set.\n:::",
    '::: {.recall title="Recall: hyperplane"}\nA hyperplane is a set.\n:::',
    "::: {#rcl-x .recall .other}\nA hyperplane is a set.\n:::",
    # A link to something other than a definition does not count.
    "::: {.recall}\nA [hyperplane](page.html#thm-x) is a set.\n:::",
    "::: {.recall}\nSee @thm-hyperplane.\n:::",
    # Links in code and comments do not count.
    "::: {.recall}\n`@def-hyperplane`\n:::",
    "::: {.recall}\n<!-- @def-hyperplane -->\n:::",
    "::: {.recall}\n```\n[x](#def-hyperplane)\n```\n:::",
    # An email address is not a cross-reference.
    "::: {.recall}\nWrite to a@def-x.org.\n:::",  # phi-allow: synthetic address
    # The allow comment needs a reason.
    "::: {.recall}\n<!-- check-recall-links: allow -->\nText.\n:::",
])
def test_flags(text):
    assert lines_flagged(text) == [1]


@pytest.mark.parametrize("text", [
    "::: {.recall}\nA [hyperplane](https://x.io/mds/m.html#def-hyperplane) is a set.\n:::",
    "::: {.recall}\nA [hyperplane](#def-hyperplane) is a set.\n:::",
    "::: {.recall}\nA [hyperplane](@mds:def-hyperplane) is a set.\n:::",
    "::: {.recall}\nAs @def-hyperplane says, it is a set.\n:::",
    "::: {.recall}\nAs @mds:def-hyperplane says, it is a set.\n:::",
    # A link in a nested div counts for the recall div around it.
    "::: {.recall}\n:::: {.inner}\n[h](#def-h)\n::::\n:::",
    # Other divs are not judged.
    "::: {.callout-note}\nNo link.\n:::",
    "::: {.recalled}\nNo link.\n:::",
    "::: {#def-x}\nNo link.\n:::",
    # Fences in code and comments are not divs.
    "```\n::: {.recall}\nNo link.\n:::\n```",
    "<!--\n::: {.recall}\nNo link.\n:::\n-->",
    "::: {.recall}\n<!-- check-recall-links: allow: restates a classroom convention -->\nText.\n:::",
    "<!-- check-recall-links: allow: restates a classroom convention -->\n::: {.recall}\nText.\n:::",
])
def test_passes(text):
    assert not lines_flagged(text)


def test_uses_the_shared_recall_pattern(monkeypatch):
    """check-term-links and check-informal-definitions use it too (gha#3342)."""
    monkeypatch.setattr(crl.mdmask, "RECALL_DIV_RE", re.compile(r":::+ \{\.sentinel\}"))
    assert lines_flagged("::: {.sentinel}\nNo link.\n:::") == [1]
    assert not lines_flagged("::: {.recall}\nNo link.\n:::")


@pytest.mark.parametrize("opening", [
    "::: {.recall} :::", "::: {.recall}:::", "::: recall :::", "::: recall ::::::",
])
def test_colons_after_the_attributes_still_open_a_div(opening):
    assert lines_flagged(f"{opening}\nNo link.\n:::") == [1]


@pytest.mark.parametrize("line", [
    "::: recall:::", "::: recall x", "::: {.recall} x", "::: {.recall}x",
    "::: recall.x", "::: .recall", "::: {.recall.x}", "::: {.recall:x}",
])
def test_lines_pandoc_does_not_read_as_a_recall_div(line):
    assert not lines_flagged(f"{line}\nNo link.\n:::")


@pytest.mark.parametrize("inner", [
    "::: {.wide} :::", "::: wide:::", "::: recall.x", "::: .recall", "::: 2col",
    "::: {}", '::: {.wide\ntitle="W"}',
])
def test_an_unusual_inner_opening_keeps_nesting_right(inner):
    """The inner div's close must not end the recall div, whose link comes later."""
    assert not lines_flagged(f"::: {{.recall}}\n{inner}\nText.\n:::\n[h](#def-h)\n:::")


def test_unclosed_recall_div_is_flagged():
    found, _ = crl.scan_file(["::: {.recall}", "Text."])
    assert [(f.line, f.unclosed) for f, _, _ in found] == [(1, True)]


def test_span_covers_the_whole_div():
    found, _ = crl.scan_file(["Intro.", "", "::: {.recall}", "Text.", ":::", "After."])
    assert [(first, last) for _, first, last in found] == [(3, 5)]


def test_link_in_nested_unrelated_div_does_not_leak_out():
    text = "::: {.recall}\nNo link here.\n:::\n\n::: {.other}\n[h](#def-h)\n:::"
    assert lines_flagged(text) == [1]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True, text=True)


def run(repo, env_extra):
    env = {**os.environ, **env_extra}
    return subprocess.run(["python3", str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True)


OLD = "::: {.recall}\nOld text.\n:::\n"


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.invalid")  # phi-allow
    (tmp_path / "a.qmd").write_text(OLD)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_untouched_div_never_blocks(repo):
    (repo / "a.qmd").write_text(OLD + "\nnew prose\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CRL_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "Every recall div" in result.stdout


def test_edit_inside_div_blocks(repo):
    (repo / "a.qmd").write_text("::: {.recall}\nNew text.\n:::\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CRL_BASE_REF": "main"})
    assert result.returncode == 1
    assert "::error file=a.qmd,line=1::" in result.stdout


def test_linking_fixes_it(repo):
    (repo / "a.qmd").write_text("::: {.recall}\nA [set](#def-set).\n:::\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CRL_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_warn_only(repo):
    (repo / "a.qmd").write_text("::: {.recall}\nNew text.\n:::\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CRL_BASE_REF": "main", "CRL_FAIL": "false"})
    assert result.returncode == 0
    assert "::warning file=a.qmd,line=1::" in result.stdout


def test_no_base_ref_skips(repo):
    result = run(repo, {})
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_finds_existing(repo):
    result = run(repo, {"CRL_WHOLE_TREE": "true"})
    assert result.returncode == 1
    assert "line=1" in result.stdout


@pytest.mark.parametrize("title", ['"$\\mathbb{R}$"', "'$\\mathbb{R}$'", "'5\" pipe'"])
def test_title_with_braces_or_quotes_is_a_recall_div(repo, title):
    (repo / "a.qmd").write_text(f"::: {{.recall title={title}}}\nNew text.\n:::\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CRL_BASE_REF": "main"})
    assert result.returncode == 1
    assert "line=1" in result.stdout


# An attribute block may go on to the next line (gha#3346).
def test_reads_attributes_that_go_on_to_the_next_line():
    assert lines_flagged('::: {.recall title="R"\n#r}\nNo link.\n:::') == [1]
    assert not lines_flagged(
        '::: {.recall}\n::: {.wide title="W"\n.b}\nText.\n:::\n[h](#def-h)\n:::')
    assert not lines_flagged('::: {.recall title="R"\n#r}\n[h](#def-h)\n:::')


def test_an_unclosed_brace_before_a_blank_line_stands_alone():
    assert not lines_flagged('::: {.recall title="R"\n\nNo link.\n:::')
