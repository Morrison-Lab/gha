r"""Unit tests for check-citation-locators.

Covers what counts as a finding (a citation locator, not in braces, that
holds "and" or "&", and with whole=True any locator Pandoc does not read
whole), what is not (a braced locator, "and" in a prefix or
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


def found(text: str, whole: bool = False):
    """{line: (cite, joiner)} for a document given as one string."""
    hits, _ = ccl.scan_file(text.split("\n"), whole)
    return {h.line: (h.cite, h.joiner) for h in hits}


# -- findings ----------------------------------------------------------------

@pytest.mark.parametrize("text, cite, joiner", [
    # The five cases in Morrison-Lab/lds#3923, and three it missed.
    ("choose [@boyd2004convex, Sections 1.1 and 4.1].",
     "[@boyd2004convex, Sections 1.1 and 4.1]", "and"),
    ("variance [@jcgm2012vim, entries 2.14 and 2.15, notes].",
     "[@jcgm2012vim, entries 2.14 and 2.15, notes]", "and"),
    ("[@uw2026cse446, Lectures 3 and 4].",
     "[@uw2026cse446, Lectures 3 and 4]", "and"),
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


# -- whole-locator: what Pandoc 3.10 leaves outside the citation --------------

@pytest.mark.parametrize("locator", [
    # Labels Pandoc does not know (dds#29 and the notes repositories).
    "appendix B", "Appendix A.2", "equation 4", "Theorem 7.5.2, p. 501",
    "Lecture 1", "Lectures 9 to 11", "table 4", "entry 2.15", "Def. 1.2.1",
    "abstract", '"Introduction"', "Use Literal Language", "ISBN 0387848576",
    "Sec 3", "sect. 3", "number 3", "article 3",
    # A known label with no number, or a number Pandoc does not read.
    "Section A", 'chap. "Matrix Cross-Products"', "part IC", "section mild",
    "iv", "Ch02", "section {A.2}",
    # Text after the numbers.
    "Section 3.4, equation 3.41", "Section 3.4, Figure 3.11", "p. 3, p. 4",
    "sections 3 to 5", "Chapter 7, Section 2", "p. 14, footnote 3",
    "section 3, for a proof", "section 3.", "section 6.1.1 -- 6.1.3",
    "section 3,", "chapter 3 exercises", "{Lecture 1}, p. 3",
    # Braces Pandoc does not read whole: a second group, or a third level.
    "{Lecture 1} {p. 3}", "{A {B {C}}}",
    # Parentheses that do not close, and an underscore.
    "p. 3)", "p. (3", "p. 3(b", "p. 3((b))", "p. 3_1", "p. 3.(b)",
])
def test_whole_locator_flags_what_pandoc_does_not_read_whole(locator):
    text = f"See [@key, {locator}]."
    assert found(text) == {}
    assert found(text, whole=True) == {1: (f"[@key, {locator}]", "")}


@pytest.mark.parametrize("locator", [
    "section 2.1", "Sections 1.1, 4.1", "SECTION 3", "sec. 2.4", "secs. 2,3",
    "chapter 4", "Ch. 1", "chaps. 1, 2", "p. 3", "p.3", "pp. 95, 294",
    "pp. 202--203", "pp. 4-5", "sections 3\u20135", "pp. 95, 294--296",
    "\u00a76.3.3", "\u00a7\u00a7 6.3, 7", "\u00b6 3", "figure 8.5", "Figs. 3, 4",
    "part 45", "Part III", "p. iv", "pp. ii--iv", "Section A.3",
    "section 2.4(b), 3", "Section II.B", "Section II-B", "chapter IV",
    "3", "33-35, 38", "12a", "vol. 2", "no. 3", "note 3", "line 5",
    "sub verbo 3", "s.v. 3", "opus 3",
    "(3)", "p. (3)a", "p. 3(b)(c)", "section (b)3", "p. (3)-4", "p. II(b)",
    # A non-breaking space, in each spelling.
    "p.\\ 3", "p.&nbsp;3", "p.\u00a03", "Sections&nbsp;1.1, 4.1",
    "{Lecture 1}", "{Section 3.4, equation 3.41}", '{"A" and {B}}',
])
def test_whole_locator_passes_what_pandoc_reads_whole(locator):
    assert found(f"See [@key, {locator}].", whole=True) == {}


@pytest.mark.parametrize("cite", [
    "[@key appendix B]", "[@key , p. 3]", "[@key p. 3, appendix B]",
    "[@key for a review]", '[@key "R@H"]',
])
def test_whole_locator_judges_text_with_no_comma_after_the_key(cite):
    assert found(cite) == {}
    assert found(cite, whole=True) == {1: (cite, "")}


def test_whole_locator_passes_a_known_locator_with_no_comma():
    assert found("[@key p. 3], [@key 3], and [see @a and @b]", whole=True) == {}


def test_whole_locator_passes_a_citation_with_no_locator():
    assert found("[@key], [@key, ], and [see @a; @b, p. 2]", whole=True) == {}


def test_whole_locator_judges_each_citation_of_a_bracket():
    text = "[@a, p. 3; @b, appendix B]"
    assert found(text, whole=True) == {1: (text, "")}


def test_whole_locator_flags_a_semicolon_in_braces():
    # Pandoc ends the citation there: "[2], {Lectures 3; 4}".
    text = "[@key, {Lectures 3; 4}]"
    assert found(text, whole=True) == {1: (text, "")}


def test_whole_locator_still_names_the_word_that_cuts():
    text = "[@key, Sections 1.1 and 4.1]"
    assert found(text, whole=True) == {1: (text, "and")}


def test_whole_locator_message_quotes_the_locator_and_names_the_fix():
    (hit,), _ = ccl.scan_file(["[@a, p. 3; @b, appendix B]"], whole=True)
    message = ccl.format_message(hit)
    assert '"appendix B"' in message and '"[@key, {Appendix B}]"' in message
    assert '"[@key, {in Section 8.1, p. 278}]"' in message


def test_whole_locator_is_linear_on_a_long_locator():
    for piece in ("1.", "1, ", "a(1", "(1)", "a.", "a", "(", "iv ", "1-", "m"):
        found(f"[@key, p. {piece * 20000}!]", whole=True)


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
    assert '"[@key, {in Section 8.1, p. 278}]"' in message
    assert "[@key, pp. 3 and 4]" in message and '"and"' in message
    assert '"Sections 1.1, 4.1"' in message
    assert '"{Lectures 3 and 4}"' in message
    assert "lds#3923" in message


# -- web links that stop at the top of a page --------------------------------

TOP = "[the syllabus](https://web.example.org/cs103/syllabus)"


def web(text: str):
    """[(link, part named, rule)] for one line, with web-parts on."""
    hits, _ = ccl.scan_file([text], web=True)
    return [(h.cite, h.locator, h.rule) for h in hits]


@pytest.mark.parametrize("text, part", [
    (f'Adapted from the "How We Grade" section of {TOP}.', '"How We Grade" section'),
    (f"Adapted from the \u201cHow We Grade\u201d part of {TOP}.", "\u201cHow We Grade\u201d part"),
    (f"{TOP}, in the *How we grade* section.", "*How we grade* section"),
    (f'See the section titled "Grading" in {TOP}.', 'section titled "Grading"'),
    (f'See the heading "Grading" in {TOP}.', 'heading "Grading"'),
    (f"Based on the Grading section of {TOP}.", "the Grading section"),
    (f"The Late and missing work section of {TOP} has it.", "The Late and missing work section"),
    (f"Based on the section on late work in {TOP}.", "the section on"),
    (f"Section 3.2 of {TOP} proves it.", "Section 3.2"),
    (f"As in {TOP}, section 3.2.", "section 3.2."),
    (f"As in {TOP} (Section 3).", "Section 3"),
    (f"{TOP}'s Grading section has it.", "'s Grading section"),
    (f"See the section titled Grading in {TOP}.", "section titled Grading"),
    (f"The Course Policies section of {TOP} has it.", "The Course Policies section"),
    (f"The short section about late work in {TOP}.", "The short section about"),
])
def test_a_link_to_the_top_of_a_page_whose_section_is_named(text, part):
    assert web(text) == [(TOP, part, "web-part")]
    assert ccl.scan_file([text])[0] == []


def test_the_part_can_be_named_in_the_link():
    link = '[the "Grading" section](https://example.org/syllabus_(2025).html "title")'
    assert web(f"From {link}.") == [(link, '"Grading" section', "web-part")]


@pytest.mark.parametrize("text", [
    'The "Grading" section of [the syllabus](https://example.org/syllabus#grading).',
    # Another link in the sentence already takes the reader to the part.
    f'The ["Grading" section](https://example.org/s#grading) of {TOP}.',
    f"This section on grading follows {TOP}.",
    f"The next section on grading follows {TOP}.",
    f"The previous section about grading follows {TOP}.",
    f"In this section, we follow {TOP}.",
    # A section of a class.
    f"Read {TOP} before the lab section on Friday.",
    f"Sign up for a discussion section on {TOP}.",
    f"The TA for your section on Monday posts to {TOP}.",
    f"The section on Tuesday follows {TOP}.",
    f"The section on Fridays follows {TOP}.",
    f"The MWF section uses {TOP}.",
    f"The Canvas section is separate from {TOP}.",
    f"The Fall section of CSCI 201 uses {TOP}.",
    f"The Fall 2026 section of CSCI 201 uses {TOP}.",
    f"The Monday morning section of CSCI 201 uses {TOP}.",
    f"Part of the credit goes to {TOP}.",
    f"A cross-section on the left, from {TOP}.",
    # The part is named in another sentence.
    f"We follow {TOP}. The Grading section below differs.",
    'The "Methods" section of [the paper](https://doi.org/10.1000/182).',
    'The "Methods" section of [the paper](https://example.org/paper.pdf).',
    'The "Methods" section of [the paper](https://arxiv.org/abs/1706.03762).',
    'The "Methods" section of [our page](methods.qmd).',
    'The "Methods" section has ![a plot](https://example.org/plot).',
    f'`the "Grading" section of {TOP}`',
    f'The "Grading" section of {TOP}. <!-- check-citation-locators: allow: no heading ids -->',
])
def test_web_links_that_pass(text):
    assert web(text) == []


def test_the_nearest_link_is_reported_once():
    text = f'[Stanford](https://example.org/) keeps a "Grading" section in {TOP}, and more in [a list](https://example.org/list).'
    assert [cite for cite, _part, _rule in web(text)] == [TOP]


@pytest.mark.parametrize("url, flagged", [
    ("https://example.org/s#:~:text=We%20grade", True),
    ("https://example.org/s#grading:~:text=We%20grade", False),
    ("https://example.org/s#grading", False),
])
def test_a_text_fragment(url, flagged):
    assert web(f"See [the page]({url}).") == ([(url, "", "text-fragment")] if flagged else [])


def test_main_only_warns_about_web_links(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(f'The "Grading" section of {TOP}.\n')
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccl.main() == 0
    assert "::" not in capsys.readouterr().out
    monkeypatch.setenv("CCL_WEB_PARTS", "true")
    assert ccl.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=1::" in out and '"Grading" section' in out
    # It doesn't soften the locator rule.
    (repo / "page.qmd").write_text("[@key, pp. 3 and 4]\n")
    assert ccl.main() == 1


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
                "CCL_WHOLE_TREE", "CCL_WHOLE_LOCATOR", "CCL_WEB_PARTS"):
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


def test_main_judges_the_whole_locator_only_when_asked(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text("See [@key, appendix B].\n")
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert ccl.main() == 0
    assert "No citation locator is cut in two" in capsys.readouterr().out
    monkeypatch.setenv("CCL_WHOLE_LOCATOR", "true")
    assert ccl.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=1::" in out and '"appendix B"' in out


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
    assert re.search(r"whole-locator:\n(?:.*\n)*?\s+default: 'false'", action)
    assert re.search(r"whole-locator:\n(?:.*\n)*?\s+default: false", workflow)
    # An input the workflow declares and does not pass on does nothing.
    assert "whole-locator: ${{ inputs.whole-locator }}" in workflow
    assert re.search(r"web-parts:\n(?:.*\n)*?\s+default: 'false'", action)
    assert re.search(r"web-parts:\n(?:.*\n)*?\s+default: false", workflow)
    assert "web-parts: ${{ inputs.web-parts }}" in workflow


def test_action_passes_every_input_to_the_script_under_the_ccl_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL",
                "WHOLE_LOCATOR", "WEB_PARTS"):
        assert f"CCL_{var}:" in action
