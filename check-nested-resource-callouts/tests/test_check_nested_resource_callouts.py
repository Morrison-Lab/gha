"""Unit tests for check-nested-resource-callouts.

The regression case is Morrison-Lab/ifp's ``def-functional-programming``
(Ezra, 2026-12-15): a Watch box inside the definition div, so it rendered as
part of the definition (fixed in ifp#40, gha#2470).

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_nested_resource_callouts", _DIR / "check-nested-resource-callouts.py"
)
assert _spec is not None and _spec.loader is not None
cnrc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cnrc)

CLASSES = cnrc.DEFAULT_CLASSES.split()


def hits(text: str, classes=None):
    return [(f.start, f.end, f.cls, f.parent)
            for f in cnrc.scan(text.split("\n"), classes or CLASSES)]


IFP_DEF = """::: {#def-functional-programming}
#### Functional programming

**Functional programming** is a style of programming.

::: {.videos}
Brian Harvey opens Berkeley's CS 61A with [functional programming](https://archive.org/details/x) [@harvey2011cs61avideos].
:::

:::"""


def test_regression_ifp_definition_is_flagged():
    assert hits(IFP_DEF) == [(6, 8, "videos", "def-functional-programming")]


def test_the_fixed_layout_passes():
    fixed = ("::: {#def-functional-programming}\nA style.\n:::\n\n"
             "::: {.videos}\nA video.\n:::")
    assert hits(fixed) == []


@pytest.mark.parametrize("cls", ["videos", "reading"])
@pytest.mark.parametrize("prefix", ["def", "thm", "exm", "rem", "exr", "fig"])
def test_each_class_inside_each_labeled_div(cls, prefix):
    text = f"::: {{#{prefix}-x}}\nText.\n\n::: {{.{cls}}}\nA link.\n:::\n:::"
    assert hits(text) == [(4, 6, cls, f"{prefix}-x")]


def test_attributes_and_title_on_the_callout():
    text = '::: {#rem-x}\n::: {.reading title="Going further"}\nA book.\n:::\n:::'
    assert hits(text) == [(2, 4, "reading", "rem-x")]


def test_bare_class_form():
    assert hits("::: {#def-x}\n::: videos\nA video.\n:::\n:::") == [
        (2, 4, "videos", "def-x")]


def test_unlabeled_wrapper_alone_is_not_a_parent():
    text = "::: {.content-visible when-format=\"html\"}\n::: {.videos}\nA.\n:::\n:::"
    assert hits(text) == []


def test_labeled_div_around_an_unlabeled_wrapper_is_the_parent():
    text = ("::: {#def-x}\n:::: {.panel-tabset}\n::: {.videos}\nA.\n:::\n"
            "::::\n:::")
    assert hits(text) == [(3, 5, "videos", "def-x")]


def test_other_classes_inside_a_definition_pass():
    assert hits("::: {#def-x}\n::: {.callout-note}\nA.\n:::\n:::") == []


def test_top_level_callout_passes():
    assert hits("::: {.videos}\nA video.\n:::") == []


def test_classes_input_narrows_the_check():
    text = "::: {#def-x}\n::: {.reading}\nA book.\n:::\n:::"
    assert hits(text, ["videos"]) == []


@pytest.mark.parametrize("wrap", [("```", "```"), ("~~~", "~~~"),
                                  ("<!--", "-->")])
def test_divs_in_code_and_comments_are_not_read(wrap):
    text = (f"::: {{#def-x}}\n{wrap[0]}\n::: {{.videos}}\nA.\n:::\n"
            f"{wrap[1]}\n:::")
    assert hits(text) == []


def test_allow_comment_with_reason_on_the_line_before():
    text = ("::: {#def-x}\n"
            "<!-- check-nested-resource-callouts: allow: shown with the text -->\n"
            "::: {.videos}\nA.\n:::\n:::")
    assert hits(text) == []


def test_allow_comment_needs_a_reason():
    text = ("::: {#def-x}\n<!-- check-nested-resource-callouts: allow -->\n"
            "::: {.videos}\nA.\n:::\n:::")
    assert hits(text) == [(3, 5, "videos", "def-x")]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True,
                   stdout=subprocess.DEVNULL)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.qmd").write_text("::: {#rem-x}\nA remark.\n:::\n")
    _git(tmp_path, "add", "a.qmd")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


NESTED = "::: {#rem-x}\nA remark.\n\n::: {.videos}\nA video.\n:::\n:::\n"


def test_run_check_flags_an_added_nested_callout(repo):
    (repo / "a.qmd").write_text(NESTED)
    report = cnrc.run_check("HEAD", ["*.qmd"], [], False, CLASSES)
    assert [(p, f.start) for p, f in report.findings] == [("a.qmd", 4)]


def test_run_check_flags_an_edit_inside_an_existing_callout(repo):
    (repo / "a.qmd").write_text(NESTED)
    _git(repo, "commit", "-q", "-am", "nested")
    (repo / "a.qmd").write_text(NESTED.replace("A video.", "A new video."))
    report = cnrc.run_check("HEAD", ["*.qmd"], [], False, CLASSES)
    assert [(p, f.start) for p, f in report.findings] == [("a.qmd", 4)]


def test_run_check_ignores_an_edit_outside_the_callout(repo):
    (repo / "a.qmd").write_text(NESTED)
    _git(repo, "commit", "-q", "-am", "nested")
    (repo / "a.qmd").write_text(NESTED.replace("A remark.", "A new remark."))
    assert cnrc.run_check("HEAD", ["*.qmd"], [], False, CLASSES).findings == []


def test_run_check_whole_tree_reads_every_file(repo):
    (repo / "a.qmd").write_text(NESTED)
    _git(repo, "commit", "-q", "-am", "nested")
    report = cnrc.run_check("", ["*.qmd"], [], True, CLASSES)
    assert [(p, f.start) for p, f in report.findings] == [("a.qmd", 4)]


def test_run_check_skips_an_unresolvable_base(repo):
    assert cnrc.run_check("no-such-ref", ["*.qmd"], [], False, CLASSES).skipped


def test_run_check_skips_an_empty_base(repo):
    assert cnrc.run_check("", ["*.qmd"], [], False, CLASSES).skipped


def test_main_fails_by_default_and_warns_without_fail(repo, monkeypatch, capsys):
    (repo / "a.qmd").write_text(NESTED)
    monkeypatch.setenv("CNRC_BASE_REF", "HEAD")
    assert cnrc.main() == 1
    assert "::error file=a.qmd,line=4::" in capsys.readouterr().out
    monkeypatch.setenv("CNRC_FAIL", "false")
    assert cnrc.main() == 0
    assert "::warning file=a.qmd,line=4::" in capsys.readouterr().out


def test_main_skips_with_no_base(repo, monkeypatch, capsys):
    monkeypatch.delenv("CNRC_BASE_REF", raising=False)
    assert cnrc.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the nested-resource")


def test_defaults_agree_between_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    assert cnrc._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1]
    assert f"default: '{cnrc.DEFAULT_CLASSES}'" in action.split("classes:")[1]
    assert cnrc.DEFAULT_GLOBS == "*.qmd"
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-nested-resource-callouts.yml").read_text(encoding="utf-8")
    assert "default: true" in workflow.split("      fail:")[1]
    assert f"default: '{cnrc.DEFAULT_CLASSES}'" in workflow.split("classes:")[1]
    assert "default: '*.qmd'" in workflow.split("globs:")[1]
