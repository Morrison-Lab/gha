"""Tests for check-undefined-notation."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-undefined-notation.py"

_spec = importlib.util.spec_from_file_location("cun", SCRIPT)
cun = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cun)

FORMS = cun.load_forms([cun.BUNDLED_FORMS])


def uses(text, notation_file=False):
    found, _ = cun.scan_file(text.split("\n"), FORMS, notation_file)
    return [(u.line, u.form, u.introduces) for u in found]


# The pds lines that motivated the check (Morrison-Lab/pds, 2026-12-11).
@pytest.mark.parametrize("text, form", [
    (r"$$\E{X} \eqdef \int_{\reals} x \, \Pr(X \in dx)$$", "differential-event"),
    (r"$\int y \, \Pr(Y \in dy \given X = 1)$", "differential-event"),
    (r"$\Pr(X \in \mathrm{d}x)$", "differential-event"),
    (r"$\Pr(X \in \dif x)$", "differential-event"),
    ("$$\n\\int g(y) \\, \\Pr(Y \\in dy)\n$$", "differential-event"),
    (r"$\int f \, \mu(dx)$", "measure-differential"),
    (r"$\int g \, F(dx)$", "measure-differential"),
])
def test_uses_found(text, form):
    found = uses(text)
    assert found and all(f == form and not intro for _, f, intro in found)


@pytest.mark.parametrize("text", [
    r"$X \ind Y$",                  # \ind is not \in followed by d
    r"$x \in D$",                   # a set named D
    r"$x \in dom(f)$",              # a word, not a differential
    r"$\int f(x) \, dx$",           # an ordinary integral
    r"$f(d)$",                      # d alone is not a differential
    r"Pr(X in dx) outside math",
    r"`$\Pr(X \in dx)$`",
    "```\n$\\Pr(X \\in dx)$\n```",
    r"<!-- $\Pr(X \in dx)$ -->",
    "---\ntitle: $\\Pr(X \\in dx)$\n---",
    r"\newcommand{\pdx}{\Pr(X \in dx)}",
    r"$\Pr(X \in dx)$ <!-- check-undefined-notation: allow: mcs defines it -->",
    "<!-- check-undefined-notation: allow: mcs defines it -->\n$\\Pr(X \\in dx)$",
])
def test_no_bare_use(text):
    assert not [u for u in uses(text) if not u[2]]


def test_allow_needs_a_reason():
    assert uses(r"$\Pr(X \in dx)$ <!-- check-undefined-notation: allow -->")


@pytest.mark.parametrize("text", [
    r"$\Pr(X \in dx) \eqdef p(x) \, dx$",
    r"Let $\Pr(X \in dx)$ denote the probability that $X$ lands in a small interval.",
    r"Here $\Pr(X \in dx)$ denotes the probability of a small interval.",
    "::: {.notation}\n$\\Pr(X \\in dx)$\n:::",
    "::: {#tbl-x .notation}\n| $\\Pr(X \\in dx)$ | small interval |\n:::",
    r"$\Pr(X \in dx)$ is shorthand for the probability of a small interval.",
    r"$\Pr(X \in dx)$ is notation for the probability of a small interval.",
])
def test_introductions(text):
    assert any(intro for _, _, intro in uses(text))


@pytest.mark.parametrize("text", [
    r"This notation is confusing: $\Pr(X \in dx)$.",
    r"In shorthand, $\Pr(X \in dx)$ is small.",
    # psw#671 names notation with "denote", so "write" introduces nothing (gha#2425).
    r"We write $\Pr(X \in dx)$ for the probability of a small interval.",
    r"The probability of a small interval is written $\Pr(X \in dx)$.",
])
def test_bare_notation_word_does_not_introduce(text):
    # Introductions count for the whole repository, so a mention of the
    # word "notation" must not clear a form (gha#2417 review).
    assert not any(intro for _, _, intro in uses(text))


def test_right_of_eqdef_is_a_use_not_an_introduction():
    assert uses(r"$$\E{X} \eqdef \int x \, \Pr(X \in dx)$$") == [(1, "differential-event", False)]


def test_notation_div_ends_at_its_fence():
    text = "::: {.notation}\n$\\Pr(X \\in dx)$\n:::\n\n$\\Pr(Y \\in dy)$"
    assert uses(text) == [(2, "differential-event", True), (5, "differential-event", False)]


def test_notation_file_introduces():
    assert uses(r"$\Pr(X \in dx)$", notation_file=True)[0][2]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True, text=True)


def run(repo, env_extra):
    env = {**os.environ, **env_extra}
    return subprocess.run(["python3", str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.invalid")  # phi-allow
    (tmp_path / "a.qmd").write_text("old $\\Pr(X \\in dx)$\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_existing_use_never_blocks(repo):
    (repo / "a.qmd").write_text("old $\\Pr(X \\in dx)$\nnew prose\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "No undefined notation" in result.stdout


def test_added_use_blocks(repo):
    (repo / "a.qmd").write_text("old $\\Pr(X \\in dx)$\nnew $\\Pr(Y \\in dy)$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1
    assert "::error file=a.qmd,line=2::" in result.stdout


def test_introduction_in_another_file_clears_the_use(repo):
    (repo / "a.qmd").write_text("old $\\Pr(X \\in dx)$\nnew $\\Pr(Y \\in dy)$\n")
    (repo / "b.qmd").write_text("Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit")
    result = run(repo, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_warn_only(repo):
    (repo / "a.qmd").write_text("old $\\Pr(X \\in dx)$\nnew $\\Pr(Y \\in dy)$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CUN_BASE_REF": "main", "CUN_FAIL": "false"})
    assert result.returncode == 0
    assert "::warning file=a.qmd,line=2::" in result.stdout


def test_no_base_ref_skips(repo):
    result = run(repo, {})
    assert result.returncode == 0
    assert "Skipping" in result.stdout


def test_whole_tree_finds_existing(repo):
    result = run(repo, {"CUN_WHOLE_TREE": "true"})
    assert result.returncode == 1
    assert "line=1" in result.stdout


def test_extra_forms_file(repo, tmp_path_factory):
    forms = tmp_path_factory.mktemp("forms") / "forms.csv"
    forms.write_text("id,pattern,name\nstar-op,\\\\star(?![A-Za-z]),the star operator\n")
    (repo / "a.qmd").write_text("old $\\Pr(X \\in dx)$\nnew $a \\star b$\n")
    git(repo, "commit", "-qam", "edit")
    result = run(repo, {"CUN_BASE_REF": "main", "CUN_FORMS_FILE": str(forms)})
    assert result.returncode == 1
    assert "star-op" in result.stdout


def test_missing_forms_file_is_an_error(repo):
    result = run(repo, {"CUN_BASE_REF": "main", "CUN_FORMS_FILE": "nope.csv"})
    assert result.returncode == 2


# A display that the line before it announces (pds#608, gha#2425).
@pytest.mark.parametrize("text", [
    "The probability that $X$ lands in a small interval is denoted by:\n"
    "$$\n\\Pr(X \\in dx)\n$$",
    "The probability of a small interval is denoted by:\n$$\\Pr(X \\in dx)$$",
    "The probability of a small interval is denoted by:\n\n$$\n\\Pr(X \\in dx)\n$$",
])
def test_announced_display_introduces(text):
    found = uses(text)
    assert found and all(intro for _, _, intro in found)


@pytest.mark.parametrize("text", [
    # A colon without a notation word announces nothing.
    "The expectation is:\n$$\n\\Pr(X \\in dx)\n$$",
    # A notation word without a colon does not reach the next display.
    "The variable $X$ is denoted by a capital letter.\n$$\n\\Pr(X \\in dx)\n$$",
    # Prose between the announcement and the display ends it.
    "It is denoted by:\nSome other sentence.\n$$\n\\Pr(X \\in dx)\n$$",
])
def test_unannounced_display_does_not_introduce(text):
    assert not any(intro for _, _, intro in uses(text))


def test_announcement_covers_only_the_next_display():
    text = ("It is denoted by:\n$$\n\\Pr(X \\in dx)\n$$\n"
            "$$\n\\Pr(Y \\in dy)\n$$")
    assert uses(text) == [(3, "differential-event", True), (6, "differential-event", False)]
