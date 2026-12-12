"""Unit tests for check-stub-sections.

Covers what a stub is (a short section whose every sentence says where its
content went, with a link to another page), what is not one (a section that
also says something else, a same-page link, a list, a div, an include, a long
body, a heading inside a div), the allow pragma and its reason, diff scoping,
the skip-not-fallback guard, and the defaults the action, the reusable
workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import os
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_stub_sections", _DIR / "check-stub-sections.py"
)
assert _spec is not None and _spec.loader is not None
css = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(css)


def found(text: str):
    """(line, title) of each finding, for a document string."""
    return [(f.line, f.title) for f in css.scan_file(text.split("\n"))]


# The lds linear-regression stubs of 2026-12-09.
DERIVATION = (
    "# Deriving the solution {#sec-derivation-moved}\n\n"
    "How to find the [coefficients](#def-parameter) that minimize the objective\n"
    "is on the [Deriving the Least-Squares Solution](linear-regression-derivation.qmd) page.\n\n"
    "{{< slidebreak >}}\n"
)
AUTO = (
    "## The Auto lab {#sec-auto-moved}\n\n"
    "The Auto lab and the diagnostics\n"
    "are on five pages of their own.\n"
    "The interaction terms are on the page [Interaction Terms](linear-regression-interactions.qmd).\n"
)


# -- stubs ---------------------------------------------------------------------

def test_location_stub_is_flagged():
    assert found(DERIVATION) == [(1, "Deriving the solution")]


def test_several_location_sentences_are_flagged():
    assert found(AUTO) == [(1, "The Auto lab")]


def test_moved_stub_is_flagged():
    doc = "# Regression\n\nThis section moved to the [Measuring Error](error.qmd#measuring-error) page.\n"
    assert found(doc) == [(1, "Regression")]


def test_moved_to_its_own_page_is_flagged():
    doc = ("## Beyond the logit link {#sec-beyond-logit}\n\n"
           "This section moved to its own page, the [Beyond](beyond.qmd) page.\n")
    assert found(doc) == [(1, "Beyond the logit link")]


def test_link_to_another_site_counts():
    doc = "# BPTT\n\nThis section moved to the [RNN page](https://example.org/rnns.html).\n"
    assert found(doc) == [(1, "BPTT")]


def test_comment_and_shortcode_lines_are_ignored():
    doc = DERIVATION.replace("{{< slidebreak >}}", "<!-- a note -->\n{{< slidebreak >}}")
    assert found(doc) == [(1, "Deriving the solution")]


def test_consecutive_stubs_are_each_flagged():
    doc = DERIVATION + "\n" + "# Regression\n\nThis moved to [E](e.qmd).\n"
    assert [t for _, t in found(doc)] == ["Deriving the solution", "Regression"]


# -- not stubs -----------------------------------------------------------------

def test_section_that_says_something_else_is_clean():
    doc = ("# Metrics Overview\n\n"
           "This chapter introduces a larger set of metrics.\n"
           "The definitions moved to [A First Model](first-model.qmd#metrics).\n")
    assert found(doc) == []


def test_same_page_link_is_clean():
    doc = "# Regression\n\nThis section moved to the [Token Sequences](#token-sequences) section.\n"
    assert found(doc) == []


def test_section_with_a_list_is_clean():
    doc = ("# Further reading\n\n"
           "These moved to [other pages](x.qmd).\n\n- @james2021islr, Chapter 3\n")
    assert found(doc) == []


def test_section_with_a_div_is_clean():
    doc = ("# Where next\n\nThis is on the [X](x.qmd) page.\n\n"
           "::: {#rem-next}\nMore.\n:::\n")
    assert found(doc) == []


def test_section_with_an_include_is_clean():
    doc = ("# Where next\n\nThis is on the [X](x.qmd) page.\n\n"
           "{{< include _subfiles/x/_rem.qmd >}}\n")
    assert found(doc) == []


def test_section_with_a_code_chunk_is_clean():
    doc = ("# Fit\n\nThis is on the [X](x.qmd) page.\n\n```{r}\nlm(y ~ x)\n```\n")
    assert found(doc) == []


def test_long_section_is_clean():
    body = "\n".join("This moved to [X](x.qmd)." for _ in range(css.MAX_BODY_LINES + 1))
    assert found("# Long\n\n" + body + "\n") == []


def test_heading_with_no_body_is_clean():
    assert found("# Parent\n\n## Child\n\nText that stays here.\n") == []


def test_heading_inside_a_div_is_not_a_section():
    doc = ("::: {#rem-x}\n#### Where it went\n\nThis moved to [X](x.qmd).\n:::\n")
    assert found(doc) == []


def test_heading_inside_a_code_fence_is_not_a_section():
    doc = "```markdown\n# Old\n\nThis moved to [X](x.qmd).\n```\n"
    assert found(doc) == []


def test_front_matter_is_skipped():
    doc = "---\ntitle: X\n---\n\n# Regression\n\nThis moved to [E](e.qmd).\n"
    assert found(doc) == [(5, "Regression")]


# -- the allow pragma ----------------------------------------------------------

def test_pragma_with_reason_exempts():
    doc = DERIVATION.replace(
        "{{< slidebreak >}}",
        "<!-- check-stub-sections: allow: mid-term pointer for current students -->")
    assert found(doc) == []


def test_pragma_without_reason_exempts_nothing():
    doc = DERIVATION.replace(
        "{{< slidebreak >}}", "<!-- check-stub-sections: allow: -->")
    assert found(doc) == [(1, "Deriving the solution")]


# -- diff scoping and the guard ------------------------------------------------

def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   capture_output=True, text=True)


def _repo(tmp_path, text):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.org")  # phi-allow
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "page.qmd").write_text(text)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _run(repo, base_ref, whole_tree=False):
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        return css.run_check(base_ref, ["*.qmd"], [], whole_tree)
    finally:
        os.chdir(cwd)


def test_existing_stub_is_not_reported_on_an_unrelated_edit(tmp_path):
    repo = _repo(tmp_path, DERIVATION + "\n# Other\n\nText.\n")
    (repo / "page.qmd").write_text(DERIVATION + "\n# Other\n\nText, edited.\n")
    _git(repo, "commit", "-q", "-am", "edit")
    report = _run(repo, "HEAD~1")
    assert not report.skipped and report.findings == []


def test_added_stub_is_reported(tmp_path):
    repo = _repo(tmp_path, "# Other\n\nText.\n")
    (repo / "page.qmd").write_text("# Other\n\nText.\n\n" + DERIVATION)
    _git(repo, "commit", "-q", "-am", "add stub")
    report = _run(repo, "HEAD~1")
    assert [f.title for _, f in report.findings] == ["Deriving the solution"]


def test_whole_tree_reports_existing_stub(tmp_path):
    repo = _repo(tmp_path, DERIVATION)
    report = _run(repo, "", whole_tree=True)
    assert len(report.findings) == 1


def test_no_base_ref_skips(tmp_path):
    repo = _repo(tmp_path, DERIVATION)
    assert _run(repo, "").skipped


# -- defaults agree ------------------------------------------------------------

def test_defaults_agree():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-stub-sections.yml").read_text()
    assert css._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("fail:")[1].split("jobs:")[0]
    assert f"default: '{css.DEFAULT_GLOBS}'" in action
    assert f"default: '{css.DEFAULT_GLOBS}'" in workflow
