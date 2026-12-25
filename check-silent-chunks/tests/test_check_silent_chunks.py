"""Unit tests for check-silent-chunks.

Covers the R and Python statements that show nothing beside near misses that
do, the options that hide a chunk, which fences are read, the allow comment
and its required reason, diff scoping with moved lines, the skip-not-fallback
guard, and the defaults the action, the reusable workflow and the script must
agree on.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_silent_chunks", _DIR / "check-silent-chunks.py"
)
assert _spec is not None and _spec.loader is not None
csl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csl)

FENCE = "`" * 3


def chunk(body: str, header: str = "r", before: str = "Text.\n\n") -> str:
    return f"{before}{FENCE}{{{header}}}\n{body}\n{FENCE}\n"


def starts(text: str):
    return [f.start for f in csl.scan_file(text.split("\n"))]


# -- R statements -----------------------------------------------------------

@pytest.mark.parametrize("body", [
    "fit <- lm(dist ~ speed, data = cars)",
    "x = 3",
    "cars |> dplyr::filter(speed > 4) -> fast",
    "library(dplyr)\nset.seed(1)",
    "library(dplyr)\nx <- 1  # a comment",
    "suppressPackageStartupMessages(library(dplyr))",
    "suppressWarnings(x <- as.numeric('a'))",
    "for (i in 1:3) {\n  total <- total + i\n}",
    "area <- function(r) {\n  print(r)\n  pi * r^2\n}",
    "ggplot2::theme_set(ggplot2::theme_bw())",
    "knitr::opts_chunk$set(fig.width = 4)",
    "options(digits = 3)",
])
def test_r_chunk_with_no_result_is_flagged(body):
    assert starts(chunk(body)) == [3]


@pytest.mark.parametrize("body", [
    "fit <- lm(dist ~ speed, data = cars)\ncoef(fit)",
    "x <- 1\nx",
    "(x <- 1)",
    "cars |> head()",
    "suppressWarnings(as.numeric('a'))",
    "suppressMessages({\n  x <- 1\n  x\n})",
    "for (i in 1:3) {\n  print(i)\n}",
    "h <- hist(cars$speed)",
    "ggplot(cars) + aes(speed) + geom_density()",
    "my_unknown_call(1)",
    "options()",
    "# only a comment",
    "",
])
def test_r_chunk_that_may_show_a_result_passes(body):
    assert starts(chunk(body)) == []


# -- Python statements ------------------------------------------------------

@pytest.mark.parametrize("body", [
    "x = 1",
    "import numpy as np\nnp.random.seed(1)",
    "def f(x):\n    print(x)\n    return x",
    "items = []\nfor i in range(3):\n    items.append(i)",
    "total: int = 0\ntotal += 1",
    "with open('a.txt') as f:\n    text = f.read()",
])
def test_python_chunk_with_no_result_is_flagged(body):
    assert starts(chunk(body, "python")) == [3]


@pytest.mark.parametrize("body", [
    "x = 1\nx",
    "x = 1\nprint(x)",
    "for i in range(3):\n    print(i)",
    "fig, ax = plt.subplots()",
    "lines = ax.plot(x, y)",
    "model.fit(x, y)",
    "%matplotlib inline\nx = 1",
    "# only a comment",
])
def test_python_chunk_that_may_show_a_result_passes(body):
    assert starts(chunk(body, "python")) == []


# -- options that hide a chunk ----------------------------------------------

@pytest.mark.parametrize("header, option", [
    ("r, include=FALSE", ""),
    ("r setup, echo = F", ""),
    ("r", "#| include: false\n"),
    ("r", "#| label: a\n#| echo: false  # hidden\n"),
    ("r", "#| eval: !expr has_data\n"),
    ("r, eval=has_data", ""),
    ("r, fig.cap=\"a, b\", include=FALSE", ""),
])
def test_hidden_chunk_passes(header, option):
    assert starts(chunk(f"{option}x <- 1", header)) == []


@pytest.mark.parametrize("header, option", [
    ("r, echo=TRUE", ""),
    ("r label, fig.width=4", ""),
    ("r", "#| echo: fenced\n"),
    ("r", "#| label: include\n"),
])
def test_shown_chunk_is_flagged(header, option):
    assert starts(chunk(f"{option}x <- 1", header)) == [3]


@pytest.mark.parametrize("front, expected", [
    ("execute:\n  echo: false\n", []),
    ("echo: false\n", []),
    ("execute:\n  echo: true\n", [7]),
    ("format:\n  echo: false\n", [7]),
])
def test_front_matter_options(front, expected):
    text = f"---\n{front}---\n" + chunk("x <- 1")
    if not expected:
        assert starts(text) == []
    else:
        assert starts(text) == expected


def test_chunk_option_overrides_front_matter():
    text = "---\necho: false\n---\n" + chunk("#| echo: true\nx <- 1")
    assert starts(text) == [6]


# -- which fences are read --------------------------------------------------

@pytest.mark.parametrize("header", [".r", "julia", "rust", "ojs", "r.x"])
def test_other_fences_are_not_read(header):
    assert starts(chunk("x <- 1", header)) == []


def test_plain_fence_is_not_read():
    assert starts(f"{FENCE}r\nx <- 1\n{FENCE}\n") == []


def test_chunk_shown_inside_a_longer_fence_is_not_read():
    assert starts("`" * 4 + "markdown\n" + chunk("x <- 1") + "`" * 4 + "\n") == []


def test_chunk_in_an_html_comment_is_not_read():
    assert starts("<!--\n" + chunk("x <- 1") + "-->\n") == []


# -- allow comment ----------------------------------------------------------

def test_allow_comment_with_reason_exempts():
    before = "<!-- check-silent-chunks: allow: the text discusses it -->\n\n"
    assert starts(chunk("x <- 1", before=before)) == []


def test_allow_comment_without_reason_exempts_nothing():
    before = "<!-- check-silent-chunks: allow: -->\n"
    assert starts(chunk("x <- 1", before=before)) == [2]


def test_allow_comment_covers_only_the_next_chunk():
    before = "<!-- check-silent-chunks: allow: the text discusses it -->\n"
    text = chunk("x <- 1", before=before) + chunk("y <- 1", before="")
    assert starts(text) == [5]


# -- diff scoping -----------------------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv(f"CSL_{name}", raising=False)
    return tmp_path


def _write(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _commit(repo, name, text):
    _write(repo, name, text)
    _git(repo, "commit", "-q", "-m", "c")


def _run(base):
    return csl.run_check(base, csl.DEFAULT_GLOBS.split(), [], False)


DOC = chunk("x <- 1\ny <- 2")


def test_untouched_chunk_is_not_reported(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC + "\nA new paragraph.\n")
    report = _run("HEAD")
    assert not report.skipped and report.findings == []


def test_editing_a_chunk_line_flags_it(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC.replace("y <- 2", "y <- 3"))
    assert [(p, f.start) for p, f in _run("HEAD").findings] == [("old.qmd", 3)]


def test_moving_a_chunk_does_not_flag_it(repo):
    _commit(repo, "a.qmd", DOC)
    _write(repo, "a.qmd", "Intro.\n")
    _write(repo, "b.qmd", DOC)
    assert _run("HEAD").findings == []


@pytest.mark.parametrize("base", ["", "no-such-ref"])
def test_missing_base_skips_instead_of_scanning_the_tree(repo, base):
    _commit(repo, "old.qmd", DOC)
    assert _run(base).skipped


def test_whole_tree_flags_every_chunk_and_honours_paths_ignore(repo):
    _commit(repo, "old.qmd", DOC)
    _commit(repo, "notes.txt", DOC)
    globs = csl.DEFAULT_GLOBS.split()
    report = csl.run_check("", globs, [], True)
    assert [(p, f.start) for p, f in report.findings] == [("old.qmd", 3)]
    ignores = csl.diffscope.compile_ignores(["old.qmd"])
    assert csl.run_check("", globs, ignores, True).findings == []


def test_main_exit_codes(repo, monkeypatch, capsys):
    _commit(repo, "old.qmd", DOC)
    monkeypatch.setenv("CSL_WHOLE_TREE", "true")
    assert csl.main() == 0
    assert "::warning file=old.qmd,line=3::" in capsys.readouterr().out
    monkeypatch.setenv("CSL_FAIL", "true")
    assert csl.main() == 1
    assert "::error file=old.qmd,line=3::" in capsys.readouterr().out


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-silent-chunks.yml").read_text(encoding="utf-8")
    assert csl._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: false" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert f"default: '{csl.DEFAULT_GLOBS}'" in action
    assert f"default: '{csl.DEFAULT_GLOBS}'" in workflow
    for name in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CSL_{name}" in action
