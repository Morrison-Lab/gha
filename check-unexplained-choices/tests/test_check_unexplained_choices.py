"""Unit tests for check-unexplained-choices (ai-config#4905).

The regression case is lds `fig-logistic-regression`: age cut into three-year
bins in a chunk whose caption never says why.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_unexplained_choices", _DIR / "check-unexplained-choices.py"
)
assert _spec is not None and _spec.loader is not None
uac = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uac)

FENCE = "`" * 3


def hits(text: str):
    return [(f.line, f.phrase) for f in uac.scan_choices(text.split("\n"))]


LDS_FIGURE = f"""::: {{#fig-logistic-regression}}

{FENCE}{{r}}
lrf_bins <- cut(wcgs_exm$age, breaks = c(38, 41, 44, 47))
{FENCE}

The groups are ages 39 to 41, 42 to 44 and 45 to 47.

:::
"""


def test_the_lds_binning_with_no_reason_is_flagged():
    assert hits(LDS_FIGURE) == [(4, "cut")]


def test_a_stated_reason_in_the_same_div_clears_it():
    text = LDS_FIGURE.replace(
        "The groups are ages 39 to 41, 42 to 44 and 45 to 47.",
        "Three-year groups are a compromise: wider ones hide the trend.",
    )
    assert hits(text) == []


def test_a_reason_inside_a_nested_tabset_div_counts_for_the_outer_unit():
    text = f"""::: {{#fig-a}}

::: {{.panel-tabset}}

{FENCE}{{r}}
x <- cut(a, breaks = 3)
{FENCE}

:::

We chose three groups because the data hold three clusters.

:::
"""
    assert hits(text) == []


def test_a_bin_outside_any_div_is_read_against_its_section():
    text = f"""# Simulation

{FENCE}{{r}}
x <- cut(a, breaks = 3)
{FENCE}

The draws are shown below.

# Next section

Because the seed matters here, it is stated.
"""
    assert hits(text) == [(4, "cut")]


def test_a_seed_is_not_a_recognized_choice():
    text = f"""{FENCE}{{r}}
set.seed(1)
{FENCE}
"""
    assert hits(text) == []


def test_the_default_fails_and_false_warns():
    assert uac._DEFAULT_FAIL is True


def test_ordinary_code_and_comments_are_not_flagged():
    text = f"""{FENCE}{{r}}
#| fig-height: 4
# cut(x, breaks = 3)
fit <- lm(y ~ x, data = d)
{FENCE}
"""
    assert hits(text) == []


def test_the_allow_marker_exempts_a_line():
    text = f"""{FENCE}{{r}}
x <- cut(a, breaks = 3)  # check-unexplained-choices: allow
{FENCE}
"""
    assert hits(text) == []


def test_a_reason_in_an_html_comment_or_math_does_not_count():
    text = f"""::: {{#fig-a}}

{FENCE}{{r}}
x <- cut(a, breaks = 3)
{FENCE}

<!-- because we like it -->

:::
"""
    assert hits(text) == [(4, "cut")]


def test_a_reason_in_display_math_does_not_count():
    text = f"""::: {{#fig-a}}

{FENCE}{{r}}
x <- cut(a, breaks = 3)
{FENCE}

$$
x = y \\text{{ because it is a choice}}
$$

:::
"""
    assert hits(text) == [(4, "cut")]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def test_run_check_reports_only_added_lines(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    page = tmp_path / "p.qmd"
    page.write_text(LDS_FIGURE)
    _git(tmp_path, "add", "p.qmd")
    _git(tmp_path, "commit", "-q", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD").strip()
    page.write_text(LDS_FIGURE + "\nA later paragraph.\n")
    _git(tmp_path, "commit", "-qam", "edit")
    import os

    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        edit_only = uac.run_check(base, ["*.qmd"], [], False)
        whole = uac.run_check("", ["*.qmd"], [], True)
    finally:
        os.chdir(cwd)
    assert edit_only.findings == []
    assert [(r, f.phrase) for r, f in whole.findings] == [("p.qmd", "cut")]


def settings(code: str, prose: str = "The model fits well.", lang: str = "python"):
    page = f"::: {{#exm-a}}\n\n{prose}\n\n{FENCE}{{{lang}}}\n{code}\n{FENCE}\n\n:::"
    return [(f.phrase, f.model_setting) for f in uac.scan_choices(page.split("\n"), True)]


@pytest.mark.parametrize("name, code", [
    ("C", "fit = LogisticRegression(C=1e6, max_iter=10000).fit(x, y)"),
    ("alpha", "fit = Ridge(alpha=0.5)"),
    ("alpha", "fit <- glmnet(x, y, alpha = 1)"),
    ("lambda", "fit <- glmnet::glmnet(x, y, lambda = 0.1)"),
    ("penalty", 'spec <- linear_reg(penalty = 0.01, mixture = tune())'),
    ("n_estimators", "fit = RandomForestClassifier(n_estimators=500)"),
    ("max_depth", "params = dict(max_depth=4)"),
    ("n_neighbors", "fit = KNeighborsClassifier(n_neighbors=5)"),
    ("k", "pred <- knn(train, test, cl, k = 5)"),
    ("learning_rate", "opt = Adam(learning_rate=.01)"),
    ("eta", "fit <- xgboost(data = d, eta = 0.3)"),
    ("epochs", "model.fit(x, y, epochs=20)"),
    ("eta", "fit <- xgb.train(params = list(eta = 0.3), data = d)"),
    ("eta", "fit = xgb.train(params=dict(eta=0.3), dtrain=d)"),
    ("degree", "x2 = PolynomialFeatures(degree=15).fit_transform(x)"),
    ("num.trees", "fit <- ranger(y ~ x, data = d, num.trees = 500)"),
    ("C", "fit = LogisticRegression(\n    solver='lbfgs',\n    C=1e6,\n)"),
    ("trees", "spec <- rand_forest(\n  trees = 500\n)"),
])
def test_an_unexplained_model_setting_is_flagged(name, code):
    assert settings(code) == [(name, True)]


@pytest.mark.parametrize("code", [
    "geom_point(alpha = 0.5)",
    "ax.scatter(x, y, alpha=0.5)",
    "fit = LogisticRegression(random_state=1)",
    "set.seed(1)",
    "spec <- linear_reg(penalty = tune())",
    "fit = Ridge(alpha=best)",
    "fit = LogisticRegression(C=C)",
    "head(d, k = 5)",
    "k = 5",
    "alpha == 0.5",
    "# LogisticRegression(C=1e6)",
    "fit = LogisticRegression()  # C=1e6 would remove the penalty",
    "print('Ridge(alpha=1)')",
    "plot(LogisticRegression().fit(x, y), alpha=0.2)",
    "z_test(x, alpha = 0.05)",
    "plot_knn_boundary(X, y, alpha=0.3)",
    "plot_kmeans(X, labels, alpha=0.5)",
    "d <- list(k = 5)",
    'doc = """\nRidge(alpha=0.5)\n"""',
    "fit = LogisticRegression(C=1e6)  # check-unexplained-choices: allow",
])
def test_these_are_not_unexplained_model_settings(code):
    assert settings(code) == []


def test_a_reason_in_the_prose_explains_a_model_setting():
    assert settings("Ridge(alpha=0.5)", "We chose a weak penalty.") == []


def test_model_settings_are_off_by_default():
    page = f"{FENCE}{{python}}\nfit = Ridge(alpha=0.5)\n{FENCE}"
    assert uac.scan_choices(page.split("\n")) == []


def test_an_unclosed_call_does_not_reach_the_next_chunk():
    page = f"{FENCE}{{python}}\nRidge(\n{FENCE}\n\n{FENCE}{{python}}\nalpha=0.5\n{FENCE}"
    assert uac.scan_choices(page.split("\n"), True) == []


def test_a_long_line_is_read_in_linear_time():
    start = time.monotonic()
    for text in ("a" * 200_000, "a.b" * 60_000, "f(" * 60_000, "alpha " * 40_000, "alpha=" * 40_000,
                 "img = \"" + "A" * 200_000 + "\"", "x" + " " * 200_000 + "y", "Ridge(" + "[" * 100_000 + "alpha=1"):
        settings(text)
    assert time.monotonic() - start < 20


def test_a_model_setting_only_warns_while_a_bin_still_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    page = tmp_path / "a.qmd"
    page.write_text(f"{FENCE}{{python}}\nfit = Ridge(alpha=0.5)\n{FENCE}\n")
    subprocess.run(["git", "add", "-A"], check=True)
    for name, value in (("WHOLE_TREE", "true"), ("FAIL", "true"), ("MODEL_SETTINGS", "true")):
        monkeypatch.setenv("UAC_" + name, value)
    assert uac.main() == 0
    assert "::warning file=a.qmd,line=2::Model setting (`alpha`)" in capsys.readouterr().out
    page.write_text(page.read_text().replace("fit =", "b = pd.cut(x, 3)\nfit ="))
    assert uac.main() == 1
    out = capsys.readouterr().out
    assert "::error file=a.qmd,line=2::Analysis choice" in out and "::warning file=a.qmd,line=3::" in out


def test_the_action_and_the_workflow_pass_model_settings():
    workflow = _DIR.parent / ".github/workflows/check-unexplained-choices.yml"
    if (workflow.parent / ".restored-from-default-branch").exists():
        pytest.skip("workflows restored from the default branch")
    for path in (_DIR / "action.yml", workflow):
        text = path.read_text()
        assert re.search(r"model-settings:\n(?: .*\n)+? +default: '?false'?\n", text), path
        assert "${{ inputs.model-settings }}" in text
