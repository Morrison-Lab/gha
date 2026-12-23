"""The two trial rules on symbols whose role the prose states (gha#2336, gha#2328)."""

import importlib.util
import pathlib
import subprocess
import sys
import time

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = HERE / "check-literal-math-letters.py"
_spec = importlib.util.spec_from_file_location("lml_roles", SCRIPT)
lml = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lml)


@pytest.fixture(autouse=True)
def roles_on(monkeypatch):
    monkeypatch.setattr(lml, "ROLES", True)


def found(text):
    """{line: messages} of the trial rules."""
    findings, _ = lml.scan_file(text.split("\n"))
    return {f.line: list(f.roles) for f in findings if f.roles}


def letters(text):
    return {n: m[0].split(": ")[1].split(". ")[0] for n, m in found(text).items()}


HYPERPLANE = r"""::: {#def-hyperplane}

### Hyperplane

A **hyperplane** with coefficients in a field is a set $\setf{\vx : \dotpf{\vec{w}}{\vx} = b}$
for some nonzero vector $\vec{w}$ and number $b$.

:::"""


@pytest.mark.parametrize("text, expected", [
    ("The parameter $w$ is fixed.", {1: "w"}),
    ("A line with parameters $a$ and $b$.", {1: "a, b"}),
    ("The coefficients $a$, $b$, and $c$ are real.", {1: "a, b, c"}),
    (r"Fit the parameter vector $\vec{w}$.", {1: "w"}),
    ("The parameter $b_0 > 0$ is a rate.", {1: "b"}),
    (HYPERPLANE, {6: "w, b"}),
])
def test_a_parameter_with_a_latin_letter(text, expected):
    assert letters(text) == expected


@pytest.mark.parametrize("text", [
    r"The parameter $\param$ is fixed.",
    r"The parameter $\theta$ is fixed.",
    "The number of parameters $K$ grows. The number of coefficients $q$ too.",
    "The parameter $p$ is a probability, and the parameter $n$ a count.",
    "The hyperparameter $C$ is tuned.",
    "The sample correlation coefficient $r$ is small.",
    "::: {#def-a}\nA family of sets, closed for any $u$ and $v$.\n:::",
    "The coefficient of $x$ is zero.",
    "The parameter $a + b$ is a sum.",
    "Set the parameter `$w$` in code.",
    "For some vector $w$ and number $b$, the sum is zero.",
    HYPERPLANE.replace("coefficients in a field", "a normal vector"),
    HYPERPLANE.replace("some nonzero vector $\\vec{w}$ and number $b$", "any point $x$"),
    "> \u274c The parameter $w$ is fixed.",
    "<!-- check-literal-math-letters: allow -->\nThe parameter $w$ is fixed.",
    "::: {.notation}\nThe parameter $w$ is fixed.\n:::",
    "```\nThe parameter $w$ is fixed.\n```",
])
def test_other_letters_pass(text):
    assert found(text) == {}


@pytest.mark.parametrize("text, line", [
    (r"The prediction is $\hfx{\Predvar}$.", 1),
    ("We predict the outcome\nas $\\epredfnf{\\vpredvar}$.", 2),
    ("The predicted value is:\n\n$$\n\\modmemf{\\newpredvar}\n$$", 4),
])
def test_a_prediction_with_a_model_macro(text, line):
    (message,) = found(text)[line]
    assert "\\predvalf{" in message


@pytest.mark.parametrize("text", [
    r"The prediction is $\predvalf{\Predvar}$.",
    r"The candidate's prediction is $\candpredvalf{\Predvar}$.",
    r"The model is $\hfx{\Predvar}$.",
    r"The predictor enters as $\hfx{\Predvar}$.",
    "The prediction comes later.\n\nThe model is $\\hfx{\\Predvar}$.",
    "The model:\n\n```{r}\npredict(fit)\n```\n\n$$\n\\hfx{\\Predvar}\n$$",
    r"The prediction uses $\hfx{\param}$ and $\hfx{\predvarset}$.",
])
def test_other_model_macros_pass(text):
    assert found(text) == {}


def test_the_rules_are_off_by_default(monkeypatch):
    monkeypatch.setattr(lml, "ROLES", False)
    assert found("The parameter $w$ is fixed.") == {}


def run(tmp_path, text, **env):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.qmd").write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.qmd"], check=True)
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True,
                          check=False, env={"PATH": "/usr/bin:/bin", "LML_WHOLE_TREE": "true",
                                            "LML_ROLES": "true", **env})


def test_a_trial_rule_never_fails_the_run(tmp_path):
    result = run(tmp_path, "The parameter $w$ is fixed.\n", LML_FAIL="true", LML_LETTERS="J")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "::warning file=a.qmd,line=1::Parameter(s)" in result.stdout
    assert "::error" not in result.stdout


def test_a_literal_letter_still_fails_beside_a_trial_rule(tmp_path):
    result = run(tmp_path, "The parameter $w$ enters $J$.\n", LML_FAIL="true", LML_LETTERS="J")
    assert result.returncode == 1
    assert "::error" in result.stdout and "::warning" in result.stdout


@pytest.mark.parametrize("line", [
    "parameters " + "$a$, " * 5000,
    "for some " + "word " * 5000,
    "for some " * 5000,
    "parameter $" * 5000,
    "$a$ and " * 5000,
])
def test_a_long_line_is_read_in_linear_time(line):
    start = time.perf_counter()
    lines = ["::: {#def-a}", "A family.", line, ":::"]
    context = lml.symbol_roles.role_context(lines)
    lml.symbol_roles.role_messages(line, [line], 3, context)
    assert time.perf_counter() - start < 2
