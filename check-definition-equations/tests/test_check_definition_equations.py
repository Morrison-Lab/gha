"""Unit tests for check-definition-equations.

Covers what counts as more than the defining equation, what is not flagged, the
exemption comment, and diff scoping.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_definition_equations", _DIR / "check-definition-equations.py"
)
assert _spec is not None and _spec.loader is not None
de = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(de)


def div(body: str, ident: str = "def-a") -> str:
    return f"::: {{#{ident}}}\n\n#### Term\n\n{body}\n\n:::\n"


def msgs(text: str, touched=None):
    return [f.message for f in de.check_file("p.qmd", text.split("\n"), touched)]


def test_single_defining_equation_passes():
    assert msgs(div("The **term** is\n\n$$\nf \\eqdef g(x).\n$$")) == []


def test_single_equality_without_definer_passes():
    assert msgs(div("The **term** is\n\n$$\nf = g(x).\n$$")) == []


def test_equal_sign_inside_brackets_is_not_a_chain():
    body = "The **term** is\n\n$$\n\\sigma \\eqdef \\Var{\\epsilon \\mid X = x}.\n$$"
    assert msgs(div(body)) == []


def test_escaped_braces_group_like_brackets():
    for rhs in (r"\{x : f(x) = 0\}", r"\indicator\{X = x\}", r"\left\{ x = 1 \right\}"):
        body = "The **term** is\n\n$$\nS \\eqdef " + rhs + ".\n$$"
        assert msgs(div(body)) == [], rhs


def test_equations_separated_by_quad_are_not_a_chain():
    for sep in (r"\\qquad", r"\\quad"):
        body = "$$\nf \\eqdef g(x) " + sep + " h = k\n$$"
        assert msgs(div(body)) == [], sep


def test_index_range_after_quad_is_not_a_chain():
    body = "$$\nf \\eqdef g_i, \\quad i = 1, \\ldots, n\n$$"
    assert msgs(div(body)) == []


def test_chain_inside_one_equation_before_a_quad_is_still_flagged():
    body = "$$\nf \\eqdef g = h \\qquad i = 1\n$$"
    assert len(msgs(div(body))) == 1


def test_fails_by_default_in_script_action_and_workflow():
    assert de._DEFAULT_FAIL is True
    root = Path(__file__).resolve().parents[2]
    action = (root / "check-definition-equations" / "action.yml").read_text()
    workflow = (root / ".github" / "workflows" / "check-definition-equations.yml").read_text()
    assert "default: 'true'" in action.split("fail:")[1]
    assert "default: true" in workflow.split("fail:")[1]


def test_chain_after_definer_is_flagged():
    out = msgs(div("The **term** is\n\n$$\nf \\eqdef g(x) = h(x).\n$$"))
    assert len(out) == 1 and "#def-a" in out[0] and "chains" in out[0]


def test_colon_equals_chain_is_flagged():
    assert len(msgs(div("$$\nf := g = h\n$$"))) == 1


def test_chain_without_definer_is_flagged():
    assert len(msgs(div("$$\nf = g = h\n$$"))) == 1


def test_aligned_chain_is_flagged():
    body = "$$\n\\ba\nf &= g \\\\\n&= h\n\\ea\n$$"
    assert len(msgs(div(body))) == 1


def test_inequality_signs_are_not_equalities():
    assert msgs(div("$$\nf \\eqdef g \\le h, \\quad g \\ge 0 \\ne 1\n$$")) == []


def test_text_and_cases_are_ignored():
    body = ("$$\nf(x) \\eqdef \\begin{cases} 1 & x = 0 \\\\ 0 & x \\ne 0 "
            "\\end{cases}\n$$")
    assert msgs(div(body)) == []


def test_two_displays_are_flagged():
    out = msgs(div("$$\nf = g\n$$\n\nand\n\n$$\nh = k\n$$"))
    assert len(out) == 1 and "2 equations" in out[0]


def test_two_displays_each_with_a_definer_pass():
    assert msgs(div("$$\nf \\eqdef g\n$$\n\n$$\nh \\eqdef k\n$$")) == []


def test_equivalence_prose_is_flagged():
    out = msgs(div("The **term** is $f$, or equivalently $g$.\n\n$$\nf \\eqdef g\n$$"))
    assert len(out) == 1 and "equivalence" in out[0]


@pytest.mark.parametrize("phrase", [
    "In other words, it is g.", "It is equivalent to g.", "It is the same as g.",
    "It is also written g.", "It equals g, which equals h."])
def test_equivalence_phrases(phrase):
    assert len(msgs(div(f"The **term** is f. {phrase}"))) == 1


def test_phrase_inside_math_or_comment_is_not_flagged():
    body = "$$\n\\text{equivalently} \\eqdef g\n$$\n\n<!-- equivalently -->"
    assert msgs(div(body)) == []


def test_exemption_comment():
    body = "<!-- def-equiv-ok: the chain is the definition -->\n\n$$\nf \\eqdef g = h\n$$"
    assert msgs(div(body)) == []


def test_only_definition_divs_are_checked():
    text = div("$$\nf = g = h\n$$", ident="thm-a")
    assert msgs(text) == []


@pytest.mark.parametrize("math", [
    r"H(\vp_i, \vq_i).",
    r"\maxf{0,\; 1 - y_i \modmemf{x_i}}.",
    r"\frac{U / k_1}{V / k_2}",
    r"\E{X^k}",
    r"z - r",
    r"\text{a = b} + c",
])
def test_display_without_lhs_is_flagged(math):
    out = msgs(div("The **term** is\n\n$$\n" + math + "\n$$"))
    assert len(out) == 1 and "no left-hand side" in out[0], math


@pytest.mark.parametrize("math", [
    r"\obsloss{i} = H(\vp_i, \vq_i).",
    r"X_1, \ldots, X_n \iid \P",
    r"H_0\colon \beta = 0",
    r"H_0: \text{the coefficients are all } 0",
    r"f\colon A \to B",
    r"\hat{y}_0 \pm t \le c",
    r"x \in \sb{a, b}",
    r"\E{Y \mid X = x}",
])
def test_display_with_a_relation_passes(math):
    assert msgs(div("The **term** is\n\n$$\n" + math + "\n$$")) == [], math


def test_relation_names_are_whole_commands():
    # \infty, \left, \top and \lim are not \in, \le, \to and \l...
    out = msgs(div("$$\n\\left( \\infty + \\top + \\lim_n a_n \\right)\n$$"))
    assert len(out) == 1 and "no left-hand side" in out[0]


def test_spacing_colon_is_not_a_relation():
    assert len(msgs(div("$$\na \\: b\n$$"))) == 1


def test_lhs_exemption_comment_exempts_only_the_lhs_reason():
    body = "<!-- def-lhs-ok: the display is a worked value -->\n\n$$\nH(p, q)\n$$"
    assert msgs(div(body)) == []
    body = "<!-- def-lhs-ok: shown value -->\n\n$$\nf = g = h\n$$"
    assert len(msgs(div(body))) == 1


def test_equiv_exemption_does_not_exempt_a_missing_lhs():
    body = "<!-- def-equiv-ok: chain -->\n\n$$\nH(p, q)\n$$"
    out = msgs(div(body))
    assert len(out) == 1 and "no left-hand side" in out[0]


def test_code_fence_is_ignored():
    assert msgs(div("```\n$$\nf = g = h\n$$\n```")) == []


def test_untouched_div_is_skipped_and_touched_div_is_checked():
    text = div("$$\nf \\eqdef g = h\n$$")
    assert msgs(text, touched=set()) == []
    assert len(msgs(text, touched={5})) == 1


def test_finding_points_at_the_div_opening():
    f = de.check_file("p.qmd", div("$$\nf = g = h\n$$").split("\n"), None)[0]
    assert (f.path, f.line) == ("p.qmd", 1)


# -- Definitions with no display equation (gha#2346) --

def bare(text: str, touched=None):
    return [f.message for f in de.check_prose_only("p.qmd", text.split("\n"), touched)]


def test_definition_in_words_only_is_pointed_out():
    out = bare(div("A **unit vector** is a vector of length one."))
    assert len(out) == 1 and "#def-a" in out[0] and "in words only" in out[0]


@pytest.mark.parametrize("math", [r"$\norm{\vx} = 1$", "$x$"])
def test_inline_math_is_not_a_display(math):
    out = bare(div(f"A **unit vector** has {math}."))
    assert len(out) == 1 and "only inside its sentences" in out[0]


@pytest.mark.parametrize("price", ["$5 or $6", "$5-$6", r"\$5, not \$6"])
def test_a_price_is_not_math(price):
    assert "in words only" in bare(div(f"A **fee** is {price}."))[0]


@pytest.mark.parametrize("display", [
    "$$\nf \\eqdef g\n$$", "$$f \\eqdef g$$ {#eq-f}", "> $$\n> f \\eqdef g\n> $$",
    "\\begin{align}\nf &= g\n\\end{align}", "\\begin{equation}\nf = g\n\\end{equation}",
    "\\begin{gather*}\nf = g\n\\end{gather*}", "\\ba\nf &= g\n\\ea",
    "::: {.callout-note}\n$$\nf = g\n$$\n:::"])
def test_any_display_satisfies_the_rule(display):
    assert bare(div("The **term** is\n\n" + display)) == []


@pytest.mark.parametrize("hidden", [
    "```\n$$\nf = g\n$$\n```", "<!--\n$$\nf = g\n$$\n-->"])
def test_a_display_the_reader_never_sees_does_not_count(hidden):
    assert len(bare(div("The **term** is f.\n\n" + hidden))) == 1


@pytest.mark.parametrize("code", [
    "```f``` is the code for it.", "````\n```\n````", "~~~\n```\n~~~", "```\n```r\n```"])
def test_code_before_the_display_does_not_hide_it(code):
    assert bare(div(f"The **term** is f.\n\n{code}\n\n$$\nf \\eqdef g\n$$")) == []


def test_an_include_may_hold_the_equation():
    assert bare(div("The **term** is f.\n\n{{< include _eq.qmd >}}")) == []


def test_prose_exemption_needs_a_reason():
    assert bare(div("<!-- def-prose-ok: a legal term -->\n**Privacy** is a right.")) == []
    for empty in ("<!-- def-prose-ok -->", "<!-- def-prose-ok: -->", "<!-- def-prose-ok:-->"):
        assert len(bare(div(empty + "\n**Privacy** is a right."))) == 1, empty


def test_other_exemptions_do_not_cover_a_missing_display():
    body = "<!-- def-equiv-ok: x --> <!-- def-lhs-ok: x -->\nThe **term** is f."
    assert len(bare(div(body))) == 1


def test_results_need_no_display_here():
    assert bare(div("Every f is g.", ident="thm-a")) == []


def test_touched_lines_reach_from_fence_to_fence():
    text = div("The **term** is f.")  # the div is lines 1 to 7
    assert bare(text, touched={8}) == []
    assert len(bare(text, touched={1})) == len(bare(text, touched={7})) == 1


def test_structural_findings_do_not_include_the_new_rule():
    assert msgs(div("The **term** is f.")) == []


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c",
                    "user.email=t", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


def run_main(monkeypatch, capsys, repo, **env):
    monkeypatch.chdir(repo)
    for k in ("DE_BASE_REF", "DE_GLOBS", "DE_PATHS_IGNORE", "DE_FAIL", "DE_WHOLE_TREE",
              "DE_PROSE_ONLY", "DE_CATEGORY", "DE_PR_BODY", "PR_BODY_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    code = de.main()
    return code, capsys.readouterr().out


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.qmd").write_text(
        div("The **term** is the colour of\n[f](old.qmd#def-f).", ident="def-old")
        + "\n" + "Filler.\n" * 5)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def test_warn_never_fails_and_fail_follows_the_fail_input(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div("The **term** is f."))
    git(repo, "add", ".")
    for env, code, level in [({}, 0, "warning"), ({"DE_PROSE_ONLY": "fail"}, 1, "error"),
                             ({"DE_PROSE_ONLY": "fail", "DE_FAIL": "false"}, 0, "warning")]:
        got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", **env)
        assert got == code and f"::{level} file=b.qmd,line=1::" in out, env
        assert "1 definition(s) with no display equation." in out
        assert "more than the defining equation" not in out and "a.qmd" not in out
    got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PROSE_ONLY="off")
    assert got == 0 and "::" not in out


def test_a_warning_does_not_hide_a_blocking_finding(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div("The **term** is f.") + div("$$\nf = g = h\n$$", "def-b"))
    git(repo, "add", ".")
    code, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD")
    assert code == 1 and "::warning file=b.qmd,line=1::" in out and "::error file=b.qmd,line=8::" in out


def test_moved_respelled_and_relinked_lines_do_not_count(repo, monkeypatch, capsys):
    text = (repo / "a.qmd").read_text()
    for new in (text.replace("colour", "color"), text.replace("old.qmd", "new.qmd")):
        assert new != text
        (repo / "a.qmd").write_text(new)
        assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD")[1].count("::") == 0
    (repo / "a.qmd").write_text("Filler.\n")
    (repo / "c.qmd").write_text(text)
    git(repo, "add", ".")
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD")[1].count("::") == 0
    (repo / "c.qmd").write_text(text.replace("colour", "shape"))
    assert "file=c.qmd,line=1::" in run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD")[1]


def test_an_unknown_value_is_an_error(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PROSE_ONLY="yes")
    assert code == 2 and "off, warn, fail" in out


def test_prose_only_default_agrees_in_script_action_and_workflow():
    root = Path(__file__).resolve().parents[2]
    for path in ("check-definition-equations/action.yml",
                 ".github/workflows/check-definition-equations.yml"):
        block = (root / path).read_text().split("prose-only:")[1]
        assert block.split("default: ")[1].startswith(f"'{de._DEFAULT_PROSE_ONLY}'"), path


# -- the category rule (gha#3185) ----------------------------------------------

def verb(body: str, touched=None):
    """The verb that the category rule names for a definition with this body, or None."""
    found = de.check_category("p.qmd", div(body).split("\n"), touched)
    return found[0].message.split('"')[1] if found else None


# Each sentence stood in a definition on mcs, dsc, lads, sds, lds or dds on 2026-12-29.
@pytest.mark.parametrize("body, expected", [
    ("A **membership table** for [sets](#def-set) $A$ has one row for each way", "has"),
    ("An **Euler diagram** of some [sets](#def-set) draws each set as a curve", "draws"),
    ("A **[proof by cases](https://e.org/a)** [@wiki], also called a **proof by\n"
     "exhaustion**, shows that a claim holds", "shows"),
    ("A **graph invariant** assigns a value $I(G)$ to each graph", "assigns"),
    ("A **directed graph**, or **digraph**, $G = (V, E)$ [@wiki] consists of\n\n- a set",
     "consists"),
    ("The **generalized cross-validation** (GCV) score replaces each entry", "replaces"),
    ("A [tensor](#def-tensor)'s **shape** lists the size of each dimension.", "lists"),
    ("The **softmax function** maps a vector to", "maps"),
    ("**Prediction** (which is also\ncalled **modeling**) [estimates](e.html) $y$.", "estimates"),
    ("The degree-$k$ **basis** has $k$ vectors.", "has"),
    ("Solving a recurrence by **iteration** finds a closed form.", "finds"),
    ("Let $x$ be a number. Its **rule** says so.", "says"),
])
def test_a_definition_that_says_what_the_term_does_is_flagged(body, expected):
    assert verb(body) == expected


@pytest.mark.parametrize("body", [
    "A **truth table** is a table that has one row for each case.",
    "A **graph** means a pair that contains two sets.",
    "A set is **countable** if a list holds each element.",
    "A function $f$ has a **limit** $L$, which gives its value.",
    "An event **occurs** if the outcome is in it.",
    "**Positivity** holds when each group has a treated person.",
    "The [decision problem](#def-decision-problem) **CLIQUE** asks:",
    "The word **range** has two meanings.",
    "A **contingency table** of the counts of two variables: it has rows.",
    "The **range** of the estimates of a mean.\n\nIt uses two numbers.",
    "The **union**\n\n$$A \\cup B \\text{ contains } A$$",
    "The **`has` operator** and `makes $x$`",
    "Some text that has no bold term.",
    "The **law** has two parts.\n<!-- def-category-ok: a statute, not an object -->",
])
def test_a_definition_that_names_a_category_or_a_property_passes(body):
    assert verb(body) is None


def test_the_category_exemption_needs_a_reason():
    assert verb("The **law** has two parts.\n<!-- def-category-ok: -->") == "has"


def test_the_category_rule_reads_only_the_defining_sentence():
    # Lines: 1 fence, 3 title, 5 the term, 6 the verb, 7 the rest, 9 fence.
    body = "The **law** of $x$\nhas two parts\nand a preamble."
    assert verb(body, touched={7}) is None
    assert verb(body, touched={5}) == verb(body, touched={6}) == "has"


def test_category_levels(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div("A **table** has rows:\n\n$$\nT \\eqdef r + 1\n$$"))
    git(repo, "add", ".")
    for env, code, level in [({}, 0, "warning"), ({"DE_CATEGORY": "fail"}, 1, "error"),
                             ({"DE_CATEGORY": "fail", "DE_FAIL": "false"}, 0, "warning")]:
        got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", **env)
        assert got == code and f"::{level} file=b.qmd,line=5::" in out, env
        assert "1 definition(s) with no category for the term." in out
        assert "display equation." not in out and "more than the defining" not in out
    got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_CATEGORY="off")
    assert got == 0 and "::" not in out
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_CATEGORY="yes")[0] == 2


def test_category_default_agrees_in_script_action_and_workflow():
    root = Path(__file__).resolve().parents[2]
    for path in ("check-definition-equations/action.yml",
                 ".github/workflows/check-definition-equations.yml"):
        block = (root / path).read_text().split("  category:")[1]
        assert block.split("default: ")[1].startswith(f"'{de._DEFAULT_CATEGORY}'"), path


# -- the second-name rule (gha#3348) -------------------------------------------

def second(math: str, extra: str = ""):
    """The symbol that the second-name rule reports for this display, or None."""
    text = div(f"The **term** is\n\n$$\n{math}\n$$\n{extra}")
    found = de.check_second_name("p.qmd", text.split("\n"), None)
    return found[0].message.split("$")[1] if found else None


# The first is from lds#4431.
@pytest.mark.parametrize("math, symbol", [
    (r"\Est{\balacc} \eqdef \Est{\TPR}_{\mathrm{macro}}.", r"\Est{\TPR}_{\mathrm{macro}}"),
    (r"\condE{Y}{x_k} \eqdef \mean_k", r"\mean_k"),
    (r"a \eqdef b", "b"),
    (r"a := {b}'_{ij}", "{b}'_{ij}"),
    (r"a \eqdef \hat b^{*}", r"\hat b^{*}"),
    (r"a \eqdef \hat{\matr{B}}", r"\hat{\matr{B}}"),
    (r"a \eqdef \param^{\text{adj}}", r"\param^{\text{adj}}"),
    (r"\text{precision} \eqdef p", "p"),         # the p in the word is not the symbol
    (r"a \eqdef \param^{(j)}", r"\param^{(j)}"),
    (r"\text{FDR} \eqdef \text{FDP}", r"\text{FDP}"),
    (r"\ba a &\eqdef b \tag{1} \ea", "b"),
    (r"a \eqdef b, \qquad c \eqdef \frac{1}{2}", "b"),
])
def test_a_right_side_that_is_one_symbol_is_flagged(math, symbol):
    assert second(math) == symbol


@pytest.mark.parametrize("math", [
    r"\fitted_i \eqdef \predvalf{x_i}",          # a macro or letter with an argument
    r"\hat{Y} \eqdef g(X)",
    r"\SE{\hparam} \eqdef \SD{\hparam}",
    r"m(X) \eqdef \mathbb{E}[X]",
    r"v(X) \eqdef \operatorname{Var}(X)",
    r"a \eqdef g\paren{x}",
    r"q(x) \eqdef c_{\clusterassignf{x}}",       # picks a value by a function
    r"P\paren{u + v} \eqdef u",                 # a value, already on the left
    r"a \eqdef \frac{b}{c}",
    r"a \eqdef \sumin b_i",
    r"a \eqdef b + c",
    r"a \eqdef -b",
    r"a \eqdef {b + c}",
    r"a \eqdef \hat{b + c}",
    r"a \eqdef \begin{cases} b, \quad & x \\ c, \quad & y \end{cases}",
    r"a \eqdef b^2",
    r"a \eqdef \matr{A}^\top",
    r"a \eqdef 0",
    r"a \eqdef \vec{0}",
    r"a \eqdef \emptyset",
    r"S \eqdef \mathbb{R}",
    r"S \eqdef \bbR",
    r"a \eqdef w \begin{cases} b \\ c \end{cases}",
    r"\text{FDR} + \text{FDP} \eqdef \text{FDP}",
    r"\text{start with } a = \frac{b}{c}",
    r"a \eqdef \text{the larger of } b \text{ and } c",
    r"a \eqdef \text{the first one}",
    r"a = b",                                    # does not say which side is defined
    r"a \eqdef b_{",
    r"a \eqdef \hat",
    r"a \eqdef",
    # From lds: the same display says what \est{a} is.
    r"\paren{\est{a}, \est{b}} = \argmin_{a, b} S(a, b), \qquad \est{f}(x) \eqdef \est{a}",
])
def test_a_right_side_that_is_an_expression_passes(math):
    assert second(math) is None


def test_deep_nesting_is_not_a_symbol():
    assert second(r"a \eqdef " + r"\hat{" * 5000 + "b" + "}" * 5000) is None


def test_a_symbol_that_the_definition_introduces_is_not_another_quantity():
    # From mcs: the prose says which number r is.
    rem = r"\remainderf{a}{n} \eqdef r"
    assert second(rem, r"where $r \in \set{0, 1}$ and $a = q n + r$.") is None
    assert second(rem, "where $r$ is known, and $n \\eqdef m$.") == "r"
    assert second(rem, "where $q n + rx = 1$.") is None
    assert second(r"a \eqdef \hat{b}", r"where $\hat { b } = 1$.") is None
    for name in (r"\rho", r"\nvar", r"\param"):  # the r in a macro's name is not the symbol
        assert second(rem, f"where ${name} = 1$.") == "r"
    assert second(r"a \eqdef \mean", r"where $\meanmat = 1$.") == r"\mean"
    assert second(rem, "```\n$r = 1$\n```\n<!-- $r = 1$ -->") == "r"


def test_the_second_name_exemption_needs_a_reason():
    assert second(r"a \eqdef b", "<!-- def-second-name-ok: shorthand -->") is None
    assert second(r"a \eqdef b", "<!-- def-second-name-ok: -->") == "b"


def test_the_second_name_message_says_what_to_write_for_an_estimator():
    lines = div("A\n\n$$\n\\Est{a} \\eqdef \\Est{b}\n$$").split("\n")
    found, = de.check_second_name("p.qmd", lines, None)
    assert "For an estimator, write what its strategy says" in found.message
    assert de.ESTIMATOR_RULE_URL in found.message


def test_the_second_name_rule_reads_only_touched_definitions():
    lines = div("A\n\n$$\na \\eqdef b\n$$").split("\n")
    assert de.check_second_name("p.qmd", lines, set()) == []
    assert [f.line for f in de.check_second_name("p.qmd", lines, {5})] == [1]


def test_second_name_levels(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div("A **count** is a number:\n\n$$\nT \\eqdef r\n$$"))
    git(repo, "add", ".")
    for env, code, level in [({}, 0, "warning"), ({"DE_SECOND_NAME": "fail"}, 1, "error"),
                             ({"DE_SECOND_NAME": "fail", "DE_FAIL": "false"}, 0, "warning")]:
        got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", **env)
        assert got == code and f"::{level} file=b.qmd,line=1::" in out, env
        assert "1 defining equation(s) with only another symbol on the right." in out
        assert "more than the defining" not in out
    got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_SECOND_NAME="off")
    assert got == 0 and "::" not in out
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_SECOND_NAME="yes")[0] == 2


def test_second_name_default_agrees_in_script_action_and_workflow():
    root = Path(__file__).resolve().parents[2]
    for path in ("check-definition-equations/action.yml",
                 ".github/workflows/check-definition-equations.yml"):
        block = (root / path).read_text().split("  second-name:")[1]
        assert block.split("default: ")[1].startswith(f"'{de._DEFAULT_SECOND_NAME}'"), path


def test_def_id_in_a_quoted_attribute_is_not_a_definition():
    body = "$$\na = b = c\n$$"
    quoted = f"::: {{#thm-a title=\"On #def-a\"}}\n\n{body}\n\n:::\n"
    assert msgs(quoted) == [] and msgs(div(body)) != []


def test_nested_environments_are_one_display():
    assert msgs(div("\\ba\n\\begin{aligned}\na &= b\n\\end{aligned}\n\\ea")) == []


def test_unclosed_fences_are_searched_once(monkeypatch):
    searches = []
    search = de.fence_end
    monkeypatch.setattr(de, "fence_end", lambda *args: searches.append(1) or search(*args))
    de.visible_lines(["```x"] * 50 + ["~~~ x"] * 50)
    assert len(searches) == 2


def test_tex_environments_are_read_as_displays():
    for name in ("equation", "equation*", "gather", "multline", "displaymath", "align"):
        shown = f"\\begin{{{name}}}\na = b = c\n\\end{{{name}}}"
        assert "chains equalities" in msgs(div(shown))[0], name
        assert msgs(div(shown.replace(" = c", ""))) == [], name


def test_an_environment_inside_equation_is_one_display():
    body = "\\begin{equation}\n\\begin{aligned}\na &= b\n\\end{aligned}\n\\end{equation}"
    assert de.displays(body) == ["\n\\begin{aligned}\na &= b\n\\end{aligned}\n"]


def test_a_definition_that_nothing_closes_is_read_to_the_end():
    assert msgs("::: {#def-a}\n\n$$\na = b = c\n$$\n\nMore.") != []


def test_a_fence_that_nothing_closes_hides_no_definition():
    chained = div("$$\na = b = c\n$$")
    assert msgs("```r\n\n" + chained) != []
    assert msgs("```r\n\n" + chained + "\n```\n") == []
    assert msgs("::: {#def-a}\n\n```r\n\n$$\na = b = c\n$$\n\n:::") != []


def test_a_commented_out_definition_is_skipped():
    chained = div("$$\na = b = c\n$$")
    assert msgs("<!--\n" + chained + "\n-->") == []
    assert msgs("<!--\n" + chained) != []


def table(cell: str, header: str = "Definition", extra: str = "a residual") -> str:
    return (f"| Name | {header} | Note |\n|:--|:-:|---|\n"
            f"| {extra} | {cell} | text |\n")


def test_table_definition_without_a_left_hand_side_is_flagged():
    for header in ("Definition", "**Definition**", "Formula"):
        out = msgs(table(r"$\fitted_i - \outvar_i$", header))
        assert len(out) == 1 and "no left-hand side" in out[0], header


def test_table_definition_with_a_left_hand_side_passes():
    assert msgs(table(r"$\prederri{i} = \fitted_i - \outvar_i$")) == []


def test_table_rule_reads_only_a_cell_that_is_one_formula():
    assert msgs(table(r"the difference $\fitted_i - \outvar_i$")) == []
    assert msgs(table(r"$\fitted_i - \outvar_i$", "Value")) == []


def test_table_row_that_shows_the_symbol_elsewhere_passes():
    assert msgs(table(r"$\fitted_i - \outvar_i$", extra=r"$\prederri{i}$")) == []


def test_table_row_exemption():
    row = table(r"$\fitted_i - \outvar_i$").replace("text |", "text <!-- def-lhs-ok: x --> |")
    assert msgs(row) == []


def test_table_pipe_inside_math_does_not_end_a_cell():
    assert len(msgs(table(r"$|a| - b$"))) == 1
    assert de.table_cells(r"| a \| b | $|x|$ | c |") == [r"a \| b", "$|x|$", "c"]


def test_table_rule_ends_with_the_table_and_reads_no_code():
    text = table("$a = b$") + "\nA line | with a pipe.\n"
    assert msgs(text) == []
    assert msgs("```\n" + table("$a - b$") + "```\n") == []


def test_table_rule_reads_only_touched_rows():
    text = table("$a - b$")
    assert msgs(text, {1}) == []
    assert len(msgs(text, {3})) == 1


def test_two_formula_columns_do_not_name_each_other():
    text = "| Definition | Formula |\n|---|---|\n| $a - b$ | $c - d$ |\n"
    assert len(msgs(text)) == 2


# -- an exemption that the description does not name (gha#3252) ------------------

EXEMPT = "A **term** is a g.\n\n$$\ng(x)\n$$\n\n<!-- def-lhs-ok: an example -->"


def test_an_unreported_exemption_fails(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div(EXEMPT))
    git(repo, "add", ".")
    for body, code in [("Adds a term.", 1), ("", 0), ("  \n", 0),
                       ("def-lhs-ok on #def-a: the display is an example.", 0)]:
        got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY=body)
        assert got == code and ("::error file=b.qmd,line=11::" in out) == bool(code), (body, out)
    got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD",
                        DE_PR_BODY="Adds a term.", DE_FAIL="false")
    assert got == 0 and "::warning file=b.qmd,line=11::" in out


def test_only_an_added_exemption_needs_a_mention(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div(EXEMPT))
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "exempt")
    (repo / "b.qmd").write_text(div(EXEMPT) + "\nMore.\n")
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY="x")[0] == 0
    (repo / "b.qmd").write_text("Filler.\n")
    (repo / "c.qmd").write_text(div(EXEMPT))
    git(repo, "add", ".")
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY="x")[0] == 0
    (repo / "d.qmd").write_text(div(EXEMPT))
    git(repo, "add", ".")
    got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY="x")
    assert got == 1 and "file=d.qmd" in out and "file=c.qmd" not in out


def test_the_comment_itself_is_no_mention(repo, monkeypatch, capsys):
    (repo / "b.qmd").write_text(div(EXEMPT))
    git(repo, "add", ".")
    for body in ("Adds a term. <!-- def-lhs-ok: an example -->", "Adds `<!--def-lhs-ok: x -->`.",
                 "<!-- adds\ndef-lhs-ok on #def-a -->", "Adds a term.\n<!-- def-lhs-ok: x",
                 "Adds a term. <!-- note\ndef-lhs-ok on #def-a"):
        got, _ = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY=body)
        assert got == 1, body
    for end in ("-->", "--!>"):
        got, _ = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD",
                          DE_PR_BODY=f"Adds `<!-- def-lhs-ok: x {end}`.\n`def-lhs-ok` on #def-a: x.")
        assert got == 0, end


def test_an_edit_beside_an_exemption_adds_none(repo, monkeypatch, capsys):
    row = table(r"$a - b$").replace("text |", "text <!-- def-lhs-ok: x --> |")
    (repo / "b.qmd").write_text(row)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "row")
    for new, code in [(row.replace("a residual", "an error"), 0),
                      (row.replace("def-lhs-ok: x", "def-lhs-ok: y"), 1)]:
        assert new != row
        (repo / "b.qmd").write_text(new)
        got, out = run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY="body")
        assert got == code, (new, out)
    (repo / "b.qmd").write_text(row + "\n" + row)
    git(repo, "commit", "-qam", "two identical rows")
    (repo / "b.qmd").write_text((row + "\n" + row).replace("a residual", "an error"))
    assert run_main(monkeypatch, capsys, repo, DE_BASE_REF="HEAD", DE_PR_BODY="body")[0] == 0


def test_a_comment_ends_at_either_closing_mark():
    for end in ("-->", "--!>"):
        assert de.lhs_comments(f"<!-- def-lhs-ok: x {end} | note |") == ["<!-- def-lhs-ok: x"]


def test_the_mention_rule_reads_divs_and_table_rows_only():
    comment = "<!-- def-lhs-ok: x -->"
    row = table(r"$a - b$").replace("text |", f"text {comment} |")
    for text, count in [(row, 1), (comment, 0), ("```\n" + row + "```\n", 0),
                        (div(comment), 1), (div("```\n" + comment + "\n```"), 1), (div("x").replace("\n", comment + "\n", 1), 0)]:
        lines = text.split("\n")
        found = de.check_unreported("p.qmd", lines, set(range(1, len(lines) + 1)), "body", de.Counter())
        assert len(found) == count, text


def test_the_body_reaches_the_script():
    root = Path(__file__).resolve().parents[2]
    assert "DE_PR_BODY: ${{ inputs.pr-body }}" in (
        root / "check-definition-equations/action.yml").read_text()
    workflow = (root / ".github/workflows/check-definition-equations.yml").read_text()
    assert "pr-body: ${{ github.event.pull_request.body }}" in workflow
    assert "PR_BODY_TOKEN: ${{ github.token }}" in workflow
