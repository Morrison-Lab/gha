"""Unit tests for check-list-markers.

Covers the wrapped lines Pandoc reads as a new list (the lds#370 poll among
them), the lettered lists and ordinary text that pass, the skips, the diff
scoping, main()'s exit codes under the CLM_ prefix, and the defaults the
action, the reusable workflow, and the script must agree on. Each flagged and
each ordinary-text case was checked with ``quarto pandoc -t native``. The diff
model is the shared engine in check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_list_markers", _DIR / "check-list-markers.py"
)
assert _spec is not None and _spec.loader is not None
clm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clm)

POLL = """3.  Could a negative $R^2$ be caused by
    (A) an underfit model, (B) an overfit model,
    (C) either, or (D) neither?
"""


def lines_found(text):
    return [f.line for f in clm.scan_file(text.split("\n"))[0]]


def test_the_poll_is_flagged_once():
    findings, _ = clm.scan_file(POLL.split("\n"))
    assert [(f.line, f.marker) for f in findings] == [(2, "(A)")]
    assert "opens with '(A)'" in clm.format_message(findings[0])


@pytest.mark.parametrize("marker", ["(C) ", "C) ", "(ii) ", "iv) ", "c. ", "C.  ", "x) "])
def test_each_marker_form_is_flagged_in_an_item(marker):
    assert lines_found(f"- Choose among\n  {marker}either one") == [2]


@pytest.mark.parametrize("text, line", [
    ("1.  Item text\n(C) either", 2),
    ("1.  Item\n\n    Text here\n    (C) either", 4),
    ("- Item text wraps\n  onto two and\n  (C) either", 3),
    ("Term\n:   text\n    (C) either", 3),
    ("Term\n\n:   text\n    (C) either", 4),
    ("<div>\n- text\n  (C) either\n</div>", 3),
    ("- We choose\n  (a) this or that", 2),
    ("- Finished sentence.\n  (c) not a first marker", 2),
])
def test_wrapped_line_in_an_item_is_flagged(text, line):
    assert lines_found(text) == [line]


@pytest.mark.parametrize("text", [
    # Lettered lists.
    "Which one?\n\na. first\nb. second\nc. third",
    "1.  Do these steps:\n    a. first\n    b. second",
    "1.  Do these steps.\n    i. first\n    ii. second",
    "1.  For each value (see $B$)\n    a. first",
    "(a) first\n(b) second",
    "::: {#exr-x}\nb. an answer\n:::",
    "## Heading\nc. an answer",
    # Text that Pandoc does not read as a list.
    "The condition is (a) when positive and\n(b) when finite.",
    "- Written by\n  C. Smith",
    "- the set\n  (ab) here",
    "- such as\n  e.g. this",
    "- the set\n  (A)first",
    "- An (A) in the middle",
    "Some ordinary paragraph\n  (b) more",
    "- item\n\nAn ordinary paragraph\n  (b) more",
    "| x | y |\n  (b) more",
    # Math that an earlier line opened.
    "- as in\n  $(a,\n  b) = 1$ and",
    "- as in\n  $$\n  x) y\n  $$",
])
def test_lists_and_ordinary_text_pass(text):
    assert lines_found(text) == []


@pytest.mark.parametrize("text", [
    "- a\n\n  ```{ojs}\n  (d) => d[1]\n  ```",
    "---\ntitle: x\n  (b) y\n---",
    "- text\n<!--\n  (b) note\n-->",
])
def test_code_front_matter_and_comments_are_skipped(text):
    assert lines_found(text) == []


@pytest.mark.parametrize("marker", ["10.", "10)", "(10)", "a.", "(b)", "ii.", "IV)"])
def test_a_line_that_is_only_a_marker_is_flagged(marker):
    findings, _ = clm.scan_file(f"::: {{.sol}}\n{marker}\nBecause 2 + 8 = 10.\n:::".split("\n"))
    assert [(f.line, f.marker, f.kind) for f in findings] == [(2, marker, "bare")]
    assert f"is only '{marker}'" in clm.format_message(findings[0])


@pytest.mark.parametrize("text", [
    # A marker with text after it, even text the masking blanks.
    "1. `(* (+ 1 2) (- 10 4))`\n2. `(+ 1 2 3 4)`",
    "The answer is 10.",
    "- item\n  10. more text",
    # Inside a paragraph Pandoc reads the line as text (checked with
    # `quarto pandoc -t native`).
    "The answer\n10.\nmore",
    # Code, math, a comment, and an allowed line.
    "```\n10.\n```",
    "$$\nx =\n10.\n$$",
    "<!--\n10.\n-->",
    "10. <!-- check-list-markers: allow: an empty item on purpose -->",
])
def test_markers_with_text_or_skipped_lines_pass(text):
    assert [f for f in clm.scan_file(text.split("\n"))[0] if f.kind == "bare"] == []


@pytest.mark.parametrize("marker", [
    "(@sec-foo)", "@sec-foo.", "@sec-foo)", "(@Fig-a_b-2)", "(@eq-1)"])
@pytest.mark.parametrize("rest", [" and more", "\tmore", ""])
def test_a_crossref_that_opens_a_wrapped_item_line_is_flagged(marker, rest):
    findings, _ = clm.scan_file(f"- Some text\n  {marker}{rest}".split("\n"))
    assert [(f.line, f.marker, f.kind) for f in findings] == [(2, marker, "crossref")]
    message = clm.format_message(findings[0])
    assert f"opens with '{marker}'" in message and "numbered example" in message


@pytest.mark.parametrize("prefix", clm.CROSSREF_PREFIXES)
def test_each_crossref_prefix_is_flagged(prefix):
    assert lines_found(f"- Some text\n  (@{prefix}-foo) and more") == [2]


@pytest.mark.parametrize("text, line", [
    # In a list item.
    ("- Some text\n(@sec-foo) more", 2),
    ("1. Some text\n   (@sec-foo) more", 2),
    ("- Item\n\n  Text here\n  (@sec-foo) more", 4),
    ("- Item\n\n  (@sec-foo) more", 3),
    ("- a finished $x$ sentence.\n  @sec-foo.", 2),
    ("- as in\n  $$\n  x\n  $$\n  (@sec-foo) more", 5),
    ("Term\n:   text\n    (@sec-foo) more", 3),
    ("a. Some text\n   (@sec-foo) more", 2),
    ("(b) Some text\n(@sec-foo) more", 2),
    ("(@good) A real example\n    (@sec-foo) more", 2),
    # Right after the item's own marker.
    ("- (@sec-foo) more", 1),
    ("- - (@sec-foo) more", 1),
    ("- [ ] task\n  (@sec-foo) more", 2),
    ("- [ ] task\n\n  text\n  (@sec-foo) more", 4),
    ("(@good) An example\n\n    (@sec-foo) more", 3),
    ("- a\n\n  | a |\n  |---|\n  | 1 |\n  (@sec-foo) more", 6),
    ("- - a\n\n  text\n  (@sec-foo) more", 4),
    ("b. (@sec-foo) more", 1),
    ("C.  (@sec-foo) more", 1),
    ("Term\n:   (@sec-foo) more", 2),
    ("Term\n\n:   (@sec-foo) more", 3),
    ("Term\n\n:   text\n    (@sec-foo) more", 4),
    ("Term\n:   text\n\n    text\n    (@sec-foo) more", 5),
    ("Term\n\n:   a\n    b\n\n:   c\n    (@sec-foo) more", 7),
    ("Term\n:   a\n    b\n\n:   c\n    (@sec-foo) more", 6),
    ("- a\n  - b\n\n  text\n  (@sec-foo) more", 5),
    # At the start of a block.
    ("(@sec-foo) more", 1),
    ("Text.\n\n@sec-foo. More", 3),
    ("Text.\n\n   (@sec-foo) more", 3),
    ("::: {.callout-note}\n(@sec-foo) more\n:::", 2),
    ("## Heading\n(@sec-foo) more", 2),
    ("```r\nx\n```\n(@sec-foo) more", 4),
    ("---\ntitle: x\n---\n(@sec-foo) more", 4),
    ("Text.\n\n<!-- a comment -->\n(@sec-foo) more", 4),
    ("Text.\n\n<!-- `f` -->\n(@sec-foo) more", 4),
    ("Text.\n\n<!--\nb\n-->\n(@sec-foo) more", 6),
    ("::: {.callout-note}\nText.\n:::\n(@sec-foo) more", 4),
])
def test_a_crossref_in_an_item_or_at_a_block_start_is_flagged(text, line):
    assert lines_found(text) == [line]


def test_findings_of_all_rules_are_in_line_order():
    assert lines_found("- a\n  (@sec-foo) b\n\n10.\n") == [2, 4]


def test_a_long_row_of_markers_is_read_quickly():
    for marker in ("i. ", "c) ", "(v) ", "- ", "C.  "):
        start = time.monotonic()
        assert lines_found(marker * 60 + "text") == []
        assert time.monotonic() - start < 1


def test_every_crossref_that_opens_a_line_of_an_item_is_flagged():
    assert lines_found("- a\n  (@sec-foo) b\n  (@sec-bar) c") == [2, 3]
    assert lines_found("Text.\n\n@sec-foo. b\n(@sec-bar) c") == [3, 4]
    assert lines_found("Text.\n\n@sec-foo.\n(@sec-bar) c") == [3, 4]


@pytest.mark.parametrize("text", [
    # A real example list, and a citation key.
    "(@good) An example\n\n(@) Another",
    "- Some text\n  (@smith2020) and more",
    # Followed by another character, Pandoc reads a reference.
    "- Some text\n  (@sec-foo), and more",
    "- Some text\n  (@sec-foo).",
    "- Some text\n  (@sec-foo; @sec-bar) and more",
    "- Some text\n  (@sec-foo, p. 3) and more",
    "- Some text\n  [@sec-foo] and more",
    "- Some text\n  (-@sec-foo) and more",
    "- Some text\n  @sec-foo and more",
    "- Some text\n  (@lds:sec-foo) and more",
    # Not a label Pandoc accepts.
    "- Some text\n  (@sec-foo--bar) and more",
    "- Some text\n  (@sec-foo.bar) and more",
    # After a task's box, or indented far past the item's text.
    "- [ ] (@sec-foo) more",
    "1. [x] (@sec-foo) more",
    "- [ ] task\n      (@sec-foo) more",
    "1. item\n        (@sec-foo) more",
    "(@good) An example\n        (@sec-foo) more",
    # In an ordinary paragraph.
    "Some text\n(@sec-foo) more\n(@sec-bar) again",
    "Some text\n- foo\n(@sec-foo) more",
    "C. Smith wrote\n(@sec-foo) more",
    "C. (@sec-foo) more",
    "p. 5 of the book lists them\n(@sec-foo) more",
    "Some text\n- (@sec-foo) more",
    "- item\n\nSome text\n(@sec-foo) more",
    "Some text\n<!-- a comment -->\n(@sec-foo) more",
    "$$\nx\n$$\n(@sec-foo) more",
    "Some text\n# 3 of them\n(@sec-foo) more",
    "Text.\n\n`f`\n(@sec-foo) more",
    "Some text <!-- check-list-markers: allow: x -->\nmore\n(@sec-foo) more",
    # In a paragraph that an item's indent does not reach.
    "1. a\n\n  text\n(@sec-foo) more",
    "-   a\n\n  text\n(@sec-foo) more",
    "- a\n\n## Heading\n  text\n  (@sec-foo) more",
    # In a table's caption.
    "+---+\n| a |\n+---+\n: A caption\n(@sec-foo) more",
    "a | b\n--|--\nc | d\n\n: A caption\n(@sec-foo) more",
    "| a |\n|---|\n| b |\n\n: A caption\n(@sec-foo) more",
    "| a |\n|---|\n| b |\n: A caption\n(@sec-foo) more",
    # Not at the start of the line's text.
    "- Some text\n  `f` (@sec-foo) more",
    "| (@sec-foo) x | y |",
    # In a table without a "|" at the start of its rows.
    "(@fig-a) x | y\n-----------|---\n1 | 2",
    "- a\n\n  (@fig-a) x | y\n  -----------|---\n  1 | 2",
    "- a\n\n  x | y\n  ---|---\n  (@fig-a) x | y",
    "(@fig-a) x    more\n----------   -----\n1            2",
    # In a caption right under a table with such a row.
    "(@fig-a) x | y\n---|---\n1 | 2\n: A caption\n(@sec-foo) more",
    "- (@fig-a) x | y\n  ---|---\n  1 | 2",
    "- a\n\n  x         y\n  -----     -----\n  (@fig-a) x    more\n  c         d",
    # In a table that dashes open and end, whose rows stand apart.
    "Text\n\n---------------\nFigure    Note\n-----     -----\na         b\n\n(@fig-a) x    more\n\nc         d\n---------------\n",
    "-----     -----\na         b\n\n(@fig-a) x    more\n-----     -----",
    # Code, math, a comment, and an allowed line.
    "- a <!-- b\n  (@sec-foo) c --> more",
    "Text.\n\n    (@sec-foo) more",
    "- a\n\n      (@sec-foo) more",
    "- a\n\n<!-- a comment -->\n    (@sec-foo) more",
    "- a\n\n`f`\n(@sec-foo) more",
    "Term\n:   a\n\n    b\n\n$$\nx\n$$\n(@sec-foo) more",
    "- a\n\n  ```markdown\n  (@sec-foo) more\n  ```",
    "- as in $f\n  (@sec-foo) x$ and",
    "- a\n  (@sec-foo) b <!-- check-list-markers: allow: shows the fault -->",
])
def test_crossrefs_that_pandoc_reads_as_references_pass(text):
    assert lines_found(text) == []


@pytest.mark.parametrize("text, line", [
    # The table has no closing line, so it ends at the blank line.
    ("Figure    Note\n-----     -----\na         b\n\n(@fig-a) x    more", 5),
    ("-----     -----\na         b\n\n(@fig-a) x    more", 4),
    # The dashes under a table's header row open no table.
    ("Figure    Note\n-----     -----\na         b\n\n(@fig-a) x    more\n\n---", 5),
    # A row that is an item's first line leaves the item open.
    ("- (@fig-a) x | y\n  ---|---\n  1 | 2\n\n    (@sec-foo) more", 5),
    # Nor do the dashes around the front matter.
    ("---\ntitle: A\n---\nText\n\n(@sec-foo) more\n\n---", 6),
    # The closing line of the first table opens no second one.
    ("-----     -----\na         b\n\nc         d\n-----     -----\n\n(@fig-a) x\n\nTitle\n---", 7),
    ("-----     -----\na         b\n-----     -----\n\n(@fig-a) x\n\n-----     -----\n\nmore", 5),
    # One run of dashes underlines a heading.
    ("- a\n\n  Heading\n  -------\n  (@sec-foo) more", 5),
    # A horizontal rule opens no table.
    ("Text\n\n---\n\n(@fig-a) x\n\n---", 5),
])
def test_crossref_beside_a_framed_table_is_flagged(text, line):
    assert lines_found(text) == [line]


def test_allow_comment_needs_a_reason():
    text = "- text and\n  (C) either <!-- check-list-markers: %s -->"
    assert lines_found(text % "allow: a name, not a choice") == []
    assert lines_found(text % "allow") == [2]
    assert lines_found(text % "allow:") == [2]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "old.qmd").write_text(POLL)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv("CLM_" + key, raising=False)
    monkeypatch.setenv("CLM_BASE_REF", "HEAD")
    return tmp_path


def test_main_fails_on_added_lines_only(repo, monkeypatch, capsys):
    (repo / "old.qmd").write_text(POLL + "\n- We choose\n  (b) that\n")
    assert clm.main() == 1
    out = capsys.readouterr().out
    assert "::error file=old.qmd,line=6::" in out
    assert "line=2" not in out
    monkeypatch.setenv("CLM_FAIL", "false")
    assert clm.main() == 0
    assert "::warning file=old.qmd,line=6::" in capsys.readouterr().out


def test_no_base_skips_under_its_own_name(repo, monkeypatch, capsys):
    monkeypatch.setenv("CLM_BASE_REF", "")
    assert clm.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the list-markers check")


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-list-markers.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{clm.DEFAULT_GLOBS}'" in text
    assert clm._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CLM_{var}:" in action
