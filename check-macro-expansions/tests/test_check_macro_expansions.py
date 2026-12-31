r"""Unit tests for check-macro-expansions.

Covers what counts as a finding (math that spells out a macro's expansion), what
is not (the macro itself, a lone font wrapper, text outside math, a deliberate
derivation step marked as allowed), what is skipped (code fences and spans,
comments, front matter, the macro's own definition), the reading of the macros
file, the diff scoping, the missing-macros-file skip, and the defaults the
action, the reusable workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_macro_expansions", _DIR / "check-macro-expansions.py"
)
assert _spec is not None and _spec.loader is not None
cme = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cme)

MACROS = (
    "```{=tex}\n"
    "\\providecommand{\\sumin}{\\sum_{i=1}^n}\n"
    "\\providecommand{\\sumto}[2]{\\sum_{#1=1}^{#2}}\n"
    "\\providecommand{\\sqf}[1]{\\powf{#1}{2}}\n"
    "\\providecommand{\\powf}[2]{{\\paren{#1}}^{#2}}\n"
    "\\providecommand{\\prederrf}[1]{\\paren{#1 - \\newoutvar}}\n"
    "\\providecommand{\\qform}[2]{\\tp{#2} #1 #2}\n"
    "\\providecommand{\\bform}[3]{\\tp{#2} #1 #3}\n"
    "\\providecommand{\\soprod}[1]{#1 \\tp{#1}}\n"
    "\\providecommand{\\oprod}[2]{#1 \\tp{#2}}\n"
    "\\providecommand{\\tprod}[2]{\\tp{#1} #2}\n"
    "\\providecommand{\\ccprod}[2]{\\tp{#1} #2}\n"
    "\\providecommand{\\stprod}[1]{\\ccprod{#1}{#1}}\n"
    "\\providecommand{\\iterpoint}[2]{{{#1}^{(#2)}}}\n"
    "\\providecommand{\\modelfam}{\\mathcal{H}}\n"
    "\\providecommand{\\distop}[1]{\\operatorname{#1}}\n"
    "\\providecommand{\\ba}{\\begin{aligned}}\n"
    "\\providecommand{\\bfX}{\\mX}\n"
    "\\providecommand{\\hist}[2]{\\bar{#1}_{#2}}\n"
    "\\def\\Sumi{\\sumin}\n"
    "```\n"
)


def load(path, exclude):
    """The expansion table of a macros file."""
    bodies = cme.load_bodies(str(path))
    assert bodies is not None
    return cme.load_expansions(bodies, exclude)


# \\Noise and \\noise print one symbol, \\eps is another name of \\noise, and
# \\cd and \\dpr print an operator.
SYMBOLS = (
    "\\providecommand{\\noise}{\\varepsilon}\n"
    "\\providecommand{\\Noise}{{\\varepsilon}}\n"
    "\\providecommand{\\eps}{\\noise}\n"
    "\\def\\hNoise{\\hat\\Noise}\n"
    "\\def\\hnoise{\\hat{\\noise}}\n"
    "\\providecommand{\\Err}{E}\n"
    "\\def\\cd{\\cdot}\n"
    "\\def\\dpr{\\cdot}\n"
)


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    macros = tmp_path_factory.mktemp("m") / "macros.qmd"
    macros.write_text(MACROS)
    loaded = load(macros, set())
    return loaded


@pytest.mark.parametrize("math", [
    r"\sumto{k}{K} \derivf{}{\alpha} \paren{p_k^{\alpha} \, q_k^{1 - \alpha}}",
    r"\paren{p_k^{2}}",
    r"\paren{p_k^2 + 1}",
])
def test_a_power_inside_the_parentheses_is_not_powf(table, math):
    """gha#2967: the closing parenthesis must come before the power."""
    assert not [names for names, _ in cme.expansion_hits(math, table) if "powf" in names]


@pytest.mark.parametrize("math", [
    r"\paren{x}^2", r"\paren{x}^{2}", r"{\paren{x}}^{\alpha}", r"\paren{x_{1}}^{2}"])
def test_a_power_of_the_whole_parenthesis_is_powf(table, math):
    assert [names for names, _ in cme.expansion_hits(math, table) if "powf" in names]


def found(table, text: str):
    """{line number: names} for a document given as one string."""
    hits, _ = cme.scan_file(text.split("\n"), table)
    return {h.line: h.names for h in hits}


NESTED = (
    "\\def\\bbZ{\\mathbb{Z}}\n"
    "\\def\\nonnegints{{\\bbZ_{\\geq 0}}}\n"
    "\\def\\sumin{\\sum_{i=1}^n}\n"
    "\\def\\avgin{\\frac{1}{n}\\sumin}\n"
    "\\def\\avgsqin{\\frac{1}{n}\\avgin}\n"
    "\\def\\ub{\\underbrace}\n"
    "\\providecommand{\\ubf}[2]{\\ub{#1}_{#2}}\n"
    "\\def\\loop{\\loop + 1 + 2}\n"
    "\\def\\pair{\\bbZ\\sumin}\n"
)


@pytest.mark.parametrize("text, names", [
    # The issue's case, in both spellings (gha#2263).
    (r"$n \in \bbZ_{\geq 0}$", ("nonnegints",)),
    (r"$n \in \mathbb{Z}_{\geq 0}$", ("nonnegints",)),
    # Two rounds deep, and the longest match wins over the sum inside it.
    (r"$\frac{1}{n} \sum_{i=1}^n x_i$", ("avgin",)),
    (r"$\frac{1}{n} \frac{1}{n} \sum_{i=1}^n x_i$", ("avgsqin",)),
    # An alias of a command that takes its argument from the body around it.
    (r"$\underbrace{\vcoef}_{p}$", ("ubf",)),
])
def test_a_macro_nested_in_a_body_is_expanded(tmp_path, text, names):
    macros = tmp_path / "macros.qmd"
    macros.write_text(NESTED)
    assert found(load(macros, set()), text) == {1: names}


@pytest.mark.parametrize("text", [
    # The subscript belongs to what is under the brace, not to the brace.
    r"$\underbrace{\vu_i \vx}$",
    # A sequence of macros is matched as written, not with them expanded.
    r"$\mathbb{Z} \sum_{j=1}^n$",
])
def test_nested_expansion_leaves_other_math_alone(tmp_path, text):
    macros = tmp_path / "macros.qmd"
    macros.write_text(NESTED)
    assert found(load(macros, set()), text) == {}


SHORTHANDS = (
    "\\def\\diff{\\Delta}\n"
    "\\def\\vx{\\vec{x}}\n"
    "\\def\\vpredvar{\\vx}\n"
    "\\def\\diffvpredvar{\\diff\\vpredvar}\n"
    "\\providecommand{\\diffvx}{\\diff \\vx}\n"
    "\\def\\hatvx{\\hat\\vx}\n"
)


@pytest.mark.parametrize("text, names", [
    (r"$\diff \vpredvar$", ("diffvpredvar",)),
    (r"$\diff\vx = 1$", ("diffvx",)),
    (r"$\diff{\vx}$", ("diffvx",)),
    (r"$\tp{\diff \vx} \vb$", ("diffvx",)),
    (r"$\diff \vx_1$", ("diffvx",)),
])
def test_a_shorthand_for_a_sequence_of_macros_is_flagged(tmp_path, text, names):
    macros = tmp_path / "macros.qmd"
    macros.write_text(SHORTHANDS)
    assert found(load(macros, set()), text) == {1: names}


@pytest.mark.parametrize("text", [
    r"$\diffvx$",
    r"$\diff \vxs$",
    # The braces hold more than the second macro, or only the first.
    r"$\diff{\vx + \vb}$",
    r"$\tp{\diff} \vx$",
    r"$\vb_\diff \vx$",
    # An alias of one macro, and a sequence with a command of LaTeX's own.
    r"$\vx$",
    r"$\hat\vx$",
    r"\def\other{\diff\vx}",
])
def test_other_macros_side_by_side_pass(tmp_path, text):
    macros = tmp_path / "macros.qmd"
    macros.write_text(SHORTHANDS)
    assert found(load(macros, set()), text) == {}


# -- the macros file ---------------------------------------------------------

def test_expansions_keep_structured_bodies_only(table):
    names = {n for exp in table for n in exp.names}
    # structured bodies are kept
    assert {"sumin", "sumto", "prederrf", "qform", "hist"} <= names
    # transpose products are kept although their bodies are short
    assert {"soprod", "oprod", "tprod", "ccprod", "stprod"} <= names
    # a lone font wrapper, an environment opener and an alias are not
    assert not {"modelfam", "distop", "ba", "bfX", "Sumi", "sqf"} & names


def test_missing_macros_file_is_none(tmp_path):
    assert cme.load_bodies(str(tmp_path / "nope.qmd")) is None


def test_exclude_drops_a_macro(tmp_path):
    macros = tmp_path / "macros.qmd"
    macros.write_text(MACROS)
    loaded = load(macros, {"hist"})
    assert "hist" not in {n for exp in loaded for n in exp.names}


# -- findings ----------------------------------------------------------------

def test_flags_a_hand_written_sum(table):
    assert found(table, r"Take $\sum_{i=1}^n y_i$.") == {1: ("sumin", "sumto")}


def test_flags_with_braces_and_spaces(table):
    assert found(table, r"$\sum_{ i = 1 }^{ n } y_i$") == {1: ("sumin", "sumto")}


def test_wildcard_arguments_are_captured(table):
    assert found(table, r"$\sum_{j=1}^{N} z_j$") == {1: ("sumto",)}


def test_repeated_placeholder_must_match_itself(table):
    # \bform's three wildcards match a quadratic form too; \qform's repeated
    # #2 matches only when both sides are the same.
    assert found(table, r"$\tp{X} W X$") == {1: ("qform", "bform")}
    assert found(table, r"$\tp{X} W Z$") == {1: ("bform",)}


def test_flags_a_self_outer_product(table):
    assert found(table, r"$\vX \tp{\vX}$") == {1: ("soprod", "oprod")}


def test_flags_an_outer_product_of_a_braced_argument(table):
    text = r"$\paren{\vX - \vmu} \tp{\paren{\vX - \vmu}}$"
    assert found(table, text) == {1: ("soprod", "oprod")}


def test_flags_an_outer_product_of_two_vectors(table):
    assert found(table, r"$\va \tp{\vb}$") == {1: ("oprod",)}


def test_flags_a_transpose_product(table):
    assert found(table, r"$\tp{\va} \vX$") == {1: ("tprod", "ccprod")}


def test_flags_a_gram_matrix_through_the_macro_it_calls(table):
    assert found(table, r"$\tp{\mX} \mX$") == {1: ("tprod", "ccprod", "stprod")}


def test_an_outer_product_inside_an_expectation_is_flagged(table):
    # The pds#478 text that went unflagged before.
    assert found(table, r"$\E{\vX \tp{\vX}}$") == {1: ("soprod", "oprod")}
    text = r"$\paren{\Expp\vX} \tp{\paren{\Expp\vX}}$"
    assert found(table, text) == {1: ("soprod", "oprod")}


def test_the_inside_of_one_factor_is_not_a_product(table):
    assert found(table, r"$\mQ \matr{\Eigvals}\tp{\mQ}$") == {}


def test_two_transposes_are_not_an_outer_product(table):
    assert found(table, r"$\tp{\va} \tp{\vb}$") == {}


def test_a_scalar_or_text_is_not_a_product_factor(table):
    assert found(table, r"$2\tp{\vb}$") == {}
    assert found(table, r"$\mA^{-1}\tp{\mQ}$") == {1: ("oprod",)}
    # the last two factors of a longer product are not flagged alone
    assert found(table, r"$\mQ \mA^{-1}\tp{\mQ}$") == {}
    assert found(table, r"$\tp{\va} \text{, with } \vb$") == {}
    assert found(table, r"$\begin{bmatrix} \tp{\vone} \end{bmatrix}$") == {}
    assert found(table, r"$\tp{\mU} \begin{bmatrix} a \end{bmatrix}$") == {}


@pytest.mark.parametrize("math", [
    r"$\tp{\mA} \otimes \mB$",
    r"$\paren{\tp{\mA} \otimes \mB} \vx$",
    r"$\mA \otimes \tp{\mB}$",
    r"$\tp{\va} \in \reals$",
    r"$\tp{\va} \approx \vb$",
    r"$\cdots \tp{\va}$",
])
def test_an_operator_is_not_a_product_factor(table, math):
    assert found(table, math) == {}


def test_a_product_beside_an_operator_is_still_flagged(table):
    hits = found(table, r"$\mI \otimes \tp{\va} \vb$")
    assert any("ccprod" in names or "tprod" in names for names in hits.values())


def test_a_macro_that_starts_like_an_operator_is_still_a_factor(table):
    # "\in" is excluded and "\inputvec" is not.
    assert found(table, r"$\tp{\inputvec} \inputvecb$") != {}


def test_only_products_take_a_braced_argument(table):
    # \prederrf is \paren{#1 - \newoutvar}; its #1 stays narrow.
    assert found(table, r"$\paren{\E{Y} - \newoutvar}$") == {}


def test_a_lone_transpose_is_clean(table):
    # \vX is one argument; it is not split into \v and X.
    assert found(table, r"$\tp{\vX}$") == {}


def test_a_macro_written_as_its_call_is_still_matched(tmp_path):
    macros = tmp_path / "macros.qmd"
    macros.write_text(MACROS)
    loaded = load(macros, set())
    bodies = {exp.body for exp in loaded if "stprod" in exp.names}
    # Tokens drop braces; "\ccprod #1 #1" has three tokens and no \tp, so only
    # the expanded form is kept.
    assert bodies == {"\\tp #1 #1"}


def test_flags_the_prediction_error_chunk(table):
    assert found(table, r"$\paren{\predval - \newoutvar}$") == {1: ("prederrf",)}


def test_display_math_across_lines(table):
    text = "$$\n\\sum_{i=1}^n y_i\n$$"
    assert found(table, text) == {2: ("sumin", "sumto")}


def test_one_expression_is_reported_once_with_every_macro(table):
    hits, _ = cme.scan_file([r"$\sum_{i=1}^n$"], table)
    assert [h.names for h in hits] == [("sumin", "sumto")]


def test_message_names_the_macros(table):
    hits, _ = cme.scan_file([r"$\sum_{i=1}^n$"], table)
    message = cme.format_message(hits[0])
    assert "\\sumin" in message and "\\sumto" in message


# -- not findings ------------------------------------------------------------

def test_the_macro_itself_is_clean(table):
    assert found(table, r"$\sumin y_i$") == {}


def test_a_line_already_using_the_macro_is_not_flagged_for_it(table):
    # \sumin is used here, so only the other macro with this expansion remains.
    assert found(table, r"$\sumin y_i + \sum_{i=1}^n z_i$") == {1: ("sumto",)}


def test_a_macro_used_in_another_span_of_the_line_is_not_flagged(table):
    assert found(table, r"$\sumin y_i$ and $\sum_{i=1}^n z_i$") == {1: ("sumto",)}


def test_a_match_stays_inside_one_span(table):
    # gha#2145: the two spans together read as \qform.
    text = r"Multiply $\tp{\design} \vy$ with $\design$ held fixed."
    assert found(table, text) == {1: ("tprod", "ccprod")}
    assert found(table, r"$\tp{\vx} \mA \vx$") == {1: ("qform", "bform")}


def test_a_two_argument_macro_is_not_split(table):
    # gha#2047: \devof{a}{b} was read as \devof{a} times b.
    assert found(table, r"$-\tp{\design} \devof{\voutvar}{\vprob}$") == {}
    assert found(table, r"$\tp{\design} \matr{Q} \vy$") == {1: ("bform",)}


@pytest.mark.parametrize("index", ["t", r"\iter"])
def test_an_iteration_superscript_is_flagged(table, index):
    assert found(table, rf"$\vcoef^{{({index})}}$") == {1: ("iterpoint",)}


@pytest.mark.parametrize("text", [r"\matr{W}^{(1)}", r"\matr{W}^{(l)}"])
def test_a_layer_or_class_superscript_is_clean(table, text):
    # gha#2030: these index a layer or a class, not a step.
    assert found(table, f"${text}$") == {}


def test_a_lone_font_wrapper_is_clean(table):
    assert found(table, r"$\mathcal{H}$ and $\operatorname{rank}(A)$") == {}


def test_text_outside_math_is_clean(table):
    assert found(table, r"Write sum_{i=1}^n in words, or \sum_{i=1}^n.") == {}


def test_an_unrelated_sum_is_clean(table):
    assert found(table, r"$\sum_{k=0}^{K} a_k$") == {}


def test_a_longer_macro_name_is_not_a_match(table):
    assert found(table, r"$\sumx_{i=1}^n$") == {}


# -- opt-out and masking -----------------------------------------------------

def test_allow_comment_on_the_line(table):
    text = r"$\sum_{i=1}^n y_i$ <!-- check-macro-expansions: allow -->"
    assert found(table, text) == {}


def test_allow_comment_with_a_reason(table):
    text = r"$\sum_{i=1}^n y_i$ <!-- check-macro-expansions: allow: shows the definition -->"
    assert found(table, text) == {}


def test_allow_comment_on_the_previous_line(table):
    text = "<!-- check-macro-expansions: allow -->\n$\\sum_{i=1}^n y_i$"
    assert found(table, text) == {}


def test_code_fence_span_comment_and_front_matter_are_skipped(table):
    text = "\n".join([
        "---", r"title: $\sum_{i=1}^n$", "---",
        "```r", r"x <- '$\sum_{i=1}^n$'", "```",
        r"A span `$\sum_{i=1}^n$` and <!-- $\sum_{i=1}^n$ --> here.",
    ])
    assert found(table, text) == {}


def test_a_macro_definition_line_is_skipped(table):
    assert found(table, r"\providecommand{\sumjn}{\sum_{i=1}^n}") == {}


# -- diff scoping and the skip -----------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def bodies(tmp_path_factory):
    macros = tmp_path_factory.mktemp("b") / "macros.qmd"
    macros.write_text(MACROS + SYMBOLS)
    return cme.load_bodies(str(macros))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "old.qmd").write_text("$\\sum_{i=1}^n a_i$\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "pr")
    (tmp_path / "new.qmd").write_text("$\\sum_{i=1}^n b_i$\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "pr")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_diff_scope_reports_added_lines_only(repo, bodies):
    report = cme.run_check("main", ["*.qmd"], [], bodies, set(), False)
    assert not report.skipped
    assert [rel for rel, _ in report.findings] == ["new.qmd"]


def test_whole_tree_reports_everything(repo, bodies):
    report = cme.run_check("", ["*.qmd"], [], bodies, set(), True)
    assert sorted(rel for rel, _ in report.findings) == ["new.qmd", "old.qmd"]


def test_no_base_ref_skips_rather_than_scanning_everything(repo, bodies):
    report = cme.run_check("", ["*.qmd"], [], bodies, set(), False)
    assert report.skipped and not report.findings


def test_paths_ignore_exempts_a_file(repo, bodies):
    ignores = cme.diffscope.compile_ignores(["new.qmd"])
    report = cme.run_check("main", ["*.qmd"], ignores, bodies, set(), False)
    assert report.findings == []


# -- two indices in one script (gha#2996) ------------------------------------

@pytest.fixture
def indexed(tmp_path):
    path = tmp_path / "indexed.qmd"
    path.write_text("\\providecommand{\\genentb}[2]{{b_{#1 #2}}}\n"
                    "\\providecommand{\\errf}[2]{{\\operatorname{err}_{#1, #2}}}\n")
    return load(path, set())


@pytest.mark.parametrize("math", [
    r"b_k c_k", r"b_{k} c_k", r"b_{k} c_{k}", r"\frac{a_k d_k}{b_k c_k}",
    r"x_{b_k c_k}", r"\operatorname{err}_i, j",
    # one index: a macro with its argument (gha#3211)
    r"b_{\assignf{x}}", r"b_{ \assignf {\vecf{x}} }", r"b_{\assignf{x}{y}}",
    r"b_{\assignf{\vecf{\tilde{x}}}}",
])
def test_a_product_of_subscripted_letters_is_not_one_entry(indexed, math):
    assert cme.expansion_hits(math, indexed) == []


@pytest.mark.parametrize(("math", "name"), [
    (r"b_{i j}", "genentb"), (r"b_{ij}", "genentb"), (r"b_{ {i} {j} }", "genentb"),
    (r"x_{b_{i j}}", "genentb"), (r"c_k b_{k_1 j}", "genentb"),
    (r"b_{\rowidx \colidx}", "genentb"), (r"b_{{\rowidx}{\colidx}}", "genentb"),
    (r"b_{i {j}}", "genentb"),
    # one of the two indices is a macro with its argument
    (r"b_{\assignf{x} j}", "genentb"), (r"b_{j \assignf{x}}", "genentb"),
    (r"b_{{i}{j}}", "genentb"),
    (r"\operatorname{err}_{1, 2}", "errf"),
])
def test_two_indices_in_one_script_are_still_reported(indexed, math, name):
    assert [names for names, _ in cme.expansion_hits(math, indexed)] == [(name,)]


# -- an entry followed by a letter (gha#3215) --------------------------------

@pytest.mark.parametrize(("math", "texts"), [
    (r"b_{ij} x", ["b_{ij}"]), (r"b_{ij} x_j", ["b_{ij}"]), (r"b_{ij}x_j", ["b_{ij}"]),
    (r"b_{i j} \vx", ["b_{i j}"]), (r"b_{ij} b_{jk}", ["b_{ij}", "b_{jk}"]),
    (r"b_{ij} b_{jk} b_{kl}", ["b_{ij}", "b_{jk}", "b_{kl}"]),
    (r"x_{b_{ij} c}", ["b_{ij}"]), (r"b_{\rowidx j} x_j", [r"b_{\rowidx j}"]),
    (r"\operatorname{err}_{1, 2} x", [r"\operatorname{err}_{1, 2}"]),
    # the entry comes after a factor with one index, which the first match takes too
    (r"b_k b_{ij}", ["b_{ij}"]), (r"b_{k} b_{ij} x", ["b_{ij}"]),
    # no script holds two indices
    (r"b_{i} x", []), (r"b_{i} x_{jk}", []), (r"b_{\assignf{x}} y", []),
])
def test_an_entry_is_reported_whatever_follows_it(indexed, math, texts):
    assert [text for _, text in cme.expansion_hits(math, indexed)] == texts


# -- a match that stops inside a script (gha#3225) ---------------------------

@pytest.fixture
def scripted(tmp_path):
    path = tmp_path / "scripted.qmd"
    path.write_text("\\providecommand{\\invn}[1]{{#1^{-1}}}\n"
                    "\\providecommand{\\sumin}{\\sum_{i=1}^n}\n"
                    "\\providecommand{\\sumto}[2]{\\sum_{#1=1}^{#2}}\n"
                    "\\providecommand{\\sumterms}[2]{\\sum_{#1=2}^{#2} x_{#2}}\n"
                    "\\providecommand{\\testset}{\\mathcal{D}_{\\text{test}}}\n"
                    "\\providecommand{\\expcond}{\\E{Y \\mid X}}\n")
    return load(path, set())


@pytest.mark.parametrize("math", [
    r"x^{-1/2}", r"2^{-1/3}", r"x^{-1 / 2}", r"x^{-12}", r"x^{-1.5}", r"x^{-1 - k}",
    r"x^{{-1}/2}", r"y_{x^{-1/2}}", "x^{-1\n/2}",
    r"x^{-1/2",  # the display goes on in the next line
    r"\paren{x^{-1/2}} y",
    r"\mathcal{D}_{\text{test}, i}",  # a subscript that goes on
    r"\sum_{i=2}^{n} x_{n-1}",  # the last placeholder is n, from its first use
])
def test_a_script_that_goes_on_is_not_the_macro(scripted, math):
    assert cme.expansion_hits(math, scripted) == []


@pytest.mark.parametrize(("math", "expected"), [
    (r"x^{-1}", [(("invn",), r"x^{-1}")]),
    (r"x^{ -1 }/2", [(("invn",), r"x^{ -1 }")]),
    (r"x^{{-1}}", [(("invn",), r"x^{{-1}}")]),
    (r"\sum_{i=2}^{n} x_{n}", [(("sumterms",), r"\sum_{i=2}^{n} x_{n}")]),
    (r"x^{-1\,}", [(("invn",), r"x^{-1")]),  # only spacing follows
    (r"\mathcal{D}_{\text{test}}", [(("testset",), r"\mathcal{D}_{\text{test}}")]),
    (r"y_{x^{-1} + 2}", [(("invn",), r"x^{-1}")]),  # the outer script opens before the match
    (r"x^{-1/2} y^{-1}", [(("invn",), r"y^{-1}")]),  # the search goes on
    (r"\sum_{i=1}^{n}", [(("sumin", "sumto"), r"\sum_{i=1}^{n}")]),
    # a body that ends with a placeholder can take the longer argument
    (r"\sum_{i=1}^{n-1}", [(("sumto",), r"\sum_{i=1}^{n")]),
    # another kind of group that goes on still names the right macro
    (r"\E{Y \mid X=x}", [(("expcond",), r"\E{Y \mid X")]),
])
def test_a_script_that_closes_is_still_reported(scripted, math, expected):
    assert cme.expansion_hits(math, scripted) == expected


# -- an entry with more than two indices (gha#3228) --------------------------

@pytest.mark.parametrize("math", [
    r"b_{i_1 i_2 \cdots i_k}", r"b_{i_1 i_2 \ldots i_k}", r"b_{i_1 i_2 \dots i_k}",
    r"b_{ij,k}", r"b_{i j , k}", r"b_{{i}{j},k}",
    r"\operatorname{err}_{1, 2, 3}",
])
def test_a_third_index_is_not_the_macro(indexed, math):
    assert cme.expansion_hits(math, indexed) == []


@pytest.mark.parametrize(("math", "texts"), [
    (r"b_{ij+1}", ["b_{ij"]), (r"b_{i 2k}", ["b_{i 2k}"]),
    (r"b_{ij}, k", ["b_{ij}"]), (r"b_{ij} \cdots b_{kl}", ["b_{ij}", "b_{kl}"]),
    (r"b_{ij,k} b_{ij}", ["b_{ij}"]),  # the search goes on
    (r"x_{b_{ij}, k}", ["b_{ij}"]),  # the outer script opens before the match
])
def test_two_indices_are_still_an_entry(indexed, math, texts):
    assert [text for _, text in cme.expansion_hits(math, indexed)] == texts


# -- the quoted text (gha#3223) ----------------------------------------------

@pytest.mark.parametrize(("math", "quoted"), [
    (r"\sum_{i=1}^{n} y_i", r"\sum_{i=1}^{n}"),
    (r"\sum_{ i = 1 }^{ n } y_i", r"\sum_{ i = 1 }^{ n }"),
    # no group is left open at the last token
    (r"\sum_{i=1}^n y_i", r"\sum_{i=1}^n"),
    # the last brace closes a group that opened before the match
    (r"\frac{\sum_{i=1}^n}{n}", r"\sum_{i=1}^n"),
    (r"\frac{\sum_{i=1}^{n}}{n}", r"\sum_{i=1}^{n}"),
    # the brace before "^" closes a group that opened before the match
    (r"\frac{\text{\sum_{i=1}}^{n}}{n}", r"\sum_{i=1}}^{n}"),
])
def test_a_quotation_closes_the_groups_it_opens(table, math, quoted):
    assert [text for _, text in cme.expansion_hits(math, table)] == [quoted]


@pytest.mark.parametrize(("math", "start", "end", "quoted"), [
    (r"{\{ x} y", 1, 5, r"\{ x"),  # an escaped brace opens no group
    (r"{\\{x}} y", 0, 5, r"{\\{x}}"),  # a line break, then a brace that opens a group
    (r"a_{b_{i} } } y", 0, 7, r"a_{b_{i} }"),  # two groups, a third brace left out
    (r"a_{i j", 0, 6, r"a_{i j"),  # the group does not close in this math
])
def test_quoted_counts_only_real_groups(math, start, end, quoted):
    assert cme._quoted(math, start, end) == quoted


def test_an_index_used_before_the_script_does_not_hide_the_match(tmp_path):
    path = tmp_path / "again.qmd"
    path.write_text("\\providecommand{\\again}[2]{{#1 b_{#1 #2}}}\n")
    hits = cme.expansion_hits(r"i b_{i j}", load(path, set()))
    assert [names for names, _ in hits] == [("again",)]


# -- \genentd, in a file that names its matrix (gha#3211) --------------------

ENTRY_MACROS = (
    "\\providecommand{\\genent}[2]{{a_{#1 #2}}}\n"
    "\\providecommand{\\genentb}[2]{{b_{#1 #2}}}\n"
    "\\providecommand{\\genentd}[2]{{d_{#1 #2}}}\n"
    "\\def\\genmatd{\\matr{D}}\n"
    "\\def\\svdmid{\\matr{D}}\n"
    "\\def\\middle{\\svdmid}\n"
    "\\def\\dirmatrix{\\matr{E}}\n"
)


def entries(tmp_path, page, extra=""):
    """The macros that a page's lines are told to use, by line number."""
    path = tmp_path / "entries.qmd"
    path.write_text(ENTRY_MACROS + extra)
    bodies = cme.load_bodies(str(path))
    lines = page.splitlines()
    table = cme.for_file(cme.load_expansions(bodies, set()), lines,
                         cme.matrix_patterns(bodies))
    return [(f.line, f.names) for f in cme.scan_file(lines, table)[0]]


@pytest.mark.parametrize("page", [
    # the log-rank test's event counts, as rme writes them
    r"Let $d_{gi}$ be the number of events in group $g$ at time $t_i$.",
    # another matrix, a letter that is no matrix, a longer macro name
    "$\\matr{A}$\n$d_{ij}$", "$D$\n$d_{ij}$", "$\\svdmidx$\n$d_{ij}$",
    "$\\matr{Dx}$\n$d_{ij}$", "$\\dirmatrix$\n$d_{ij}$",
    # named outside math
    "<!-- $\\matr{D}$ -->\n$d_{ij}$", "`$\\matr{D}$`\n$d_{ij}$", "\\matr{D}\n$d_{ij}$",
])
def test_two_indices_are_no_matrix_entry_without_the_matrix(tmp_path, page):
    assert entries(tmp_path, page) == []


@pytest.mark.parametrize(("page", "expected"), [
    ("$\\matr{D}$\n$d_{ij}$", [(2, ("genentd",))]),
    ("$\\matr{ D }$\n$d_{ij}$", [(2, ("genentd",))]),
    ("$\\genmatd$\n$d_{ij}$", [(2, ("genentd",))]),
    # another macro for the same matrix, one step or two away
    ("$\\svdmid$\n$d_{ij}$", [(2, ("genentd",))]),
    ("$\\middle$\n$d_{ij}$", [(2, ("genentd",))]),
    # named after the entry, and inside a display
    ("$d_{ij}$\n\n$$\n\\inv{\\matr{D}}\n$$", [(1, ("genentd",))]),
    # the other entry macros need no named matrix
    ("$a_{ij} + b_{ij} + d_{ij}$", [(1, ("genent",)), (1, ("genentb",))]),
])
def test_a_matrix_entry_is_suggested_where_the_matrix_is_named(tmp_path, page, expected):
    assert entries(tmp_path, page) == expected


def test_another_macro_with_the_form_of_an_entry_is_still_suggested(tmp_path):
    extra = "\\providecommand{\\nevents}[2]{{d_{#1 #2}}}\n"
    assert entries(tmp_path, "$d_{gi}$", extra) == [(1, ("nevents",))]
    assert entries(tmp_path, "$\\matr{D} d_{gi}$", extra) == [(1, ("genentd", "nevents"))]


def test_no_suggestion_when_the_macros_file_defines_no_matrix(tmp_path):
    path = tmp_path / "entries.qmd"
    path.write_text("\\providecommand{\\genentd}[2]{{d_{#1 #2}}}\n")
    bodies = cme.load_bodies(str(path))
    table = cme.for_file(cme.load_expansions(bodies, set()), ["$\\matr{D}$"],
                         cme.matrix_patterns(bodies))
    assert table == []


def test_a_run_reads_the_whole_file_for_the_matrix(repo, tmp_path):
    """The matrix may be named on a line that the pull request does not change."""
    macros = tmp_path / "entries.txt"
    macros.write_text(ENTRY_MACROS)
    old = tmp_path / "old.qmd"
    old.write_text("$\\matr{D}$\n")
    _git(tmp_path, "commit", "-q", "-am", "name the matrix")
    _git(tmp_path, "branch", "-f", "main")
    old.write_text("$\\matr{D}$\n$d_{ij}$\n")
    (tmp_path / "new.qmd").write_text("$d_{gi}$\n")
    _git(tmp_path, "commit", "-q", "-am", "entry and count")
    report = cme.run_check("main", ["*.qmd"], [], cme.load_bodies(str(macros)), set(), False)
    assert [(rel, f.line, f.names) for rel, f in report.findings] == [
        ("old.qmd", 2, ("genentd",))]


# -- two macros that print one symbol (gha#3128) -----------------------------

def same(bodies, text, keep=None):
    """``{line: names}`` for the symbols that two macros print."""
    symbols = cme.shared_symbols(bodies, set())
    hits = cme.same_symbol_hits(text.splitlines(), symbols, bodies, keep)
    return {f.line: f.names for f in hits}


@pytest.mark.parametrize(("text", "expected"), [
    (r"$\Pr{\Noise \le \noise}$", {1: ("Noise", "noise")}),
    (r"$\Noise_1 - \noise_{1}$", {1: ("Noise", "noise")}),
    ("$$\n\\Noise\n\\le \\noise\n$$", {2: ("Noise", "noise")}),
    # an accent on one macro and the same accent on the other
    (r"$\hNoise + \hnoise$", {1: ("hNoise", "hnoise")}),
    # one finding for one symbol, however many times it is used
    (r"$\Noise + \noise + \Noise$", {1: ("Noise", "noise")}),
])
def test_two_macros_for_one_symbol_are_reported(bodies, text, expected):
    assert same(bodies, text) == expected


@pytest.mark.parametrize("text", [
    r"$\Noise$ and $\noise$",  # two expressions
    r"$\noise_1 - \noise_2$",  # one macro
    r"$\Noise - \noise_{\text{mach}}$",  # the subscript tells them apart
    r"$\noise + \eps$",  # two names of one macro
    r"$\noise + \hNoise$",  # the hat tells them apart
    r"$a \cd b \dpr c$",  # an operator is not an object
    r"$\noise + \Err$",
    r"`$\Noise \le \noise$`",
    "$\\Noise \\le \\noise$ <!-- check-macro-expansions: allow: a value of the noise -->",
    "```r\n$\\Noise \\le \\noise$\n```",
])
def test_what_is_not_one_symbol_for_two_macros(bodies, text):
    assert same(bodies, text) == {}


def test_a_changed_line_anywhere_in_the_display_counts(bodies):
    text = "$$\n\\Noise\n\\le \\noise\n+ 1\n$$"
    assert same(bodies, text, {3}) == {3: ("Noise", "noise")}
    assert same(bodies, text, {4}) == {}


def test_an_excluded_macro_is_not_paired(bodies):
    assert "noise" not in cme.shared_symbols(bodies, {"Noise", "eps"})


def test_run_check_reports_a_shared_symbol(repo, bodies):
    (repo / "same.qmd").write_text("$\\Pr{\\Noise \\le \\noise}$\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "same")
    report = cme.run_check("main", ["same.qmd"], [], bodies, set(), False)
    assert [f.same_symbol for _, f in report.findings] == [True]
    message = cme.format_message(report.findings[0][1])
    assert "\\Noise and \\noise print the same symbol (\\varepsilon)" in message


# -- \devof: a deviation, not any subtraction (gha#3208) ---------------------

DEVOF = "\\providecommand{\\devof}[2]{{\\paren{#1 - #2}}}\n"


@pytest.fixture
def with_devof(tmp_path):
    path = tmp_path / "devof.qmd"
    path.write_text(DEVOF + "\\providecommand{\\sumin}{\\sum_{i=1}^n}\n")
    return cme.load_bodies(str(path))


@pytest.mark.parametrize("math", [
    r"\paren{1 - \prob_i}", r"\paren{u - \outvar_i}", r"\paren{\vx - \vxs}",
    # a deviation too, but the form alone cannot show it
    r"\paren{\outvar_i - \mean_i}",
])
def test_a_subtraction_is_not_a_suggestion_for_devof(with_devof, math):
    assert cme.expansion_hits(math, cme.load_expansions(with_devof, set())) == []


def test_another_macro_with_the_form_of_devof_is_still_suggested(tmp_path):
    path = tmp_path / "two.qmd"
    path.write_text(DEVOF + "\\providecommand{\\gap}[2]{\\paren{#1 - #2}}\n")
    hits = cme.expansion_hits(r"\paren{a - b}", load(path, set()))
    assert [names for names, _ in hits] == [("gap",)]


@pytest.mark.parametrize(("text", "expected"), [
    (r"$\devof{1}{\prob_i}$", [(1, r"\devof{1}{\prob_i}", r"\paren{1 - \prob_i}")]),
    (r"$\devof { 1 } {p}$", [(1, r"\devof { 1 } {p}", r"\paren{1 - p}")]),
    (r"$\devof1{p}$", [(1, r"\devof1{p}", r"\paren{1 - p}")]),
    (r"$\devof{1}\prob_i$", [(1, r"\devof{1}\prob", r"\paren{1 - \prob}")]),
    (r"$\devof12$", [(1, r"\devof12", r"\paren{1 - 2}")]),
    (r"$\devof{1}$", [(1, r"\devof{1}", r"\paren{1 - ...}")]),
    (r"$\devof{1}\,p$", [(1, r"\devof{1}", r"\paren{1 - ...}")]),
    ("$$\n\\devof{1} % note\n{p}\n$$", [(2, r"\devof{1}", r"\paren{1 - ...}")]),
    # nested braces, and a call inside another macro
    (r"$\sqf{\devof{1}{\frac{a}{b}}}$", [(1, r"\devof{1}{\frac{a}{b}}", r"\paren{1 - \frac{a}{b}}")]),
    (r"$\devof{1}{p} \devof{1}{q}$", [(1, r"\devof{1}{p}", r"\paren{1 - p}"),
                                      (1, r"\devof{1}{q}", r"\paren{1 - q}")]),
    ("$$\na\n\\devof{1}\n{p}\n$$", [(3, r"\devof{1}", r"\paren{1 - ...}")]),
    ("$$\n\\devof{1}{p\n+ q}\n$$", [(2, r"\devof{1}", r"\paren{1 - ...}")]),
])
def test_a_complement_written_as_a_deviation_is_reported(text, expected):
    hits = cme.complement_hits(text.split("\n"))
    assert [(f.line, f.text, f.complement) for f in hits] == expected


@pytest.mark.parametrize("text", [
    r"$\devof{\outvar_i}{\mean_i}$",
    r"$\devof{40}{\smean{x}} + \devof{3.5}{3} + \devof{0}{\mean} + \devof{1.5}{\mean}$",
    r"$\devof{10}{\mean}$",
    r"$\devof{1 + a}{\mean}$",
    r"$\devof{a}{1}$",
    r"$\devoff{1}{p}$",
    r"$\paren{1 - p}$",
    r"\devof{1}{p}",
    r"`$\devof{1}{p}$`",
    r"\providecommand{\comp}[1]{$\devof{1}{#1}$}",
    "$\\devof{1}{p}$ <!-- check-macro-expansions: allow: 1 is an observed outcome -->",
])
def test_what_is_not_a_complement(text):
    assert cme.complement_hits(text.split("\n")) == []


def test_run_check_reports_a_changed_complement(repo, with_devof):
    (repo / "old.qmd").write_text("$\\sum_{i=1}^n a_i$\n\n$\\devof{1}{\\prob}$\n")
    _git(repo, "commit", "-q", "-am", "complement")
    report = cme.run_check("main", ["old.qmd"], [], with_devof, set(), False)
    assert [(rel, f.line) for rel, f in report.findings] == [("old.qmd", 3)]
    message = cme.format_message(report.findings[0][1])
    assert "\\devof{1}{\\prob} -> \\paren{1 - \\prob}: \\devof names a deviation" in message
    # an unchanged complement is not reported, and `exclude` turns the rule off
    _git(repo, "branch", "-f", "main")
    assert cme.run_check("main", ["old.qmd"], [], with_devof, set(), False).findings == []
    whole = cme.run_check("", ["old.qmd"], [], with_devof, {"devof"}, True)
    assert [f.names for _, f in whole.findings] == [("sumin",)]


def test_the_summary_counts_each_kind(repo, monkeypatch, capsys):
    (repo / "macros.qmd").write_text(MACROS + SYMBOLS + DEVOF)
    monkeypatch.setenv("CME_MACROS_FILE", "macros.qmd")
    monkeypatch.setenv("CME_WHOLE_TREE", "true")
    monkeypatch.setenv("CME_GLOBS", "old.qmd")
    (repo / "old.qmd").write_text(
        "$\\sum_{i=1}^n a_i$ $\\Noise + \\noise$ $\\devof{1}{p} \\devof{1}{q}$\n")
    assert cme.main() == 0
    assert ("1 expression(s) spell out a shared macro's expansion, 1 print one symbol for "
            "two macros, 2 write a complement with \\devof, and 0 write out a deviation."
            ) in capsys.readouterr().out
    (repo / "old.qmd").write_text("$a$\n")
    assert cme.main() == 0
    assert "no \\devof is a complement" in capsys.readouterr().out


# -- a deviation that is written out, beside a link that calls it one (gha#3309) --

DEVIATIONS = (DEVOF + "\\def\\devval{\\mathbbm{d}}\n\\def\\deviation{\\devval}\n"
              "\\def\\devn{\\deviation}\n\\def\\errsym{\\mathbbm{e}}\n"
              "\\providecommand{\\prederrf}[1]{{\\errsym\\paren{#1}}}\n"
              "\\def\\Noise{\\varepsilon}\n\\def\\truemean{\\mu}\n"
              "\\def\\llgaus{\\frac{\\devn^2}{2}}\n")
LINKED = "the [deviation](@pds:def-deviation-pop-mean) of $\\Outvar$"


@pytest.fixture
def deviations(tmp_path):
    path = tmp_path / "deviations.qmd"
    path.write_text(DEVIATIONS)
    return cme.load_bodies(str(path))


def _div(body, link=LINKED, opening="::: {#thm-variance}"):
    return f"{opening}\n{link}\n\n$$\n{body}\n$$\n:::".split("\n")


def _found(lines, bodies):
    return [(f.line, f.deviation) for f in cme.deviation_hits(lines, bodies)]


def test_a_squared_difference_beside_a_link_to_deviation_is_reported(deviations):
    lines = _div(r"\Expp\sqf{\Outvar - \truemeanf{\predvar}}")
    assert _found(lines, deviations) == [(5, r"\devof{\Outvar}{\truemeanf{\predvar}}^2")]


@pytest.mark.parametrize("math", [
    r"\sqf{a - b}", r"\paren{a - b}^2", r"\paren{a - b}^{2}", r"{\paren{a - b}}^2",
    r"(a - b)^2", r"\left(a - b\right)^2", r"\sum_i (a - b) ^ 2", r"2(a - b)^2",
    r"\Expp\sqf{a-b}", r"\frac{\sqf{a - b}}{n - 1}", "\\sqf{a\n- b}",
    # Another bracket, or a second one around the same difference.
    r"\sqf{\paren{a - b}}", r"\sqf{\sb{a - b}}", r"\sqf{((a - b))}", r"\sum_i\left(a - b\right)^2",
    r"\sqf{\left(a - b\right)}",
    r"\paren{\paren{a - b}}^2", r"((a - b))^2",
    r"\sb{a - b}^2", r"[a - b]^2", r"\left[a - b\right]^2",
    r"\big(a - b\big)^2", r"\Biggl[a - b\Biggr]^2",
    r"\sum(a - b)^2", r"2 \cdot(a - b)^2", r"2 \times[a - b]^2",
])
def test_each_form_of_a_squared_difference(deviations, math):
    assert _found(_div(math), deviations) == [(5, r"\devof{a}{b}^2")]


@pytest.mark.parametrize("math", [
    "a - b", r"\paren{a - b}", r"\paren{a - b}^3", r"\paren{a - b}^{2k}",
    r"\sqf{a}", r"\sqf{-a}", r"\sqf{a + b}", r"\sqf{a - b - c}", r"\sqf{a - b + c}",
    r"\sqf{a - 1}", r"\sqf{\Expp{a - b}}", r"\sqf{f(a - b)}", r"f(a - b)^2",
    r"\hat{f}(a - b)^2", r"\sqf{a - b", r"\sqf{a - }",
    # A complement, which \devof would misname.
    r"(1 - p)^2", r"\sqf{1 - \pi}", r"\sqf{\paren{1 - p}}",
    # An expectation of a difference, squared.
    r"\Expp[a - b]^2", r"\Expp\left[a - b\right]^2", r"\Expp\sb{a - b}^2",
    r"\sqf{(a - b)(c - d)}",
])
def test_what_is_not_a_squared_difference(deviations, math):
    assert _found(_div(math), deviations) == []


@pytest.mark.parametrize("math", [
    r"\devn^2 = \sqf{a - b}", r"\devof{a}{b}^2 + \sqf{a - b}", r"\prederrf{a} + \sqf{a - b}",
    r"\Noise^2 = \sqf{a - b}",
])
def test_a_div_with_a_macro_for_the_deviation_passes(deviations, math):
    assert _found(_div(math), deviations) == []


def test_a_macro_for_a_formula_that_uses_a_deviation_does_not_count(deviations):
    assert _found(_div(r"\llgaus = \sqf{a - b}"), deviations) == [(5, r"\devof{a}{b}^2")]


@pytest.mark.parametrize(("link", "count"), [
    ("a [deviation](#def-deviation)", 1),
    ("a [deviation](expectation.qmd#def-deviation)", 1),
    ("a deviation, @def-deviation", 1),
    ("a [deviation](@pds:def-deviation)", 1),
    ("a [standard deviation](@pds:def-standard-deviation)", 0),
    ("a [deviation](@pds:def-deviation-score)", 0),
    ("a deviation", 0),
    ("a <!-- [deviation](#def-deviation) --> value", 0),
    ("a `[deviation](#def-deviation)` value", 0),
])
def test_which_links_call_a_difference_a_deviation(deviations, link, count):
    assert len(_found(_div(r"\sqf{a - b}", link), deviations)) == count


def test_the_definition_of_a_deviation_does_not_link_itself(deviations):
    lines = _div(r"\sqf{a - b}", "no link", "::: {#def-deviation}")
    assert _found(lines, deviations) == []


def test_the_link_the_formula_and_the_macro_may_be_in_one_outermost_div(deviations):
    inner = ["::: {.proof}", r"$$\sqf{a - b}$$", ":::"]
    outer = ["::::: {#prp-x}", LINKED, *inner]
    assert _found([*outer, ":::::"], deviations) == [(4, r"\devof{a}{b}^2")]
    assert _found([*outer, r"$\devn$", ":::::"], deviations) == []
    # another div, before or after it, neither links for it nor uses a macro for it
    assert _found(["::: {.a}", LINKED, ":::", *inner], deviations) == []
    assert _found([*outer, ":::::", "::: {.a}", r"$\devn$", ":::"], deviations) == [
        (4, r"\devof{a}{b}^2")]


@pytest.mark.parametrize("marker", ["```", "~~~~"])
def test_a_div_fence_in_code_opens_no_div(deviations, marker):
    lines = [marker, "::: {.a}", marker, LINKED, r"$$\sqf{a - b}$$"]
    assert _found(lines, deviations) == []


def test_a_div_that_never_closes_goes_on_to_the_end(deviations):
    assert _found(["::: note", LINKED, r"$$\sqf{a - b}$$"], deviations) == [
        (3, r"\devof{a}{b}^2")]


def test_a_written_out_deviation_can_be_allowed(deviations):
    allowed = ("$$\\sqf{a - b}$$ "
               "<!-- check-macro-expansions: allow: b is another observation -->")
    assert _found(["::: note", LINKED, allowed, ":::"], deviations) == []


def test_a_macros_file_without_devof_turns_the_rule_off(deviations):
    bodies = {name: body for name, body in deviations.items() if name != "devof"}
    assert _found(_div(r"\sqf{a - b}"), bodies) == []


def test_run_check_reports_a_changed_deviation(repo, deviations):
    (repo / "old.qmd").write_text("\n".join(_div(r"\sqf{a - b}")) + "\n")
    _git(repo, "commit", "-q", "-am", "deviation")
    report = cme.run_check("main", ["old.qmd"], [], deviations, set(), False)
    assert [(rel, f.line) for rel, f in report.findings] == [("old.qmd", 5)]
    message = cme.format_message(report.findings[0][1])
    assert "a - b is squared in a div that links the definition of a deviation" in message
    assert "write \\devof{a}{b}^2, or a symbol for the deviation such as \\devn" in message
    _git(repo, "branch", "-f", "main")
    assert cme.run_check("main", ["old.qmd"], [], deviations, set(), False).findings == []
    assert cme.run_check("", ["old.qmd"], [], deviations, {"devof"}, True).findings == []


# -- the defaults must agree -------------------------------------------------

def _inputs(path: Path) -> str:
    return path.read_text()


def test_action_and_script_agree_on_defaults():
    action = _inputs(_DIR / "action.yml")
    assert "latex-macros/macros.qmd" in action
    assert cme.DEFAULT_MACROS_FILE == "latex-macros/macros.qmd"
    fail_input = action.split("\n  fail:\n", 1)[1].split("\nruns:", 1)[0]
    assert fail_input.rstrip().endswith("default: 'false'")
    assert cme._DEFAULT_FAIL is False
    for var in ("CME_BASE_REF", "CME_WHOLE_TREE", "CME_MACROS_FILE", "CME_GLOBS",
                "CME_PATHS_IGNORE", "CME_EXCLUDE", "CME_FAIL"):
        assert var in action
