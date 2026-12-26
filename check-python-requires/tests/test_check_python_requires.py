"""Unit tests for check-python-requires.

Each test writes a small Quarto project in a throwaway git repository and runs
main() there. The script's name has a hyphen, so load it by path.
"""

import csv
import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_python_requires", _DIR / "check-python-requires.py"
)
assert _spec is not None and _spec.loader is not None
cpq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpq)

SETUP = "```{r}\nlibrary(reticulate)\n```\n\n"
# The chunk of Morrison-Lab/lads#43, shortened.
PLOT = "```{python}\nimport numpy as np\nimport matplotlib.pyplot as plt\nplt.plot(np.arange(3))\n```\n"
REQUIRE = "```{r}\n#| include: false\nreticulate::py_require(\"matplotlib\")\n```\n\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE", "PROVIDED", "BASE_REF"):
        monkeypatch.delenv("CPQ_" + key, raising=False)

    def write(commit=False, **files):
        for name, text in files.items():
            path = tmp_path / name.replace("__", "/").replace("_DOT_", ".")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git("add", "-A")
        if commit:
            git("commit", "-q", "-m", "base")
    return write


def scan(monkeypatch, capsys):
    """(exit code, output) of a whole-tree run."""
    monkeypatch.setenv("CPQ_WHOLE_TREE", "true")
    code = cpq.main()
    return code, capsys.readouterr().out


def test_the_lads43_import_is_flagged(repo, monkeypatch, capsys):
    repo(page_DOT_qmd=SETUP + PLOT)
    code, out = scan(monkeypatch, capsys)
    assert code == 1
    assert "::error file=page.qmd,line=7::" in out
    assert 'reticulate::py_require("matplotlib")' in out
    assert out.count("::error") == 1  # numpy comes with reticulate


@pytest.mark.parametrize("r_code", [
    'reticulate::py_require("matplotlib")',
    'py_require(c("pandas", "Matplotlib>=3.8"))',
    'pkgs <- c("matplotlib")\npy_require(pkgs)',
    "use_torch(c('matplotlib'))",
    'py_require("seaborn")',  # which brings matplotlib along
])
def test_a_named_package_passes(repo, monkeypatch, capsys, r_code):
    repo(page_DOT_qmd=f"```{{r}}\n{r_code}\n```\n\n" + PLOT)
    assert scan(monkeypatch, capsys)[0] == 0


@pytest.mark.parametrize("r_code", [
    '# py_require("matplotlib")',
    'py_require("pandas")',
    '#| eval: false\npy_require("matplotlib")',
])
def test_a_package_the_code_does_not_ask_for_is_flagged(repo, monkeypatch, capsys, r_code):
    repo(page_DOT_qmd=SETUP + f"```{{r}}\n{r_code}\n```\n\n" + PLOT)
    assert scan(monkeypatch, capsys)[0] == 1


def test_a_sourced_script_and_the_rprofile_count(repo, monkeypatch, capsys):
    repo(chapters__page_DOT_qmd='```{r}\nsource("../tools/setup.R")\n```\n\n' + PLOT,
         tools__setup_DOT_R='py_require("matplotlib")\n')
    assert scan(monkeypatch, capsys)[0] == 0
    repo(tools__setup_DOT_R="x <- 1\n")
    assert scan(monkeypatch, capsys)[0] == 1
    repo(_DOT_Rprofile='reticulate::py_require("matplotlib")\n')
    assert scan(monkeypatch, capsys)[0] == 0


def test_an_included_import_is_judged_by_each_page(repo, monkeypatch, capsys):
    include = "{{< include _subfiles/_plot.qmd >}}\n"
    repo(good_DOT_qmd=REQUIRE + include, _subfiles___plot_DOT_qmd=PLOT)
    assert scan(monkeypatch, capsys)[0] == 0
    repo(bad_DOT_qmd=SETUP + include)
    code, out = scan(monkeypatch, capsys)
    assert code == 1
    assert "file=_subfiles/_plot.qmd,line=3" in out
    assert "no R code of bad.qmd names it" in out


def test_an_underscore_file_no_page_includes_is_skipped(repo, monkeypatch, capsys):
    repo(_draft_DOT_qmd=SETUP + PLOT)
    assert scan(monkeypatch, capsys)[0] == 0


@pytest.mark.parametrize("page", [
    PLOT,  # no {r} chunk, so Quarto runs it with Jupyter
    "---\njupyter: python3\n---\n\n" + SETUP + PLOT,
    "---\nengine: jupyter\n---\n\n" + SETUP + PLOT,
    '```{r}\nreticulate::use_virtualenv("env")\n```\n\n' + PLOT,
    SETUP + PLOT.replace("import numpy", "#| eval: false\nimport numpy"),
    SETUP + PLOT.replace("{python}", "{python, eval=FALSE}"),
    SETUP + "````markdown\n" + PLOT + "````\n",
    SETUP + "<!--\n" + PLOT + "-->\n",
    SETUP + PLOT.replace("{python}", "python"),
])
def test_pages_and_chunks_that_do_not_run_through_reticulate(repo, monkeypatch, capsys, page):
    repo(page_DOT_qmd=page)
    assert scan(monkeypatch, capsys)[0] == 0


def test_the_knitr_engine_without_an_r_chunk_counts(repo, monkeypatch, capsys):
    repo(page_DOT_qmd="---\nengine: knitr\n---\n\n" + PLOT)
    assert scan(monkeypatch, capsys)[0] == 1
    repo(page_DOT_qmd=PLOT, _quarto_DOT_yml="engine: knitr\n")
    assert scan(monkeypatch, capsys)[0] == 1


@pytest.mark.parametrize("line, package", [
    ("from sklearn.linear_model import Lasso", "scikit-learn"),
    ("import PIL.Image", "pillow"),
    ("import os, pandas as pd", "pandas"),
    ("def f():\n    import scipy", "scipy"),
    ("%matplotlib inline\nimport seaborn as sns", "seaborn"),
])
def test_the_message_names_the_package_to_ask_for(repo, monkeypatch, capsys, line, package):
    repo(page_DOT_qmd=SETUP + f"```{{python}}\n{line}\n```\n")
    code, out = scan(monkeypatch, capsys)
    assert code == 1
    assert f"a package from '{package}'" in out


@pytest.mark.parametrize("line", [
    "import os, json, collections.abc",
    "from __future__ import annotations",
    "import helpers",
    "from tools.shared import x",
    "import torch  # check-python-requires: allow: skipped when missing",
    "# check-python-requires: allow: skipped when missing\nimport torch",
    's = """\nimport torch\n"""',
])
def test_imports_that_need_no_package(repo, monkeypatch, capsys, line):
    repo(page_DOT_qmd=SETUP + f"```{{python}}\n{line}\n```\n",
         tools__helpers_DOT_py="", tools__shared_DOT_py="")
    assert scan(monkeypatch, capsys)[0] == 0


def test_a_folder_above_a_scripts_folder_is_no_module(repo, monkeypatch, capsys):
    repo(page_DOT_qmd=SETUP + "```{python}\nimport torch\n```\n", torch__tools__fit_DOT_py="")
    assert scan(monkeypatch, capsys)[0] == 1


def test_the_allow_comment_needs_a_reason(repo, monkeypatch, capsys):
    repo(page_DOT_qmd=SETUP + "```{python}\nimport torch  # check-python-requires: allow:\n```\n")
    assert scan(monkeypatch, capsys)[0] == 1


def test_provided_packages_pass_with_what_they_bring(repo, monkeypatch, capsys):
    repo(page_DOT_qmd=SETUP + PLOT + "\n```{python}\nimport scipy\n```\n")
    monkeypatch.setenv("CPQ_PROVIDED", "matplotlib scikit-learn")
    assert scan(monkeypatch, capsys)[0] == 0


def test_only_an_added_import_is_reported(repo, monkeypatch, capsys):
    repo(commit=True, page_DOT_qmd=SETUP + PLOT, other_DOT_qmd=SETUP)
    monkeypatch.setenv("CPQ_BASE_REF", "HEAD")
    repo(page_DOT_qmd=SETUP + PLOT + "\nNew prose.\n")
    assert cpq.main() == 0
    assert "named on its page" in capsys.readouterr().out
    repo(page_DOT_qmd=SETUP + PLOT, other_DOT_qmd=SETUP + "```{python}\nimport pandas\n```\n")
    assert cpq.main() == 1
    out = capsys.readouterr().out
    assert "file=other.qmd,line=6" in out and "page.qmd" not in out
    monkeypatch.setenv("CPQ_FAIL", "false")
    assert cpq.main() == 0
    assert "::warning file=other.qmd,line=6" in capsys.readouterr().out


def test_an_added_include_brings_its_imports_into_scope(repo, monkeypatch, capsys):
    repo(commit=True, page_DOT_qmd=SETUP, _all_DOT_qmd="{{< include _plot.qmd >}}\n",
         _plot_DOT_qmd=PLOT)
    monkeypatch.setenv("CPQ_BASE_REF", "HEAD")
    repo(page_DOT_qmd=SETUP + "{{< include _all.qmd >}}\n")
    assert cpq.main() == 1
    assert "file=_plot.qmd,line=3" in capsys.readouterr().out


def test_a_moved_import_is_new_on_its_new_page(repo, monkeypatch, capsys):
    repo(commit=True, old_DOT_qmd=REQUIRE + PLOT, new_DOT_qmd=SETUP)
    monkeypatch.setenv("CPQ_BASE_REF", "HEAD")
    repo(old_DOT_qmd=REQUIRE, new_DOT_qmd=SETUP + PLOT)
    assert cpq.main() == 1
    assert "file=new.qmd,line=7" in capsys.readouterr().out


def test_no_base_or_a_bad_base_skips(repo, monkeypatch, capsys):
    repo(commit=True, page_DOT_qmd=SETUP + PLOT)
    assert cpq.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the python-requires check")
    monkeypatch.setenv("CPQ_BASE_REF", "no-such-ref")
    assert cpq.main() == 0
    assert capsys.readouterr().out.startswith("::warning::Skipping")


def test_the_package_table_uses_normalized_names():
    with cpq.PACKAGES_CSV.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    names = [row["package"] for row in rows]
    assert names == sorted(set(names))
    for row in rows:
        for name in [row["package"], *filter(None, row["brings"].split(";"))]:
            assert name == cpq.normalize(name)


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (workflows / "check-python-requires.yml").read_text(encoding="utf-8")
    for text in (action, workflow):
        assert f"default: '{cpq.DEFAULT_GLOBS}'" in text
        assert f"default: '{cpq.DEFAULT_PROVIDED}'" in text
    assert cpq._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "PROVIDED", "FAIL"):
        assert f"CPQ_{var}:" in action
