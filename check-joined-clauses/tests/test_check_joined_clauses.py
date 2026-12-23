"""Unit tests for check-joined-clauses.

Covers what counts as joined clauses, what is masked or skipped, the
exemption comment, and diff scoping.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_joined_clauses", _DIR / "check-joined-clauses.py"
)
assert _spec is not None and _spec.loader is not None
jc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jc)


def msgs(text: str, touched=None, min_words=3):
    return [f.message for f in jc.check_file("p.qmd", text.split("\n"),
                                             touched, min_words)]


def test_main_rejects_a_bad_min_words(monkeypatch, capsys):
    monkeypatch.setenv("CJC_MIN_WORDS", "three")
    assert jc.main() == 2
    assert "CJC_MIN_WORDS must be a whole number" in capsys.readouterr().out


def test_main_skips_with_no_base(monkeypatch, capsys):
    monkeypatch.delenv("CJC_MIN_WORDS", raising=False)
    monkeypatch.delenv("CJC_WHOLE_TREE", raising=False)
    monkeypatch.setenv("CJC_BASE_REF", "")
    assert jc.main() == 0
    assert "Skipping the joined-clauses check" in capsys.readouterr().out


def test_motivating_sentence_is_flagged():
    text = ("The lecture notes are on separate sites,\n"
            "which the [Lecture Notes](#menu) menu links;\n"
            "[Where CSCI 201 Fits](chapters/course-connections.qmd)\n"
            "shows which topics each site covers.")
    out = msgs(text)
    assert len(out) == 1 and "joined clauses" in out[0]


def test_semicolon_list_is_flagged():
    text = "The sites are mcs, for logic; ifp, for programming; and dsc, for graphs."
    assert len(msgs(text)) == 1


def test_one_finding_per_sentence():
    text = "The first fact is here; the second fact is here; the third fact is here."
    assert len(msgs(text)) == 1


def test_list_item_is_its_own_unit():
    text = ("- The first item holds one fact.\n"
            "- The second item is long enough; it holds another fact.")
    out = jc.check_file("p.qmd", text.split("\n"), None)
    assert [f.line for f in out] == [2]


def test_short_side_passes():
    assert msgs("Proofs are hard; really.") == []
    assert msgs("Yes; the set is empty when no element satisfies it.") == []


def test_min_words_is_configurable():
    assert len(msgs("Proofs are hard; they take practice.")) == 1
    assert msgs("Proofs are hard; they take practice.", min_words=4) == []


def test_min_words_reaches_the_files(tmp_path, monkeypatch):
    (tmp_path / "p.qmd").write_text("Proofs are hard; they take practice.\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    assert len(jc.run_check("", ["*.qmd"], [], True, 3).findings) == 1
    assert jc.run_check("", ["*.qmd"], [], True, 4).findings == []


def test_two_sentences_pass():
    assert msgs("The notes are on separate sites. The menu links each one.") == []


def test_semicolon_inside_brackets_passes():
    text = "The notes cite three books (Epp, 2019; Rosen, 2019; Fleck, 2013) in all."
    assert msgs(text) == []


def test_semicolon_in_code_math_and_link_targets_passes():
    assert msgs("Run `(define x 1); (define y 2); (+ x y)` in the REPL now.") == []
    assert msgs("The set is $\\{x ; x > 0 ; x < 1\\}$ for all real numbers here.") == []
    assert msgs("See [the page](https://example.org/a;b;c) for the full list here.") == []


def test_quotation_passes():
    text = 'Ask the tutor "I am a student; give me a hint, not the answer" first.'
    assert msgs(text) == []


def test_blockquote_passes():
    text = "> The notes are on two sites;\n> the menu links each one of them."
    assert msgs(text) == []


def test_html_entity_passes():
    assert msgs("The pair R &amp; Python is taught in the second course here.") == []


def test_code_fence_and_display_math_pass():
    text = ("```racket\n(define x 1); this is a long comment; with words\n```\n\n"
            "$$\na; b; c\n$$")
    assert msgs(text) == []


def test_front_matter_heading_and_table_pass():
    text = ("---\ndescription: one fact here; another fact here\n---\n\n"
            "# A heading with words; and more words here\n\n"
            "| a cell with words; another cell with words |")
    assert msgs(text) == []


def test_multiline_comment_passes():
    text = ("<!-- Outtakes, not adopted here;\nrestore by moving the text out\n"
            "of this comment; it holds old words. -->\n\nThe notes are here.")
    assert msgs(text) == []


def test_allow_comment_and_cross_mark_exempt():
    text = "The set is closed; it holds its limit points. <!-- joined-ok: one fact -->"
    assert msgs(text) == []
    assert msgs("❌ The notes are on two sites; the menu links each one.") == []


J = "The notes are on two sites; the menu links each one of them."


def test_comment_opener_in_code_does_not_hide_the_file():
    assert len(msgs("```html\n<!-- open\n```\n\n" + J)) == 1
    assert len(msgs("Use `<!--` to open a comment.\n\n" + J)) == 1


def test_prose_after_comment_close_is_checked():
    assert len(msgs("<!-- a note\nthat ends here --> " + J)) == 1


def test_allow_comment_split_across_lines_exempts():
    assert msgs(J + " <!-- joined-ok:\none fact -->") == []


def test_unbalanced_display_does_not_hide_the_file():
    text = "$$\\begin{aligned}\na &= b\n\\end{aligned}$$\n\n" + J
    assert len(msgs(text)) == 1
    text = "We have $$\na = b\n$$\n\n" + J
    out = jc.check_file("p.qmd", text.split("\n"), None)
    assert [f.line for f in out] == [5]


def test_display_inside_paragraph_is_masked():
    text = "The map is\n$$\nf(x) = a; b; c; d\n$$\nfor every real number here."
    assert msgs(text) == []


def test_currency_is_prose():
    assert len(msgs("It costs $5 for one; the other one costs $10 today.")) == 1


def test_reported_line_holds_the_semicolon():
    text = "A first sentence on its own line.\nThe notes are on two sites;\nthe menu links each one."
    out = jc.check_file("p.qmd", text.split("\n"), None)
    assert [f.line for f in out] == [2]


def test_only_touched_units_are_checked():
    text = ("The first fact is here; the second fact is here.\n\n"
            "The third fact is here; the fourth fact is here.")
    out = jc.check_file("p.qmd", text.split("\n"), {3})
    assert [f.line for f in out] == [3]
    assert jc.check_file("p.qmd", text.split("\n"), set()) == []


def test_added_lines_exempts_moved_text():
    diff = ("diff --git a/p.qmd b/p.qmd\n--- a/p.qmd\n+++ b/p.qmd\n"
            "@@ -1,1 +0,0 @@\n-Moved line; with words in it.\n"
            "@@ -5,0 +3,2 @@\n+Moved line; with words in it.\n+A new line here.\n")
    assert jc.added_lines(diff) == {"p.qmd": {4}}
