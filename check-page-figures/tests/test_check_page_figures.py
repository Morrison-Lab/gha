"""Unit tests for check-page-figures.

Covers what counts as a figure and what does not, the count of definitions and
examples, includes, the allow comment, the diff scope in throwaway git repos,
main()'s exit codes, and the defaults the action, the reusable workflow, and
the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_page_figures", _DIR / "check-page-figures.py"
)
assert _spec is not None and _spec.loader is not None
cpf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpf)

DIVS = "::: {#def-a}\nA.\n:::\n\n::: {#def-b}\nB.\n:::\n\n::: {#exm-c}\nC.\n:::\n"


def read(tmp_path, text, **subfiles):
    (tmp_path / "_config.yml").write_text("")
    for name, body in subfiles.items():
        (tmp_path / f"_{name}.qmd").write_text(body)
    page = tmp_path / "page.qmd"
    page.write_text(text)
    return cpf.read_page(page.resolve(), tmp_path.resolve())


@pytest.mark.parametrize("figure", [
    "![A plot](a.svg)",
    "![A plot whose alt text\nruns on](a.svg)",
    "![A plot][ref]",
    '<img src="a.svg" alt="A plot">',
    "<svg></svg>",
    "::: {#fig-a}\nCaption.\n:::",
    "```{r}\n#| label: fig-a\nplot(1)\n```",
    "```{r}\n#| fig-cap: A plot.\nplot(1)\n```",
    "```{r fig-a}\nplot(1)\n```",
    '```{r, fig.cap="A plot."}\nplot(1)\n```',
    "```{mermaid}\nflowchart LR\n```",
    "```{dot}\ndigraph {}\n```",
])
def test_these_count_as_a_figure(tmp_path, figure):
    assert read(tmp_path, DIVS + figure + "\n").has_figure


@pytest.mark.parametrize("text", [
    "",
    "See @fig-elsewhere.",
    "See [the figure](other.qmd#fig-a).",
    "<!-- ![A plot](a.svg) -->",
    "Write `![alt](a.svg)` for an image.",
    "```r\n#| label: fig-a\n```",
    "```markdown\n![A plot](a.svg)\n```",
    "```{r}\nx <- 1 # fig-cap\n```",
    "```{r, fig-width=5}\nx <- 1\n```",
    "```{r config-fig-setup}\nx <- 1\n```",
])
def test_these_do_not_count(tmp_path, text):
    assert not read(tmp_path, DIVS + text + "\n").has_figure


def test_only_definitions_and_examples_are_counted(tmp_path):
    text = DIVS + "::: {#thm-d}\nD.\n:::\n<!--\n::: {#def-e}\n-->\n```\n::: {#def-f}\n```\n"
    assert read(tmp_path, text).divs == 3


def test_an_include_brings_in_its_divs_and_figures(tmp_path):
    report = read(tmp_path, "{{< include _a.qmd >}}\n\n{{< include _b.qmd >}}\n",
                  a=DIVS, b="![A plot](a.svg)\n")
    assert report.divs == 3 and report.has_figure
    assert set(report.sources) == {"page.qmd", "_a.qmd", "_b.qmd"}


def test_the_allow_comment_needs_a_reason(tmp_path):
    assert read(tmp_path, "<!-- check-page-figures: allow: a glossary -->\n" + DIVS).allowed
    assert not read(tmp_path, "<!-- check-page-figures: allow: -->\n" + DIVS).allowed
    assert not read(tmp_path, "Write `<!-- check-page-figures: allow: why -->`.\n" + DIVS).allowed


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "page.qmd").write_text("{{< include _sub.qmd >}}\n")
    (tmp_path / "_sub.qmd").write_text(DIVS)
    (tmp_path / "old.qmd").write_text(DIVS.replace("A.", "Old."))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE", "MIN_DIVS"):
        monkeypatch.delenv("CPF_" + key, raising=False)
    monkeypatch.setenv("CPF_BASE_REF", "HEAD")
    return tmp_path


def test_an_edited_subfile_puts_its_page_in_scope(repo, monkeypatch, capsys):
    assert cpf.main() == 0
    assert "Read 0 page(s)" in capsys.readouterr().out
    (repo / "_sub.qmd").write_text(DIVS + "\nNew prose.\n")
    assert cpf.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=1::This page holds 3 definitions" in out
    assert "file=old.qmd" not in out and "file=_sub.qmd" not in out
    monkeypatch.setenv("CPF_FAIL", "true")
    assert cpf.main() == 1
    monkeypatch.setenv("CPF_MIN_DIVS", "4")
    assert cpf.main() == 0


def test_no_base_or_an_unknown_one_skips(repo, monkeypatch, capsys):
    monkeypatch.setenv("CPF_FAIL", "true")
    for base in ("", "no-such-ref"):
        monkeypatch.setenv("CPF_BASE_REF", base)
        assert cpf.main() == 0
        assert "Skipping the page-figures check" in capsys.readouterr().out


def test_whole_tree_reads_every_page_but_no_subfile(repo, monkeypatch, capsys):
    monkeypatch.setenv("CPF_WHOLE_TREE", "true")
    monkeypatch.setenv("CPF_PATHS_IGNORE", "old.qmd")
    assert cpf.main() == 0
    out = capsys.readouterr().out
    assert "Read 1 page(s)" in out and "file=page.qmd" in out


def test_a_bad_min_divs_is_an_error(repo, monkeypatch):
    monkeypatch.setenv("CPF_MIN_DIVS", "three")
    assert cpf.main() == 2


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-page-figures.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cpf.DEFAULT_GLOBS}'" in text
        assert f"default: '{cpf._DEFAULT_MIN_DIVS}'" in text
    assert cpf._DEFAULT_FAIL is False
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: 'false'", action)
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: false", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL", "MIN_DIVS"):
        assert f"CPF_{var}:" in action
