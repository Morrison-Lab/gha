r"""Unit tests for check-prose-math-relations.

Covers what counts as a finding (a relation phrase in the sentence that runs
into a display, or in a result div's title, with none of its symbols in the
math), what passes (the symbol shown, a negated, counting or completed
phrase, a bold term, a difference, a display with no relation, a paragraph
that ends its sentence), the relation macros read from the macros file, what
is skipped (code, comments, front matter, the allow comment, which needs a
reason), the diff scoping, and the defaults the script, the action and the
reusable workflow must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_prose_math_relations", _DIR / "check-prose-math-relations.py"
)
assert _spec is not None and _spec.loader is not None
cpmr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpmr)


def found(text: str, macros=None):
    """[(line, relation, phrase)] for a document given as one string."""
    hits, _ = cpmr.scan_file(text.split("\n"), macros)
    return [(h.line, h.relation, h.phrase) for h in hits]


def doc(sentence: str, display: str) -> str:
    return f"{sentence}\n\n$$\n{display}\n$$\n"


# The lds instance Ezra asked about (2026-12-02), reduced.
BAYES = doc(r"Then the posterior of class $k$ is proportional to its prior $\pi_k$"
            r" times its class density $f_k(\vx)$:",
            r"\Pr[Y = k \mid \vX = \vx] = \frac{\pi_k f_k(\vx)}{\sum_l \pi_l f_l(\vx)},")


# -- what is flagged ---------------------------------------------------------

def test_the_bayes_rule_instance_is_flagged():
    assert found(BAYES) == [(3, "proportional", "proportional to")]


@pytest.mark.parametrize("sentence, display, relation", [
    ("The error is approximately", "e = 0.31", "approximately"),
    ("The loss is at most", "L(\\theta) = 3", "inequality"),
    ("The risk is no greater than", "R = c", "inequality"),
    ("The bias is less than", "b \\le 1", "strict inequality"),
    ("Each weight exceeds the next:", "w_j \\ge w_{j+1}", "strict inequality"),
    ("The estimate equals", "\\hat\\theta \\approx 0.4", "equals"),
    ("The odds are proportional to the weight:", "o = 2w", "proportional"),
])
def test_mismatch_is_flagged(sentence, display, relation):
    assert [r for _, r, _ in found(doc(sentence, display))] == [relation]


def test_display_opened_on_the_sentence_line_is_read():
    assert len(found("The loss is approximately $$L = 0.2$$")) == 1


def test_a_result_title_is_checked_against_the_div_math():
    text = ("::: {#thm-x}\n#### The posterior is proportional to the prior\n\n"
            "It is\n\n$$p = \\frac{a}{b}$$\n\n:::\n")
    assert found(text) == [(2, "title", "proportional to")]


def test_a_title_attribute_is_checked_too():
    text = ('::: {#lem-x title="The bias is at most the variance"}\n'
            "It reads\n\n$$b = c$$\n\n:::\n")
    assert [r for _, r, _ in found(text)] == ["title"]


def test_a_title_saying_equals_over_an_approximation_is_flagged():
    text = ("::: {#prp-x}\n#### The error equals the bias\n\n"
            "It reads\n\n$$e \\approx b$$\n\n:::\n")
    assert found(text) == [(2, "title", "equals")]


def test_a_title_over_math_with_no_relation_passes():
    text = ("::: {#def-x}\n#### A bound at most the variance\n\n"
            "It is\n\n$$\\frac{a}{b}$$\n\n:::\n")
    assert found(text) == []


# -- what passes -------------------------------------------------------------

@pytest.mark.parametrize("sentence, display", [
    ("The posterior is proportional to the prior times the likelihood:",
     "p(\\theta \\mid x) \\propto p(\\theta) L(\\theta)"),
    ("The error is approximately", "e \\approx 0.31"),
    ("The loss is at most", "L \\le 3"),
    ("The loss is at least", "L > 0"),
    ("Each term is at least as large as the one before it:", "a_n \\le a_{n+1}"),
    ("The bias is less than", "b < 1"),
    ("The estimate equals", "\\hat\\theta = 0.4"),
])
def test_matching_symbol_passes(sentence, display):
    assert found(doc(sentence, display)) == []


@pytest.mark.parametrize("sentence", [
    "The loss is not proportional to the weight:",
    "The risk is never less than",
    "There are at least two classes, and the fit is",
    "A polynomial of degree at most $d$ is",
    "A worker earning more than \\$250,000 has",
    "Each term is at most $M$, so",
    "If the count is proportional to the dose, then the rate is",
    "The **at least as flexible** procedure has",
    "The amount by which the loss exceeds the bound is",
    "Its error is larger than the fit's by",
])
def test_phrase_that_does_not_describe_the_display_passes(sentence):
    assert found(doc(sentence, "y = x")) == []


def test_the_sentence_math_can_show_the_symbol():
    assert found(doc("Here $a \\propto b$, and the rate is proportional to it:",
                     "r = 2b")) == []


def test_display_with_no_relation_passes():
    # The relation is the prose's: "is at most $$ bound $$".
    assert found(doc("Every eigenvalue is at most", "\\tfrac{1}{4} \\lambda_{\\max}.")) == []


def test_paragraph_that_ends_its_sentence_passes():
    assert found(doc("The posterior is proportional to the prior.", "p = q")) == []


def test_only_the_last_sentence_counts():
    assert found(doc("The rate is proportional to the dose. The total is",
                     "T = 3")) == []


def test_heading_or_div_fence_before_the_display_is_no_sentence():
    assert found("## Approximately normal\n\n$$y = x$$\n") == []
    assert found("::: {.callout}\n$$y = x$$\n:::\n") == []


# -- relation macros ---------------------------------------------------------

MACROS = r"""
\def\eqdef{\stackrel{\text{def}}{=}}
\providecommand{\eqby}[1]{\overset{#1}{=}}
\def\dsim{\ \dot{\sim} \ }
\def\siid{\ \sim_{\iid}\ }
\def\simiid{\siid}
\def\~{\approx}
\def\nonnegints{{\bbZ_{\geq 0}}}
\def\cossim{\operatorname{cossim}}
"""


def test_relation_macros_are_read(tmp_path):
    path = tmp_path / "macros.qmd"
    path.write_text(MACROS)
    assert cpmr.relation_macros(str(path)) == {
        "\\eqdef": "=", "\\eqby": "=", "\\dsim": "\\sim", "\\siid": "\\sim",
        "\\simiid": "\\sim", "\\~": "\\approx"}


def test_missing_macros_file_reads_none(tmp_path):
    assert cpmr.relation_macros(str(tmp_path / "nope.qmd")) == {}


def test_a_relation_macro_shows_its_relation():
    # Unexpanded, \~ is no relation, so the display states none and passes;
    # expanded, it is an approximation that "equals" misnames.
    text = doc("The error equals", "e \\~ 0.3")
    assert found(text) == []
    assert [r for _, r, _ in found(text, {"\\~": "\\approx"})] == ["equals"]
    assert found(doc("So $Z^2$ is approximately chi-square:", "Z^2 \\dsim \\chi^2_1"),
                 {"\\dsim": "\\sim"}) == []


def test_a_macro_name_is_not_read_inside_a_longer_one():
    assert cpmr.expand_relations("\\dsimx + \\dsim", {"\\dsim": "\\sim"}) \
        == "\\dsimx +  \\sim "


# -- what is skipped ---------------------------------------------------------

def test_code_comments_and_front_matter_are_skipped():
    fenced = "```\n" + BAYES + "```\n"
    assert found(fenced) == []
    assert found("<!--\n" + BAYES + "-->\n") == []
    assert found("---\ntitle: x\n---\n" + BAYES)[0][0] == 6


def test_allow_comment_on_the_sentence_or_display():
    allow = "<!-- check-prose-math-relations: allow: the rule's counterexample -->"
    assert found(allow + "\n" + BAYES) == []
    assert found(BAYES.replace("$$\n\\Pr", "$$ " + allow + "\n\\Pr")) == []


def test_allow_comment_needs_a_reason():
    assert len(found("<!-- check-prose-math-relations: allow -->\n" + BAYES)) == 1


# -- diff scoping ------------------------------------------------------------

def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@example.com", *args],  # phi-allow
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text(BAYES + "\nPlain line.\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(base_ref="HEAD", whole_tree=False):
    return cpmr.run_check(base_ref, ["*.qmd"], cpmr.diffscope.compile_ignores([]),
                          whole_tree)


NEW = doc("The loss is approximately", "L = 0.2")


def test_existing_finding_in_an_untouched_line_is_not_reported(repo):
    (repo / "page.qmd").write_text(BAYES + "\nPlain line.\nNew line.\n")
    report = _run()
    assert report.findings == [] and not report.skipped


def test_added_finding_is_reported(repo):
    (repo / "page.qmd").write_text(BAYES + "\nPlain line.\n\n" + NEW)
    assert [f.relation for _, f in _run().findings] == ["approximately"]


def test_an_edit_to_the_sentence_alone_puts_the_display_in_scope(repo):
    edited = BAYES.replace("Then the posterior", "Then the posterior probability")
    (repo / "page.qmd").write_text(edited + "\nPlain line.\n")
    assert [f.relation for _, f in _run().findings] == ["proportional"]


def test_moved_lines_are_not_new(repo):
    (repo / "page.qmd").write_text("Plain line.\n\n" + BAYES)
    assert _run().findings == []


def test_whole_tree_reports_the_existing_finding(repo):
    assert [f.line for _, f in _run(whole_tree=True).findings] == [3]


def test_no_base_ref_skips_instead_of_scanning(repo):
    assert _run(base_ref="").skipped


def test_unresolvable_base_ref_skips(repo):
    assert _run(base_ref="no-such-ref").skipped


# -- main() ------------------------------------------------------------------

def test_main_warns_by_default(repo, monkeypatch, capsys):
    (repo / "page.qmd").write_text(NEW)
    monkeypatch.setenv("CPMR_BASE_REF", "HEAD")
    monkeypatch.delenv("CPMR_FAIL", raising=False)
    assert cpmr.main() == 0
    assert "::warning file=page.qmd,line=3::" in capsys.readouterr().out


def test_main_blocks_when_fail_is_true(repo, monkeypatch, capsys):
    (repo / "page.qmd").write_text(NEW)
    monkeypatch.setenv("CPMR_BASE_REF", "HEAD")
    monkeypatch.setenv("CPMR_FAIL", "true")
    assert cpmr.main() == 1
    assert "::error file=page.qmd,line=3::" in capsys.readouterr().out


def test_main_reads_the_macros_file(repo, monkeypatch, capsys):
    (repo / "macros.qmd").write_text(MACROS)
    (repo / "page.qmd").write_text(doc("So $Z$ is approximately normal:", "Z \\dsim N"))
    monkeypatch.setenv("CPMR_BASE_REF", "HEAD")
    monkeypatch.setenv("CPMR_MACROS_FILE", "macros.qmd")
    assert cpmr.main() == 0
    assert "No prose-math relation mismatches." in capsys.readouterr().out


def test_main_skips_without_a_base(repo, monkeypatch):
    (repo / "page.qmd").write_text(NEW)
    monkeypatch.delenv("CPMR_BASE_REF", raising=False)
    assert cpmr.main() == 0


# -- defaults declared in three places ---------------------------------------

def _default(path: Path, name: str) -> str:
    """The ``default:`` of input ``name`` in an action or workflow file."""
    lines = path.read_text().split("\n")
    for number, line in enumerate(lines):
        if re.fullmatch(rf"\s+{re.escape(name)}:\s*", line):
            for follow in lines[number + 1:number + 12]:
                found_default = re.match(r"\s+default:\s*(.*)", follow)
                if found_default:
                    return found_default.group(1).strip().strip("'\"")
    raise AssertionError(f"no default for {name} in {path}")


_ROOT = _DIR.parent
_FILES = [_DIR / "action.yml",
          _ROOT / ".github" / "workflows" / "check-prose-math-relations.yml"]


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.name)
def test_defaults_agree_with_the_script(path):
    assert _default(path, "globs") == cpmr.DEFAULT_GLOBS
    assert _default(path, "fail") == str(cpmr._DEFAULT_FAIL).lower()
    assert _default(path, "macros-file") == cpmr.DEFAULT_MACROS_FILE
