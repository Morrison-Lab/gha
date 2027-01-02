"""Tests for check-term-links.py: term harvesting, first-use scoping and diff scoping."""

import importlib.util
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check-term-links.py"
spec = importlib.util.spec_from_file_location("check_term_links", SCRIPT)
ctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctl)

RISK_DEF = """\
::: {#def-risk}

#### Risk

The **risk** (also called **population risk**) of a rule is its expected loss.

:::
"""


def run_text(text, extra_files=None, added=None, touched_divs=False, allowed=frozenset()):
    """Findings for `text` as page.qmd, with `extra_files` (name -> text) in the corpus."""
    files = dict(extra_files or {})
    files["page.qmd"] = text
    terms = {}
    def_words = {}
    for name, body in files.items():
        masked, _ = ctl.preprocess(body.splitlines())
        for k, ids in ctl.harvest_terms(masked, allowed).items():
            terms.setdefault(k, set()).update(ids)
        for did, ws in ctl.harvest_def_words(masked).items():
            def_words.setdefault(did, set()).update(ws)
    rx = ctl.scan_regex(terms, allowed)
    return ctl.scan_file(
        Path("page.qmd"), text.splitlines(), terms, rx, added, def_words, touched_divs,
        allowed_out=set(allowed),
    )


def rules(findings):
    return [(f.rule, f.term) for f in findings]


def test_harvest_title_bold_and_alias():
    masked, _ = ctl.preprocess(RISK_DEF.splitlines())
    terms = ctl.harvest_terms(masked, set())
    assert set(terms) == {"risk", "population risk"}
    assert terms["risk"] == {"def-risk"}


def test_harvest_from_link_to_def_anchor_on_another_site():
    text = "See the [validation set](https://x.github.io/sds/ch.html#def-validation-set).\n"
    masked, _ = ctl.preprocess(text.splitlines())
    assert "validation set" in ctl.harvest_terms(masked, set())


def test_unlinked_first_use_in_div_is_flagged():
    page = "::: {#exm-a}\n\nThe risk is large here.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("unlinked-first-use", "risk")]


def test_findings_say_to_keep_and_link_the_term():
    # Ezra, 2026-11-20: never delete a flagged term to quiet the check; link it.
    page = "::: {#exm-a}\n\nThe risk is large. The **frobnication** grows.\n\n:::\n"
    found = run_text(page, {"d.qmd": RISK_DEF})
    assert {f.rule for f in found} == {"unlinked-first-use", "no-definition"}
    for f in found:
        assert "Never delete or replace the term" in f.message


def test_linked_first_use_passes_even_when_a_later_use_is_bare():
    page = "::: {#exm-a}\n\nThe [risk](#def-risk) is large; the risk shrinks.\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_trailing_crossref_is_reported_not_counted_as_a_link():
    page = "::: {#exm-a}\n\nThe risk (@def-risk) is large.\n\n:::\n"
    found = run_text(page, {"d.qmd": RISK_DEF})
    assert [f.rule for f in found] == ["trailing-crossref"]
    assert "link the term itself" in found[0].message


def test_trailing_crossref_counts_as_the_first_use():
    page = (
        "::: {#exm-a}\n\nThe risk (@def-risk) is large.\n"
        "The risk is small.\n\n:::\n"
    )
    found = run_text(page, {"d.qmd": RISK_DEF})
    assert [f.rule for f in found] == ["trailing-crossref"]


def test_linked_term_passes():
    page = "::: {#exm-a}\n\nThe [risk](d.qmd#def-risk) is large.\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_only_the_first_use_is_reported_per_div():
    page = "::: {#exm-a}\n\nThe risk is large.\nThe risk is small.\n\n:::\n"
    assert len(run_text(page, {"d.qmd": RISK_DEF})) == 1


def test_each_div_starts_over():
    page = (
        "::: {#exm-a}\n\nThe [risk](#def-risk) is large.\n\n:::\n\n"
        "::: {#exm-b}\n\nThe risk is small.\n\n:::\n"
    )
    found = run_text(page, {"d.qmd": RISK_DEF})
    assert [f.line for f in found] == [9]


def test_paragraphs_outside_divs_share_one_scope_until_the_next_heading():
    # psw's rule: a passage is the prose outside divs between one heading and the next (gha#1283).
    page = "The [risk](#def-risk) is large.\n\nThe risk is small.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_heading_starts_a_new_scope_outside_divs():
    page = "## One\n\nThe [risk](#def-risk) is large.\n\n## Two\n\nThe risk is small.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [7]


def test_an_unlinked_use_is_reported_once_per_section():
    page = "The risk is large.\n\nThe risk is small.\n"
    found = run_text(page, {"d.qmd": RISK_DEF})
    assert [f.line for f in found] == [1]
    assert "section" in found[0].message


def test_a_div_inside_a_section_does_not_split_the_prose_around_it():
    page = (
        "The [risk](#def-risk) is large.\n\n"
        "::: {.callout-note}\n\nAn aside.\n\n:::\n\n"
        "The risk is small.\n"
    )
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_div_keeps_its_own_scope_inside_a_section():
    page = "The [risk](#def-risk) is large.\n\n::: {#exm-a}\n\nThe risk is small.\n\n:::\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [5]


def test_a_link_inside_a_div_does_not_cover_the_prose_around_it():
    page = "::: {#exm-a}\n\nThe [risk](#def-risk) is large.\n\n:::\n\nThe risk is small.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [7]


def test_a_heading_inside_a_div_does_not_start_a_new_section():
    page = (
        "The [risk](#def-risk) is large.\n\n"
        "::: {.callout-note}\n\n## Aside\n\nText.\n\n:::\n\n"
        "The risk is small.\n"
    )
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize("underline", ["===", "---", "-"])
def test_a_setext_heading_starts_a_new_scope_outside_divs(underline):
    page = f"One\n{underline}\n\nThe [risk](#def-risk) is large.\n\nTwo\n{underline}\n\nThe risk is small.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [9]


def test_a_setext_title_is_not_prose():
    page = "The risk\n===\n\nText.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize("before", ["\n", "- an item\n", "| a | b |\n"])
def test_a_rule_that_is_not_an_underline_does_not_start_a_section(before):
    page = f"The [risk](#def-risk) is large.\n\n{before}---\n\nThe risk is small.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_an_underline_after_a_longer_paragraph_is_not_a_heading():
    # Pandoc reads `one\ntwo\n---` as one paragraph, so no new section starts
    # and the last line is still prose.
    page = "The [risk](#def-risk) is large.\nMore text\n---\n\nThe risk is small.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []
    page = "Some text.\nThe risk is small.\n---\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [2]


def test_an_underline_after_a_list_continuation_is_not_a_heading():
    page = "- The [risk](#def-risk) is large.\n  more\n---\n\nThe risk is small.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_setext_heading_right_after_a_div_opens_is_a_heading():
    page = "::: {.callout-note}\nThe risk\n---\n\nText.\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_setext_heading_right_after_an_atx_heading_is_a_heading():
    page = "# One\nThe risk\n===\n\nThe [risk](#def-risk) is large.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_rule_after_a_blank_line_in_a_div_keeps_the_paragraph_above_it():
    page = "::: {#exm-a}\n\nThe risk is large.\n\n---\n\nText.\n\n:::\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [3]


def test_an_opted_out_use_does_not_count_as_the_first_use():
    page = (
        "The risk table label. <!-- check-term-links: allow: table label -->\n\n"
        "The risk is small.\n"
    )
    assert [(f.line, f.rule) for f in run_text(page, {"d.qmd": RISK_DEF})] == [(3, "unlinked-first-use")]


def test_a_plural_link_covers_the_singular_in_later_paragraphs():
    term_def = "::: {#def-term}\n\n#### Term\n\nA **term** is a word.\n\n:::\n"
    page = "The [terms](#def-term) matter.\n\nEach term counts.\n"
    assert run_text(page, {"d.qmd": term_def}) == []


def test_a_terms_own_def_div_is_skipped():
    assert run_text(RISK_DEF) == []


def test_a_callout_in_the_same_file_as_the_def_div_is_skipped():
    page = RISK_DEF + "\n::: {.callout-note}\n\nThe risk was introduced in 1990.\n\n:::\n"
    assert rules(run_text(page)) == []


def test_prose_after_the_def_div_in_the_same_file_is_still_checked():
    page = RISK_DEF + "\nThe risk was introduced in 1990.\n"
    assert rules(run_text(page)) == [("unlinked-first-use", "risk")]


def test_source_label_is_not_a_term():
    kappa = "::: {#def-kappa}\n\n**Source**: a note on kappa.\n\n:::\n"
    page = "::: {#exm-a}\n\nSource of the data.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": kappa})) == []


def test_the_longer_term_wins_over_its_prefix():
    defs = RISK_DEF + "\n::: {#def-test-set}\n\n#### Test set\n\nA **test set** is held out.\n\n:::\n"
    defs += "\n::: {#def-set}\n\n#### Set\n\nA **set** is a collection.\n\n:::\n"
    page = "::: {#exm-a}\n\nThe [test set](#def-test-set) is held out.\n\n:::\n"
    assert run_text(page, {"d.qmd": defs}) == []


LOGISTIC_DEFS = (
    "::: {#def-regression}\n\n#### Regression\n\nA **regression** predicts a value.\n\n:::\n"
    "\n::: {#def-logistic-regression}\n\n#### Logistic regression\n\n"
    "A **logistic regression** predicts a probability.\n\n:::\n"
)


def test_link_over_part_of_a_longer_defined_phrase_is_flagged():
    page = "::: {#exm-a}\n\nWe fit a logistic [regression](#def-regression).\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": LOGISTIC_DEFS})) == [
        ("partial-link", "logistic regression")
    ]


def test_link_over_the_leading_words_of_a_longer_phrase_is_flagged():
    page = "::: {#exm-a}\n\nWe fit a [logistic](#def-regression) regression.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": LOGISTIC_DEFS})) == [
        ("partial-link", "logistic regression")
    ]


def test_link_over_the_whole_longer_phrase_passes():
    page = "::: {#exm-a}\n\nWe fit a [logistic regression](#def-logistic-regression).\n\n:::\n"
    assert run_text(page, {"d.qmd": LOGISTIC_DEFS}) == []


def test_unlinked_longer_phrase_is_reported_as_the_phrase_not_its_tail():
    page = "::: {#exm-a}\n\nWe fit a logistic regression.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": LOGISTIC_DEFS})) == [
        ("unlinked-first-use", "logistic regression")
    ]


def test_shorter_term_alone_still_links_normally():
    page = "::: {#exm-a}\n\nA [regression](#def-regression) predicts.\n\n:::\n"
    assert run_text(page, {"d.qmd": LOGISTIC_DEFS}) == []


def test_plural_and_case_are_matched():
    page = "::: {#exm-a}\n\nRisks differ.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("unlinked-first-use", "risk")]


def test_a_word_inside_another_word_or_hyphenated_name_is_not_a_use():
    page = "::: {#exm-a}\n\nThe brisk walk and the risk-free rate.\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize(
    "body",
    [
        "Inline code `risk` here.\n",
        "Inline code ``a ` risk ` b`` here.\n",
        "Math $\\text{risk}$ here.\n",
        "<!-- risk -->\n",
        "```r\nrisk <- 1\n```\n",
        "![risk](fig.png)\n",
        "Link [elsewhere](https://x/risk.html).\n",
        "The risk. <!-- check-term-links: allow: test reason -->\n",
    ],
)
def test_non_prose_is_skipped(body):
    page = "::: {#exm-a}\n\n" + body + "\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize(
    "body",
    [
        "Here $risk = `r 0.5`$ holds.\n",
        "Here $`r 0.5` = risk$ holds.\n",
        # A span that opens on a letter may close right before inline code.
        "Here $risk$`r y` holds.\n",
        "Here $risk$`code` and more.\n",
        # Inline R both inside the span and right after it.
        "Here $risk = `r a`$`r b` holds.\n",
    ],
)
def test_inline_r_next_to_a_math_delimiter_keeps_the_math_masked(body):
    # gha#1143: blanking the code span with spaces left whitespace at the
    # `$`, so the math span no longer matched and its contents read as prose.
    page = "::: {#exm-a}\n\n" + body + "\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize(
    "body",
    [
        # Two currency dollars: the second opens on held code, so it cannot close.
        "The fee is $`r a` for the risk ($`r b` in total).\n",
        # A currency dollar before real math: the `$` before `x` follows a space,
        # so it cannot close the currency dollar's span.
        "The fee is $`r fee` for the risk, where $x$ is small.\n",
    ],
)
def test_currency_dollar_before_inline_r_keeps_the_prose_unmasked(body):
    # A `$` before `` `r ...` `` is currency once knitr runs, so the words
    # after it stay prose and an unlinked term is reported.
    page = "::: {#exm-a}\n\n" + body + "\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("unlinked-first-use", "risk")]


def test_inline_code_outside_math_is_still_blank():
    masked, _ = ctl.preprocess(["A `risk` and $x$ here."])
    assert masked == ["A        and $x$ here."]


def test_inline_code_inside_math_keeps_the_line_length():
    masked, _ = ctl.preprocess(["$p = `r 1`$ and `x`"])
    assert len(masked[0]) == len("$p = `r 1`$ and `x`")
    assert "\0" not in masked[0]
    assert ctl.mask_inline(masked[0]).strip() == "and"


@pytest.mark.parametrize("body", ["A ` risk `` here.\n", "A `` risk ` here.\n"])
def test_unequal_backtick_runs_open_no_code_span(body):
    # A run closes a span only on a run of the same length (gha#1856), so
    # these lines hold no span and the term is prose.
    page = "::: {#exm-a}\n\n" + body + "\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("unlinked-first-use", "risk")]


def test_bare_allow_is_flagged_but_still_suppresses():
    page = "::: {#exm-a}\n\nThe risk is large. <!-- check-term-links: allow -->\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("bare-allow", "")]


def test_allow_with_an_empty_reason_is_bare():
    page = "::: {#exm-a}\n\nThe risk is large. <!-- check-term-links: allow:  -->\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("bare-allow", "")]


def test_allow_with_a_reason_is_clean():
    page = (
        "::: {#exm-a}\n\nThe risk is large. "
        "<!-- check-term-links: allow: risk here is ordinary English -->\n\n:::\n"
    )
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def phrase_page(reason):
    return f"::: {{#exm-a}}\n\nThe true risk minimizer. <!-- check-term-links: allow: {reason} -->\n\n:::\n"


@pytest.mark.parametrize("reason", [
    "part of the phrase risk minimizer",
    "part of the phrase \"risk minimizer\", not the expected loss",
    "Part of the phrase the risk minimizer; see the text",
    "risk here is part of the phrase risk minimizer",
    "part of the phrase risk minimizer and not the expected loss",
    "part of the phrase risk minimizer -- not the expected loss",
])
def test_allow_naming_an_undefined_phrase_is_flagged(reason):
    # Morrison-Lab/lds#4318: "part of the phrase target function", a term with no definition (gha#3015).
    found = run_text(phrase_page(reason), {"d.qmd": RISK_DEF})
    assert rules(found) == [("undefined-phrase", "risk minimizer")]


@pytest.mark.parametrize("reason", [
    "part of the phrase population risk",
    "part of the phrase population risks, not one risk",
    "part of the phrase population risk and not one risk",
    "part of the phrase population risk here",
    "part of the name of a theorem",
    "risk here is ordinary English",
])
def test_allow_naming_a_defined_phrase_or_no_phrase_passes(reason):
    assert run_text(phrase_page(reason), {"d.qmd": RISK_DEF}) == []


def test_listing_the_phrase_in_the_allow_file_leaves_the_pragma_unneeded():
    page = phrase_page("part of the phrase risk minimizer")
    assert rules(run_text(page, {"d.qmd": RISK_DEF}, allowed=frozenset({"risk minimizer"}))) == [("stale-allow", "")]


def test_undefined_phrase_is_scoped_to_added_lines():
    page = phrase_page("part of the phrase risk minimizer")
    assert run_text(page, {"d.qmd": RISK_DEF}, added={1}) == []


def test_allow_pragma_that_suppresses_nothing_is_stale():
    page = "::: {#exm-a}\n\nA plain sentence. <!-- check-term-links: allow: test reason -->\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("stale-allow", "")]


def test_allow_pragma_that_suppresses_a_finding_is_not_stale():
    page = "::: {#exm-a}\n\nThe risk is large. <!-- check-term-links: allow: test reason -->\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_stale_allow_is_scoped_to_added_lines():
    page = "::: {#exm-a}\n\nA plain sentence. <!-- check-term-links: allow: test reason -->\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}, added={1}) == []


def test_ignore_file_directive():
    page = "<!-- check-term-links: ignore-file -->\n\nThe risk is large.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_bold_term_with_no_definition_is_flagged():
    page = "::: {#exm-a}\n\nThe **partial residual** is useful.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": RISK_DEF})) == [("no-definition", "partial residual")]


def test_bold_emphasis_and_labels_are_not_undefined_terms():
    page = "::: {#exm-a}\n\nDo **not** repeat. **Note:** here. **Example**\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


PROOF_DEF = (
    ":::{#def-proof}\n#### Proof\n\n"
    "A **proof** of a proposition is a finite list of statements.\n\n:::\n"
)


def test_label_word_that_a_def_div_defines_is_a_term():
    # gha#3241: mcs's def-strong-induction said "is a proof that" unlinked, and passed.
    page = "::: {#def-strong}\n#### Strong induction\n\nA **strong induction** is a proof that $P(n)$ holds.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": PROOF_DEF})) == [("unlinked-first-use", "proof")]


def test_label_word_is_not_a_term_when_only_a_link_names_it():
    page = "::: {#exm-a}\n\nSee the [proof](#def-proof). The proof is short.\n\n:::\n"
    masked, _ = ctl.preprocess(page.splitlines())
    assert "proof" not in ctl.harvest_terms(masked, set())


def test_block_label_is_not_a_use_of_a_defined_label_word():
    page = (
        "::: {#thm-a}\n\nEvery set is a subset of itself.\n\n:::\n\n"
        "::: {.proof}\n\n*Proof.* Take any element of the set.\n\n:::\n\n"
        "::: {#exm-b}\n\n**Proof**\n\nNothing to show.\n\n:::\n"
    )
    assert run_text(page, {"d.qmd": PROOF_DEF}) == []


def test_bold_term_defined_elsewhere_is_known():
    page = "::: {#exm-a}\n\nThe **risk** is [defined](#def-risk).\n\n:::\n"
    assert [f.rule for f in run_text(page, {"d.qmd": RISK_DEF})] == ["unlinked-first-use"]


def test_only_added_lines_are_reported():
    page = "::: {#exm-a}\n\nThe risk is large.\n\n:::\n"
    assert run_text(page, {"d.qmd": RISK_DEF}, added={99}) == []
    assert len(run_text(page, {"d.qmd": RISK_DEF}, added={3})) == 1


def test_ignore_regexes_match_nested_paths():
    rxs = ctl.ignore_regexes("chapters/outtakes/**")
    assert any(rx.match("chapters/outtakes/_a.qmd") for rx in rxs)
    assert not any(rx.match("chapters/a.qmd") for rx in rxs)


def test_ignore_regexes_reach_under_a_wildcard_and_a_bare_directory():
    # paths-ignore has always ignored what is under any pattern, not only a bare directory.
    rxs = ctl.ignore_regexes("chapters/*, /outtakes/")
    assert any(rx.match("chapters/a/b.qmd") for rx in rxs)
    assert any(rx.match("outtakes/x.qmd") for rx in rxs)
    assert not any(rx.match("other/chapters/a.qmd") for rx in rxs)


def test_cli_name_with_a_quote_is_scoped_to_its_added_lines(repo):
    # git quotes this name in a diff header; read unquoted, its first use is flagged (gha#1923).
    (repo / 'q"a.qmd').write_text("::: {#exm-q}\n\nThe risk is quoted.\n\n:::\n")
    (repo / "é.qmd").write_text("::: {#exm-e}\n\nThe risk is accented.\n\n:::\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "names")
    res = run_cli(repo, BASE_REF="main", FAIL="true")
    assert 'q"a.qmd:3' in res.stdout
    assert "é.qmd:3" in res.stdout


def test_defaults_agree_across_script_action_and_workflow():
    action = (SCRIPT.parent / "action.yml").read_text()
    workflow = (SCRIPT.parents[1] / ".github/workflows/check-term-links.yml").read_text()
    for text in (action, workflow):
        assert "default: '*.qmd'" in text
        assert "default: false" in text or "default: 'false'" in text
    assert ctl.DEFAULT_GLOBS == "*.qmd"


# End to end, in a throwaway git repository.


def git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def run_cli(repo, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("TERM_LINKS_")}
    full.update({f"TERM_LINKS_{k}": v for k, v in env.items()})
    return subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=repo, env=full,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "d.qmd").write_text(RISK_DEF)
    (tmp_path / "old.qmd").write_text("::: {#exm-o}\n\nThe risk was here.\n\n:::\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "pr")
    (tmp_path / "new.qmd").write_text("::: {#exm-n}\n\nThe risk is new.\n\n:::\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "pr")
    return tmp_path


def test_cli_diff_scope_reports_only_the_pr(repo):
    res = run_cli(repo, BASE_REF="main", FAIL="true")
    assert res.returncode == 1
    assert "new.qmd:3" in res.stdout
    assert "old.qmd" not in res.stdout
    assert "::error file=new.qmd" in res.stdout


def test_cli_blocks_with_error_annotations_by_default(repo):
    res = run_cli(repo, BASE_REF="main")
    assert res.returncode == 1
    assert "::error file=new.qmd" in res.stdout


def test_cli_fail_false_warns_without_failing(repo):
    res = run_cli(repo, BASE_REF="main", FAIL="false")
    assert res.returncode == 0
    assert "::warning file=new.qmd" in res.stdout


def test_cli_no_base_skips_rather_than_scanning_the_whole_tree(repo):
    res = run_cli(repo, FAIL="true")
    assert res.returncode == 0
    assert "skipping" in res.stderr


def test_cli_whole_tree_reports_old_findings_too(repo):
    res = run_cli(repo, WHOLE_TREE="true", FAIL="true")
    assert res.returncode == 1
    assert "old.qmd:3" in res.stdout and "new.qmd:3" in res.stdout


def test_cli_allow_file_and_terms_file(repo):
    (repo / "allow.txt").write_text("# ordinary English here\nrisk\n")
    res = run_cli(repo, WHOLE_TREE="true", FAIL="true", ALLOW_FILE="allow.txt")
    assert res.returncode == 0
    (repo / "terms.txt").write_text("new thing\n")
    (repo / "t.qmd").write_text("::: {#exm-t}\n\nA new thing.\n\n:::\n")
    git(repo, "add", "t.qmd")
    res = run_cli(repo, WHOLE_TREE="true", FAIL="true", ALLOW_FILE="allow.txt", TERMS_FILE="terms.txt")
    assert res.returncode == 1 and "t.qmd:3" in res.stdout


def test_cli_paths_ignore(repo):
    res = run_cli(repo, WHOLE_TREE="true", FAIL="true", PATHS_IGNORE="old.qmd, new.qmd")
    assert res.returncode == 0


def test_cli_moved_line_is_not_new(repo):
    # Splitting a file moves lines; a first use the base already carried is not reflagged.
    text = (repo / "old.qmd").read_text()
    (repo / "moved.qmd").write_text(text)
    (repo / "old.qmd").write_text("Nothing left here.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "move")
    res = run_cli(repo, BASE_REF="main", FAIL="true")
    assert "moved.qmd" not in res.stdout and "new.qmd:3" in res.stdout


def test_cli_edited_line_with_the_same_first_use_is_still_flagged(repo):
    (repo / "old.qmd").write_text("::: {#exm-o}\n\nThe risk was here, and still is.\n\n:::\n")
    git(repo, "commit", "-q", "-am", "edit")
    res = run_cli(repo, BASE_REF="main", FAIL="true")
    assert "old.qmd:3" in res.stdout


def test_parse_added_lines_ignores_body_lines_that_look_like_headers(tmp_path):
    diff = (
        "diff --git a/a.qmd b/a.qmd\n--- a/a.qmd\n+++ b/a.qmd\n"
        "@@ -1,0 +2,2 @@\n++ not a header\n+++ b/also not a header\n"
    )
    assert ctl.parse_added_lines(diff, tmp_path) == {tmp_path / "a.qmd": {2, 3}}


def test_parse_added_lines_drops_lines_the_diff_also_deletes(tmp_path):
    diff = (
        "--- a/a.qmd\n+++ b/a.qmd\n@@ -3,1 +0,0 @@\n-The risk was here.\n"
        "--- a/b.qmd\n+++ b/b.qmd\n@@ -0,0 +1,2 @@\n+The risk was here.\n+A new line.\n"
    )
    out = ctl.parse_added_lines(diff, tmp_path)
    assert out[tmp_path / "b.qmd"] == {2}


TAYLOR_DEF = """\
:::{#def-linear-approximation}

#### Linear approximation (first-order Taylor approximation, first-order Taylor expansion)

The **linear approximation** (also called the **first-order Taylor expansion**) of $f$ is a line.

:::
"""


@pytest.fixture
def prereq_repo(tmp_path):
    """A repo whose page uses a term that only a prerequisite site defines."""
    site = tmp_path / "prereq-site"
    site.mkdir()
    (site / "calculus.qmd").write_text(TAYLOR_DEF)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "base.qmd").write_text("# Base\n\nText.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "pr")
    (repo / "ex.qmd").write_text(
        "::: {#exr-a}\n\nWrite the first-order Taylor expansion of the cost.\n\n:::\n"
    )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "pr")
    return repo, site


def test_cli_terms_from_a_prerequisite_site_are_enforced(prereq_repo):
    repo, site = prereq_repo
    res = run_cli(repo, BASE_REF="main", FAIL="true", TERMS_DIRS=str(site))
    assert res.returncode == 1
    assert "ex.qmd:3" in res.stdout and "first-order taylor expansion" in res.stdout.lower()
    assert "calculus.qmd" not in res.stdout


NARROW_DEFS = """\
:::{#def-mean}

#### Mean

The **mean** of a vector is the average of its entries.

:::

:::{#def-diagonal-matrix}

#### Diagonal matrix

A **diagonal matrix** is zero off its **column of $A$** entries.

:::
"""


def test_cli_phrases_dirs_teach_only_whole_phrases(prereq_repo, tmp_path):
    repo, _ = prereq_repo
    site = tmp_path / "narrow-site"
    site.mkdir()
    (site / "linear.qmd").write_text(NARROW_DEFS)
    (repo / "ex.qmd").write_text(
        "::: {#exr-a}\n\nThe mean is known.\n\nMove a column of numbers.\n\nWrite the diagonal matrix.\n\n:::\n"
    )
    git(repo, "commit", "-q", "-am", "use")
    res = run_cli(repo, BASE_REF="main", FAIL="true", PHRASES_DIRS=str(site))
    assert res.returncode == 1
    found = [line for line in res.stdout.splitlines() if line.startswith("  ")]
    assert len(found) == 1 and found[0].startswith("  ex.qmd:7: [unlinked-first-use] 'diagonal matrix'")
    res = run_cli(repo, BASE_REF="main", FAIL="true", TERMS_DIRS=str(site), PHRASES_DIRS=str(site))
    assert "'mean' is a defined term" in res.stdout


@pytest.mark.parametrize("key,whole", [
    ("mutual information", True), ("minimum description length", True), ("almost surely", True),
    ("entropy", False), ("matrix of", False), ("entropy given", False), ("information about", False),
    ("almost every", False), ("on average", False), ("these codes", False),
])
def test_a_whole_phrase_has_no_function_word_at_either_end(key, whole):
    assert ctl.is_whole_phrase(key) is whole


SITES_STEP_RE = re.compile(r"        id: terms-from\n.*?        run: \|\n(.*?)(?=\n      - name:)", re.S)


@pytest.mark.parametrize("repo,terms,phrases", [
    ("Morrison-Lab/pds", "mds", "lads vcods"),
    ("Morrison-Lab/sds", "mds pds", "lads vcods"),
    ("Morrison-Lab/itds", "mds pds", "lads vcods"),
    ("Morrison-Lab/rme", "mds pds sds", "lads vcods"),
    ("Morrison-Lab/lds", "mds pds sds", "lads vcods itds"),
    ("Morrison-Lab/mlg", "mds pds sds lds", "lads vcods itds"),
    ("Morrison-Lab/dds", "mds pds sds lds", "lads vcods itds"),
    ("someone/else", "", ""),
])
def test_the_workflow_reads_the_sites_before_each_repository(tmp_path, repo, terms, phrases):
    """Run the workflow's own step, with a `git` that makes an empty clone (gha#3259)."""
    workflow = (SCRIPT.parents[1] / ".github/workflows/check-term-links.yml").read_text()
    step = textwrap.dedent(SITES_STEP_RE.search(workflow).group(1))
    fake_git = tmp_path / "bin" / "git"
    fake_git.parent.mkdir()
    fake_git.write_text('#!/usr/bin/env bash\nmkdir -p "${@: -1}"\n')
    fake_git.chmod(0o755)
    output = tmp_path / "output"
    subprocess.run(["bash", "-c", step], check=True, env={
        "PATH": f"{fake_git.parent}:{os.environ['PATH']}", "REPO": repo, "TERMS_FROM": "", "PHRASES_FROM": "",
        "GH_TOKEN": "x", "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output)})
    read = dict(line.split("=", 1) for line in output.read_text().splitlines())
    names = {key: " ".join(d.rsplit("__", 1)[1] for d in dirs.split()) for key, dirs in read.items()}
    assert names == {"dirs": terms, "phrases-dirs": phrases}


def test_cli_without_terms_dirs_the_prerequisite_term_is_unknown(prereq_repo):
    repo, _ = prereq_repo
    res = run_cli(repo, BASE_REF="main", FAIL="true")
    assert res.returncode == 0


def test_cli_linked_prerequisite_term_passes(prereq_repo):
    repo, site = prereq_repo
    (repo / "ex.qmd").write_text(
        "::: {#exr-a}\n\nWrite the [first-order Taylor expansion](https://x.org/c.html#def-linear-approximation) of the cost.\n\n:::\n"
    )
    git(repo, "commit", "-q", "-am", "link")
    res = run_cli(repo, BASE_REF="main", FAIL="true", TERMS_DIRS=str(site))
    assert res.returncode == 0


def test_cli_missing_terms_dir_warns_and_continues(prereq_repo):
    repo, _ = prereq_repo
    res = run_cli(repo, BASE_REF="main", FAIL="true", TERMS_DIRS="/no/such/dir")
    assert res.returncode == 0 and "not found" in res.stderr


def test_function_words_and_generic_nouns_are_not_terms():
    # gha#1488: a prerequisite site tags "and", "not" and "number" as terms.
    for word in ("and", "not", "number", "values", "that", "also"):
        assert not ctl.usable_term(word, set()), word
    for word in ("therefore", "thus", "hence", "computes", "using"):  # gha#1498
        assert not ctl.usable_term(word, set()), word
    assert ctl.usable_term("risk", set())
    assert ctl.usable_term("test set", set())


def test_ordinary_words_defined_in_a_prerequisite_are_not_flagged():
    defs = (
        "::: {#def-conjunction}\n\n#### Conjunction\n\n"
        "A **conjunction** holds when both parts hold, written with **and**; "
        "a [number](#def-number) has a [value](#def-value).\n\n:::\n"
    )
    page = "::: {#exm-a}\n\nThe sum and the number of values are not equal.\n\n:::\n"
    assert run_text(page, {"d.qmd": defs}) == []


@pytest.mark.parametrize("div_id", ["sol-b", "exr-b", "exm-b", "thm-b", "prf-b"])
def test_worked_div_in_the_defining_file_is_checked(div_id):
    """gha#1316, gha#1539: a solution in the same file as the definition was never checked."""
    page = (
        RISK_DEF
        + f"\n::: {{#{div_id}}}\n\nThe risk is large here.\n\n:::\n"
    )
    assert rules(run_text(page)) == [("unlinked-first-use", "risk")]


def test_proof_class_div_in_the_defining_file_is_checked():
    page = RISK_DEF + "\n::: {.proof}\n\nThe risk is large here.\n\n:::\n"
    assert rules(run_text(page)) == [("unlinked-first-use", "risk")]


def test_source_callout_beside_the_definition_stays_exempt():
    page = RISK_DEF + "\n::: {#rem-source-risk}\n\nThe risk is defined as in the text.\n\n:::\n"
    assert run_text(page) == []


ENTROPY_DEF = """\
::: {#def-entropy}

#### Entropy

The **entropy** of a variable is its expected surprisal.

:::
"""


@pytest.mark.parametrize(
    "title,plural",
    [
        ("Entropy", "entropies"),
        ("Matrix", "matrices"),
        ("Hypothesis", "hypotheses"),
        ("Maximum", "maxima"),
        ("Criterion", "criteria"),
        ("Half", "halves"),
        ("Loss function", "loss functions"),
    ],
)
def test_irregular_plural_of_a_defined_term_is_flagged(title, plural):
    """gha#1630: only a trailing s or es used to count as a plural."""
    definition = f"::: {{#def-t}}\n\n#### {title}\n\nA **{title.lower()}** is x.\n\n:::\n"
    page = f"::: {{#sol-a}}\n\nAll finite {plural} are fine.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": definition})) == [("unlinked-first-use", title.lower())]


def test_a_linked_singular_covers_a_plural_in_the_same_div():
    page = "::: {#sol-a}\n\nThe [entropy](d.qmd#def-entropy) of two entropies.\n\n:::\n"
    assert run_text(page, {"d.qmd": ENTROPY_DEF}) == []


def test_parenthetical_alias_and_dashed_term_are_learned():
    """gha#1631: the title's parenthetical is an alias, and an en dash is part of a term."""
    definition = (
        "::: {#def-kl}\n\n#### Kullback\u2013Leibler divergence (KL divergence)\n\nx\n\n:::\n"
    )
    masked, _ = ctl.preprocess(definition.splitlines())
    assert set(ctl.harvest_terms(masked, set())) == {
        "kullback leibler divergence",
        "kl divergence",
    }
    page = "::: {#sol-a}\n\nThe KL divergence is large.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": definition})) == [("unlinked-first-use", "kl divergence")]


POSITIVE_DEF = """::: {#def-positive-classification}

a **positive classification**
(also called **positive**) is a prediction of the target class.

:::
"""


def test_one_word_alias_of_a_multiword_term_is_not_learned():
    """gha#1635: "positive" for "positive classification" is an ordinary adjective elsewhere."""
    masked, _ = ctl.preprocess(POSITIVE_DEF.splitlines())
    assert set(ctl.harvest_terms(masked, set())) == {"positive classification"}
    page = "::: {#exm-a}\n\nEvery value has positive probability.\n\n:::\n"
    assert run_text(page, {"d.qmd": POSITIVE_DEF}) == []
    page = "::: {#exm-a}\n\nThis is a positive classification.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": POSITIVE_DEF})) == [
        ("unlinked-first-use", "positive classification")
    ]


def test_link_text_still_teaches_a_one_word_alias():
    text = "See the [affirmative](https://x.github.io/sds/c.html#def-positive-classification).\n"
    masked, _ = ctl.preprocess((POSITIVE_DEF + text).splitlines())
    assert "affirmative" in ctl.harvest_terms(masked, set())


@pytest.mark.parametrize("title", ["sample mean, mean", "mean, sample mean", "sample mean or mean"])
def test_listed_alias_is_learned_in_either_order(title):
    """gha#1636: a plainly listed alias is a term whichever side of the multi-word term it sits."""
    definition = "::: {#def-m}\n\nThe **" + title + "** is x.\n\n:::\n"
    masked, _ = ctl.preprocess(definition.splitlines())
    assert {"mean", "sample mean"} <= set(ctl.harvest_terms(masked, set()))


def test_drop_sibling_moves_keeps_original_file_split(tmp_path):
    (tmp_path / "orig.qmd").write_text("Setup text for the risk.\n  - The risk was here.\nOnly here.\n")
    (tmp_path / "part.qmd").write_text("Setup text for the risk.\n1. The risk was here.\nBrand new line.\n")
    added = {tmp_path / "part.qmd": {1, 2, 3}}
    assert ctl.drop_sibling_moves(added) == {tmp_path / "part.qmd": {3}}


def test_drop_sibling_moves_ignores_other_directories(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "orig.qmd").write_text("Setup text for the risk.\n")
    (tmp_path / "sub" / "part.qmd").write_text("Setup text for the risk.\n")
    added = {tmp_path / "sub" / "part.qmd": {1}}
    assert ctl.drop_sibling_moves(added) == added


def test_drop_sibling_moves_ignores_lines_the_sibling_also_adds(tmp_path):
    (tmp_path / "a.qmd").write_text("A brand new sentence.\n")
    (tmp_path / "b.qmd").write_text("A brand new sentence.\n")
    added = {tmp_path / "a.qmd": {1}, tmp_path / "b.qmd": {1}}
    assert ctl.drop_sibling_moves(added) == added

MARGINAL_DEF = """
::: {#def-marginal-density}

#### Marginal density

The **marginal density** of a variable is its density with the others integrated out.

:::

::: {#def-fitted-value}

#### Fitted value

A **fitted value** is a model's prediction.

:::
"""


PDF_DEF = """
::: {#def-pdf}

#### Probability density function

A **probability density function** integrates to a probability.

:::
"""


def test_link_on_part_of_target_title_is_partial_link():
    page = "A [probability](d.qmd#def-pdf) density is used.\n"
    assert rules(run_text(page, {"d.qmd": PDF_DEF})) == [("partial-link", "probability")]


def test_link_that_stops_before_about_is_partial_link():
    """"about" ends no learned phrase, but a title can hold it (gha#3274's review)."""
    defs = "::: {#def-bet}\n\n#### Statement about chance\n\nA **statement about chance** is a claim.\n\n:::\n"
    page = "A [statement](d.qmd#def-bet) about odds is used.\n"
    assert rules(run_text(page, {"d.qmd": defs})) == [("partial-link", "statement")]


def test_link_before_a_defined_longer_phrase_is_reported_once():
    page = "A [marginal](d.qmd#def-marginal-density) density is used.\n"
    assert rules(run_text(page, {"d.qmd": MARGINAL_DEF})) == [("partial-link", "marginal density")]


def test_link_on_whole_target_title_is_clean():
    page = "A [marginal density](d.qmd#def-marginal-density) is used.\n"
    assert rules(run_text(page, {"d.qmd": MARGINAL_DEF})) == []


def test_following_word_outside_target_title_is_clean():
    page = "A [fitted](d.qmd#def-fitted-value) probability is used.\n"
    assert rules(run_text(page, {"d.qmd": MARGINAL_DEF})) == []


CV_DEF = """
::: {#def-cross-validation}

#### $k$-fold cross-validation

**$k$-fold cross-validation** splits the pairs into $k$ folds.

:::
"""


@pytest.mark.parametrize("prefix", ["10-fold", "ten-fold", "$K$-fold", "Five-fold"])
def test_word_before_link_from_target_title_is_partial_link(prefix):
    page = f"Estimate it by {prefix} [cross-validation](d.qmd#def-cross-validation).\n"
    found = run_text(page, {"d.qmd": CV_DEF})
    assert rules(found) == [("partial-link", "cross validation")]
    assert f"'{prefix} cross-validation'" in found[0].message


def test_whole_phrase_with_number_linked_is_clean():
    page = "Estimate it by [10-fold cross-validation](d.qmd#def-cross-validation).\n"
    assert rules(run_text(page, {"d.qmd": CV_DEF})) == []


def test_word_before_link_outside_target_title_is_clean():
    page = "Estimate it by repeated [cross-validation](d.qmd#def-cross-validation).\n"
    assert rules(run_text(page, {"d.qmd": CV_DEF})) == []


def test_function_word_before_link_is_clean():
    # "over" is a word of this title, but a function word never extends a term.
    mixture = "::: {#def-mixture}\n\n#### Mixture over components\n\nA **mixture** averages.\n\n:::\n"
    page = "Averaged over [components](d.qmd#def-mixture) here.\n"
    assert rules(run_text(page, {"d.qmd": mixture})) == []


def test_link_over_math_only_is_clean():
    mean = "::: {#def-sample-mean}\n\n#### Sample mean\n\nThe **sample mean** averages.\n\n:::\n"
    page = "Compute the sample [$\\bar x$](d.qmd#def-sample-mean) now.\n"
    assert rules(run_text(page, {"d.qmd": mean})) == []


def test_word_before_link_already_in_the_link_is_clean():
    page = "Use validation [cross-validation](d.qmd#def-cross-validation) here.\n"
    assert rules(run_text(page, {"d.qmd": CV_DEF})) == []


def test_defined_longer_phrase_before_link_is_reported_once():
    page = "We fit a logistic [regression](#def-logistic-regression).\n"
    assert rules(run_text(page, {"d.qmd": LOGISTIC_DEFS})) == [("partial-link", "logistic regression")]


def test_prefix_on_the_previous_line_is_not_read():
    page = "Estimate it by 10-fold \n[cross-validation](d.qmd#def-cross-validation).\n"
    assert rules(run_text(page, {"d.qmd": CV_DEF})) == []


def test_message_does_not_take_punctuation_before_the_count():
    page = "Estimate it (10-fold [cross-validation](d.qmd#def-cross-validation)).\n"
    found = run_text(page, {"d.qmd": CV_DEF})
    assert "'10-fold cross-validation'" in found[0].message


def test_word_before_link_reported_only_on_added_line():
    page = "Estimate it by 10-fold [cross-validation](d.qmd#def-cross-validation).\n"
    assert rules(run_text(page, {"d.qmd": CV_DEF}, added={5})) == []


def test_partial_link_on_untouched_line_is_not_reported():
    page = "A [marginal](d.qmd#def-marginal-density) density estimate is used.\n"
    assert rules(run_text(page, {"d.qmd": MARGINAL_DEF}, added={5})) == []


@pytest.mark.parametrize(("text", "learned"), [
    ("The power set, in the course notes", {"power set"}),  # Morrison-Lab/mcsg
    ("the power set; see the course notes", {"power set"}),
    ("power set (in the course notes)", {"power set"}),
    ("power set (course notes, week two)", {"power set"}),
    ("mean squared error (MSE)", {"mean squared error", "mse"}),
    ("receiver operating characteristic (ROC curve)",
     {"receiver operating characteristic", "roc curve"}),
    ("probability mass function (pmf)", {"probability mass function", "pmf"}),
    ("the cumulative distribution function (cdf), in the notes",
     {"cumulative distribution function", "cdf"}),
    ("k-nearest neighbors (k-NN)", {"k nearest neighbors", "k nn"}),
    ("k-nearest neighbors (k-nn)", {"k nearest neighbors", "k nn"}),
    ("t-distributed stochastic neighbor embedding (t-SNE)",
     {"t distributed stochastic neighbor embedding", "t sne"}),
    ("sample covariance (cov)", {"sample covariance", "cov"}),
    ("test error (test)", {"test error"}),  # a word of the term, not short for one
    ("power set (mcs)", {"power set"}),  # a course name, not its initials
    ("power set (below)", {"power set"}),
    ("power set or set of subsets", {"power set", "set of subsets"}),
    (", in the course notes", set()),
])
def test_link_text_teaches_only_the_term(text, learned):
    """A phrase after the term is about the link, not a second name (gha#2392)."""
    url = "https://morrison-lab.github.io/mcs/chapters/sets.html#def-power-set"
    masked, _ = ctl.preprocess([f"See [{text}]({url})."])
    assert set(ctl.harvest_terms(masked, set())) == learned


def test_a_def_div_title_still_lists_its_aliases():
    masked, _ = ctl.preprocess(["::: {#def-power-set}", "# Power set, set of subsets", ":::"])
    assert set(ctl.harvest_terms(masked, set())) == {"power set", "set of subsets"}


def test_common_word_from_link_only_is_not_a_term():
    masked, _ = ctl.preprocess("See a [linear](https://x.io/m.html#def-linear-map) map.\n".splitlines())
    assert "linear" not in ctl.harvest_terms(masked, set())


def test_common_word_from_def_title_is_still_a_term():
    masked, _ = ctl.preprocess("::: {#def-linear}\n\n#### Linear\n\nA **linear** function.\n\n:::\n".splitlines())
    assert "linear" in ctl.harvest_terms(masked, set())


def test_uncommon_one_word_link_term_is_still_learned():
    masked, _ = ctl.preprocess("See the [estimator](https://x.io/m.html#def-estimator).\n".splitlines())
    assert "estimator" in ctl.harvest_terms(masked, set())


FENCE = "`" * 3


def test_a_code_fence_is_not_prose():
    page = f"{FENCE}\nThe risk is code.\n{FENCE}\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


@pytest.mark.parametrize("prefix", ["> ", ">", "> > ", "  > "])
def test_a_code_fence_inside_a_blockquote_is_not_prose(prefix):
    # gha#1905: the quote marker hid the fence, so the code was read as prose.
    page = f"{prefix}{FENCE}\n{prefix}The risk is code.\n{prefix}{FENCE}\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_lazy_line_stays_inside_a_quoted_fence():
    # Pandoc carries an unquoted line into a quoted fence as a lazy continuation,
    # so the fence still closes at the next quoted fence and the prose after it is read.
    page = f"> {FENCE}\n> code\nlazy\n> {FENCE}\n> The risk is prose.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [5]


def test_a_blank_line_ends_a_quoted_fence():
    # The blank line ends the blockquote and clears the fence, so line 4 is prose,
    # even though a later unquoted fence pair follows.
    page = f"> {FENCE}\n> code\n\nThe risk is prose.\n\n{FENCE}\nx\n{FENCE}\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [4]


def test_a_line_blank_inside_a_shallower_quote_ends_a_quoted_fence():
    # ">" alone ends the inner ">>" quote and clears its fence, so line 3 is prose.
    page = f">> {FENCE}\n>\n>> The risk is prose.\n>> {FENCE}\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [3]


def test_a_line_blank_at_the_fence_depth_stays_code():
    # ">" alone inside a ">" fence is a blank code line, not the end of the quote.
    page = f"> {FENCE}\n>\n> The risk is code.\n> {FENCE}\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_quote_marker_inside_an_unquoted_fence_does_not_end_it():
    page = f"{FENCE}\ncode\n\nThe risk is code.\n> quoted code\n{FENCE}\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_a_quoted_fence_line_inside_an_unquoted_fence_does_not_close_it():
    # Pandoc keeps `> ```` inside an unquoted block as code.
    page = f"{FENCE}\ncode\n> {FENCE}\nThe risk is code.\n{FENCE}\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


def test_an_unquoted_fence_closes_a_quoted_one():
    # Pandoc reads a bare fence as closing a quoted one, so the next line is prose.
    page = f"> {FENCE}\n> code\n{FENCE}\nThe risk is after.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [4]


TILDES = "~" * 3


@pytest.mark.parametrize("prefix", ["", "> "])
def test_a_tilde_fence_is_not_prose(prefix):
    page = f"{prefix}{TILDES}\n{prefix}The risk is code.\n{prefix}{TILDES}\n{prefix}The risk is prose.\n"
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [4]


@pytest.mark.parametrize("prefix", ["", "> "])
def test_a_backtick_line_does_not_close_a_tilde_fence(prefix):
    # A closer must use the opener's character, so the backtick line is code.
    page = (f"{prefix}{TILDES}\n{prefix}{FENCE}\n{prefix}The risk is code.\n"
            f"{prefix}{TILDES}\n{prefix}The risk is prose.\n")
    assert [f.line for f in run_text(page, {"d.qmd": RISK_DEF})] == [5]


def test_a_setext_heading_right_after_a_div_closes_is_a_heading():
    # Flash review of gha#1906: the title after a closing fence is a heading, not prose.
    page = "::: {#exm-a}\nbody\n:::\nThe risk\n---\n\nText.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}) == []


TABSET_DEF = """\
::: {#def-curve}

#### Curve

A **curve** is a plotted function.

::: {.panel-tabset group="language"}

### R

R code.

### Python

Python code.

:::

:::
"""


def _harvest(text):
    masked, _ = ctl.preprocess(text.splitlines())
    return ctl.harvest_terms(masked, set())


def test_a_tab_heading_inside_a_definition_is_not_a_term():
    # lds#2355: "### Python" in a def div's code tabset made every "Python" a term.
    terms = _harvest(TABSET_DEF)
    assert "curve" in terms
    assert "python" not in terms
    assert "r" not in terms


def test_a_tab_heading_does_not_enter_the_def_words():
    masked, _ = ctl.preprocess(TABSET_DEF.splitlines())
    assert ctl.harvest_def_words(masked)["def-curve"] == {"curve"}


def test_a_heading_after_the_tabset_closes_is_still_a_term():
    text = (
        "::: {#def-curve}\n\n#### Curve\n\n"
        "::: {.panel-tabset}\n\n### Python\n\nCode.\n\n:::\n\n"
        "#### Plot\n\n:::\n"
    )
    terms = _harvest(text)
    assert "plot" in terms
    assert "python" not in terms


VARIANCE_DEF = """
::: {#def-variance}

#### Variance of a random variable

The **variance of** a random variable is its expected squared deviation.

:::
"""


def test_preposition_before_link_is_clean():
    page = "The class of [variance](d.qmd#def-variance) 1 wins.\n"
    assert rules(run_text(page, {"d.qmd": VARIANCE_DEF})) == []


def test_hyphenated_word_before_link_that_is_not_a_count_is_clean():
    page = "The in-sample [mean squared error](d.qmd#def-mse) falls.\n"
    mse = "::: {#def-mse}\n\n#### Sample mean squared error\n\nThe **sample mean squared error** is an average.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": mse})) == []


def test_unlinked_first_use_names_the_whole_counted_phrase():
    page = "See [cross-validation](d.qmd#def-cross-validation).\n\n## Next\n\nUse 5-fold cross-validation here.\n"
    found = [f for f in run_text(page, {"d.qmd": CV_DEF}) if f.rule == "unlinked-first-use"]
    assert len(found) == 1
    assert "'5-fold cross-validation' is a defined term" in found[0].message
    assert "the whole phrase" in found[0].message


def test_function_word_after_link_from_target_title_is_clean():
    lasso = "::: {#def-lasso}\n\n#### Lasso (least absolute shrinkage and selection operator)\n\nThe **lasso** penalizes.\n\n:::\n"
    page = "Fit the [lasso](d.qmd#def-lasso) and ridge regression.\n"
    assert rules(run_text(page, {"d.qmd": lasso})) == []


def test_parse_added_lines_drops_lines_whose_only_change_is_a_link_target(tmp_path):
    # A page split repoints old.html#id to new.html#id; the prose is unchanged.
    diff = (
        "--- a/a.qmd\n+++ b/a.qmd\n@@ -3,1 +3,2 @@\n"
        "-The [risk](old.html#def-risk) was here.\n"
        "+The [risk](new.html#def-risk) was here.\n"
        "+The risk is new.\n"
    )
    out = ctl.parse_added_lines(diff, tmp_path)
    assert out[tmp_path / "a.qmd"] == {4}


TOUCHED = "unlinked-first-use-in-touched-div"
TWO_DIVS = """::: {#rem-a}

The risk is old text.
A new sentence.

:::

::: {#rem-b}

The risk is old text here too.

:::
"""


def touched(text, added):
    found = run_text(text, {"d.qmd": RISK_DEF}, added=added, touched_divs=True)
    return [(f.line, f.rule) for f in found]


def test_an_old_line_of_an_edited_div_is_reported_under_its_own_rule():
    assert touched(TWO_DIVS, {4}) == [(3, TOUCHED)]


def test_an_unlinked_old_use_does_not_hide_the_one_a_diff_adds():
    page = "The risk is old.\n\nA second sentence on the risk.\n\nA third one on the risk.\n"
    found = run_text(page, {"d.qmd": RISK_DEF}, added={3, 5})
    assert [(f.line, f.rule) for f in found] == [(3, "unlinked-first-use")]
    assert "Line 1 used it first, with no link" in found[0].message


def test_an_unlinked_old_use_before_a_tabset_is_named_for_the_use_added_in_a_tab():
    page = "\n".join([
        "::: {#exm-a}", "", "The risk is old.", "", "::: {.panel-tabset}", "", "## R", "",
        "The risk in a tab.", "", ":::", "", ":::", ""])
    found = run_text(page, {"d.qmd": RISK_DEF}, added={9})
    assert [(f.line, f.rule) for f in found] == [(9, "unlinked-first-use")]
    assert "Line 3 used it first, with no link" in found[0].message


def test_a_linked_old_use_covers_the_one_a_diff_adds():
    page = "The [risk](#def-risk) is old.\n\nA second sentence on the risk.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}, added={3}) == []


def test_a_linked_new_use_after_an_unlinked_old_one_is_enough():
    page = "The risk is old.\n\nA [risk](#def-risk) here, and the risk again.\n"
    assert run_text(page, {"d.qmd": RISK_DEF}, added={3}) == []


def test_touched_divs_is_off_by_default():
    assert run_text(TWO_DIVS, {"d.qmd": RISK_DEF}, added={4}) == []


def test_a_new_line_keeps_the_ordinary_rule():
    assert touched(TWO_DIVS, {3}) == [(3, "unlinked-first-use")]


def test_a_blank_or_fence_line_does_not_edit_a_div():
    assert touched(TWO_DIVS, {1, 2, 5, 6}) == []


def test_an_edited_section_is_read_whole_but_its_divs_and_neighbors_are_not():
    page = (
        "## One\n\nThe risk here.\n\nNew prose.\n\n::: {#rem-c}\n\nThe risk there.\n\n:::\n\n"
        "## Two\n\nThe risk again.\n"
    )
    assert touched(page, {5}) == [(3, TOUCHED)]


@pytest.mark.parametrize("middle", ["::: {.callout-note}\nAside.\n:::", "**Part two.**\n\n### Sub"])
def test_a_nested_div_or_a_heading_does_not_split_an_edited_div(middle):
    page = f"::: {{#thm-a}}\nThe risk here.\n\n{middle}\n\nNew tail.\n:::\n"
    tail = page.splitlines().index("New tail.") + 1
    assert touched(page, {tail}) == [(2, TOUCHED)]


def test_an_edit_in_a_nested_div_does_not_reach_the_outer_div():
    page = "::: {#thm-a}\nThe risk here.\n\n::: {.callout-note}\nAside.\n:::\n:::\n"
    assert touched(page, {5}) == []


def test_an_allowed_old_line_passes_and_leaves_the_next_use_as_the_first():
    page = TWO_DIVS.replace("The risk is old text.", "The risk. <!-- check-term-links: allow: x -->\nThe risk.")
    assert touched(page, {5}) == [(4, TOUCHED)]


def test_a_linked_first_use_leaves_nothing_to_report():
    page = TWO_DIVS.replace("The risk is old text.", "The [risk](d.html#def-risk) is old text.")
    assert touched(page, {4}) == []


def test_the_touched_divs_input_reaches_the_script():
    root = Path(ctl.__file__).resolve().parent
    action = (root / "action.yml").read_text()
    workflow = (root.parent / ".github/workflows/check-term-links.yml").read_text()
    assert "TERM_LINKS_TOUCHED_DIVS: ${{ inputs.touched-divs }}" in action
    assert "touched-divs: ${{ inputs.touched-divs }}" in workflow
    assert 'env("TERM_LINKS_TOUCHED_DIVS", "false")' in (root / "check-term-links.py").read_text()


@pytest.mark.parametrize("value,code", [("true", 1), ("false", 0)])
def test_main_reads_touched_divs_from_the_environment(tmp_path, monkeypatch, capsys, value, code):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "d.qmd").write_text(RISK_DEF)
    page = tmp_path / "page.qmd"
    page.write_text(TWO_DIVS.replace("A new sentence.\n", ""))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    page.write_text(TWO_DIVS)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["check-term-links.py"])
    monkeypatch.setenv("TERM_LINKS_BASE_REF", "HEAD")
    monkeypatch.setenv("TERM_LINKS_TOUCHED_DIVS", value)
    assert ctl.main() == code
    assert (f"line=3,title=Term link::[{TOUCHED}]" in capsys.readouterr().out) == bool(code)


AUG_DEF = """\
::: {#def-augmented-vector}

#### Augmented vector

The **augmented vector** of $\\vx$ is

$$\\aug{\\vx} \\eqdef \\pvec{1, x_1, \\ldots, x_p}$$

:::
"""


def run_macros(tmp_path, page, site=AUG_DEF, allow="", own="", extra=()):
    """The unlinked-macro findings of a whole-tree run over `page`, with `site` as a prerequisite."""
    repo, other = tmp_path / "repo", tmp_path / "site"
    repo.mkdir()
    other.mkdir()
    (other / "d.qmd").write_text(site)
    (repo / "page.qmd").write_text(page)
    if own:
        (repo / "own.qmd").write_text(own)
    (repo / "allow.txt").write_text(allow)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("TERM_LINKS_")}
    args = ["--whole-tree", "true", "--terms-dirs", str(other), "--allow-file", "allow.txt"]
    out = subprocess.run(
        [sys.executable, str(SCRIPT), *args, *(extra or ["--macros", "true"])],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    assert out.returncode in (0, 1), out.stderr
    return [line.strip() for line in out.stdout.splitlines()
            if line.startswith("  ") and "[unlinked-macro]" in line]


def test_unlinked_macro_is_reported_once_with_its_definition(tmp_path):
    found = run_macros(tmp_path, "Stack $\\aug{\\vx_1}$ and\n$\\aug{\\vx_2}$.\n")
    assert len(found) == 1
    assert found[0].startswith("page.qmd:1:")
    assert "'\\aug' in #def-augmented-vector" in found[0]


@pytest.mark.parametrize("page", [
    "The [augmented vector](@mds:def-augmented-vector) $\\aug{\\vx}$.\n",
    "Take $\\aug{\\vx}$, the [vector](https://x.io/mds/v.html#def-augmented-vector).\n",
    "`$\\aug{\\vx}$` in code.\n",
    "$$a \\\\aug$$\n",
    "$\\augment{\\vx}$ is another macro.\n",
    "$\\aug{\\vx}$ here. <!-- check-term-links: allow: defined on the slide before -->\n",
])
def test_linked_or_exempt_macro_passes(tmp_path, page):
    assert run_macros(tmp_path, page) == []


@pytest.mark.parametrize("page", [
    "The [shape](@mds:def-augmented-vector-shape) of $\\aug{\\vx}$.\n",
    "$\\aug{\\vx}$ <!-- [v](@mds:def-augmented-vector) -->\n",
    "$\\aug{\\vx}$ and `[v](@mds:def-augmented-vector)`\n",
    "$\\aug{a}$ <!-- check-term-links: allow: why --> \n\n$\\aug{b}$\n",
])
def test_what_is_not_a_link_or_an_exemption(tmp_path, page):
    assert len(run_macros(tmp_path, page)) == 1


@pytest.mark.parametrize("display", [
    "\\hat{y} \\eqdef 1",                  # TeX's own command
    "\\aug{\\vx}_1 \\eqdef 1",             # the macro is only part of the left side
    "\\aug{\\vx} + 1 = 2",
    "\\aug{\\vx} = 1",
    "f(\\aug{\\vx}) \\eqdef 1",
    "\\aug{\\vx} \\le 1",
])
def test_display_that_defines_no_macro_teaches_none(tmp_path, display):
    site = "::: {#def-a}\n\n#### A\n\nAn **a** is\n\n$$" + display + "$$\n\n:::\n"
    assert run_macros(tmp_path, "$\\aug{\\vx}$ and $\\hat{y}$\n", site) == []


@pytest.mark.parametrize("display", [
    "\\aug{\\vx} := 1",
    "\\aug{\\vx} \\, \\triangleq 1",
    "\\begin{aligned}\n\\aug{\\vx} &\\eqdef 1\n\\end{aligned}",
    "\\aug{\\vec{\\vx}}{b}\n  \\coloneqq 1",
])
def test_display_shapes_that_define_a_macro(tmp_path, display):
    site = "::: {#def-a}\n\n#### A\n\nAn **a** is\n\n$$\n" + display + "\n$$\n\n:::\n"
    assert len(run_macros(tmp_path, "$\\aug{\\vx}$\n", site)) == 1


def test_only_the_first_display_of_a_definition_counts(tmp_path):
    site = AUG_DEF.replace("$$\\aug", "$$\\pvec{a} \\eqdef 1$$\n\nand\n\n$$\\aug")
    assert run_macros(tmp_path, "$\\aug{\\vx}$\n", site) == []


def test_macro_with_two_definitions_is_not_learned(tmp_path):
    site = AUG_DEF + "\n" + AUG_DEF.replace("def-augmented-vector", "def-other")
    assert run_macros(tmp_path, "$\\aug{\\vx}$\n", site) == []


def test_macro_the_repository_defines_itself_is_not_learned(tmp_path):
    own = AUG_DEF + "\n<!-- check-term-links: ignore-file -->\n"
    assert run_macros(tmp_path, "$\\aug{\\vx}$\n", own=own) == []


def test_allow_file_macro_is_case_sensitive(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert run_macros(tmp_path / "a", "$\\aug{\\vx}$\n", allow="# notes\n\\aug\n") == []
    assert len(run_macros(tmp_path / "b", "$\\aug{\\vx}$\n", allow="\\Aug\naug\n")) == 1


def test_macros_are_off_by_default(tmp_path):
    assert run_macros(tmp_path, "$\\aug{\\vx}$\n", extra=["--fail", "true"]) == []


def test_macro_finding_needs_the_first_use_on_an_added_line():
    lines = ["$\\aug{a}$", "$\\aug{b}$"]
    masked, _ = ctl.preprocess(lines)
    macros = {"aug": "def-augmented-vector"}
    page = Path("page.qmd")
    assert ctl.unlinked_macros(page, masked, macros, set(), {2}, set()) == []
    assert len(ctl.unlinked_macros(page, masked, macros, set(), {1}, set())) == 1


LINKED_RISK = "The [risk](#def-risk) is low.\n\n"
RISK_FILE = {"defs.qmd": RISK_DEF}


def first_use_lines(text, extra_files=RISK_FILE):
    return [f.line for f in run_text(text, extra_files) if f.rule == "unlinked-first-use"]


def test_prose_after_a_tabset_continues_its_div():
    # lds#3462: the term is linked before the tabset, so the use after it is no first use.
    text = ("::: {#exm-a}\n\n" + LINKED_RISK
            + "::: {.panel-tabset}\n\n### R\n\nThe risk in R.\n\n### Python\n\nThe risk in Python.\n\n:::\n\n"
            + "The risk again.\n\n:::\n")
    assert first_use_lines(text) == []


def test_each_tab_is_read_alone():
    """A link in one tab doesn't serve a reader of the other, or the prose after the tabset."""
    text = ("::: {#exm-a}\n\n::: {.panel-tabset}\n\n### R\n\n" + LINKED_RISK + "#### Detail\n\nThe risk in R.\n\n"
            "### Python\n\nThe risk in Python.\n\n:::\n\nThe risk again.\n\n:::\n")
    lines = text.splitlines()
    assert first_use_lines(text) == [lines.index("The risk in Python.") + 1, lines.index("The risk again.") + 1]


def test_a_nested_tabset_continues_every_div_around_it():
    inner = "::: {.panel-tabset}\n\n### One\n\nThe risk.\n\n:::\n"
    text = ("::: {#exm-a}\n\n" + LINKED_RISK + "::: {.panel-tabset}\n\n### R\n\n" + inner + "\n:::\n\n:::\n")
    assert first_use_lines(text) == []


@pytest.mark.parametrize("middle", ["### Part two", "::: {.callout-note}\nA note.\n:::"])
def test_a_heading_or_nested_div_does_not_restart_a_div(middle):
    text = f"::: {{#exm-a}}\n\n{LINKED_RISK}{middle}\n\nThe risk again.\n\n:::\n"
    assert first_use_lines(text) == []


def test_a_nested_div_that_is_no_tabset_keeps_its_own_scope():
    text = f"::: {{#exm-a}}\n\n{LINKED_RISK}::: {{.callout-note}}\nThe risk.\n:::\n\n:::\n"
    assert len(first_use_lines(text)) == 1


def test_a_tab_outside_divs_is_called_a_tab():
    text = LINKED_RISK + "::: {.panel-tabset}\n\n### R\n\nThe risk in R.\n\n:::\n"
    found = run_text(text, RISK_FILE)
    assert len(found) == 1 and "first use in this tab" in found[0].message


ESTIMATE_DEF = {"defs.qmd": "::: {#def-estimate}\n\n# Estimate\n\nAn **estimate** is a value.\n\n:::\n"
                            "A value is [estimated](#def-estimate).\n"}


def test_an_inflection_of_a_linked_term_is_no_first_use():
    text = "The [estimate](#def-estimate) of $x$ is good. We estimated it, and two estimates agree.\n"
    assert first_use_lines(text, ESTIMATE_DEF) == []
    assert first_use_lines("We estimated it.\n", ESTIMATE_DEF) == [1]


def test_an_inflection_with_its_own_definition_is_a_first_use():
    defs = {"defs.qmd": "::: {#def-kernel}\n\n# Weight\n\n:::\n\n::: {#def-w}\n\n# Weighted\n\n:::\n"}
    text = "The [weight](#def-kernel) is one. It is weighted.\n"
    assert first_use_lines(text, defs) == [1]


def test_arithmetic_words_are_not_terms():
    defs = {"defs.qmd": "::: {#def-matrix-mult}\n\n# Matrix product\n\nA **matrix product**, or **product**.\n\n:::\n"
                        "::: {#def-matrix-equality}\n\nIt **equals** the other.\n\n:::\n"}
    assert first_use_lines("The product $ab$ equals one.\n", defs) == []
    assert first_use_lines("The matrix product is one.\n", defs) == [1]


DATA_DEF = {"defs.qmd": "::: {#def-data-set}\n\n# Data set, data\n\n:::\n"
                        "::: {#def-function}\n\n# Function\n\n:::\n"}


@pytest.mark.parametrize("text", [
    "A data frame holds columns.\n",
    "Two data frames, and a data-frame printer.\n",  # Morrison-Lab/lds#4023
    "Read the data\nframe.\n",
    "The function call fails.\n",
])
def test_a_compound_is_not_a_use_of_its_first_word(text):
    assert run_text(text, DATA_DEF) == []


@pytest.mark.parametrize(("text", "term"), [
    ("The data, framed by theory.\n", "data"),
    ("The data set is small.\n", "data set"),
    ("A data frame holds data.\n", "data"),
    ("The function, called twice.\n", "function"),
])
def test_a_term_beside_a_compound_is_still_flagged(text, term):
    assert rules(run_text(text, DATA_DEF)) == [("unlinked-first-use", term)]


def test_a_defined_compound_is_a_term():
    defs = {"defs.qmd": DATA_DEF["defs.qmd"] + "::: {#def-data-frame}\n\n# Data frame\n\n:::\n"}
    assert rules(run_text("A data frame holds columns.\n", defs)) == [("unlinked-first-use", "data frame")]


@pytest.mark.parametrize(("title", "text", "allowed"), [
    ("List", "Canvas lists every due date.\n", "lists"),
    ("Lists", "Make two lists.\n", "list"),
    ("Leaf", "She leaves early.\n", "leaves"),
    ("Data set", "Two data sets.\n", "data sets"),
])
def test_an_allowed_word_covers_its_singular_and_plural(title, text, allowed):  # gha#1928
    defs = {"defs.qmd": f"::: {{#def-x}}\n\n# {title}\n\n:::\n"}
    assert rules(run_text(text, defs)) != []
    assert run_text(text, defs, allowed=frozenset({allowed})) == []


def test_an_allowed_word_leaves_out_no_other_term():
    defs = {"defs.qmd": "::: {#def-x}\n\n# Linked list\n\n:::\n"}
    found = run_text("A linked list.\n", defs, allowed=frozenset({"lists"}))
    assert rules(found) == [("unlinked-first-use", "linked list")]


def test_equal_is_not_a_term():  # gha#1928
    defs = {"defs.qmd": "::: {#def-matrix-equality}\n\nTwo matrices are **equal** if so.\n\n:::\n"}
    assert run_text("The priors are equal.\n", defs) == []


def test_a_phrase_in_the_allow_file_is_passed_over_whole():
    text = "The data pipeline runs.\n"
    assert rules(run_text(text, DATA_DEF)) == [("unlinked-first-use", "data")]
    assert run_text(text, DATA_DEF, allowed=frozenset({"data pipeline"})) == []


def test_the_message_names_the_other_sense_for_one_word_only():
    assert "link the whole phrase to a section that teaches it" in run_text("The data.\n", DATA_DEF)[0].message
    assert "means something else" not in run_text("The data set.\n", DATA_DEF)[0].message


NATURALS_DEF = """\
::: {#def-nonnegative-integers aliases="def-natural-numbers def-nonneg-ints"}

#### Non-negative integers, natural numbers

The **non-negative integers** start at $0$.

:::
"""


def alias_findings(tmp_path, page, site=False, definition=NATURALS_DEF, **env):
    """The canonical-for-alias lines and exit code of a whole-tree run over `page`."""
    repo, other = tmp_path / "repo", tmp_path / "site"
    repo.mkdir()
    other.mkdir()
    ((other if site else repo) / "d.qmd").write_text(definition)
    (repo / "page.qmd").write_text(page)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    res = run_cli(repo, WHOLE_TREE="true", TERMS_DIRS=str(other), **env)
    return [ln for ln in res.stdout.splitlines() if ln.startswith("::") and "canonical-for-alias" in ln], res


@pytest.mark.parametrize("site", [False, True])
@pytest.mark.parametrize("link", [
    "[natural numbers](#def-nonnegative-integers)",
    "[natural number](https://x.io/mcs/chapters/sets.html#def-nonnegative-integers)",
    "[The natural\nnumbers](sets.qmd#def-nonnegative-integers)",
    "[natural numbers](@mcs:def-nonnegative-integers)",
])
def test_a_link_naming_the_alias_term_uses_the_alias_id(tmp_path, link, site):
    found, res = alias_findings(tmp_path, f"Plain.\n\nTake {link} here.\n", site)
    assert len(found) == 1
    assert found[0].startswith("::warning file=page.qmd,line=3,")
    assert "'def-natural-numbers' instead of 'def-nonnegative-integers'" in found[0]
    assert res.returncode == 0  # a warning even though the check fails by default


@pytest.mark.parametrize("link", [
    "[natural numbers](#def-natural-numbers)",
    "[non-negative integers](#def-nonnegative-integers)",
    "[whole numbers](#def-nonnegative-integers)",
    "[natural numbers](#def-integers)",
    "[natural numbers](#def-nonnegative-integers-order)",
    "`[natural numbers](#def-nonnegative-integers)`",
    "[natural numbers](#def-nonnegative-integers) <!-- check-term-links: allow: the ISO name -->",
])
def test_other_links_to_an_aliased_definition_pass(tmp_path, link):
    found, res = alias_findings(tmp_path, f"Take {link} here.\n")
    assert found == []
    assert "stale-allow" not in res.stdout


@pytest.mark.parametrize("body", [
    "# Covariance (of two variables)\n\nText.",
    "The **covariance** of $X$ and $Y$ is small.",
    "# Joint spread\n\nThe __covariance__ of $X$ and $Y$.",
])
def test_an_alias_that_only_renames_the_id_is_not_another_name(tmp_path, body):
    renamed = f'::: {{#def-cov aliases="def-covariance"}}\n\n{body}\n\n:::\n'
    assert alias_findings(tmp_path, "The [covariance](#def-cov).\n", definition=renamed)[0] == []


def test_a_warning_beside_an_error_still_fails(tmp_path):
    page = "[natural numbers](#def-nonnegative-integers)\n\n# Next\n\nThe non-negative integers.\n"
    found, res = alias_findings(tmp_path, page)
    assert len(found) == 1 and "::error" in res.stdout and res.returncode == 1


LOGISTIC_DEF = """\
::: {#def-logistic-regression}

#### Logistic regression

A **logistic regression** is a [model](#def-statistical-model) for a binary outcome.

:::
"""


def kind_findings(tmp_path, page, site=False, definition=LOGISTIC_DEF, **env):
    """The kind-only-link lines and the result of a whole-tree run over `page`."""
    res = alias_findings(tmp_path, page, site, definition, **env)[1]
    return [ln for ln in res.stdout.splitlines() if ln.startswith("::") and "kind-only-link" in ln], res


@pytest.mark.parametrize("site", [False, True])
@pytest.mark.parametrize("link", [
    "[model](#def-logistic-regression)",
    "[models](https://x.io/rme/logistic.html#def-logistic-regression)",
    "[The\nmodel](@rme:def-logistic-regression)",
    "[our model](logistic.qmd#def-logistic-regression)",
    "[estimate](#def-estimated-balanced-accuracy)",
    "[an estimator](@sds:def-sample-mean)",
    "[probabilities](#def-surv-fn)",
])
def test_a_link_that_names_only_a_kind_is_reported(tmp_path, link, site):
    """gha#3360: the definition may be known, or named by its id alone."""
    found, res = kind_findings(tmp_path, f"Plain.\n\nFit {link} here.\n", site)
    assert len(found) == 1
    assert found[0].startswith("::warning file=page.qmd,line=3,")
    assert "names only a kind of object" in found[0]
    assert res.returncode == 0


@pytest.mark.parametrize("link", [
    "[logistic regression model](#def-logistic-regression)",
    "[estimated balanced accuracy](#def-estimated-balanced-accuracy)",
    "[definition](#def-logistic-regression)",
    "[model](#def-model)",
    "[model](@sds:def-statistical-model)",
    "[probability](@pds:def-probability-measure)",
    "[estimates](https://x.io/sds/estimation.html#def-estimate)",
    "[model](#exm-logistic-regression)",
    "[model](logistic.qmd)",
    "`[model](#def-logistic-regression)`",
    "![[model](#def-logistic-regression)](fit.png)",
    "[model](#def-logistic-regression) <!-- check-term-links: allow: named in the title -->",
])
def test_a_link_with_a_name_or_to_the_kind_itself_passes(tmp_path, link):
    found, res = kind_findings(tmp_path, f"Fit {link} here.\n")
    assert found == []
    assert "stale-allow" not in res.stdout


@pytest.mark.parametrize("site", [False, True])
@pytest.mark.parametrize("body", ["#### Statistical model\n\nText.", "A **model** is a set of distributions."])
def test_a_definition_that_names_itself_by_the_kind_defines_the_kind(tmp_path, body, site):
    definition = f"::: {{#def-family}}\n\n{body}\n\n:::\n"
    assert kind_findings(tmp_path, "Fit the [model](#def-family).\n", site, definition)[0] == []


def test_a_kind_on_the_allow_list_still_names_its_definition(tmp_path):
    """The allow-list excuses unlinked uses of a term, and the definition keeps its name."""
    (tmp_path / "allow.txt").write_text("statistical model\n")
    definition = "::: {#def-family}\n\n#### Statistical model\n\nText.\n\n:::\n"
    assert kind_findings(tmp_path, "Fit the [model](#def-family).\n", definition=definition,
                         ALLOW_FILE=str(tmp_path / "allow.txt"))[0] == []


def test_a_phrases_site_names_its_definitions(tmp_path):
    site = tmp_path / "phrases"
    site.mkdir()
    (site / "models.qmd").write_text("::: {#def-family}\n\n#### Statistical model\n\nText.\n\n:::\n")
    assert kind_findings(tmp_path, "Fit the [model](@sds:def-family).\n", PHRASES_DIRS=str(site))[0] == []


def test_a_definition_whose_id_is_the_kind_defines_the_kind(tmp_path):
    definition = "::: {#def-model}\n\n#### Family of distributions\n\nText.\n\n:::\n"
    assert kind_findings(tmp_path, "Fit the [model](#def-model).\n", definition=definition)[0] == []


def test_an_old_link_that_names_only_a_kind_is_left_alone(repo):
    line = "Fit the [model](#def-logistic-regression).\n"
    git(repo, "checkout", "-q", "main")
    (repo / "fit.qmd").write_text(line)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "old link")
    git(repo, "checkout", "-q", "-b", "later")
    (repo / "fit.qmd").write_text(line + "\n# Next\n\nUse the [estimate](#def-sample-mean).\n")
    git(repo, "add", ".")
    out = run_cli(repo, BASE_REF="main").stdout
    assert "fit.qmd:5: [kind-only-link]" in out
    assert "fit.qmd:1: [kind-only-link]" not in out


CIRCUIT_LINK = "::: {#prf-shannon}\n\nBuild a [circuit](https://x.io/dsa#def-boolean-circuit).\n\n:::\n"
CIRCUIT_USE = "::: {#exm-c}\n\nEach circuit is small.\n\n:::\n"


def test_a_finding_names_the_new_link_that_made_the_word_a_term(repo):
    (repo / "proof.qmd").write_text(CIRCUIT_LINK)
    (repo / "use.qmd").write_text(CIRCUIT_USE)
    git(repo, "add", ".")
    out = run_cli(repo, BASE_REF="main").stdout
    assert [ln for ln in out.splitlines() if "use.qmd:3" in ln and "adds at proof.qmd:3" in ln]
    assert "'risk' a term" not in out  # a definition div teaches that one


def test_a_link_that_was_there_before_is_not_named(repo):
    git(repo, "checkout", "-q", "main")
    (repo / "proof.qmd").write_text(CIRCUIT_LINK)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "link")
    git(repo, "checkout", "-q", "-b", "later")
    (repo / "use.qmd").write_text(CIRCUIT_USE + CIRCUIT_LINK.replace("prf-shannon", "prf-two"))
    git(repo, "add", ".")
    out = run_cli(repo, BASE_REF="main").stdout
    assert "use.qmd:3: [unlinked-first-use]" in out
    assert "is what makes" not in out


@pytest.mark.parametrize("target", ["#def-power-set", "@mcs:def-power-set",
                                    "https://morrison-lab.github.io/mcs/sets.html#def-power-set"])
def test_a_link_to_a_definition_teaches_its_term_in_every_form(target):
    """gha#2764: the short form of a link between lab sites is a definition target too."""
    masked, _ = ctl.preprocess([f"The [power set]({target}) of a set."])
    assert ctl.harvest_terms(masked, set()) == {"power set": {"def-power-set"}}


@pytest.mark.parametrize("target", ["@mcs:thm-power-set", "@def-power-set", "@mcs:def-power-set/x", "mcs:def-power-set"])
def test_other_targets_teach_no_term(target):
    masked, _ = ctl.preprocess([f"The [power set]({target}) of a set."])
    assert not ctl.harvest_terms(masked, set())


@pytest.mark.parametrize("word", ["correct", "size", "images", "largest", "smallest"])
def test_an_ordinary_word_in_a_short_link_is_not_a_term(word):
    masked, _ = ctl.preprocess([f"The [{word}](@mcs:def-power-set) one."])
    assert not ctl.harvest_terms(masked, set())


def test_a_short_link_over_part_of_a_title_is_a_partial_link():
    page = "::: {#exr-a}\n\nFind the [marginal](@pds:def-marginal-density) density.\n\n:::\n"
    assert rules(run_text(page, {"d.qmd": MARGINAL_DEF})) == rules(
        run_text(page.replace("@pds:", "#"), {"d.qmd": MARGINAL_DEF})) != []


@pytest.mark.parametrize("image", [
    '![A curve](a.png){#fig-a fig-alt="A curve whose\nrisk falls\nto {0, 1} and risk."}',
    '![A curve [@key]](a.png){fig-alt="A curve whose\nrisk falls."\nwidth=80%}',
    '![A curve [@key]](a.png){fig-alt="The \\"best\\"\nrisk."}',
    "![A curve [@key]](a.png){fig-alt='The \"best\"\nrisk.'}",
])
def test_multiline_image_attributes_are_not_prose(image):
    # gha#3281: only one-line attributes were blanked after a caption with brackets.
    assert run_text(RISK_DEF + "\n## Next\n\n" + image + "\n") == []
    assert ctl.mask_inline(image).count("\n") == image.count("\n")


def test_prose_after_multiline_image_attributes_is_still_checked():
    text = RISK_DEF + '\n## Next\n\n![A curve](a.png){fig-alt="A\ncurve."} The risk falls.\n'
    assert rules(run_text(text)) == [("unlinked-first-use", "risk")]


@pytest.mark.parametrize("text", [
    '![A](a.png){fig-alt="A curve\n\nof risk."}',  # a blank line inside the quotes
    "![A](a.png){.wide\n\n#fig-a}",               # and outside them
    "The set {a,\nb} of labels",                  # braces that follow no image or link
])
def test_what_is_not_an_attribute_block_stays(text):
    assert ctl.mask_attr_blocks(text) == text


def test_an_escaped_quote_does_not_end_an_attribute():
    image = '![A](a.png){fig-alt="A \\" mark\nand {risk}."}'
    assert ctl.mask_attr_blocks(image).split() == ["![A](a.png)"]


@pytest.mark.parametrize("fence", [
    '::: {.recall title="Recall: noise term"}',
    "::: recall",
    '::: {#rcl-noise .callout-note .recall}',
])
def test_a_recall_div_asks_for_no_definition(fence):
    text = f"{fence}\nA **noise term** is what a mean leaves out.\n:::\n"
    assert rules(run_text(text)) == []


def test_a_div_nested_in_a_recall_div_asks_for_no_definition():
    text = ":::: {.recall}\n::: {.callout-note}\nA **noise term** is left over.\n:::\n::::\n"
    assert rules(run_text(text)) == []


@pytest.mark.parametrize("text", [
    "::: {.recall}\nSee above.\n:::\n\nA **noise term** is left over.\n",
    "::: {.recall-box}\nA **noise term** is left over.\n:::\n",
])
def test_outside_a_recall_div_a_definition_is_still_asked_for(text):
    assert rules(run_text(text)) == [("no-definition", "noise term")]
