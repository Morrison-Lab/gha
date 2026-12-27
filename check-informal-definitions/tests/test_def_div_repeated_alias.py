"""Unit tests for an alias that a definition div gives twice (gha#3010)."""

import importlib.util
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_informal_definitions", _DIR / "check-informal-definitions.py"
)
assert _spec is not None and _spec.loader is not None
check_defs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_defs)

FIRST = [
    "The [logical connective](#def-logical-connective) **implies**",
    "(also called the **conditional** or the **implication**)",
    r"builds from [propositions](#def-proposition) $P$ and $Q$ the proposition $P \Rightarrow Q$.",
]


def repeated(prose, added=None):
    """``(line, name)`` of each repeated alias in a def div that holds ``prose``."""
    lines = ["::: {#def-implies}", "#### Implies, conditional, implication", "", *prose, "", ":::"]
    return [(f.line, f.term)
            for f in check_defs.scan_def_div_terms(Path("t.qmd"), lines, added)
            if f.rule == "repeated-alias"]


def test_the_definition_that_motivated_the_rule():
    """mcs's def-implies, as mcs#532 first had it."""
    second = r"The proposition $P \Rightarrow Q$ is also called a conditional or an implication."
    assert repeated([*FIRST, second]) == [(7, "conditional"), (7, "implication")]


@pytest.mark.parametrize("second, names", [
    ("It is also known as a **Conditional**.", ["Conditional"]),
    ("Such statements are sometimes called conditionals.", ["conditionals"]),
    ("It is also called an\n[implication](#def-x) [@wiktionary_implication].", ["implication"]),
    ("It is also called an \"if-then statement\", or a \"conditional\".", ["conditional"]),
])
def test_other_spellings_of_the_second_mention(second, names):
    assert [name for _, name in repeated([*FIRST, "", *second.split("\n")])] == names


@pytest.mark.parametrize("second", [
    "A conditional is false in only one case, and an implication is a proposition.",
    "The proposition is also called an if-then statement.",
    "The converse of the conditional is also called something else.",
    "It is called a conditional in logic.",
    "`also called a conditional`",
    "<!-- also called a conditional -->",
    "::: {.callout-note}\nIt is also called a conditional.\n:::",
])
def test_a_name_given_once_passes(second):
    assert repeated([*FIRST, "", *second.split("\n")]) == []


def test_two_definitions_may_share_an_alias():
    div = ["::: {#def-a}", "", *FIRST, "", ":::", ""]
    found = check_defs.scan_def_div_terms(Path("t.qmd"), [*div, *div], None)
    assert not [f for f in found if f.rule == "repeated-alias"]


def test_the_allow_comment_exempts_the_div():
    allow = "<!-- check-informal-definitions: allow -->"
    assert repeated([allow, *FIRST, "It is also called a conditional."]) == []


@pytest.mark.parametrize("added, count", [({7}, 1), ({5}, 1), ({4}, 0)])
def test_a_diff_that_adds_either_mention_is_reported(added, count):
    assert len(repeated([*FIRST, "It is also called a conditional."], added)) == count
