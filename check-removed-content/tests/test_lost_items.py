"""Tests for the ids, functions and code files that check-removed-content asks for (gha#1211)."""
import os

import pytest

from test_check_removed_content import HERE, rco, run

lost_items = rco.lost_items

DEF = "::: {#def-x}\n$x$ is short\n:::\n"
KEEP = "Kept.\n"
FUN = "fit <- function(x) {\n  x\n}\n"


def page(text):
    return {"a.qmd": KEEP + text}


@pytest.mark.parametrize("after,code", [
    (page(""), 1),
    # Moved to another file, or into another div that keeps the old id working.
    ({"a.qmd": KEEP, "b.qmd": DEF}, 0),
    (page('::: {#def-y aliases="def-x"}\n$x$\n:::\n'), 0),
    (page('::: {#def-y aliases="def-w def-x"}\n$x$\n:::\n'), 0),
    (page('<script>const moved = {"def-x": "def-x"};</script>\n'), 0),
    # Renamed, or only linked to: the old address goes nowhere.
    (page("::: {#def-y}\n$x$ is short\n:::\n"), 1),
    (page("See [x](#def-x).\n"), 1),
    (page("::: {#def-x-long}\n$x$\n:::\n"), 1),
])
def test_a_removed_id_needs_a_home(tmp_path, monkeypatch, after, code):
    assert run(tmp_path, monkeypatch, page(DEF), after) == code


@pytest.mark.parametrize("body,extra,code", [
    ("", {}, 1),
    ("", {"RCO_FAIL": "false"}, 0),
    ("", {"RCO_IDS": "false"}, 0),
    ("", {"RCO_CODE": "false"}, 1),
    ("", {"RCO_PATHS_IGNORE": "a.qmd"}, 0),
    ("removed-content-ok: it was a duplicate", {}, 0),
    ("Drops `#def-x`, which lds defines.", {}, 0),
    ("Drops `#def-x-long`.", {}, 1),
])
def test_a_removed_id_can_be_excused(tmp_path, monkeypatch, body, extra, code):
    assert run(tmp_path, monkeypatch, page(DEF), page(""), body=body, extra=extra) == code


def test_a_chunk_label_sets_an_id_and_an_example_div_does_not(tmp_path, monkeypatch, capsys):
    before = page("```{r}\n#| label: fig-a\nplot(1)\n```\n\n````markdown\n" + DEF + "````\n")
    assert run(tmp_path, monkeypatch, before, page("")) == 1
    out = capsys.readouterr().out
    assert "file=a.qmd,line=3::Removed id that nothing in the repository replaces: 'fig-a'." in out
    assert "def-x" not in out


@pytest.mark.parametrize("after,code", [
    ({"R/a.R": "y <- 1\n"}, 1),
    ({"R/a.R": None}, 1),
    ({"R/a.R": "y <- 1\n", "R/b.R": FUN}, 0),
    ({"R/a.R": "y <- 1\n", "p.qmd": "```{r}\n" + FUN + "```\n"}, 0),
    ({"R/a.R": "y <- 1\nfit <- \\(x) x\n"}, 0),
    ({"R/a.R": "y <- fit(1)\n"}, 1),
])
def test_a_removed_function_needs_a_home(tmp_path, monkeypatch, after, code):
    assert run(tmp_path, monkeypatch, {"R/a.R": "y <- 1\n" + FUN}, after) == code


def test_two_deleted_files_that_share_a_function_name(tmp_path, monkeypatch, capsys):
    before = {"R/a.R": FUN, "R/b.R": FUN}
    assert run(tmp_path, monkeypatch, before, dict.fromkeys(before)) == 1
    out = capsys.readouterr().out
    assert out.count("::error") == 1
    assert "'fit'" in out


@pytest.mark.parametrize("body,extra,code", [
    ("", {}, 1),
    ("", {"RCO_CODE": "false"}, 0),
    ("", {"RCO_CODE_GLOBS": "*.py"}, 0),
    ("", {"RCO_PATHS_IGNORE": "R"}, 0),
    ("Drops `fit()`, which no page calls.", {}, 0),
    ("Drops a.R.", {}, 0),
    ("removed-content-ok: unused", {}, 0),
])
def test_a_removed_function_can_be_excused(tmp_path, monkeypatch, body, extra, code):
    assert run(tmp_path, monkeypatch, {"R/a.R": FUN}, {"R/a.R": None}, body=body, extra=extra) == code


def test_a_script_without_functions_is_asked_for_by_name(tmp_path, monkeypatch, capsys):
    script = "library(stats)\nx <- rnorm(10)\nprint(mean(x))\n"
    assert run(tmp_path, monkeypatch, {"sim.R": script}, {"sim.R": None}) == 1
    assert "Removed file that nothing in the repository replaces: 'sim.R'." in capsys.readouterr().out


def test_a_moved_script_passes(tmp_path, monkeypatch):
    script = "library(stats)\nx <- rnorm(10)\nprint(mean(x))\n"
    assert run(tmp_path, monkeypatch, {"sim.R": script}, {"sim.R": None, "old/sim.R": script}) == 0


@pytest.mark.parametrize("line,name", [
    ("def solve(x):", "solve"),
    ("async def solve(x):", "solve"),
    ("function solve!(x)", "solve!"),
    ("fit.lm = function(x) x", "fit.lm"),
    ("def _solve(x):", ""),
    ("def test_solve(x):", ""),
    (".fit <- function(x) x", ""),
    ("  def method(self):", ""),
    ("fit <- lm(y ~ x)", ""),
])
def test_which_lines_define_a_function(line, name):
    assert lost_items.function_name(line) == name


def test_a_long_list_is_cut():
    items = [lost_items.Lost("a.R", 1, "function", f"f{i}") for i in range(7)]
    assert lost_items.listing(items) == "'f0', 'f1', 'f2', 'f3', 'f4' and 2 more"
    assert lost_items.listing(items[:5]) == "'f0', 'f1', 'f2', 'f3', 'f4'"


@pytest.mark.parametrize("name", ["ids", "code", "code-globs"])
def test_each_input_reaches_the_script(name):
    root = os.path.join(HERE, "..")
    with open(os.path.join(root, "action.yml"), encoding="utf-8") as f:
        action = f.read()
    with open(os.path.join(root, "..", ".github/workflows/check-removed-content.yml"),
              encoding="utf-8") as f:
        workflow = f.read()
    variable = "RCO_" + name.upper().replace("-", "_")
    assert f"{variable}: ${{{{ inputs.{name} }}}}" in action
    assert f"{name}: ${{{{ inputs.{name} }}}}" in workflow
