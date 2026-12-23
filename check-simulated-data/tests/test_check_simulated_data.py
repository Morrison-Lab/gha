"""Tests for check-simulated-data."""

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("check_simulated_data", _HERE / "check-simulated-data.py")
csd = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(csd)

FRAME_R = "d <- data.frame(x = rnorm(100), y = rnorm(100))\nlm(y ~ x, data = d)"


def page(code, lang="r", div="::: {#exm-fit}", text="Fit a line."):
    return f"{div}\n\n{text}\n\n```{{{lang}}}\n{code}\n```\n\n:::\n"


def found(text):
    return csd.find_all(text.split("\n"))


@pytest.mark.parametrize("lang, code", [
    ("r", FRAME_R),
    ("r", "set.seed(1)\nx <- rnorm(100)\ny <- 2 * x + rnorm(100)\nd <- tibble(x, y)"),
    ("r", "x <- runif(9)\nd <- data.frame(x = x)"),
    ("r", "d <- tibble(id = 1:100) |>\n  mutate(y = rnorm(100))"),
    ("r", "d <- data.frame(id = 1:9)\nd$y <- rnorm(9)"),
    ("r", "d <- data.frame(id = 1:9)\nd[[\"y\"]] <- rnorm(9)"),
    ("r", "my.data <- data.frame(id = 1:9)\nmy.data$y <- rnorm(9)"),
    ("python", "d = pd.DataFrame({'i': i})\nd.loc[:, 'y'] = rng.normal(size=9)"),
    ("r", "d <- data.table::data.table(x = rnorm(9))"),
    ("r", "X <- MASS::mvrnorm(9, mu, sigma)\nd <- as.data.frame(X)\nd <- data.frame(X)"),
    ("r", "x <-\n  rnorm(100)\nd <- tibble(x)"),
    ("r", "x <- 1 +\n  rnorm(100)\nd <- tibble(x)"),
    ("python", "rng = np.random.default_rng(1)\nx = rng.normal(size=9)\nd = pd.DataFrame({'x': x})"),
    ("python", "d = pd.DataFrame({'x': np.random.randn(9)})"),
    ("python", "d = pd.DataFrame({\n    'x': stats.norm.rvs(size=9),\n})"),
    ("python", "d = pl.DataFrame({'i': i}).with_columns(y=rng.normal(size=9))"),
    ("python", "d = pd.DataFrame({'i': i})\nd['y'] = rng.normal(size=9)"),
    ("python", "X, y = make_classification()\nd = pd.DataFrame(make_blobs()[0])"),
    ("julia", "x = randn(9)\nd = DataFrame(x = x)"),
    ("julia", "d = DataFrame(x = rand(9))"),
])
def test_a_simulated_dataset_is_flagged(lang, code):
    assert len(found(page(code, lang))) == 1


@pytest.mark.parametrize("lang, code", [
    ("r", "d <- read_csv('wages.csv')\nd$noise <- rnorm(nrow(d))\ne <- data.frame(d)"),
    ("r", "data(wages)\nd <- data.frame(x = rnorm(9))"),
    ("r", "d <- palmerpenguins::penguins\ne <- tibble(x = rnorm(9))"),
    ("r", "fit <- lm(mpg ~ wt, data = mtcars)\nnew <- data.frame(wt = runif(9))"),
    ("r", "x <- rnorm(100)\nmean(x)"),
    ("r", "train <- sample(nrow(d), 100)\nd2 <- data.frame(d[train, ])"),
    ("r", "means <- replicate(1000, mean(rnorm(30)))\nd <- tibble(means)"),
    ("r", "d <- tibble(m = map_dbl(1:99, \\(i) mean(rnorm(30))))"),
    ("r", "f <- function(n) {\n  data.frame(x = rnorm(n))\n}"),
    ("r", "f <- function(n) data.frame(x = rnorm(n))\nd <- data.frame(a = 1)"),
    ("r", "for (i in 1:9) {\n  m[i] <- mean(rnorm(9))\n}\nd <- data.frame(m)"),
    ("r", "# d <- data.frame(x = rnorm(9))\nd <- data.frame(x = 1:9)"),
    ("r", "d <- data.frame(x = 1, label = 'rnorm(9)')"),
    ("r", "x <- rnorm(9)\nd <- data.frame(x = 1:9)"),
    ("r", "x <- rnorm(9)\nd <- data.frame(m = mean(x))"),
    ("r", "res <- data.frame(a = 1)\nw <- numeric(2)\nw[1] <- runif(1)"),
    ("r", "res <- data.frame(a = 1)\ninit <- list()\ninit$beta <- rnorm(2)"),
    ("r", "d <- data.frame(a)\nd$train <- runif(nrow(d)) < 0.8"),
    ("r", "x <- rnorm(9)\nx <- data.frame(a = 1)\ny$b <- rnorm(9)"),
    ("python", "d = pd.DataFrame({'a': a})\nparams['w'] = rng.normal()\nmodel.coef_ = rng.normal(size=1)"),
    ("r", "d <- data.frame(p = pnorm(x), q = my_rnorm(9))"),
    ("python", "iris = load_iris()\nd = pd.DataFrame(rng.normal(size=9))"),
    ("python", "def f(n):\n    x = rng.normal(size=n)\n    return pd.DataFrame({'x': x})\n"),
    ("python", "m = [rng.normal(size=9).mean() for _ in range(99)]\nd = pd.DataFrame({'m': m})"),
    ("python", "for i in range(9):\n    x = rng.normal()\nd = pd.DataFrame({'a': a})"),
    ("python", "from palmerpenguins import load_penguins\nd = load_penguins()\ne = pd.DataFrame(rng.normal(size=9))"),
    ("python", "s = random.choice(items)\nd = pd.DataFrame({'s': s})"),
    ("julia", "d = CSV.read(\"wages.csv\", DataFrame)\ne = DataFrame(x = rand(9))"),
])
def test_these_pass(lang, code):
    assert found(page(code, lang)) == []


@pytest.mark.parametrize("text", [
    "This simulation study compares two estimators.",
    "We use Monte Carlo integration.",
    "Bootstrap the median.",
    "Plot the sampling distribution of the mean.",
    "The coverage probability is close to 0.95.",
    "Simulate a random walk.",
    "Simulate 1000 draws from a binomial distribution.",
])
def test_an_example_about_simulation_passes(text):
    assert found(page(FRAME_R, text=text)) == []


@pytest.mark.parametrize("div", ["::: {#def-x}", "::: {.notes}", "::: {#fig-x}"])
def test_only_examples_and_exercises_are_read(div):
    assert found(page(FRAME_R, div=div)) == []


def test_code_outside_a_div_or_in_a_plain_fence_is_not_read():
    assert found(f"```{{r}}\n{FRAME_R}\n```\n") == []
    assert found(page(FRAME_R).replace("{r}", "r")) == []


def test_the_message_names_the_kind_and_the_draw():
    one = found(page(FRAME_R, div="::: {#exr-fit}"))[0]
    assert (one.line, one.kind, one.draw) == (6, "exercise", "rnorm()")
    assert "This exercise" in csd.format_message(one)


def test_a_solution_after_the_exercise_belongs_to_it():
    exercise = "::: {#exr-a}\nFit a line.\n:::\n\n<!-- answer -->\n"
    solution = f"::: {{.solution}}\n```{{r}}\n{FRAME_R}\n```\n:::\n"
    one = found(exercise + solution)
    assert [(f.first, f.last) for f in one] == [(1, 11)]
    assert found(exercise + "Some text.\n\n" + solution) == []
    assert found(exercise + solution.replace(".solution", ".notes")) == []


def test_an_example_in_a_wrapper_is_read_once():
    wrapped = f":::: {{.content-visible when-format=\"html\"}}\n{page(FRAME_R)}::::\n"
    assert len(found(wrapped)) == 1
    nested = page(FRAME_R).replace("Fit a line.", "::: {.panel-tabset}\n## R\n:::")
    assert len(found(nested)) == 1


def test_each_example_is_judged_alone():
    real = page("d <- read_csv('a.csv')")
    assert [f.first for f in found(real + "\n" + page(FRAME_R))] == [11]


@pytest.mark.parametrize("comment, count", [
    ("<!-- check-simulated-data: allow: shows a known truth -->", 0),
    ("<!-- check-simulated-data: allow: -->", 1),
    ("<!-- check-simulated-data: allow -->", 1),
])
def test_the_allow_comment_needs_a_reason(comment, count):
    assert len(found(f"{comment}\n{page(FRAME_R)}")) == count
    assert len(found(page(FRAME_R, text=comment))) == count


@pytest.mark.parametrize("code", [
    "data.frame(" * 20000, "x <- rnorm(1)\n" * 20000, "[" * 20000, "function(" * 20000,
    "d <- data.frame(x = 1)\n" + "map(" * 20000, "d$x <- f(\n" * 20000, "x" * 200000, "a." * 100000,
])
def test_long_input_is_quick(code):
    start = time.monotonic()
    found(page(code))
    assert time.monotonic() - start < 20


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for name in ("WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        monkeypatch.delenv("CSD_" + name, raising=False)
    monkeypatch.delenv("CONTENT_CHECKS_BUNDLE", raising=False)
    (tmp_path / "a.qmd").write_text(page(FRAME_R) + "\nText.\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    monkeypatch.setenv("CSD_BASE_REF", "HEAD")
    return tmp_path


def test_an_untouched_example_is_not_reported(repo, capsys):
    (repo / "a.qmd").write_text(page(FRAME_R) + "\nOther text.\n", encoding="utf-8")
    assert csd.main() == 0
    assert "::warning" not in capsys.readouterr().out


def test_an_edited_example_is_reported_and_fails_on_request(repo, capsys, monkeypatch):
    (repo / "a.qmd").write_text(page(FRAME_R, text="Fit another line."), encoding="utf-8")
    assert csd.main() == 0
    assert "::warning file=a.qmd,line=6::" in capsys.readouterr().out
    monkeypatch.setenv("CSD_FAIL", "true")
    assert csd.main() == 1


def test_no_base_skips_and_whole_tree_reads_everything(repo, capsys, monkeypatch):
    monkeypatch.setenv("CSD_BASE_REF", "")
    monkeypatch.setenv("CSD_FAIL", "true")
    assert csd.main() == 0
    assert "Skipping" in capsys.readouterr().out
    monkeypatch.setenv("CSD_WHOLE_TREE", "true")
    assert csd.main() == 1


def test_the_bundle_does_not_run_it(repo, monkeypatch):
    monkeypatch.setenv("CSD_WHOLE_TREE", "true")
    monkeypatch.setenv("CSD_FAIL", "true")
    monkeypatch.setenv("CONTENT_CHECKS_BUNDLE", "true")
    assert csd.main() == 0


def test_defaults_agree_across_action_workflow_and_script():
    root = _HERE.parent
    workflows = root / ".github" / "workflows"
    if (workflows / ".restored-from-default-branch").exists():
        pytest.skip("workflows restored from the default branch")
    for path in (_HERE / "action.yml", workflows / "check-simulated-data.yml"):
        text = path.read_text(encoding="utf-8")
        for name, want in (("globs", csd.DEFAULT_GLOBS), ("fail", str(csd._DEFAULT_FAIL).lower())):
            block = re.search(rf"^ +{name}:\n((?: +.*\n)+?) +default: '?([^'\n]*)'?$", text, re.M)
            assert block and block.group(2) == want, (path, name)
