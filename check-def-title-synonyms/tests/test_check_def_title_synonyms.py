"""Unit tests for check-def-title-synonyms (the script's name has a hyphen, so load by path)."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_def_title_synonyms", _DIR / "check-def-title-synonyms.py")
assert _spec is not None and _spec.loader is not None
dts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dts)


@pytest.mark.parametrize("title", [
    "Logistic function (also called the sigmoid or expit)",
    "Level set (level curve, contour)",
    "Mean, also known as the average",
    "Norm a.k.a. length",
    "Function, or simply map",
])
def test_bad_titles(title):
    assert dts.bad_title(title)


@pytest.mark.parametrize("title", [
    "Logistic function, sigmoid, expit",
    "Level set, level curve, contour",
    "Almost everywhere ($f = g$ a.e.)",
    "Norm of $(1, 2)$",
    r"$L^p$ space ($L^p(S, \mu)$, $L^p(\mu)$)",
    "Postulate, axiom",
])
def test_good_titles(title):
    assert not dts.bad_title(title)


def test_heading_inside_def_div_is_the_title():
    text = ":::{#def-a}\n\n#### Mean (average)\n\nBody (with parentheses).\n:::\n"
    assert dts.def_titles(text.split("\n")) == [(3, "Mean (average)")]


def test_non_def_div_is_ignored():
    assert dts.def_titles([":::{#thm-a}", "#### Thm (a)", ":::"]) == []


def test_title_attribute():
    assert dts.def_titles(['::: {#def-a title="Mean (average)"}', "x", ":::"]) == [
        (1, "Mean (average)")]


def test_added_lines_from_diff():
    diff = "+++ b/a.qmd\n@@ -1,0 +2,2 @@\n+x\n+y\n@@ -9 +11 @@\n+z\n"
    assert dts.added_lines(diff) == {"a.qmd": {2, 3, 11}}


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t",
                    *args], check=True, capture_output=True)


def _run(repo, monkeypatch, capsys, **env):
    monkeypatch.chdir(repo)
    for key in ("DTS_BASE_REF", "DTS_FAIL", "DTS_WHOLE_TREE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    code = dts.main()
    return code, capsys.readouterr().out


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "old.qmd").write_text(":::{#def-o}\n#### Old (legacy)\n:::\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "new.qmd").write_text(
        ":::{#def-n}\n#### New (also called fresh)\n:::\n\n:::{#def-g}\n#### Good, fine\n:::\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "pr")
    return tmp_path


def test_diff_scope_flags_only_added_title(repo, monkeypatch, capsys):
    code, out = _run(repo, monkeypatch, capsys, DTS_BASE_REF="HEAD~1", DTS_FAIL="true")
    assert code == 1
    assert "new.qmd,line=2" in out and "old.qmd" not in out and "Good, fine" not in out


def test_warn_only_by_default(repo, monkeypatch, capsys):
    code, out = _run(repo, monkeypatch, capsys, DTS_BASE_REF="HEAD~1")
    assert code == 0 and "::warning file=new.qmd" in out


def test_whole_tree_flags_existing(repo, monkeypatch, capsys):
    code, out = _run(repo, monkeypatch, capsys, DTS_WHOLE_TREE="true", DTS_FAIL="true")
    assert code == 1 and "old.qmd,line=2" in out


def test_no_base_ref_skips(repo, monkeypatch, capsys):
    code, out = _run(repo, monkeypatch, capsys, DTS_FAIL="true")
    assert code == 0 and "Skipping" in out


def _body(text):
    lines = text.split("\n")
    return dts.def_bodies(lines)


def test_alias_title_with_two_defining_equations_is_flagged():
    text = (":::{#def-a}\n\n#### Cross-entropy loss, log loss\n\n"
            "$$\nL := -\\log p\n$$\n\n$$\nL := H(q, p)\n$$\n\n:::\n")
    bodies = _body(text)
    assert dts.two_definitions("Cross-entropy loss, log loss", bodies[3])


def test_alias_title_with_equivalence_prose_is_flagged():
    text = (":::{#def-a}\n\n#### Mean, average\n\nThe mean is the sum over n.\n"
            "Equivalently, it is the balance point.\n\n:::\n")
    assert dts.two_definitions("Mean, average", _body(text)[3])


def test_alias_title_with_one_definition_passes():
    text = ":::{#def-a}\n\n#### Mean, average\n\n$$\nm := \\sum x / n\n$$\n\n:::\n"
    assert not dts.two_definitions("Mean, average", _body(text)[3])


def test_single_name_title_is_not_checked():
    assert not dts.two_definitions("Mean", "Equivalently, the average.")


def test_allow_comment_exempts():
    body = "Equivalently, x. <!-- def-title-synonyms: allow -->"
    assert not dts.two_definitions("A, B", body)


def test_body_of_nested_div_is_whole_definition():
    text = (":::{#def-a}\n\n#### A, B\n\n::: {.callout-note}\nEquivalently x.\n:::\n\n:::\n")
    assert "Equivalently" in _body(text)[3]


TWO_DEFINITIONS = "$$\nL := a\n$$\n\n$$\nL := b\n$$"
ALIASED = f":::{{#def-a}}\n\n#### A, B\n\n{TWO_DEFINITIONS}\n\n:::"


def _stated_twice(text):
    """The titles in ``text`` whose definition states the term twice."""
    lines = text.split("\n")
    bodies = dts.def_bodies(lines)
    return [title for number, title in dts.def_titles(lines)
            if dts.two_definitions(title, bodies.get(number, ""))]


@pytest.mark.parametrize("text", [
    f"::: {{.callout-note}}\n\n{ALIASED}\n\n:::",
    f"::::: {{.panel-tabset}}\n\n## One\n\n{ALIASED}\n\n:::::",
], ids=["callout", "tabset"])
def test_definition_inside_another_div_is_read(text):
    assert _stated_twice(text) == ["A, B"]


@pytest.mark.parametrize("before", [
    "```\n::: {.x}\n```",
    "~~~\n:::\n::: {.x}\n~~~",
    "<!--\n::: {.x}\n-->",
    "<!--\n```\n-->",
], ids=["backticks", "tildes", "comment", "fence in a comment"])
def test_markers_in_code_or_comment_do_not_hide_a_later_definition(before):
    after = "```\nx\n```"  # a fence that a misread one before could pair with
    assert _stated_twice(f"{before}\n\n{ALIASED}\n\n{after}") == ["A, B"]


def test_nested_definitions_each_keep_their_own_body():
    inner = ":::{#def-in}\n\n#### C, D\n\nOne definition.\n\n:::"
    text = f"::::{{#def-out}}\n\n#### A, B\n\nEquivalently, x.\n\n{inner}\n\n::::"
    assert _stated_twice(text) == ["A, B"]


@pytest.mark.parametrize("hidden", [
    "<!-- Equivalently, x. -->",
    "```\nEquivalently, x.\n```",
    "The word `equivalently` is used.",
], ids=["comment", "code", "code span"])
def test_equivalence_that_readers_do_not_see_passes(hidden):
    assert _stated_twice(f":::{{#def-a}}\n\n#### A, B\n\n{hidden}\n\n:::") == []


@pytest.mark.parametrize("body", [
    TWO_DEFINITIONS.replace(":=", "\\doteq"),
    "\\begin{align}\na := b\n\\end{align}\n\n\\begin{align}\na := c\n\\end{align}",
], ids=["doteq", "align"])
def test_other_defining_displays_are_read(body):
    assert _stated_twice(f":::{{#def-a}}\n\n#### A, B\n\n{body}\n\n:::") == ["A, B"]


def test_title_shown_in_a_code_fence_is_not_a_title():
    assert dts.def_titles(["```", ":::{#def-a}", "#### Mean (average)", ":::", "```"]) == []


def test_comment_beside_a_title_is_not_part_of_it():
    assert dts.def_titles([":::{#def-a}", "#### Mean, average <!-- (see x) -->", ":::"]) == [
        (2, "Mean, average")]


def test_heading_after_a_comment_or_code_is_not_a_title():
    for hidden in ("<!-- note -->", "```\nx\n```"):
        assert dts.def_titles([":::{#def-a}", *hidden.split("\n"), "#### Mean (average)"]) == []


def test_def_id_in_a_quoted_attribute_is_not_a_definition():
    assert dts.def_titles(['::: {#thm-a title="On #def-a (b)"}', "x", ":::"]) == []


def test_empty_title_attribute_does_not_crash():
    titles = dts.def_titles(['::: {#def-a title=""}', "x", ":::"])
    assert titles == [(1, "")] and not dts.bad_title("")


def test_main_flags_a_definition_stated_twice_in_a_callout(repo, monkeypatch, capsys):
    (repo / "twice.qmd").write_text(f"::: {{.callout-note}}\n\n{ALIASED}\n\n:::\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "twice")
    code, out = _run(repo, monkeypatch, capsys, DTS_BASE_REF="HEAD~1", DTS_FAIL="true")
    assert code == 1
    assert "::error file=twice.qmd,line=5" in out and "states the term twice" in out


@pytest.mark.parametrize("literal", [
    "```",
    "    ```",
    "Type <!-- to start a comment.",
    "<!-- closed --> and <!-- open",
], ids=["fence", "indented fence", "comment", "second comment"])
def test_marker_that_nothing_closes_hides_nothing(literal):
    assert _stated_twice(f"{literal}\n\n{ALIASED}") == ["A, B"]
    assert dts.def_titles([literal, ":::{#def-a}", "#### Mean (average)", ":::"]) == [
        (3, "Mean (average)")]


def test_nested_environments_are_one_display():
    body = "\\ba\n\\begin{aligned}\na &:= b\n\\end{aligned}\n\\ea"
    assert _stated_twice(f":::{{#def-a}}\n\n#### A, B\n\n{body}\n\n:::") == []


def test_shorter_fence_after_an_unclosed_one_still_hides_its_code():
    lines = ["````", "```", ":::{#def-a}", "#### Mean (average)", ":::", "```"]
    assert dts.def_titles(lines) == []


def test_unclosed_fences_are_searched_once(monkeypatch):
    searches = []
    search = dts.fence_end
    monkeypatch.setattr(dts, "fence_end", lambda *args: searches.append(1) or search(*args))
    dts.visible_lines(["```x"] * 50 + ["~~~ x"] * 50)
    assert len(searches) == 2
