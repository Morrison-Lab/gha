r"""Unit tests for check-citation-locators.

Covers what counts as a finding (a citation locator, not in braces, that
holds "and" or "&"), what is not (a braced locator, "and" in a prefix or
between citations, a word holding "and", a link or span, a bracket that
spans a line break), what is skipped (code fences and spans, comments,
front matter, the allow comment), main()'s exit codes under the CCL_
prefix, and the defaults the action, the reusable workflow and the script
must agree on. The diff model is the shared engine in check-write-idiom,
which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_citation_locators", _DIR / "check-citation-locators.py"
)
assert _spec is not None and _spec.loader is not None
ccl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ccl)


def found(text: str):
    """{line: (cite, joiner)} for a document given as one string."""
    hits, _ = ccl.scan_file(text.split("\n"))
    return {h.line: (h.cite, h.joiner) for h in hits}


# -- findings ----------------------------------------------------------------

@pytest.mark.parametrize("text, cite, joiner", [
    # The five cases in Morrison-Lab/lds#3923, and three it missed.
    ("choose [@boyd2004convex, Sections 1.1 and 4.1].",
     "[@boyd2004convex, Sections 1.1 and 4.1]", "and"),
    ("variance [@jcgm2012vim, entries 2.14 and 2.15, notes].",
     "[@jcgm2012vim, entries 2.14 and 2.15, notes]", "and"),
    ("[@jaques2026cse446, Lectures 3 and 4].",
     "[@jaques2026cse446, Lectures 3 and 4]", "and"),
    ("[@vonluxburg2020statml, parts 47 and 48].",
     "[@vonluxburg2020statml, parts 47 and 48]", "and"),
    ('[@samuel1959checkers, "Polynomial modification procedure" and "Term replacement"]',
     '[@samuel1959checkers, "Polynomial modification procedure" and "Term replacement"]',
     "and"),
    ("[@hastie2009esl, Chapter 1 and Sections 2.1--2.2];",
     "[@hastie2009esl, Chapter 1 and Sections 2.1--2.2]", "and"),
    ("[@key, Sections 1.1 & 4.1]", "[@key, Sections 1.1 & 4.1]", "&"),
    ("[-@key, pp. 3 and 5]", "[-@key, pp. 3 and 5]", "and"),
    ("[see @key, p. 3 and p. 5]", "[see @key, p. 3 and p. 5]", "and"),
    ("[@a; @b, chapters 2 and 3]", "[@a; @b, chapters 2 and 3]", "and"),
    ("[@a, ch. 1; @b, chapters 2 and 3]", "[@a, ch. 1; @b, chapters 2 and 3]", "and"),
])
def test_flagged(text, cite, joiner):
    assert found(text) == {1: (cite, joiner)}


def test_each_bracket_on_a_line_is_judged_once():
    text = "[@a, pp. 1 and 2] and [@b, pp. 3 and 4 and 5]"
    hits, _ = ccl.scan_file([text])
    assert [h.cite for h in hits] == ["[@a, pp. 1 and 2]", "[@b, pp. 3 and 4 and 5]"]


# -- not flagged -------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "[@key, {Lectures 3 and 4}]",
    "[@key, { Chapter 1 and Section 2 }]",
    "[@key, Sections 1.1, 4.1]",
    "[@key, p. 3]",
    "[@key]",
    "[see @a and @b]",
    "[@a; @b] and [@c]",
    "[@and_key, p. 3]",
    "[@key, Sandwich theorem]",
    "[@key, pp. 3 and 4](https://example.org)",
    "[@key, pp. 3 and 4]{.hl}",
    "[@key, pp. 3 and 4][ref]",
    "[text and more]",
    "Mail me@key.org [about p. 3 and 4].",  # phi-allow
    "@key [p. 3] and more.",
])
def test_unflagged_forms(text):
    assert found(text) == {}


def test_a_bracket_spanning_a_line_break_is_not_judged():
    assert found("[@key,\nLectures 3 and 4]") == {}


def test_code_fence_is_skipped():
    assert found("```\n[@key, pp. 3 and 4]\n```") == {}


def test_code_span_is_skipped():
    assert found("Type `[@key, pp. 3 and 4]` here.") == {}


def test_html_comment_is_skipped():
    assert found("<!-- [@key, pp. 3 and 4] -->") == {}


def test_front_matter_is_skipped():
    assert found("---\ntitle: '[@key, pp. 3 and 4]'\n---\nbody") == {}


def test_allow_comment_with_a_reason_on_the_line_or_the_line_before():
    allow = "<!-- check-citation-locators: allow: the suffix is deliberate -->"
    assert found(f"[@key, pp. 3 and 4] {allow}") == {}
    assert found(f"{allow}\n[@key, pp. 3 and 4]") == {}


def test_allow_comment_without_a_reason_does_not_exempt():
    want = {1: ("[@key, pp. 3 and 4]", "and")}
    assert found("[@key, pp. 3 and 4] <!-- check-citation-locators: allow -->") == want
    assert found("[@key, pp. 3 and 4] <!-- check-citation-locators: allow: -->") == want


def test_message_names_both_fixes_and_the_source():
    message = ccl.format_message(ccl.Finding(1, "[@key, pp. 3 and 4]", "and"))
    assert "[@key, pp. 3 and 4]" in message and '"and"' in message
    assert '"Sections 1.1, 4.1"' in message
    assert '"{Lectures 3 and 4}"' in message
    assert "lds#3923" in message


# -- main(): the shared engine under this check's prefix and wording ---------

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
    for key in ("CCL_BASE_REF", "CCL_GLOBS", "CCL_PATHS_IGNORE", "CCL_FAIL",
                "CCL_WHOLE_TREE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CCL_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_fails_by_default_and_warns_when_fail_is_off(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("prose\nSee [@key, pp. 3 and 4].\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccl.main() == 1
    assert "::error file=page.qmd,line=2::" in capsys.readouterr().out
    monkeypatch.setenv("CCL_FAIL", "false")
    assert ccl.main() == 0
    assert "::warning file=page.qmd,line=2::" in capsys.readouterr().out


def test_main_reports_only_added_lines(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("See [@key, pp. 3 and 4].\n")
    git("add", "-A")
    git("commit", "-q", "-m", "old prose")
    (repo / "page.qmd").write_text("See [@key, pp. 3 and 4].\nNew prose.\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccl.main() == 0
    assert "No citation locator is cut in two" in capsys.readouterr().out


def test_main_without_base_skips_under_its_own_name(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("[@key, pp. 3 and 4]\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CCL_BASE_REF="")
    assert ccl.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the citation-locators check")


# -- the action, the workflow and the script agree ---------------------------

def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-citation-locators.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{ccl.DEFAULT_GLOBS}'" in text
    assert ccl._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)


def test_action_passes_every_input_to_the_script_under_the_ccl_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CCL_{var}:" in action
