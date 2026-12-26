"""Unit tests for check-step-reasons.

Covers the display forms the check reads, what counts as a reason beside a
row, arithmetic on numbers, separate equations, continuation rows, the rule
for a derivation "from the definition", the allow comment and its required
reason, diff scoping with moved lines, the skip-not-fallback guard, and the
defaults the action, the reusable workflow and the script must agree on.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_step_reasons", _DIR / "check-step-reasons.py")
assert _spec is not None and _spec.loader is not None
csr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csr)


def display(*rows: str, before: str = "Text.", env: str = "aligned") -> str:
    body = " \\\\\n".join(rows)
    if env == "macro":
        return f"{before}\n\n$$\n\\ba\n{body}\n\\ea\n$$\n"
    return f"{before}\n\n$$\n\\begin{{{env}}}\n{body}\n\\end{{{env}}}\n$$\n"


def found(text: str):
    return csr.scan_file(text.split("\n"))


def flagged(text: str):
    return [f.line for f in found(text)]


GOOD = ("a &= b && \\text{(given)}", "&= c && \\text{(LOTUS)}", "&= d && \\text{(simplify)}")
BARE = ("a &= b && \\text{(given)}", "&= c", "&= d && \\text{(simplify)}")


# -- a row with no reason ---------------------------------------------------

@pytest.mark.parametrize("env", ["aligned", "align", "align*", "split", "macro"])
def test_a_bare_row_is_flagged_in_each_display(env):
    assert flagged(display(*GOOD, env=env)) == []
    assert flagged(display(*BARE, env=env)) == [6]


def test_every_bare_row_is_flagged_the_first_one_included():
    assert flagged(display("a &= b", "&\\le c", "&< d")) == [5, 6, 7]


@pytest.mark.parametrize("row", [
    "&= c && \\text{(LOTUS)}",
    "&= c && f \\text{ is even}",
    "&= c \\quad\\text{(LOTUS)}",
    "&= c \\qquad \\text{by symmetry}",
    "&= c \\text{(LOTUS)}",
    "&\\overset{(a)}{=} c",
    "&\\stackrel{\\text{iid}}{=} c",
    # the reason may stand on a line that carries the row on
    "&= c \\\\\n&\\qquad + d && \\text{(LOTUS)}",
])
def test_what_counts_as_a_reason(row):
    assert flagged(display(GOOD[0], row, GOOD[2])) == []


@pytest.mark.parametrize("rows", [
    # two steps are not a derivation
    ("a &= b", "&= c"),
    # separate equations, each with its own left side
    ("a &= 1", "b &= 2", "c &= 3"),
    # arithmetic, from numbers alone to numbers alone
    ("a &= \\tfrac{1}{2} \\cdot 2 + 1 && \\text{(values)}", "&= 1 + 1", "&= 2 \\text{ bits.}"),
    ("4 + 10 &= 2 \\cdot 2 + 2 \\cdot 5", "&= 2 \\cdot 7", "&= 14"),
    ("a &= `r x`/`r n` && \\text{(values)}", "&= `r x / n`", "&= 0.5"),
])
def test_what_is_not_flagged(rows):
    assert flagged(display(*rows)) == []


def test_a_step_from_a_symbol_to_a_number_needs_a_reason():
    rows = ("a &= \\mu + 1 && \\text{(given)}", "&= 3 + 1", "&= 4")
    assert flagged(display(*rows)) == [6]


def test_row_ends_and_cells_inside_a_block_do_not_split_the_display():
    matrix = "\\begin{bmatrix} x & y \\\\ z & w \\end{bmatrix}"
    rows = (f"a &= {matrix} && \\text{{(given)}}", f"&= {matrix}", "&= d && \\text{(simplify)}")
    assert flagged(display(*rows)) == [6]
    assert flagged(display(GOOD[0], "&= \\text{x & y \\\\ z}", GOOD[2])) == [6]


def test_fences_comments_and_definition_divs_are_not_read():
    bare = display(*BARE)
    assert flagged("```latex\n" + bare + "```\n") == []
    assert flagged("<!--\n" + bare + "-->\n") == []
    assert flagged("::: {#def-a}\n" + bare + ":::\n") == []
    assert flagged("::: {#thm-a}\n" + bare + ":::\n") == [7]


@pytest.mark.parametrize("relation", [
    "&\\ne", "&\\neq", "&\\to", "&\\mapsto", "&\\sim", "&\\subseteq", "&{}=", "&\\quad =",
    "&\\Longrightarrow", "&\\longrightarrow", "&\\leqslant", "&\\preceq", "&\\in",
])
def test_every_relation_starts_a_row(relation):
    assert flagged(display(GOOD[0], f"{relation} c", GOOD[2])) == [6]


def test_the_relation_may_stand_before_the_ampersand():
    assert flagged(display("a =& b && \\text{(given)}", "=& c", "=& d && \\text{(simplify)}")) == [6]


def test_a_display_that_holds_another_is_read_too():
    stacked = "a &= b && \\begin{aligned}[t] &\\text{(two} \\\\ &\\text{lines)} \\end{aligned}"
    assert flagged(display(stacked, "&= c", GOOD[2])) == [6]


def test_words_between_rows_do_not_end_the_chain():
    assert flagged(display(GOOD[0], "\\intertext{and so}\n&= c", GOOD[2])) == [6]


def test_an_inner_display_is_read():
    inner = "\\begin{split}\n" + " \\\\\n".join(BARE) + "\n\\end{split}"
    assert flagged(f"$$\n\\begin{{align}}\n{inner}\n\\end{{align}}\n$$\n") == [5]


def test_latex_comments_hold_no_reason_and_no_brace():
    assert flagged(display("a &= b && \\text{(given)} % {\n", "&= c % && x\n", GOOD[2])) == [7]
    assert flagged(display(GOOD[0], "% \\end{aligned}\n&= c", GOOD[2])) == [7]
    assert flagged(display('a &= `r format(1, "%d")` + b && \\text{(w)}', "&= c", GOOD[2])) == [6]
    assert flagged(display(GOOD[0], "&= 50\\% \\cdot c", GOOD[2])) == [6]


def test_a_display_named_in_a_code_span_opens_nothing():
    assert flagged(display(*BARE, before="Write `\\begin{aligned}` or `\\ba`.")) == [6]


# -- from the definition ----------------------------------------------------

LOTUS_FIRST = ("a &= \\sum_x x && \\text{(LOTUS)}", "&= b && \\text{(simplify)}")
OTHER_NAMES = ("a &\\eqdef m", "a &\\overset{\\text{def}}{=} m", "a &= m && \\text{(@def-mean)}")
DEFINED_FIRST = ("a &= m && \\text{(definition of the mean)}", *LOTUS_FIRST[1:])


@pytest.mark.parametrize("before", [
    "From the definition,",
    "By definition:",
    "The first part is above.\nThen, by the [definition of the mean](#def-mean),",
    "Applying the definitions of the two means gives",
])
def test_a_derivation_from_the_definition_starts_with_it(before):
    findings = found(display(*LOTUS_FIRST, before=before))
    assert len(findings) == 1 and "starts from a definition" in findings[0].message
    assert found(display(*DEFINED_FIRST, before=before)) == []
    lead_in = display(*LOTUS_FIRST, before=before).replace("$$\n\\begin", "$$\n\\Var{X}\n\\begin")
    assert len(found(lead_in)) == 1


@pytest.mark.parametrize("before", [
    "Text.",
    "This follows from the definition. Next, expand the sum:",
    "From the definition, $a$ is a sum.\n\nExpand it:",
    "By the definition of $H$, $y = Hz$, so",
])
def test_other_sentences_do_not_ask_for_the_definition(before):
    assert found(display(*LOTUS_FIRST, before=before)) == []


@pytest.mark.parametrize("first", OTHER_NAMES)
def test_other_ways_to_name_a_definition(first):
    assert flagged(display(first, *GOOD[1:])) == []
    assert found(display(first, LOTUS_FIRST[1], before="By definition,")) == []


def test_a_word_that_only_looks_like_definition_names_none():
    rows = ("a &= m && \\text{($A$ is positive definite)}", LOTUS_FIRST[1])
    assert len(found(display(*rows, before="By definition,"))) == 1


def test_a_first_row_is_reported_once():
    rows = ("a &= b", "&= c && \\text{(LOTUS)}", "&= d && \\text{(simplify)}")
    assert flagged(display(*rows, before="From the definition,")) == [5]


# -- "by definition" that names none ----------------------------------------

@pytest.mark.parametrize("text", [
    "By definition $G(0) = 0$, which is also $2 \\cdot 0$.",
    "Text here.\nThe determinant is $d_1$ by definition.\nMore text.",
    "It is $0$ by\nthe definition, as before.",
    "$$\na = b \\quad \\text{(by definition)}\n$$",
    "The [mean](expectation.qmd) is $m$. By definition, $a = m$.",
    "By definition,\n\n$$\na = b\n$$",
    "By definition,\n\n$$\n\\begin{aligned}\nf(x) &= x^2\n\\end{aligned}\n$$",
    "::: {#def-a}\nBy definition, $a = m$.\n:::",
    "## The mean {#def-b}\nBy definition, $a = m$.",
])
def test_by_definition_must_name_a_definition(text):
    findings = found(text)
    assert len(findings) == 1 and "which definition" in findings[0].message


@pytest.mark.parametrize("text", [
    "By the definition of the mean, $a = m$.",
    "It is $0$ by the definition\nof $G$.",
    "By definition, the [mean](#def-mean) is $m$.",
    "By definition (@mds:def-mean), $a = m$.",
    "By definition, @eq-mean gives $a = m$.",
    "> By definition, $a = m$.",
    "`by definition`",
    "## True by definition\n\nText.",
    "By the definition above, $a = m$.",
    "<!-- check-step-reasons: allow: @def-mean is above -->\n"
    "\\begin{align}\na &= b \\quad \\text{(by definition)}\n\\end{align}",
    "---\ntitle: True by definition\n---\n\nText.",
    "By definition, a loss, e.g. [squared error](#def-se), is $a$.",
    "<!-- check-step-reasons: allow: @def-mean is above -->\n$$\na = b \\quad \\text{(by definition)}\n$$",
    "<!-- check-step-reasons: allow: the sentence before names it -->\nBy definition, $a = m$.",
])
def test_a_named_definition_passes(text):
    assert found(text) == []


# -- the allow comment ------------------------------------------------------

@pytest.mark.parametrize("comment, lines", [
    ("<!-- check-step-reasons: allow: each step is in the exercise -->", []),
    ("<!-- check-step-reasons: allow: this holds for n > 1 -->", []),
    ("<!-- check-step-reasons: allow: -->", [6]),
    ("<!-- check-step-reasons: allow -->", [6]),
])
def test_the_allow_comment_needs_a_reason(comment, lines):
    assert flagged(display(*BARE, before=comment)) == lines


def test_the_allow_comment_may_share_the_line_that_opens_the_display():
    text = display(*BARE).replace("$$\n\\begin", "<!-- check-step-reasons: allow: shown -->$$\n\\begin")
    assert flagged(text) == []


def test_the_allow_comment_covers_a_display_with_no_dollar_signs():
    text = "<!-- check-step-reasons: allow: shown earlier -->\n\\begin{align}\n" \
        + " \\\\\n".join(BARE) + "\n\\end{align}\n"
    assert flagged(text) == []


@pytest.mark.parametrize("text", [
    "$$\nf(x) =\n\\begin{aligned}\nROWS\n\\end{aligned}\n$$\n",
    "\\[\n\\begin{aligned}\nROWS\n\\end{aligned}\n\\]\n",
    "\n::: {#eq-a}\n\n$$\n\\begin{aligned}\nROWS\n\\end{aligned}\n$$\n:::\n",
    "$$\\begin{aligned}\nROWS\n\\end{aligned}$$\n",
])
def test_the_allow_comment_covers_each_layout(text):
    text = text.replace("ROWS", " \\\\\n".join(BARE))
    assert len(flagged(text)) == 1
    assert flagged("<!-- check-step-reasons: allow: shown earlier -->\n" + text) == []
    assert len(flagged("<!-- check-step-reasons: allow: shown earlier -->\n\nWords.\n\n" + text)) == 1


# -- diff scoping -----------------------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv(f"CSR_{name}", raising=False)
    return tmp_path


def _write(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _commit(repo, name, text):
    _write(repo, name, text)
    _git(repo, "commit", "-q", "-m", "c")


def _run(base):
    return csr.run_check(base, csr.DEFAULT_GLOBS.split(), [], False)


DOC = display("a &= b", "&= c", "&= d")


def test_only_the_edited_row_is_reported(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC.replace("&= c", "&= c + 0") + "\nA new paragraph.\n")
    assert [(p, f.line) for p, f in _run("HEAD").findings] == [("old.qmd", 6)]


def test_a_sentence_added_before_an_old_display_is_reported(repo):
    _commit(repo, "old.qmd", display(*LOTUS_FIRST, before="Text."))
    _write(repo, "old.qmd", display(*LOTUS_FIRST, before="From the definition,"))
    assert len(_run("HEAD").findings) == 1


def test_an_untouched_or_moved_derivation_is_not_reported(repo):
    _commit(repo, "a.qmd", DOC)
    _write(repo, "a.qmd", DOC + "\nMore.\n")
    assert _run("HEAD").findings == []
    _write(repo, "a.qmd", "Intro.\n")
    _write(repo, "b.qmd", DOC)
    assert _run("HEAD").findings == []


@pytest.mark.parametrize("base", ["", "no-such-ref"])
def test_missing_base_skips_instead_of_scanning_the_tree(repo, base):
    _commit(repo, "old.qmd", DOC)
    assert _run(base).skipped


def test_whole_tree_honours_paths_ignore(repo):
    _commit(repo, "old.qmd", DOC)
    globs = csr.DEFAULT_GLOBS.split()
    assert len(csr.run_check("", globs, [], True).findings) == 3
    ignores = csr.diffscope.compile_ignores(["old.qmd"])
    assert csr.run_check("", globs, ignores, True).findings == []


def test_main_exit_codes(repo, monkeypatch, capsys):
    _commit(repo, "old.qmd", DOC)
    monkeypatch.setenv("CSR_WHOLE_TREE", "true")
    assert csr.main() == 0
    assert "::warning file=old.qmd,line=5::" in capsys.readouterr().out
    monkeypatch.setenv("CSR_FAIL", "true")
    assert csr.main() == 1
    assert "::error file=old.qmd,line=5::" in capsys.readouterr().out


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-step-reasons.yml").read_text(encoding="utf-8")
    assert csr._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: false" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert f"default: '{csr.DEFAULT_GLOBS}'" in action
    assert f"default: '{csr.DEFAULT_GLOBS}'" in workflow
    for name in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CSR_{name}" in action
