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


@pytest.mark.parametrize("text, macros", [
    (r"$$\Nat \eqdef \cb{0, 1, 2, 3, \ldots}$$", {r"\Nat"}),
    (r"$\E{X} \eqdef \int x \, p(x) \, dx$", {r"\E"}),
    (r"$\Var(X) := \E{(X - \mu)^2}$", {r"\Var"}),
    ("::: {.notation}\n| $\\posints$ | positive integers |\n:::", {r"\posints"}),
    (r"$\displaystyle \Nat \eqdef \cb{0, 1}$", {r"\Nat"}),
    (r"$\paren{\Nat} \eqdef \cb{0, 1}$", {r"\Nat"}),
    (r"$\left( \E{X} \right) \eqdef 0$", {r"\E"}),
    # A "denotes" sentence mentions many symbols, so it introduces no macro.
    (r"Let $\Nat$ denote the natural numbers.", set()),
    (r"Here $\vx \in \Nat$ denotes a vector.", set()),
    # Only the leading macro of a notation-div span counts.
    ("::: {.notation}\n| $\\vx \\in \\Nat$ | a vector |\n:::", {r"\vx"}),
    # Environment openers, sizing and relation macros are TeX's own.
    (r"$\begin{aligned} x \eqdef 1$", set()),
    (r"$\ell \eqdef 2$", set()),
    (r"$\eqdef$ is the defining relation", set()),
    # An update step assigns; it does not define.
    (r"Repeat $\vcoef^{(t+1)} \eqdef \vcoef^{(t)} - \steplen g$.", set()),
    (r"$\vx := \vx - g$", set()),
    # An accent wraps the defined macro.
    (r"$\hat{\Nat} \eqdef \cb{0}$", {r"\Nat"}),
    # A display spanning lines is one piece of math, split at its row breaks.
    ("$$\n\\Nat\n  \\eqdef \\cb{0, 1}\n$$", {r"\Nat"}),
    ("$$\n\\begin{aligned}\n\\Nat &\\eqdef 1 \\\\\n\\Int &\\eqdef 2\n"
     "\\end{aligned}\n$$", {r"\Nat", r"\Int"}),
    # TeX's own commands, and macros right of the relation, are not introduced.
    (r"$\hat{\beta} \eqdef \argmin_b f(b)$", set()),
    (r"$\alpha \eqdef 0.05$", set()),
    (r"$y \eqdef \Nat$", set()),
    (r"We use $\Nat$ here.", set()),
    (r"\newcommand{\Nat}{\mathbb{N}}", set()),
])
def test_introduced_macros(text, macros):
    assert cun.introduced_macros(text.split("\n")) == macros


@pytest.mark.parametrize("text, macros", [
    (r"Let $\Nat$ denote $\cb{0}$.", {r"\Nat"}),
    (r"Here $\vx \in \Nat^n$ denotes a vector.", {r"\vx"}),
    ("::: {.notation}\n- $n \\in \\Nat$: a count\n:::", {r"\Nat"}),
    # gha#2419: a plain letter opens the span, so its first semantic macro counts.
    (r'distributed (shorthand: "$X_i\ \iid$")', {r"\iid"}),
    (r"denoted $Y \sim \Pois(\mean)$", {r"\Pois"}),
    (r"The shorthand $x_i$ names an entry.", set()),
])
def test_head_introduces_more(text, macros):
    # The head reads "denotes" sentences and every notation-div macro, so a
    # rewording can hide a removal but never report one.
    assert cun.introduced_macros(text.split("\n"), lenient=True) == macros


def test_announcement_covers_only_the_next_display():
    text = ("It is denoted by:\n$$\n\\Pr(X \\in dx)\n$$\n"
            "$$\n\\Pr(Y \\in dy)\n$$")
    assert uses(text) == [(3, "differential-event", True), (6, "differential-event", False)]


# A PR that deletes a form's only introduction (Morrison-Lab/mcs#448, gha#2569).
@pytest.fixture
def defined(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "t")
    git(tmp_path, "config", "user.email", "t@example.invalid")  # phi-allow
    (tmp_path / "defs.qmd").write_text(
        "::: {#def-natural-numbers}\n$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n:::\n"
        "Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    (tmp_path / "note.qmd").write_text(
        "ISO 80000-2 includes $0$ in $\\Nat$.\nThen $\\Pr(Y \\in dy)$ is small.\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "topic")
    return tmp_path


def test_deleted_macro_definition_reports_untouched_use(defined):
    (defined / "defs.qmd").write_text("Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    git(defined, "commit", "-qam", "drop def")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "::error file=note.qmd,line=1::" in result.stdout
    assert "removed its last introduction" in result.stdout
    assert "macro \\Nat" in result.stdout
    assert "line=2" not in result.stdout


def test_deleted_form_introduction_reports_untouched_use(defined):
    (defined / "defs.qmd").write_text(
        "::: {#def-natural-numbers}\n$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n:::\n")
    git(defined, "commit", "-qam", "drop notation")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "::error file=note.qmd,line=2::" in result.stdout
    assert "line=1::" not in result.stdout


def test_deleted_file_counts_as_deleted_introduction(defined):
    git(defined, "rm", "-q", "defs.qmd")
    git(defined, "commit", "-qm", "drop page")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "note.qmd,line=1::" in result.stdout and "note.qmd,line=2::" in result.stdout


@pytest.mark.parametrize("new_defs", [
    # Reworded, still introducing both.
    "$$\\Nat \\eqdef \\cb{0, 1, 2, 3, \\ldots}$$\n"
    "Here $\\Pr(X \\in dx)$ denotes a small interval.\n",
    # Moved to another place in the same file.
    "Intro.\n\nLet $\\Pr(X \\in dx)$ denote a small interval.\n"
    "$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n",
])
def test_kept_introduction_reports_nothing(defined, new_defs):
    (defined / "defs.qmd").write_text(new_defs)
    git(defined, "commit", "-qam", "edit defs")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "removed the last introduction" not in result.stdout


def test_reworded_denotes_sentence_reports_no_macro(defined):
    # A "denotes" sentence mentions macros it does not introduce (\vx, \eqdef,
    # \displaystyle); rewording it must not report their uses elsewhere.
    (defined / "defs.qmd").write_text(
        "::: {#def-natural-numbers}\n$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n:::\n"
        "Let $\\Pr(X \\in dx)$ denote a small interval.\n"
        "Here $\\displaystyle \\vx \\in \\Nat^n$ denotes a vector.\n")
    (defined / "uses.qmd").write_text("$\\vx$ and $\\displaystyle a \\eqdef b$\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "more")
    git(defined, "branch", "-f", "main")
    (defined / "defs.qmd").write_text(
        "::: {#def-natural-numbers}\n$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n:::\n"
        "Let $\\Pr(X \\in dx)$ denote a small interval.\n"
        "Here $\\vx$ is a vector.\n")
    git(defined, "commit", "-qam", "reword")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert "uses.qmd" not in result.stdout, result.stdout
    assert "\\displaystyle" not in result.stdout and "\\eqdef" not in result.stdout


def test_use_left_of_a_relation_elsewhere_does_not_mask_removal(defined):
    # \Nat sits left of \eqdef here, but does not open the relation, so it
    # introduces nothing at either end of the diff.
    (defined / "defs.qmd").write_text(
        "Let $\\Pr(X \\in dx)$ denote a small interval.\n"
        "$\\sum_{n \\in \\Nat} a_n \\eqdef S$\n")
    git(defined, "commit", "-qam", "drop def")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "::error file=note.qmd,line=1::" in result.stdout


@pytest.mark.parametrize("new_def", [
    # Reworded into psw's "denote" phrasing.
    "Let $\\Nat$ denote $\\cb{0, 1, 2, \\ldots}$.\n",
    # Reflowed across lines.
    "$$\n\\Nat\n  \\eqdef \\cb{0, 1, 2, \\ldots}\n$$\n",
])
def test_rewritten_definition_reports_nothing(defined, new_def):
    (defined / "defs.qmd").write_text(
        new_def + "Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    git(defined, "commit", "-qam", "rewrite")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout
    assert "removed the last introduction" not in result.stdout


def test_one_annotation_per_line_and_form(defined):
    (defined / "note.qmd").write_text("Both $\\Nat$ and $\\Nat^2$ are sets.\n")
    (defined / "defs.qmd").write_text("")
    git(defined, "commit", "-qam", "drop defs")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.stdout.count("file=note.qmd,line=1::") == 1, result.stdout


def test_deleted_update_step_reports_nothing(defined):
    (defined / "gd.qmd").write_text(
        "Repeat $\\vcoef^{(t+1)} \\eqdef \\vcoef^{(t)} - g$.\n")
    (defined / "uses.qmd").write_text("The fit $\\vcoef$ converges.\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "gd")
    git(defined, "branch", "-f", "main")
    (defined / "gd.qmd").write_text("Repeat until done.\n")
    git(defined, "commit", "-qam", "drop step")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_introduction_moved_to_another_file_reports_nothing(defined):
    git(defined, "mv", "defs.qmd", "numbers.qmd")
    git(defined, "commit", "-qm", "rename")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_left_behind_use_respects_allow_and_ignore(defined):
    (defined / "defs.qmd").write_text("")
    (defined / "note.qmd").write_text(
        "ISO 80000-2 includes $0$ in $\\Nat$. "
        "<!-- check-undefined-notation: allow: mcs defines it -->\n")
    (defined / "old.qmd").write_text("$\\Pr(Y \\in dy)$\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "edit")
    result = run(defined, {"CUN_BASE_REF": "main", "CUN_PATHS_IGNORE": "old.qmd"})
    assert result.returncode == 0, result.stdout


def test_whole_tree_reports_no_removals(defined):
    result = run(defined, {"CUN_WHOLE_TREE": "true"})
    assert result.returncode == 0, result.stdout
    assert "removed the last introduction" not in result.stdout


@pytest.mark.parametrize("name, is_page", [
    ("notation.qmd", True),
    ("notational-shorthands.qmd", True),
    ("names-and-notation.qmd", True),
    ("_notation.qmd", True),
    ("_sec-notational-shorthands.qmd", True),
    ("_congruence-notation_rem.qmd", False),
    ("_rem-log-notation.qmd", False),
    ("_exm-set-predicate-notation.qmd", False),
    ("numbers.qmd", False),
])
def test_default_notation_pages(name, is_page):
    # A remark about notation uses macros that it does not introduce (gha#3014).
    assert cun._notation_file(f"chapters/{name}", cun.DEFAULT_NOTATION_FILES.split()) is is_page


def test_moving_a_sentence_out_of_a_remark_removes_no_introduction(defined):
    # The mcs case of gha#3014: the remark only used the macro.
    remark = defined / "_congruence-notation_rem.qmd"
    remark.write_text("The value is $\\vx$.\n")
    (defined / "use.qmd").write_text("Add $\\vx$.\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "remark")
    git(defined, "branch", "-f", "main")
    remark.write_text("Nothing here.\n")
    (defined / "_operator_rem.qmd").write_text("The value is $\\vx$.\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "split")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


# Macros mode and prerequisite sites (gha#2419).
@pytest.fixture
def sibling(tmp_path):
    site = tmp_path / "mcs"
    (site / "_subfiles").mkdir(parents=True)
    (site / "_subfiles" / "_def-sets.qmd").write_text(
        "::: {#def-set}\n$$\\set{a, b} \\eqdef \\cb{a, b}$$\n:::\n"
        "Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    # A self-link, as the notes sites have, must not loop the walk.
    os.symlink(".", site / "mcs")
    return site


@pytest.fixture
def uses_macros(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.name", "t")
    git(work, "config", "user.email", "t@example.invalid")  # phi-allow
    (work / "a.qmd").write_text("Base.\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    git(work, "switch", "-q", "-c", "topic")
    (work / "a.qmd").write_text(
        "Base.\nTake $\\set{1, 2}$ and $\\paren{x + 1} \\cd y$.\n"
        "Here $\\Normal(0, 1)$ and $\\cdff{t}$.\n"
        "::: {#def-cdf}\n$$\\cdf \\eqdef t \\mapsto \\Pr(X \\le t)$$\n:::\n")
    git(work, "commit", "-qam", "edit")
    return work


def test_macros_mode_off_by_default(uses_macros):
    result = run(uses_macros, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_macros_mode_reports_unintroduced_macros(uses_macros):
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true"})
    assert result.returncode == 1, result.stdout
    assert "the macro \\Normal" in result.stdout
    assert "the macro \\set" in result.stdout
    # Layout macros name no notation, and \cdff is the applied form of the
    # \cdf this page introduces.
    for quiet in ("\\paren", "\\cd ", "\\cdff", "\\Pr", "\\mapsto"):
        assert f"the macro {quiet}" not in result.stdout


def test_intro_dirs_count_a_sibling_introduction(uses_macros, sibling):
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true",
                               "CUN_INTRO_DIRS": str(sibling)})
    assert "the macro \\set" not in result.stdout
    assert "the macro \\Normal" in result.stdout


@pytest.mark.parametrize("text, macros", [
    # lads's transpose: inline math only, no defining relation.
    ("::: {#def-transpose}\nThe **transpose** of $\\mA$ is the matrix $\\tp{\\mA}$.\n:::\n",
     {"\\mA", "\\tp"}),
    # pds's i.i.d. and normal definitions, with and without the space after the fence.
    (":::{#def-normal}\nWe write $X \\sim \\Normal(0, 1)$.\n:::\n", {"\\Normal"}),
    # Left of the first display's relation, on one line or on several.
    ("::: {#def-a}\n$$\\cdf(t) = \\used(t)$$\n:::\n", {"\\cdf"}),
    ("::: {#def-a}\n$$\n\\cdf(t)\n\\equiv \\used(t)\n$$\n:::\n", {"\\cdf"}),
    # A later display in the same definition uses what it shows.
    ("::: {#def-a}\n$$\\cdf = 1$$\n$$\\used = 2$$\n:::\n", {"\\cdf"}),
    # ... and each definition has a first display of its own.
    ("::: {#def-a}\n$$\\cdf = 1$$\n:::\n::: {#def-b}\n$$\\pmf = 2$$\n:::\n",
     {"\\cdf", "\\pmf"}),
    # A display with no relation names nothing.
    ("::: {#def-a}\n$$\\used(t)$$\n:::\n", set()),
    # A div nested in the definition belongs to it; text after it does not.
    ("::: {#def-a}\n::: {.notes}\nAlso $\\pmf$.\n:::\n:::\nThen $\\used$.\n", {"\\pmf"}),
    # Other divs explain nothing by this rule.
    ("::: {#exm-a}\nTake $\\used$.\n:::\n", set()),
])
def test_defined_macros(text, macros):
    assert cun.defined_macros(text.split("\n")) == macros


DEFINES_NORMAL = ("::: {#def-normal}\nA **normal** variable, "
                  "written $X \\sim \\Normal(0, 1)$, has a density.\n:::\n")


def test_macros_mode_reads_definitions(uses_macros):
    (uses_macros / "b.qmd").write_text(DEFINES_NORMAL)
    git(uses_macros, "add", "-A")
    git(uses_macros, "commit", "-qm", "define")
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true"})
    assert "the macro \\Normal" not in result.stdout
    assert "the macro \\set" in result.stdout


def test_macros_mode_reads_definitions_of_a_sibling(uses_macros, sibling):
    (sibling / "normal.qmd").write_text(DEFINES_NORMAL)
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true",
                               "CUN_INTRO_DIRS": str(sibling)})
    assert result.returncode == 0, result.stdout


def test_a_mention_in_a_definition_does_not_hide_a_removal(defined):
    """The looser rule is the macros mode's own: a removed definition is still reported."""
    (defined / "other.qmd").write_text("::: {#def-other}\nTake $\\Nat$ here.\n:::\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "mention")
    git(defined, "branch", "-f", "main")
    (defined / "defs.qmd").write_text("Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    git(defined, "commit", "-qam", "remove")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "macro \\Nat" in result.stdout


def test_macros_mode_skips_familiar_shapes(uses_macros):
    (uses_macros / "b.qmd").write_text(DEFINES_NORMAL + "\nAdd $\\sumto{i}{n} x_i$.\n")
    git(uses_macros, "add", "-A")
    git(uses_macros, "commit", "-qm", "sum")
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true"})
    assert "the macro \\set" in result.stdout
    assert "\\sumto" not in result.stdout


def test_removing_the_definition_of_a_shape_is_reported(defined):
    """mds defines \\sumto, so the list of shapes must not reach the removal report."""
    (defined / "sum.qmd").write_text("$$\n\\sumto{i}{n} x_i \\eqdef x_1 + x_2\n$$\n")
    (defined / "other.qmd").write_text("Add $\\sumto{i}{n} y_i$.\n")
    git(defined, "add", "-A")
    git(defined, "commit", "-qm", "define the sum")
    git(defined, "branch", "-f", "main")
    (defined / "sum.qmd").write_text("No sum here.\n")
    git(defined, "commit", "-qam", "remove")
    result = run(defined, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "the macro \\sumto" in result.stdout


def test_macros_ignore_file(uses_macros, tmp_path):
    ignore = tmp_path / "ignore.txt"
    ignore.write_text("# local layout\n\\Normal\nset\n")
    result = run(uses_macros, {"CUN_BASE_REF": "main", "CUN_MACROS": "true",
                               "CUN_MACROS_IGNORE_FILE": str(ignore)})
    assert result.returncode == 0, result.stdout


@pytest.fixture
def recolored(tmp_path):
    """A branch that recolors the one definition that opens with a color."""
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.name", "t")
    git(work, "config", "user.email", "t@example.invalid")  # phi-allow
    (work / "defs.qmd").write_text("$$\n\\blue{x_0} \\eqdef 1\n$$\n$$\n\\Nat \\eqdef 2\n$$\n")
    (work / "uses.qmd").write_text("Here $\\blue{y}$ is shared.\nHere $\\Nat$ is used.\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "base")
    git(work, "switch", "-q", "-c", "topic")
    (work / "defs.qmd").write_text("$$\n\\teal{x_0} \\eqdef 1\n$$\n$$\n\\Nat \\eqdef 2\n$$\n")
    git(work, "commit", "-qam", "recolor")
    return work


def test_recoloring_a_definition_removes_no_notation(recolored):
    result = run(recolored, {"CUN_BASE_REF": "main"})
    assert result.returncode == 0, result.stdout


def test_macros_ignore_file_applies_to_removals(recolored, tmp_path):
    (recolored / "defs.qmd").write_text("$$\n\\teal{x_0} \\eqdef 1\n$$\n")
    git(recolored, "commit", "-qam", "drop the other definition")
    result = run(recolored, {"CUN_BASE_REF": "main"})
    assert result.returncode == 1, result.stdout
    assert "the macro \\Nat" in result.stdout
    ignore = tmp_path / "ignore.txt"
    ignore.write_text("\\Nat\n")
    result = run(recolored, {"CUN_BASE_REF": "main",
                             "CUN_MACROS_IGNORE_FILE": str(ignore)})
    assert result.returncode == 0, result.stdout


def test_missing_intro_dir_is_an_error(uses_macros, tmp_path):
    result = run(uses_macros, {"CUN_BASE_REF": "main",
                               "CUN_INTRO_DIRS": str(tmp_path / "nowhere")})
    assert result.returncode == 2
    assert "intro-dirs names no directory" in result.stdout


def test_sibling_keeps_a_removed_introduction(defined, sibling):
    (sibling / "_subfiles" / "_def-nat.qmd").write_text(
        "::: {#def-natural-numbers}\n$$\\Nat \\eqdef \\cb{0, 1, 2, \\ldots}$$\n:::\n")
    (defined / "defs.qmd").write_text("Let $\\Pr(X \\in dx)$ denote a small interval.\n")
    git(defined, "commit", "-qam", "drop def")
    result = run(defined, {"CUN_BASE_REF": "main", "CUN_INTRO_DIRS": str(sibling)})
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("macro, introduced, expected", [
    ("\\cdff", {"\\cdf"}, True),
    ("\\cdf", {"\\cdff"}, True),
    ("\\Varf", {"\\Var"}, True),
    ("\\cdf", {"\\cd"}, False),   # \cdf is not the applied form of \cd
    ("\\Normal", set(), False),
])
def test_family_introduced(macro, introduced, expected):
    assert cun.family_introduced(macro, introduced) is expected
