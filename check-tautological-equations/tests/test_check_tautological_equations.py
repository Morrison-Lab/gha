r"""Unit tests for check-tautological-equations.

Covers the macro expansion (arguments, optional arguments, ``\def`` with
parameters, nesting), the split into sides (top-level relations only,
relation macros, alignments and their continuation rows), the normalization
(spacing, sizing, single-token groups, trailing punctuation), what is skipped
(code fences and spans, comments, front matter, macro definitions, the allow
comment), two macros that print one symbol, the diff scoping, the
missing-macros-file skip, and the defaults the action, the reusable workflow
and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_ROOT = _DIR.parent
_spec = importlib.util.spec_from_file_location(
    "check_tautological_equations", _DIR / "check-tautological-equations.py"
)
assert _spec is not None and _spec.loader is not None
te = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(te)

MACROS = r"""
```{=tex}
\providecommand{\tp}[1]{{#1}^{\top}}
\providecommand{\matr}[1]{\mathbf{#1}}
\providecommand{\vx}{\mathbf{x}}
\providecommand{\vy}{\mathbf{y}}
\providecommand{\bform}[3]{\tp{#2} #1 #3}
\providecommand{\dprod}[2]{#1 \cdot #2}
\providecommand{\paren}[1]{\mathopen{}\left(#1\right)\mathclose{}}
\providecommand{\cb}[1]{\left\{#1\right\}}
\def\eqdef{\stackrel{\text{def}}{=}}
\def\ba{\begin{aligned}}
\def\ea{\end{aligned}}
\def\sdpar{\sigma}
\def\varpar{\sdpar^2}
\def\pair#1#2{(#1, #2)}
\newcommand{\norm}[2][2]{\left\| #2 \right\|_{#1}}
\renewcommand{\vy}{\mathbf{y}}
\providecommand{\vx}{\mathbf{WRONG}}
\DeclareMathOperator{\rank}{rank}
```
"""


@pytest.fixture(scope="module")
def macros(tmp_path_factory):
    path = tmp_path_factory.mktemp("m") / "macros.qmd"
    path.write_text(MACROS)
    loaded = te.load_macros([str(path)])
    assert loaded is not None
    return loaded


def hits(macros, math):
    return [rel for rel, _, _ in te.tautologies(math, macros)]


# -- the macros file -----------------------------------------------------------

def test_reads_every_definition_form(macros):
    assert macros["\\bform"].nargs == 3
    assert macros["\\pair"].nargs == 2
    assert macros["\\norm"].nargs == 2 and macros["\\norm"].default == ["2"]
    assert macros["\\rank"].body[0] == "\\operatorname"


def test_providecommand_does_not_override(macros):
    assert "".join(macros["\\vx"].body) == "\\mathbf{x}"


def test_missing_macros_file_is_none(tmp_path):
    assert te.load_macros([str(tmp_path / "nope.qmd")]) is None


# -- what is flagged -------------------------------------------------------------

def test_flags_the_bilinear_form_definition(macros):
    math = r"\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx}\, \matr{A}\, \vy."
    assert hits(macros, math) == ["\\eqdef"]


def test_flags_a_macro_whose_body_is_the_other_side(macros):
    assert hits(macros, r"\dprod{\vx}{\vy} = \vx \cdot \vy") == ["="]
    assert hits(macros, r"\varpar = \sdpar^2") == ["="]


def test_flags_each_definitional_relation(macros):
    assert hits(macros, r"a := a") == [":="]
    assert hits(macros, r"a =: a") == ["=:"]
    assert hits(macros, r"a \coloneqq a") == ["\\coloneqq"]
    assert hits(macros, r"a \equiv a") == ["\\equiv"]
    assert hits(macros, r"a \overset{\text{def}}{=} a") == ["\\overset{\\text{def}}{=}"]


def test_single_token_groups_and_spacing_do_not_matter(macros):
    assert hits(macros, r"x^{2} = x^2") == ["="]
    assert hits(macros, r"\paren{x} = \left( x \right)") == ["="]
    assert hits(macros, r"\mathbf{x} = \mathbf x \quad .") == ["="]


def test_def_parameters_and_optional_arguments_expand(macros):
    assert hits(macros, r"\pair{a}{b} = (a, b)") == ["="]
    assert hits(macros, r"\norm{x} = \left\| x \right\|_2") == ["="]
    assert hits(macros, r"\norm[1]{x} = \left\| x \right\|_{1}") == ["="]
    assert hits(macros, r"\norm[1]{x} = \left\| x \right\|_2") == []


def test_aligned_continuation_rows_join_the_chain(macros):
    math = "\\ba\nf(x) &= g(x) \\\\\n&= g(x)\n\\ea"
    assert hits(macros, math) == ["="]


def test_a_relation_inside_parentheses_does_not_hide_the_outer_one(macros):
    assert hits(macros, "f(a = b) = f(a = b)") == ["="]


def test_left_right_pairs_count_once(macros):
    # A one-sided or mixed \left...\right pair opens and closes one level,
    # so the top-level relation after it still splits.
    assert hits(macros, r"\left\{ a \right. = \left\{ a \right.") == ["="]
    assert hits(macros, r"\left( 0, 1 \right] = \left( 0, 1 \right]") == ["="]
    assert hits(macros, r"\left ( a \right ) = \left( a \right)") == ["="]


def test_half_open_intervals_balance(macros):
    assert hits(macros, r"(0, 1] = (0, 1]") == ["="]
    assert hits(macros, r"[0, 1) = [0, 1)") == ["="]


def test_only_neighbouring_sides_are_compared(macros):
    assert hits(macros, r"a = b = a") == []


# -- what is not flagged -----------------------------------------------------------

def test_a_genuine_equation_is_clean(macros):
    assert hits(macros, r"\bform{\matr{A}}{\vx}{\vy} = \tp{\vy} \matr{A} \vx") == []


def test_nested_relations_do_not_split(macros):
    assert hits(macros, r"\Pr(X = x) = p") == []
    assert hits(macros, r"\cb{x : x = 0} = A") == []
    assert hits(macros, r"\paren{a = a} = b") == []
    assert hits(macros, r"\Pr(X \in [0, 1), Y = Y) = p") == []
    assert hits(macros, r"\Pr(\left[ 0, 1 \right), Y = Y) = p") == []
    assert hits(macros, r"\begin{cases} a = a \end{cases} = b") == []


def test_aligned_rows_with_their_own_left_side_start_new_chains(macros):
    math = "\\begin{aligned} a &= b \\\\ b &= c \\end{aligned}"
    assert hits(macros, math) == []


@pytest.mark.parametrize("env", ["alignat", "alignat*", "alignedat"])
def test_alignat_column_count_is_not_a_side(macros, env):
    # The {cols} argument of alignat and alignedat is not part of the
    # first side, so x = 2x is clean and x = x is a hit.
    begin, end = f"\\begin{{{env}}}{{2}}", f"\\end{{{env}}}"
    assert hits(macros, f"{begin} x &= 2x {end}") == []
    assert hits(macros, f"{begin} x &= x {end}") == ["="]


def test_alpha_x_is_not_alphax(macros):
    assert hits(macros, r"\alpha x = \alphax") == []


def test_an_empty_side_is_not_compared(macros):
    assert hits(macros, r"= x") == []


# -- scanning a file ----------------------------------------------------------------

def found(macros, text):
    return [f.line for _, _, f in te.scan_file(text.split("\n"), macros)[0]]


def test_inline_and_display_math_are_scanned(macros):
    text = "Here $a := a$ inline.\n\n$$\n\\dprod{\\vx}{\\vy} = \\vx \\cdot \\vy\n$$\n"
    assert found(macros, text) == [1, 3]


def test_code_comments_and_front_matter_are_skipped(macros):
    text = ("---\ntitle: $a = a$\n---\n"
            "```\n$a = a$\n```\n"
            "`$a = a$` and <!-- $a = a$ -->\n")
    assert found(macros, text) == []


def test_math_defining_a_macro_is_skipped(macros):
    assert found(macros, "$$\n\\newcommand{\\foo}{x} \\\\\na = a\n$$") == []


def test_allow_comment_on_or_before_the_equation(macros):
    assert found(macros, "<!-- check-tautological-equations: allow -->\n$a = a$") == []
    assert found(macros, "$a = a$ <!-- check-tautological-equations: allow -->") == []
    assert found(macros, "<!-- check-tautological-equations: allow -->\n\n$a = a$") == [3]


def test_message_names_both_sides(macros):
    (_, _, f), = te.scan_file(["$a := a$"], macros)[0]
    msg = te.format_message(f)
    assert "a := a" in msg and "check-tautological-equations: allow" in msg


# -- diff scoping -----------------------------------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_COMMITTER_NAME": "t",
                        "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "macros.qmd").write_text(MACROS)
    (tmp_path / "old.qmd").write_text("$b = b$\n")
    (tmp_path / "page.qmd").write_text("$$\nx\n= y\n$$\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_diff_scope_reports_only_touched_equations(repo, macros):
    (repo / "page.qmd").write_text("$$\ny\n= y\n$$\n")
    _git(repo, "commit", "-qam", "edit")
    report = te.run_check("HEAD~1", ["*.qmd"], [], macros, False)
    assert [(rel, f.line) for rel, f in report.findings] == [("page.qmd", 1)]


def test_whole_tree_reports_everything(repo, macros):
    report = te.run_check("", ["*.qmd"], [], macros, True)
    assert [rel for rel, _ in report.findings] == ["old.qmd"]


def test_moved_line_is_not_new(repo, macros):
    (repo / "old.qmd").write_text("intro\n\n$b = b$\n")
    _git(repo, "commit", "-qam", "move")
    report = te.run_check("HEAD~1", ["*.qmd"], [], macros, False)
    assert report.findings == []


def test_no_base_skips(repo, macros):
    assert te.run_check("", ["*.qmd"], [], macros, False).skipped
    assert te.run_check("nope", ["*.qmd"], [], macros, False).skipped


def test_main_fails_by_default_and_skips_without_macros(repo, monkeypatch, capsys):
    monkeypatch.setenv("TE_WHOLE_TREE", "true")
    monkeypatch.setenv("TE_MACROS_FILE", "macros.qmd")
    assert te.main() == 1
    monkeypatch.setenv("TE_FAIL", "false")
    assert te.main() == 0
    monkeypatch.setenv("TE_FAIL", "true")
    monkeypatch.setenv("TE_MACROS_FILE", "missing.qmd")
    assert te.main() == 0
    assert "Skipping" in capsys.readouterr().out


def test_main_warns_when_no_base_ref_is_given(repo, monkeypatch, capsys):
    monkeypatch.setenv("TE_MACROS_FILE", "macros.qmd")
    monkeypatch.delenv("TE_BASE_REF", raising=False)
    monkeypatch.delenv("TE_WHOLE_TREE", raising=False)
    assert te.main() == 0
    assert "::warning::Skipping" in capsys.readouterr().out


# -- two macros that print one symbol ------------------------------------------------

SYMBOL_MACROS = r"""
\def\noise{\varepsilon}
\def\Noise{\varepsilon}
\def\smallconst{\varepsilon}
\def\err{\noise}
\def\erate{\hat{\lambda}}
\def\hrate{\hat\lambda}
\def\eother{\hat{\mu}}
\def\hdiff{\hat{\mu}}
\def\haz{\lambda}
\def\rate{\lambda}
\def\Expp{\mathbb{E}}
\def\Ep{\mathbb{E}}
\providecommand{\paren}[1]{\mathopen{}\left(#1\right)\mathclose{}}
\providecommand{\vecf}[1]{\underset{\sim}{#1}}
\providecommand{\smean}[1]{{\bar{#1}}}
\providecommand{\hazf}[1]{\haz\paren{#1}}
\providecommand{\noisei}{\noise_i}
\providecommand{\noisefor}[1]{\noise_{#1}}
"""


@pytest.fixture(scope="module")
def symbol_macros(tmp_path_factory):
    path = tmp_path_factory.mktemp("s") / "macros.qmd"
    path.write_text(SYMBOL_MACROS)
    return te.load_macros([str(path)])


def clashing(macros, math, synonyms=None):
    symbols = te.build_symbols(macros, synonyms)
    return [names for _, names in te.clashes(math, symbols, macros)]


NOISES = ("\\Noise", "\\noise")


def test_flags_the_theorem_that_printed_one_epsilon_twice(symbol_macros):
    # gha#3128: the reader saw Pr(epsilon <= epsilon).
    assert clashing(symbol_macros, r"\Pr(\Noise \le \noise)") == [NOISES]


@pytest.mark.parametrize("math", [
    r"\hat{\Noise} \le \hat\noise",
    r"\vecf{\Noise} \le \vecf{\noise}",
    r"\Noise_i \le {\noise}_{i}",
    r"\Noise^2 \le \noise",
    r"\Noise^{-2} \le \noise",
    r"\Noise^{1/2} \le \noise^{0.5}",
    r"\Noise_i^2 \le \noise^3_i",
    r"\Noise \le \frac{1}{\noise}",
    r"x_{\Noise} \le \noise",
    r"\Noise(x) \le \noise\paren{y}",
    r"\Noise_i \le \noisefor{i}",
    r"\hat{\Noise}_i \le \hat{\noise}_i",
    r"\Noise'_i \le \noise_i'",
    r"\Noise^\top \noise",
    r"\hat{x}_{\Noise} \le \noise",
    r"{\Noise + 1} \le \noise",
    r"\smean{\Noise}_i \le \smean{\noise}_i",
])
def test_flags_two_uses_that_look_the_same(symbol_macros, math):
    assert clashing(symbol_macros, math) == [NOISES]


@pytest.mark.parametrize("math", [
    r"\Noise \le \hat{\noise}",
    r"\Noise \le \vecf{\noise}",
    r"\hat{\Noise} \le \bar{\noise}",
    r"\Noise_{\text{mach}} / \noise",
    r"\Noise_i^2 \le \noise_j^2",
    r"\hat{\Noise}_i \le \hat{\noise}_j",
    r"\vecf{\Noise}_i \le \vecf{\noise}_j",
    r"\Noise'_i \le \noise'_j",
    r"{\hat{\Noise}}_i \le {\hat{\noise}}_j",
    r"\smean{\Noise}_i \le \smean{\noise}_j",
    r"{\hat{\haz}}(t) = \hat{\rate}",
    r"\Noise' \le \noise",
    r"\Noise^* \le \noise",
    r"\Noise^+ \le \noise",
    r"\Noise^{(1)} \le \noise^{(2)}",
    r"\hat{\haz}(t) = \hat{\rate}",
    r"\haz(t) = \rate",
    r"\haz[t] = \rate",
    r"\haz\{t\} = \rate",
    r"\hazf{t} = \rate",
    r"\Noise \le \Noise",
    r"\Noise \le \varepsilon",
])
def test_passes_two_uses_the_reader_can_tell_apart(symbol_macros, math):
    assert clashing(symbol_macros, math) == []


def test_three_macros_are_one_finding(symbol_macros):
    assert clashing(symbol_macros, r"\Noise + \noise + \smallconst") == [
        ("\\Noise", "\\noise", "\\smallconst")]


def test_an_alias_names_the_same_concept(symbol_macros):
    assert clashing(symbol_macros, r"\err = \noise + 1") == []
    # The alias still clashes with a macro for something else.
    assert clashing(symbol_macros, r"\err \le \Noise") == [("\\Noise", "\\err")]


def test_a_hatted_pair_names_one_estimate(symbol_macros):
    assert clashing(symbol_macros, r"\hrate - \erate = 0", []) == []
    # Only the same name after the prefix is a pair.
    assert clashing(symbol_macros, r"\eother - \hdiff", []) == [("\\eother", "\\hdiff")]


def test_the_synonym_table_exempts_its_rows(symbol_macros):
    math = r"\Expp X = \Ep X"
    assert clashing(symbol_macros, math) == []
    assert clashing(symbol_macros, math, []) == [("\\Ep", "\\Expp")]


def test_the_table_does_not_join_macros_that_print_different_symbols(symbol_macros):
    rows = [["\\Noise", "\\rate"], ["\\rate", "\\noise"]]
    assert clashing(symbol_macros, r"\Noise \le \noise", rows) == [NOISES]


def test_every_synonym_row_names_two_macros_once():
    groups = te.load_synonyms()
    names = [name for group in groups for name in group]
    assert all(len(group) > 1 for group in groups)
    assert all(name.startswith("\\") for name in names)
    assert len(names) == len(set(names))


def test_a_clash_is_reported_on_its_equation_and_can_be_allowed(symbol_macros):
    lines = ["Text.", "$$", "\\Noise", "\\le \\noise", "$$", "$\\Noise$ and $\\noise$"]
    (first, last, finding), = te.scan_file(lines, symbol_macros)[0]
    assert (first, last, finding.macros) == (2, 5, NOISES)
    message = te.format_message(finding)
    assert r"\Noise and \noise print the same symbol (\varepsilon)" in message
    allowed = ["<!-- check-tautological-equations: allow -->", r"$\Noise \le \noise$"]
    assert te.scan_file(allowed, symbol_macros)[0] == []


def test_the_message_leaves_out_a_long_expansion():
    message = te.format_message(te.Clash(1, "x" * 31, ("\\a", "\\b")))
    assert r"\a and \b print the same symbol in one" in message


def test_main_fails_on_a_clash(tmp_path, monkeypatch, capsys):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "macros.qmd").write_text(SYMBOL_MACROS)
    (tmp_path / "page.qmd").write_text("$\\Noise \\le \\noise$\n")
    _git(tmp_path, "add", ".")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TE_WHOLE_TREE", "true")
    monkeypatch.setenv("TE_MACROS_FILE", "macros.qmd")
    monkeypatch.delenv("TE_FAIL", raising=False)
    assert te.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=1::" in out
    assert "0 tautology finding(s) and 1 same-symbol finding(s)" in out


# -- defaults agree ------------------------------------------------------------------------

def _yaml_default(path, name):
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.strip() == f"{name}:":
            for nxt in lines[i + 1:i + 12]:
                if nxt.strip().startswith("default:"):
                    return nxt.split(":", 1)[1].strip().strip("'")
    raise AssertionError(f"no default for {name} in {path}")


@pytest.mark.parametrize("path", [
    _DIR / "action.yml",
    _ROOT / ".github" / "workflows" / "check-tautological-equations.yml",
])
def test_defaults_agree(path):
    assert _yaml_default(path, "globs") == te.DEFAULT_GLOBS
    assert _yaml_default(path, "macros-file") == te.DEFAULT_MACROS_FILE
    assert _yaml_default(path, "fail").lower() == str(te._DEFAULT_FAIL).lower()
