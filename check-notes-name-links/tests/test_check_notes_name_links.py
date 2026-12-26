"""Unit tests for check-notes-name-links.

The diff model is the shared engine in check-write-idiom, which has its own
tests. The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_notes_name_links", _DIR / "check-notes-name-links.py"
)
assert _spec is not None and _spec.loader is not None
cnl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cnl)

HOME = "https://morrison-lab.github.io/dds/"
LINK = f"[CSCI 481 notes]({HOME})"
# The sentence that prompted the rule, shortened (Morrison-Lab/psw#906).
PROMPT = ("The [first page](https://morrison-lab.github.io/dds/chapters/a.html) "
          "of the CSCI 481 notes fits a model.\n")


def found(text):
    return [(f.line, f.course) for f in cnl.scan_file(text.split("\n"))[0]]


def test_the_sentence_that_prompted_the_rule():
    assert found(PROMPT) == [(1, "CSCI 481")]


@pytest.mark.parametrize("name", [
    "DATA 571 notes", "CSCI 481 course notes", "CS 103X lecture notes", "MATH 224A class notes",
])
def test_the_forms_of_the_name(name):
    assert len(found(f"See the {name} for more.")) == 1


def test_a_name_over_a_line_break():
    assert found("One line.\n\nThis is in the CSCI\n481 notes today.") == [(3, "CSCI 481")]


@pytest.mark.parametrize("text", [
    f"The {LINK} fit a model.",
    f"A page of the {LINK} fits a model.\nThe CSCI 481 notes then test it.",
    f"The CSCI 481 notes fit a model, and the {LINK} test it.",
    f"See [an exercise in the CSCI 481 notes]({HOME}a.html).",
    "See the [CSCI 481 notes][dds].",
    "Reread your CSCI 145 notes on stacks.",
    'Names such as "the CSCI 481 notes" need a link.',
    "It follows Koltun's CS 103X lecture notes [-@koltun2008cs103x].",
    "## The CSCI 481 notes",
    '::: {#rem-x title="The CSCI 481 notes"}',
    "> \u274c The CSCI 481 notes explain it.",
    "Run `the CSCI 481 notes`.",
    "```\nthe CSCI 481 notes\n```",
    "<!-- Moved to the CSCI 481 notes. -->",
    "---\ntitle: the CSCI 481 notes\n---",
    "The CSCI 481 notebook and CSCI 481 are fine.",
    "The CSCI 481 notes. <!-- check-notes-name-links: allow: the site is private -->",
    "<!-- check-notes-name-links: allow: the site is private -->\nThe CSCI 481 notes.",
])
def test_what_passes(text):
    assert found(text) == []


@pytest.mark.parametrize("text", [
    f"The {LINK} fit a model.\n\nThe CSCI 481 notes test it.",
    f"The {LINK} fit a model, and the DATA 571 notes test it.",
    "> The CSCI 481 notes explain it.",
    "The CSCI 481 notes. <!-- check-notes-name-links: allow: -->",
])
def test_what_does_not_excuse_a_name(text):
    assert len(found(text)) == 1


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "old.qmd").write_text(PROMPT)
    (tmp_path / "page.qmd").write_text(f"The {LINK} fit a model.\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE", "SITES"):
        monkeypatch.delenv("CNL_" + key, raising=False)
    monkeypatch.setenv("CNL_BASE_REF", "HEAD")
    return tmp_path


def test_it_warns_by_default_and_fails_on_request(repo, monkeypatch, capsys):
    (repo / "new.qmd").write_text(PROMPT.replace("fits", "trains"))
    subprocess.run(["git", "add", "new.qmd"], cwd=repo, check=True)
    assert cnl.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=new.qmd,line=1::" in out and "old.qmd" not in out
    monkeypatch.setenv("CNL_FAIL", "true")
    assert cnl.main() == 1
    assert "::error file=new.qmd,line=1::" in capsys.readouterr().out


def test_a_line_that_only_lost_its_link_is_new(repo, capsys):
    (repo / "page.qmd").write_text("The CSCI 481 notes fit a model.\n")
    assert cnl.main() == 0
    assert "::warning file=page.qmd,line=1::" in capsys.readouterr().out


def test_an_untouched_name_is_not_reported(repo, capsys):
    (repo / "old.qmd").write_text(PROMPT + "\nNew prose.\n")
    assert cnl.main() == 0
    assert "Every course's notes" in capsys.readouterr().out


def test_sites_name_the_link_to_add(repo, monkeypatch, capsys):
    monkeypatch.setenv("CNL_WHOLE_TREE", "true")
    monkeypatch.setenv("CNL_SITES", f"DATA 571 = https://x.org/\nCSCI 481 = {HOME}\n")
    assert cnl.main() == 0
    assert f"[CSCI 481 notes]({HOME})" in capsys.readouterr().out


@pytest.mark.parametrize("sites", ["CSCI 481", "CSCI 481 = dds", "dds = https://x.org/"])
def test_a_malformed_site_is_an_error(repo, monkeypatch, capsys, sites):
    monkeypatch.setenv("CNL_SITES", sites)
    assert cnl.main() == 2
    assert "::error::CNL_SITES" in capsys.readouterr().out


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-notes-name-links.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cnl.DEFAULT_GLOBS}'" in text
    assert cnl._DEFAULT_FAIL is False
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: 'false'", action)
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: false", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "SITES", "FAIL"):
        assert f"CNL_{var}:" in action
