r"""Unit tests for check-citation-placement.

Covers what counts as a finding (a citation after a bold or italic term in a
#def- div, followed by more of the same sentence), what is not (a citation
that ends its sentence, one after a copula, a crossref, a link or span, a div
of another kind), what is skipped (code, math, comments, headings, front
matter, the allow comment), the diff scope (the term's or the citation's line
added), main()'s exit codes under the CCP_ prefix, and the defaults the
action, the reusable workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_citation_placement", _DIR / "check-citation-placement.py"
)
assert _spec is not None and _spec.loader is not None
ccp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ccp)


def in_def(body: str, attrs: str = "#def-x") -> str:
    return f":::{{{attrs}}}\n#### Title\n\n{body}\n\n:::\n"


def found(text: str, prefixes=("def",)):
    """{citation line: (term, cite)} for a document given as one string."""
    return {f.line: (f.term, f.cite) for f in ccp.scan(text.split("\n"), prefixes)}


# -- findings ----------------------------------------------------------------

def test_lads16_shape_across_line_breaks():
    # Morrison-Lab/lads#16: the term, the citation and the rest on three lines.
    text = in_def("A **unit vector**\n[@wikipedia_unit_vector]\n"
                  "is a vector whose Euclidean norm is $1$.")
    assert found(text) == {5: ("**unit vector**", "[@wikipedia_unit_vector]")}


def test_mcs242_shape_with_words_of_the_defined_phrase():
    # Morrison-Lab/mcs#242: more of the defined phrase before the citation.
    text = in_def("an **operation** on $S$ with $k$ inputs\n"
                  "[@wikipedia_operation_mathematics]\nis a function.")
    assert found(text) == {
        5: ("**operation**", "[@wikipedia_operation_mathematics]")}


def test_term_line_is_reported_with_the_finding():
    text = in_def("A **unit vector**\n[@k]\nis a vector.")
    (hit,) = ccp.scan(text.split("\n"), ["def"])
    assert (hit.term_line, hit.line) == (4, 5)


@pytest.mark.parametrize("body, term", [
    ("A **term** [@k] is a thing.", "**term**"),
    ("A __term__ [@k] is a thing.", "__term__"),
    ("A *term* [@k] is a thing.", "*term*"),
    ("A _term_ [@k] is a thing.", "_term_"),
    ("A **term** [@k, p. 3] is a thing.", "**term**"),
    ("A **term** [-@k] is a thing.", "**term**"),
    ("A **term** [@a; @b] is a thing.", "**term**"),
    # Pandoc lets a citation key start with a digit.
    ("A **term** [@2019ncov] is a thing.", "**term**"),
    ("A **[term](https://en.wiktionary.org/wiki/term)** [@k] is a thing.",
     "**[term](https://en.wiktionary.org/wiki/term)**"),
    ("A **proof by cases** [@k], also called a **proof by exhaustion**, is x.",
     "**proof by cases**"),
    ("$f$ is **odd** [@k] if $f(-x) = -f(x)$.", "**odd**"),
    # A second defined term, not an alias: the verb follows its citation.
    ("A **norm** is a length. A **unit vector** [@k] is x.", "**unit vector**"),
    # A bold alias with words before its citation, and an italic one.
    ("A **term**, or **alias** in one book [@k], is x.", "**alias**"),
    ("A **term**, or *alias* [@k], is x.", "*alias*"),
])
def test_flagged_forms(body, term):
    hits = found(in_def(body))
    assert [t for t, _ in hits.values()] == [term]


def test_math_holding_a_star_does_not_open_a_term():
    text = in_def("The map $a*b$ and $c*d$ [@k] is x.")
    assert found(text) == {}


def test_a_div_without_an_id_inside_a_definition_counts():
    text = ":::{#def-x}\n::: {.callout-note}\nA **t** [@k] is x.\n:::\n:::\n"
    assert list(found(text)) == [3]


def test_prefixes_widen_the_divs_read():
    text = in_def("A **t** [@k] is x.", attrs="#thm-x")
    assert found(text) == {}
    assert list(found(text, prefixes=("def", "thm"))) == [4]


# -- not flagged -------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "are the **normal equations**\n[@k].",
    "are the **normal equations** [@k]:",
    "the **term** [@k]; next clause.",
    "(the **term** [@k])",
    "the **term**\n[@k]",
    "A **unit vector** is a vector [@k] of norm one.",
    "A **term** means a thing [@k] here.",
    "A **term** [@def-y] is a thing.",
    "A **term** [@fig-y; @eq-z] is a thing.",
    "A **term** [@k](https://example.org) is a thing.",
    "A **term** [@k]{.hl} is a thing.",
    "A **term** [text] is a thing.",
    "A **term**, with commas, [@k] is a thing.",
    "A **term** of one two three four five six seven eight nine [@k] is x.",
    "A **term** `[@k]` is a thing.",
    # psw, "Cite an alias directly" (gha#3022, seen on Morrison-Lab/lds#4353).
    "The **mean** $m$,\nalso called the **regression function** [@k, p. 2]\n"
    "or the **target function** [@j, p. 3],\nis the x of y.",
    "The __term__ (or __alias__ [@k] in short) is a thing.",
    "A **term** <!-- [@k] --> is a thing.",
])
def test_unflagged_forms(body):
    assert found(in_def(body)) == {}


def test_outside_a_definition_div_is_not_read():
    assert found("A **term** [@k] is a thing.") == {}
    assert found(in_def("A **term** [@k] is a thing.", attrs="#exm-x")) == {}


def test_paragraph_break_ends_the_sentence():
    assert found(in_def("A **term** [@k]\n\nis a thing.")) == {}


def test_code_fence_display_math_and_heading_are_skipped():
    assert found(in_def("```\nA **term** [@k] is x.\n```")) == {}
    assert found(in_def("$$\nA **term** [@k] is x.\n$$")) == {}
    assert found(":::{#def-x}\n#### A **term** [@k] is x\n:::\n") == {}


def test_front_matter_is_skipped():
    assert found("---\ntitle: 'A **t** [@k] is x'\n---\nbody") == {}


def test_allow_comment_with_a_reason_on_the_line_or_the_line_before():
    allow = "<!-- check-citation-placement: allow: the source names the term -->"
    assert found(in_def(f"A **t** [@k] {allow}\nis x.")) == {}
    assert found(in_def(f"A **t**\n{allow}\n[@k] is x.")) == {}


def test_allow_comment_without_a_reason_does_not_exempt():
    bare = "<!-- check-citation-placement: allow -->"
    assert list(found(in_def(f"A **t** [@k] {bare} is x."))) == [4]


def test_message_names_the_term_the_citation_and_the_fix():
    message = ccp.format_message(ccp.Finding(5, 4, "**t**", "[@k]", "def"))
    assert "[@k]" in message and "**t**" in message and "#def-" in message
    assert "end of the sentence" in message
    assert "check-citation-placement: allow: <reason>" in message


def test_message_quotes_the_source_not_the_mask():
    text = in_def("A **$\\sigma$-finite** [@k] measure is x.")
    (hit,) = ccp.scan(text.split("\n"), ["def"])
    assert hit.term == "**$\\sigma$-finite**"


def test_a_long_paragraph_does_not_backtrack():
    # A word may not be split two ways between separators (gha#2346 review).
    body = "A **t** " + "word " * 4000 + "[@k] is x."
    assert found(in_def(body)) == {}


# -- main(): diff scope, exit codes and the skip -----------------------------

def _repo(tmp_path):
    """A git repo with one commit; returns its path and a git runner."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "README.md").write_text("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return tmp_path, git


def _main_env(monkeypatch, repo, **extra):
    monkeypatch.chdir(repo)
    for key in ("CCP_BASE_REF", "CCP_GLOBS", "CCP_PATHS_IGNORE", "CCP_FAIL",
                "CCP_WHOLE_TREE", "CCP_PREFIXES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CCP_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_fails_by_default_and_warns_when_fail_is_off(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(in_def("A **t**\n[@k]\nis x."))
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccp.main() == 1
    assert "::error file=page.qmd,line=5::" in capsys.readouterr().out
    monkeypatch.setenv("CCP_FAIL", "false")
    assert ccp.main() == 0
    assert "::warning file=page.qmd,line=5::" in capsys.readouterr().out


def test_main_reports_a_finding_when_only_the_term_line_is_added(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(in_def("A **old**\n[@k]\nis x."))
    git("add", "-A")
    git("commit", "-q", "-m", "old prose")
    (repo / "page.qmd").write_text(in_def("A **new**\n[@k]\nis x."))
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccp.main() == 1
    assert "::error file=page.qmd,line=5::" in capsys.readouterr().out


def test_main_leaves_an_untouched_finding_alone(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(in_def("A **t**\n[@k]\nis x."))
    git("add", "-A")
    git("commit", "-q", "-m", "old prose")
    (repo / "page.qmd").write_text(in_def("A **t**\n[@k]\nis x.\nNew prose."))
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccp.main() == 0
    assert "No citation splits a defined phrase." in capsys.readouterr().out


def test_main_exempts_lines_moved_to_another_file(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    # Both files exist at the base, so git reports no rename: the lines are
    # deleted from page.qmd and added to other.qmd.
    (repo / "page.qmd").write_text("Keep.\n\n" + in_def("A **t**\n[@k]\nis x."))
    (repo / "other.qmd").write_text("Other.\n")
    git("add", "-A")
    git("commit", "-q", "-m", "old prose")
    (repo / "page.qmd").write_text("Keep.\n")
    (repo / "other.qmd").write_text("Other.\n\n" + in_def("A **t**\n[@k]\nis x."))
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccp.main() == 0
    assert "No citation splits a defined phrase." in capsys.readouterr().out


def test_main_without_base_skips_under_its_own_name(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(in_def("A **t** [@k] is x."))
    git("add", "-A")
    _main_env(monkeypatch, repo, CCP_BASE_REF="")
    assert ccp.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the citation-placement check")


def test_main_whole_tree_and_prefixes(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(in_def("A **t** [@k] is x.", attrs="#thm-x"))
    git("add", "-A")
    git("commit", "-q", "-m", "page")
    _main_env(monkeypatch, repo, CCP_WHOLE_TREE="true")
    assert ccp.main() == 0
    monkeypatch.setenv("CCP_PREFIXES", "def thm")
    assert ccp.main() == 1
    assert "#thm- div" in capsys.readouterr().out


def test_main_whole_tree_errors_when_files_cannot_be_listed(tmp_path, monkeypatch, capsys):
    # Not a git repository, so git ls-files fails: an error, not a skip.
    _main_env(monkeypatch, tmp_path, CCP_WHOLE_TREE="true")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert ccp.main() == 2
    out = capsys.readouterr().out
    assert out.startswith("::error::")
    assert "base-ref" not in out


# -- the action, the workflow and the script agree ---------------------------

def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-citation-placement.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{ccp.DEFAULT_GLOBS}'" in text
        assert f"default: '{ccp.DEFAULT_PREFIXES}'" in text
    assert ccp._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)


def test_action_passes_every_input_to_the_script_under_the_ccp_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "PREFIXES", "FAIL"):
        assert f"CCP_{var}:" in action
