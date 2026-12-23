"""Unit tests for terms that a definition div defines by the way (gha#1823)."""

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


def nested(prose, title="Linear map", term="linear map", added=None):
    """``(line, term)`` of each nested term in a def div that holds ``prose``."""
    lines = ["::: {#def-x}", "", f"#### {title}", "", f"A **{term}** is a function.",
             *prose, "", ":::"]
    return [(f.line, f.term)
            for f in check_defs.scan_def_div_terms(Path("t.qmd"), lines, added)
            if f.rule == "nested-term-in-definition"]


def test_the_example_that_motivated_the_rule():
    """mds's def-linear-map, as the issue quotes it."""
    assert nested([
        "",
        r"1. $f(\vx + \vy) = f(\vx) + f(\vy)$ (*additivity*)",
        r"2. $f(c\vx) = c f(\vx)$ (*homogeneity*)",
    ]) == [(7, "additivity"), (8, "homogeneity")]


@pytest.mark.parametrize("prose, term", [
    # From dsc, mcs, and rme.
    (["- a finite set $E$, whose elements are called the *edges* of $G$;"], "edges"),
    (["Such a drawing is called a *plane drawing*."], "plane drawing"),
    (["Observations with $Z = 1$ are called **structural zeros**."], "structural zeros"),
    (["Assuming $P(n)$ in the second step", "is called the **induction hypothesis**."],
     "induction hypothesis"),
    (["The value at the end is called", "the *limit value*."], "limit value"),
    (["1. **Base case:** $P(n_0)$ holds."], "Base case"),
    (["2. *Recursive rule:*"], "Recursive rule"),
    (["- **Inductive step**: the next one."], "Inductive step"),
    (["1. **Initial [terms](#def-sequence-term):** the first ones."], "Initial terms"),
])
def test_a_term_defined_by_the_way_is_flagged(prose, term):
    assert [t for _, t in nested(prose)] == [term]


@pytest.mark.parametrize("prose", [
    # The div's own term, or an alias of it.
    ["Such a function is called a *linear map*."],
    ["It is called *linear* because its graph is a line."],
    ["A **linear map** is called *a linear operator* by some authors."],
    ["It is also called a *linear operator*."],
    ["The **linear map** (*linear operator*) is a function."],
    # A linked term is defined elsewhere.
    ["whose elements are called [*vectors*](#def-vector)."],
    # Labels that name cases, not terms.
    ["- **Positive:** the slope is above zero."],
    ["- **The first interval:** $I_0$;"],
    ["1. **Identify $b$**: the expression from the last step."],
    ["- **Step 1:** add the vectors."],
    # Emphasis, a symbol, code, a table row, and a nested callout.
    ["It keeps sums (that is, *all* sums)."],
    ["whose value is called *f*."],
    ["The source writes `is called *x y*`."],
    ["| 1 | is called a *plane drawing* |"],
    ["", "::: {.callout-note}", "Such a drawing is called a *plane drawing*.", ":::"],
    ["Such a drawing is called a *plane drawing*.",
     "<!-- check-informal-definitions: allow -->"],
])
def test_other_prose_is_not_flagged(prose):
    assert nested(prose) == []


def test_a_name_before_the_own_term_can_be_the_own_term():
    lines = ["::: {#def-x}", "", "#### Null set", "",
             "The set with no elements is called the *empty set*.", "", ":::"]
    assert not [f for f in check_defs.scan_def_div_terms(Path("t.qmd"), lines)
                if f.rule == "nested-term-in-definition"]


def test_only_an_added_line_is_reported():
    prose = ["whose elements are called *edges*,", "and whose ends are called *vertices*."]
    assert nested(prose, added={7}) == [(7, "vertices")]


def test_a_title_in_the_attributes_counts_as_the_own_term():
    lines = ['::: {#def-x title="Plane drawing"}', "", "A **drawing** is a figure.",
             "Such a drawing is called a *plane drawing*.", "", ":::"]
    assert not [f for f in check_defs.scan_def_div_terms(Path("t.qmd"), lines)
                if f.rule == "nested-term-in-definition"]


def test_a_bold_name_is_reported_by_one_rule_only():
    lines = ["::: {#def-x}", "", "A **graph** is a pair.",
             "Its first part is called the **vertex set**.", "", ":::"]
    rules = [f.rule for f in check_defs.scan_def_div_terms(Path("t.qmd"), lines)]
    assert rules.count("nested-term-in-definition") == 1
    assert "multiple-terms-in-definition" not in rules
