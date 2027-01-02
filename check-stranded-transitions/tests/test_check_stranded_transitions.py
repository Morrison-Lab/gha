"""Unit tests for check-stranded-transitions.

Covers the mds passage the check came from, each kind of passage before a
line, the edits that must not be reported, the allow comment and its required
reason, hunk mapping in throwaway git repos, the skip, and the defaults the
action, the reusable workflow and the script must agree on.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_stranded_transitions", _DIR / "check-stranded-transitions.py")
assert _spec is not None and _spec.loader is not None
cst = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cst)

DISPLAY = "$$\nG(x) = 2x\n$$ {#eq-a}\n"
MDS_NOW = f"{DISPLAY}\nBy definition $G(0) = 0$.\nFor example,\n\n$$G(1.5) = 3$$\n"


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL"):
        monkeypatch.delenv(f"CST_{name}", raising=False)
    return tmp_path


def _write(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _edit(repo, before, now):
    """The lines reported when a committed page changes from ``before`` to ``now``."""
    _write(repo, "a.qmd", before)
    _git(repo, "commit", "-q", "-m", "c")
    _write(repo, "a.qmd", now)
    return [f.line for _rel, f in cst.run_check("HEAD", ["*.qmd"], []).findings]


# -- what is reported -------------------------------------------------------

def test_a_sentence_put_before_an_unchanged_example_is_reported(repo):
    before = MDS_NOW.replace("By definition $G(0) = 0$.\n", "")
    assert _edit(repo, before, MDS_NOW) == [6]


@pytest.mark.parametrize("opening", ["So", "Thus,", "That is,", "However,", "This", "Its value"])
def test_each_kind_of_opening_is_read(repo, opening):
    page = f"The mean of a sample is unbiased.\n{opening} we continue here.\n"
    assert _edit(repo, page, page.replace(
        "is unbiased.\n", "is unbiased.\nCats sleep all day long.\n")) == [3]


def test_a_removed_sentence_is_reported(repo):
    page = "Dogs bark at the mail carrier.\nThe variance is finite.\nSo the bound holds.\n"
    assert _edit(repo, page, page.replace("The variance is finite.\n", "")) == [2]


@pytest.mark.parametrize("removed", ["The variance is finite.\n\n", "$$\na = b\n$$\n\n",
                                     "```{r}\nplot(x)\n```\n\n"])
def test_a_line_left_opening_its_section_is_reported(repo, removed):
    page = f"## Bounds\n\n{removed}So the bound holds.\n"
    assert _edit(repo, page, page.replace(removed, "")) == [3]


def test_a_replaced_display_is_reported(repo):
    page = "$$\na = b + c\n$$\n\nThat is, the sum is $a$.\n"
    assert _edit(repo, page, page.replace("a = b + c", "\\int_0^1 \\exp(u) \\, du \\le 7")) == [5]


def test_a_sentence_over_two_lines_is_one_passage(repo):
    page = "The variance of the average is small,\nwhen the sample is large.\nSo we use it.\n"
    assert _edit(repo, page, page.replace("when", "once")) == []
    assert "small, when the" in cst.passage_before(cst.read_page(page.split("\n")), 2)


# -- what is not reported ---------------------------------------------------

@pytest.mark.parametrize("now", [
    "The [variance](#def-var) is finite.\nSo the bound holds.\n",
    "The variance is always finite.\nSo the bound holds.\n",
    "Cats sleep.\n\nThe variance is finite.\nSo the bound holds.\n",
    "The variance is finite.\n\n{{< slidebreak >}}\n\nSo the bound holds.\n",
    "The variance is finite.\nSo the bound holds.\nCats sleep all day long.\n",
    "Cats sleep all day long. The variance is finite.\nSo the bound holds.\n",
    "The variance\n<!-- a note -->\nis finite.\nSo the bound holds.\n",
    "The variance is finite.\n<!-- a note -->\nSo the bound holds.\n",
])
def test_an_edit_that_keeps_the_passage_is_not_reported(repo, now):
    assert _edit(repo, "The variance is finite.\nSo the bound holds.\n", now) == []


def test_an_abbreviation_does_not_end_the_passage():
    page = cst.read_page("Some moments are finite, e.g. [the variance](#def-a).\nSo it holds.".split("\n"))
    assert cst.passage_before(page, 1).startswith("Some moments")


def test_a_div_put_before_the_line_is_said_to_be_there(repo, monkeypatch, capsys):
    page = "The variance is finite.\nSo the bound holds.\n"
    assert _edit(repo, page, page.replace("\nSo", "\n\n::: {#def-a}\nA cat is a pet.\n:::\n\nSo")) == [7]
    monkeypatch.setenv("CST_BASE_REF", "HEAD")
    cst.main()
    assert "right after a heading, a div" in capsys.readouterr().out


def test_a_long_code_cell_is_compared_quickly():
    cells = ["\n".join(f"x{n} <- f{n}(a, b + {n * k})" for n in range(2000)) for k in (2, 3)]
    start = time.perf_counter()
    cst.alike(*cells)
    assert time.perf_counter() - start < 2


@pytest.mark.parametrize("line", ["The bound holds.", "Some bounds hold.", "Sofia agrees.",
                                  "So-called bounds hold.", "Then the bound holds."])
def test_other_openings_are_not_read(repo, line):
    page = f"The variance is finite.\n{line}\n"
    assert _edit(repo, page, page.replace("The variance is finite.", "Cats sleep all day long.")) == []


def test_a_line_the_diff_edits_is_not_reported(repo):
    assert _edit(repo, "The variance is finite.\nSo the bound holds.\n",
                 "Cats sleep all day long.\nSo cats need a bed.\n") == []


def test_code_comments_and_front_matter_are_not_read(repo):
    page = "---\nA: 1\nSo: 2\n---\n\n```{r}\nx <- 1\nSo <- 2\n```\n\n<!--\nOne.\nSo two.\n-->\n"
    now = page.replace("A: 1", "Completely: other").replace("x <- 1", "library(dplyr)").replace(
        "One.", "Cats sleep all day long.")
    assert _edit(repo, page, now) == []


@pytest.mark.parametrize("opening", ["---", "{{< slidebreak >}}"])
def test_a_page_that_opens_with_a_slide_break_is_read(repo, opening):
    page = f"{opening}\n\nThe variance is finite.\nSo the bound holds.\n\n---\n\nMore.\n"
    assert _edit(repo, page, page.replace("The variance is finite.", "Cats sleep all day long.")) == [4]


def test_changing_an_opening_slide_break_strands_nothing(repo):
    page = "---\n\nThe variance is finite.\nSo the bound holds.\n"
    assert _edit(repo, page, page.replace("---", "{{< slidebreak >}}", 1)) == []


# -- the allow comment ------------------------------------------------------

@pytest.mark.parametrize("comment, reported", [
    ("allow: the bound uses both sentences", False),
    ("allow:", True),
    ("allow", True),
])
def test_the_allow_comment_needs_a_reason(repo, comment, reported):
    before = "The variance is finite.\nSo the bound holds.\n"
    now = ("Cats sleep all day long.\n"
           f"<!-- check-stranded-transitions: {comment} -->\nSo the bound holds.\n")
    assert bool(_edit(repo, before, now)) is reported


# -- the diff ---------------------------------------------------------------

def test_lines_are_matched_across_several_hunks(repo):
    page = "".join(f"Sentence number {n} is here.\nSo case {n} holds.\n\n" for n in range(6))
    now = page.replace("Sentence number 0 is here.\n", "A\nB\nC\nSentence number 0 is here.\n")
    now = now.replace("Sentence number 2 is here.\nSo case 2 holds.\n\n", "")
    now = now.replace("Sentence number 4 is here.\n", "Cats sleep all day long.\n")
    assert _edit(repo, page, now) == [now.split("\n").index("So case 4 holds.") + 1]


@pytest.mark.parametrize("base", ["", "no-such-ref"])
def test_a_missing_base_skips(repo, base):
    _write(repo, "a.qmd", MDS_NOW)
    _git(repo, "commit", "-q", "-m", "c")
    assert cst.run_check(base, ["*.qmd"], []).skipped


def test_a_new_file_and_an_ignored_one_are_not_read(repo):
    assert _edit(repo, "Text.\n", "Text.\n") == []
    _write(repo, "b.qmd", MDS_NOW)
    assert cst.run_check("HEAD", ["*.qmd"], []).findings == []
    before = MDS_NOW.replace("By definition $G(0) = 0$.\n", "")
    _write(repo, "b.qmd", before)
    _git(repo, "commit", "-q", "-m", "c")
    _write(repo, "b.qmd", MDS_NOW)
    assert len(cst.run_check("HEAD", ["*.qmd"], []).findings) == 1
    ignores = cst.diffscope.compile_ignores(["b.qmd"])
    assert cst.run_check("HEAD", ["*.qmd"], ignores).findings == []


def test_main_exit_codes(repo, monkeypatch, capsys):
    _edit(repo, MDS_NOW.replace("By definition $G(0) = 0$.\n", ""), MDS_NOW)
    monkeypatch.setenv("CST_BASE_REF", "HEAD")
    assert cst.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=a.qmd,line=6::" in out and "By definition $G(0) = 0$." in out
    monkeypatch.setenv("CST_FAIL", "true")
    assert cst.main() == 1
    assert "::error file=a.qmd,line=6::" in capsys.readouterr().out


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-stranded-transitions.yml").read_text(encoding="utf-8")
    assert cst._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: false" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert f"default: '{cst.DEFAULT_GLOBS}'" in action
    assert f"default: '{cst.DEFAULT_GLOBS}'" in workflow
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CST_{name}" in action
