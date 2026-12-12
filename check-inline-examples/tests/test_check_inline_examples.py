"""Unit tests for check-inline-examples.

The regression case is the remark on the Relations page of Morrison-Lab/dsc
(Ezra, 2026-12-11): a "For example" paragraph at the end of
``rem-relation-on-set``.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_inline_examples", _DIR / "check-inline-examples.py"
)
assert _spec is not None and _spec.loader is not None
cie = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cie)

PREFIXES = cie.DEFAULT_PREFIXES.split()


def hits(text: str, prefixes=None):
    return [(f.line, f.phrase, f.kind)
            for f in cie.scan(text.split("\n"), prefixes or PREFIXES)]


DSC_REMARK = """::: {#rem-relation-on-set}
#### A relation on a set is a set of pairs

So a relation on $S$ is the same as a relation from $S$ to $S$.

For example, the relation $<$ on $\\reals$ of @mcs:exm-relation is the set of points $(x, y)$ of the plane with $x < y$,
which are the points above the line $y = x$.

:::"""


def test_regression_dsc_remark_is_flagged():
    assert hits(DSC_REMARK) == [(6, "For example", "rem")]


@pytest.mark.parametrize("phrase", [
    "For example", "for example", "For instance", "for instance",
    "As an example", "e.g.", "E.g.", "e. g.",
])
def test_each_marker_is_flagged(phrase):
    text = f"::: {{#def-x}}\nA thing is a set, {phrase} the empty set.\n:::"
    assert hits(text) == [(2, phrase, "def")]


@pytest.mark.parametrize("prefix", ["def", "thm", "lem", "cor", "prp", "cnj", "rem"])
def test_each_default_kind_is_read(prefix):
    text = f"::: {{#{prefix}-x}}\nFor example, one.\n:::"
    assert hits(text) == [(2, "For example", prefix)]


@pytest.mark.parametrize("prefix", ["exm", "exr", "sol", "fig", "sec"])
def test_other_kinds_are_not_read(prefix):
    assert hits(f"::: {{#{prefix}-x}}\nFor example, one.\n:::") == []


def test_prose_outside_any_div_is_not_read():
    assert hits("For example, a paragraph of running text.") == []


def test_a_div_without_an_id_inherits_its_parent_kind():
    text = ("::: {#def-x}\nA thing.\n::: {.callout-note}\n"
            "For instance, the empty set.\n:::\n:::")
    assert hits(text) == [(4, "For instance", "def")]


def test_a_top_level_div_without_an_id_is_not_read():
    assert hits("::: {.callout-note}\nFor example, this.\n:::") == []


def test_a_nested_example_div_is_not_read():
    text = ("::: {#rem-x}\nA remark.\n\n::: {#exm-y}\n"
            "For example, this is the example.\n:::\n\n:::")
    assert hits(text) == []


def test_the_parent_kind_returns_after_a_nested_div_closes():
    text = ("::: {#rem-x}\n::: {#exm-y}\nFor example, inside.\n:::\n"
            "For example, after.\n:::")
    assert hits(text) == [(5, "For example", "rem")]


def test_longer_fence_divs_nest():
    text = (":::: {#thm-x}\n::: {#fig-y}\nFor example, a caption.\n:::\n"
            "For example, the theorem.\n::::")
    assert hits(text) == [(5, "For example", "thm")]


def test_custom_prefixes():
    text = "::: {#exr-x}\nFor example, one.\n:::"
    assert hits(text, ["exr"]) == [(2, "For example", "exr")]
    assert hits("::: {#rem-x}\nFor example, one.\n:::", ["def"]) == []


def test_allow_marker_on_the_line_or_the_line_before():
    same = ("::: {#def-x}\nA set, for example $A$. "
            "<!-- check-inline-examples: allow: part of the definition -->\n:::")
    before = ("::: {#def-x}\n<!-- check-inline-examples: allow: instance list -->\n"
              "A set, for example $A$.\n:::")
    assert hits(same) == []
    assert hits(before) == []


def test_code_fence_math_comment_and_heading_are_skipped():
    text = "\n".join([
        "::: {#def-x}",
        "#### For example, a title",
        "```r",
        "# for example, code",
        "```",
        "$$",
        "\\text{for example}",
        "$$",
        "<!-- For example, a comment -->",
        "Use `e.g.` literally, and $\\text{e.g.}$ in math.",
        ":::",
    ])
    assert hits(text) == []


def test_multi_line_comment_is_skipped():
    text = "::: {#def-x}\n<!--\nFor example, hidden.\n-->\nA thing.\n:::"
    assert hits(text) == []


def test_a_word_containing_a_marker_is_not_flagged():
    assert hits("::: {#def-x}\nThe foreg.g. thing and examples of sets.\n:::") == []


def test_a_longer_word_after_a_phrase_is_not_flagged():
    text = "::: {#def-x}\nTests for examples of use, and for instances of it.\n:::"
    assert hits(text) == []


def test_one_line_display_math_is_skipped():
    text = "::: {#def-x}\n$$ x \\text{for example} y $$\n:::"
    assert hits(text) == []


@pytest.mark.parametrize("line", [
    "See http://x.com/e.g.html for it.",
    "See [the page](docs/e.g.html) for it.",
    "See <https://x.com/for example> for it.",
    "The file is notes/e.g.qmd here.",
])
def test_urls_and_paths_are_not_prose(line):
    assert hits(f"::: {{#def-x}}\n{line}\n:::") == []


def test_link_text_is_still_prose():
    text = "::: {#def-x}\nSee [for example this page](x.html).\n:::"
    assert hits(text) == [(2, "for example", "def")]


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


def test_run_check_flags_an_added_example(repo):
    (repo / "a.qmd").write_text(
        "::: {#rem-x}\nA remark.\nFor example, this one.\n:::\n")
    report = cie.run_check("HEAD", ["*.qmd"], [], False, PREFIXES)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 3)]


def test_run_check_ignores_an_existing_example(repo):
    (repo / "a.qmd").write_text("::: {#rem-x}\nFor example, old.\n:::\n")
    _git(repo, "commit", "-q", "-am", "old example")
    (repo / "a.qmd").write_text(
        "::: {#rem-x}\nFor example, old.\nA new sentence.\n:::\n")
    assert cie.run_check("HEAD", ["*.qmd"], [], False, PREFIXES).findings == []


def test_run_check_exempts_a_moved_line(repo):
    (repo / "a.qmd").write_text("::: {#rem-x}\nFor example, moved.\n:::\n")
    _git(repo, "commit", "-q", "-am", "example")
    (repo / "a.qmd").write_text(
        "::: {#rem-x}\nA remark.\nFor example, moved.\n:::\n")
    assert cie.run_check("HEAD", ["*.qmd"], [], False, PREFIXES).findings == []


def test_run_check_whole_tree_reads_every_file(repo):
    (repo / "a.qmd").write_text("::: {#rem-x}\nFor example, old.\n:::\n")
    _git(repo, "commit", "-q", "-am", "old example")
    report = cie.run_check("", ["*.qmd"], [], True, PREFIXES)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 2)]


def test_run_check_skips_an_unresolvable_base(repo):
    assert cie.run_check("no-such-ref", ["*.qmd"], [], False, PREFIXES).skipped


def test_run_check_skips_an_empty_base(repo):
    assert cie.run_check("", ["*.qmd"], [], False, PREFIXES).skipped


def test_main_warns_by_default_and_fails_with_fail(repo, monkeypatch, capsys):
    (repo / "a.qmd").write_text(
        "::: {#rem-x}\nA remark.\nFor example, this one.\n:::\n")
    monkeypatch.setenv("CIE_BASE_REF", "HEAD")
    assert cie.main() == 0
    assert "::warning file=a.qmd,line=3::" in capsys.readouterr().out
    monkeypatch.setenv("CIE_FAIL", "true")
    assert cie.main() == 1
    assert "::error file=a.qmd,line=3::" in capsys.readouterr().out


def test_main_skips_with_no_base(repo, monkeypatch, capsys):
    monkeypatch.delenv("CIE_BASE_REF", raising=False)
    assert cie.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the inline-examples")


def test_defaults_agree_between_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    assert cie._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1]
    assert f"default: '{cie.DEFAULT_PREFIXES}'" in action.split("prefixes:")[1]
    assert cie.DEFAULT_GLOBS == "*.qmd"
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-inline-examples.yml").read_text(encoding="utf-8")
    assert "default: false" in workflow.split("      fail:")[1]
    assert f"default: '{cie.DEFAULT_PREFIXES}'" in workflow.split("prefixes:")[1]
    assert "default: '*.qmd'" in workflow.split("globs:")[1]
