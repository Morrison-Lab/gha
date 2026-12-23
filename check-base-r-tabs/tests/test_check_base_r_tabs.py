"""Unit tests for check-base-r-tabs.

Covers what is flagged (a panel-tabset with an "R (tidymodels)" tab and no
base R tab), what is not (a base R sibling under any accepted heading, no
tidymodels tab, headings in code fences or nested divs, the opt-out comment),
the warning about languages that draw different random numbers,
diff scoping through ``main()``, and the defaults the script, the action and
the reusable workflow must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_base_r_tabs", _DIR / "check-base-r-tabs.py"
)
assert _spec is not None and _spec.loader is not None
cbr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cbr)


def flagged(text: str):
    return [h for h, _s, _e in cbr.missing_base_r(text.split("\n"))]


def tabset(*headings: str, level: str = "###", extra: str = "") -> str:
    body = "\n\n".join(f"{level} {h}\n\n```{{r}}\nx <- 1\n```" for h in headings)
    return f"::: {{.panel-tabset}}\n\n{extra}{body}\n\n:::"


def test_tidymodels_without_base_r_is_flagged_at_its_heading():
    text = tabset("Python", "R (tidymodels)")
    assert flagged(text) == [text.split("\n").index("### R (tidymodels)") + 1]


@pytest.mark.parametrize("base", ["R", "Base R", "R (base)", "R (base R)", "r"])
def test_a_base_r_sibling_passes(base):
    assert flagged(tabset("Python", base, "R (tidymodels)")) == []


@pytest.mark.parametrize("heading", ["R (Tidymodels)", "R (tidymodels) {#tab-a}",
                                     "R ( tidymodels )"])
def test_tidymodels_heading_variants_are_flagged(heading):
    assert len(flagged(tabset("Python", heading))) == 1


def test_no_tidymodels_tab_is_not_flagged():
    assert flagged(tabset("Python", "R")) == []
    assert flagged(tabset("Python", "Julia")) == []


def test_tabset_with_group_attribute_is_recognized():
    text = '::: {.panel-tabset group="language"}\n\n## R (tidymodels)\n\nx\n\n:::'
    assert len(flagged(text)) == 1


def test_r_heading_outside_the_tabset_does_not_count():
    text = "### R\n\nprose\n\n" + tabset("Python", "R (tidymodels)")
    assert len(flagged(text)) == 1


def test_r_heading_after_the_tabset_closes_does_not_count():
    text = tabset("Python", "R (tidymodels)") + "\n\n### R\n\nprose"
    assert len(flagged(text)) == 1


def test_heading_in_a_code_fence_is_ignored():
    fenced = "```markdown\n### R\n```\n\n"
    assert len(flagged(tabset("Python", "R (tidymodels)", extra=fenced))) == 1
    fenced_tidy = "```markdown\n### R (tidymodels)\n```\n\n"
    assert flagged(tabset("Python", "R", extra=fenced_tidy)) == []


def test_deeper_heading_inside_a_tab_is_not_a_tab():
    text = ("::: {.panel-tabset}\n\n### Python\n\n#### R\n\nx\n\n"
            "### R (tidymodels)\n\ny\n\n:::")
    assert len(flagged(text)) == 1


def test_heading_in_a_nested_div_is_not_a_tab():
    text = ("::: {.panel-tabset}\n\n### Python\n\n:::: {.callout-note}\n"
            "### R\n::::\n\n### R (tidymodels)\n\ny\n\n:::")
    assert len(flagged(text)) == 1


def test_nested_tabsets_are_judged_separately():
    inner = ":::: {.panel-tabset}\n\n#### R (tidymodels)\n\nz\n\n::::"
    text = (f"::: {{.panel-tabset}}\n\n### R\n\n{inner}\n\n"
            "### R (tidymodels)\n\ny\n\n:::")
    assert len(flagged(text)) == 1


def test_opt_out_needs_a_reason():
    with_reason = "<!-- base-r-tab: none: no base R function fits this -->\n\n"
    assert flagged(tabset("Python", "R (tidymodels)", extra=with_reason)) == []
    without = "<!-- base-r-tab: none: -->\n\n"
    assert len(flagged(tabset("Python", "R (tidymodels)", extra=without))) == 1


def test_two_offending_tabsets_give_two_findings():
    text = tabset("Python", "R (tidymodels)") + "\n\n" + tabset("R (tidymodels)")
    assert len(flagged(text)) == 2


# --- random numbers that differ between languages ---------------------------

def languages(*chunks: str, extra: str = "") -> str:
    """A tabset with one tab per ``"<engine>: <code>"``."""
    tabs = []
    for chunk in chunks:
        engine, code = chunk.split(": ", 1)
        tabs.append(f"## {engine}\n\n```{{{engine}}}\n{code}\n```\n")
    return "::: {.panel-tabset}\n\n" + extra + "\n".join(tabs) + "\n:::"


def drawn(text: str, keep=None):
    """[(the code on the line reported, languages)]"""
    lines = text.split("\n")
    return [(lines[n - 1], langs) for n, langs in cbr.unsynced(lines, keep)]


@pytest.mark.parametrize("r, python", [
    ("set.seed(1)", "rng = np.random.default_rng(1)"),
    ("x <- rnorm(10)", "x = rng.normal(size=10)  # rng = numpy\nnumpy.random.seed(1)"),
    ("i <- sample(10)", "random.shuffle(i)"),
    ("s <- rsample::initial_split(d)", "a, b = train_test_split(d)"),
    ("f <- vfold_cv(d)", "f = KFold(5, shuffle=True, random_state=1)"),
    ("d |> slice_sample(n = 5)", "stats.norm.rvs(size=5)"),
    ("rnorm(5)", "d.sample(n=5)"),
    ("rnorm(5)", "train_test_split(\n    a, test_size=(1 / 4))"),
])
def test_two_native_generators_are_flagged_at_the_first_draw(r, python):
    assert drawn(languages(f"r: {r}", f"python: {python}")) == [(r, "Python and R")]


def test_one_synced_language_is_not_enough():
    sync = "s = SyncRNG(seed=1)"
    assert drawn(languages("r: x <- runif(5)", f"python: {sync}")) == [("x <- runif(5)", "Python and R")]
    assert drawn(languages("r: s <- SyncRNG(seed = 1)", "python: x = np.random.rand(5)")) \
        == [("x = np.random.rand(5)", "Python and R")]


@pytest.mark.parametrize("engines", [("webr-r", "pyodide-python"), ("r", "pyodide"), ("r", "julia")])
def test_other_engines(engines):
    code = {"r": "rnorm(1)", "a": "rand(3)", "n": "random.random()", "e": "random.random()"}
    first, second = engines
    assert len(drawn(languages(f"{first}: rnorm(1)", f"{second}: {code[second[-1]]}"))) == 1


@pytest.mark.parametrize("text", [
    languages("r: s <- SyncRNG(seed = 1)", "python: s = SyncRNG(seed=1)"),
    # A synced language may still set a seed for something else.
    languages("r: library(SyncRNG)\nset.seed(1)", "python: from SyncRNG import SyncRNG"),
    languages("r: x <- rnorm(5)", "python: x = r.x"),
    languages("r: set.seed(1)", "r: set.seed(1)"),
    languages("r: mean(x)", "python: x.mean()"),
    languages("r: # set.seed(1)", "python: rng = np.random.default_rng(1)"),
    languages("r: x$sample(1)\nresample(x)\nrtx(1)", "python: np.random.seed(1)"),
    languages("r: set.seed(1)", "python: LogisticRegression(random_state=None)"),
    languages("r: rnorm(5)", "python: train_test_split(a, shuffle=False)"),
    languages("r: rnorm(5)", "python: train_test_split(\n    a, len(b),\n    shuffle=False)"),
    languages("r: rnorm(5)", "python: train_test_split(a, y.reshape(len(y)), shuffle=False)"),
    languages("r: rnorm(5)", "python: def f(rng: np.random.Generator): pass"),
    languages("r: rnorm(5)", "python: msg = 'call random.sample() later'"),
    languages("r: rnorm(5)", 'python: msg = "a \\"quoted\\" np.random.seed(1)"'),
    languages("r: set.seed(1)", "python: np.random.seed(1)",
              extra="<!-- synced-rng: none: both read the shipped draws -->\n\n"),
    # Code that is shown and not run.
    languages("r: set.seed(1)", ".python: np.random.seed(1)"),
    # Not in a tabset.
    "```{r}\nset.seed(1)\n```\n\n```{python}\nnp.random.seed(1)\n```",
])
def test_tabs_that_agree_or_do_not_draw(text):
    assert drawn(text) == []


def test_the_sync_opt_out_needs_a_reason():
    for comment in ("<!-- synced-rng: none: -->", "<!-- synced-rng: none -->"):
        assert len(drawn(languages("r: set.seed(1)", "python: np.random.seed(1)", extra=comment + "\n\n"))) == 1


def test_a_nested_tabset_is_judged_once_and_on_its_own():
    inner = languages("r: set.seed(1)", "python: np.random.seed(1)").replace(":::", "::::")
    outer = f"::: {{.panel-tabset}}\n\n# Question\n\n{inner}\n\n# Data\n\n```{{python}}\nrandom.random()\n```\n\n:::"
    assert len(drawn(outer)) == 1


def test_unclosed_quotes_and_parentheses_are_read_in_linear_time():
    start = time.monotonic()
    cbr.code_only('s = "' + "\\" * 20000)
    cbr.draws_natively("x", "Python", ["train_test_split(" + "(" * 5000])
    cbr.draws_natively("x", "Python", ["train_test_split(" + "a()" * 5000])
    assert time.monotonic() - start < 2


def test_a_language_tab_may_hold_a_nested_tabset():
    inner = languages("r: rnorm(5)", "r: rnorm(6)").replace(":::", "::::").replace("## ", "### ")
    outer = f"::: {{.panel-tabset}}\n\n## R\n\n{inner}\n\n## Python\n\n```{{python}}\nnp.random.rand(5)\n```\n\n:::"
    assert drawn(outer) == [("rnorm(5)", "Python and R")]


def test_a_draw_after_a_split_that_does_not_shuffle_counts():
    text = languages("r: rnorm(5)", "python: train_test_split(a, shuffle=False)\ntrain_test_split(a)")
    assert drawn(text) == [("rnorm(5)", "Python and R")]


def test_in_a_diff_only_an_added_draw_counts():
    text = languages("r: set.seed(1)\ny <- 1", "python: np.random.seed(1)\ny = 1")
    lines = text.split("\n")
    assert drawn(text, {lines.index("y <- 1") + 1}) == []
    assert drawn(text, {lines.index("np.random.seed(1)") + 1}) == [("np.random.seed(1)", "Python and R")]


# --- main(): diff scoping --------------------------------------------------

def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow
    (tmp_path / "old.qmd").write_text(tabset("Python", "R (tidymodels)") + "\n")
    (tmp_path / "keep.qmd").write_text("prose\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "tag", "base")
    monkeypatch.chdir(tmp_path)
    for name in ("CBR_BASE_REF", "CBR_GLOBS", "CBR_FAIL", "CBR_WHOLE_TREE", "CBR_RANDOM_NUMBERS"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


def test_untouched_offending_tabset_passes(repo, monkeypatch):
    commit(repo, "keep.qmd", "prose\nmore prose\n")
    monkeypatch.setenv("CBR_BASE_REF", "base")
    assert cbr.main() == 0


def test_new_offending_tabset_fails(repo, monkeypatch, capsys):
    commit(repo, "new.qmd", tabset("Python", "R (tidymodels)") + "\n")
    monkeypatch.setenv("CBR_BASE_REF", "base")
    assert cbr.main() == 1
    assert "file=new.qmd" in capsys.readouterr().out


def test_edit_inside_an_old_offending_tabset_fails(repo, monkeypatch):
    text = (repo / "old.qmd").read_text().replace("x <- 1", "x <- 2", 1)
    commit(repo, "old.qmd", text)
    monkeypatch.setenv("CBR_BASE_REF", "base")
    assert cbr.main() == 1


def test_adding_the_base_r_tab_passes(repo, monkeypatch):
    commit(repo, "old.qmd", tabset("Python", "R", "R (tidymodels)") + "\n")
    monkeypatch.setenv("CBR_BASE_REF", "base")
    assert cbr.main() == 0


def test_warn_only_mode_returns_zero(repo, monkeypatch):
    commit(repo, "new.qmd", tabset("R (tidymodels)") + "\n")
    monkeypatch.setenv("CBR_BASE_REF", "base")
    monkeypatch.setenv("CBR_FAIL", "false")
    assert cbr.main() == 0


def test_random_numbers_only_warn(repo, monkeypatch, capsys):
    commit(repo, "new.qmd", languages("r: set.seed(1)", "python: np.random.seed(1)") + "\n")
    monkeypatch.setenv("CBR_BASE_REF", "base")
    assert cbr.main() == 0
    assert "::warning" not in capsys.readouterr().out
    monkeypatch.setenv("CBR_RANDOM_NUMBERS", "true")
    assert cbr.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=new.qmd,line=6::The Python and R tabs draw different" in out


def test_no_base_ref_skips(repo):
    assert cbr.main() == 0


def test_whole_tree_flags_the_old_tabset(repo, monkeypatch):
    monkeypatch.setenv("CBR_WHOLE_TREE", "true")
    assert cbr.main() == 1


# --- defaults agree ---------------------------------------------------------

def yaml_default(path: Path, name: str) -> str:
    lines = path.read_text().split("\n")
    for i, line in enumerate(lines):
        if line.strip() == f"{name}:":
            for follow in lines[i + 1:i + 12]:
                if follow.strip().startswith("default:"):
                    return follow.split(":", 1)[1].strip().strip("'\"")
    raise AssertionError(f"no default for {name} in {path}")


@pytest.mark.parametrize("path", [
    _DIR / "action.yml",
    _DIR.parent / ".github" / "workflows" / "check-base-r-tabs.yml",
])
def test_defaults_agree(path):
    assert yaml_default(path, "globs") == cbr.DEFAULT_GLOBS
    assert yaml_default(path, "fail") == "true"
    assert yaml_default(path, "random-numbers") == "false"


def test_the_random_numbers_input_reaches_the_script():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github/workflows/check-base-r-tabs.yml").read_text()
    assert "CBR_RANDOM_NUMBERS: ${{ inputs.random-numbers }}" in action
    assert "random-numbers: ${{ inputs.random-numbers }}" in workflow
