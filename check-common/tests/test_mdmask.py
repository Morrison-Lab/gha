"""Unit tests for check-common/mdmask.py (gha#1856)."""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mdmask  # noqa: E402


def test_code_span_is_blanked_and_length_kept():
    line = "Write `the code` here"
    masked, open_ = mdmask.mask_markdown_line(line, False)
    assert masked == "Write " + " " * 10 + " here"
    assert len(masked) == len(line) and not open_


def test_double_backtick_span_is_blanked():
    masked, _ = mdmask.mask_markdown_line("a ``x ` y`` b", False)
    assert masked == "a " + " " * 9 + " b"


def test_closed_comment_is_blanked():
    line = "keep <!-- drop --> keep"
    masked, open_ = mdmask.mask_markdown_line(line, False)
    assert masked == "keep " + " " * 13 + " keep"
    assert not open_
    assert mdmask.blank_closed_comments("<!--a--> x <!--b-->") == " " * 8 + " x " + " " * 8


def test_comment_open_across_lines():
    masked, open_ = mdmask.mask_markdown_line("text <!-- starts", False)
    assert masked == "text " and open_
    masked, open_ = mdmask.mask_markdown_line("still inside", True)
    assert masked == "" and open_
    masked, open_ = mdmask.mask_markdown_line("ends --> after", True)
    assert masked == " " * 8 + " after" and not open_


def test_span_inside_comment_does_not_survive():
    masked, _ = mdmask.mask_markdown_line("<!-- `x` --> y", False)
    assert masked.strip() == "y"


def test_fence_re_reads_marker_and_language():
    m = mdmask.FENCE_RE.match("  ```{r} ")
    assert m and m.group(1) == "```" and m.group(2) == "{r}"
    m = mdmask.FENCE_RE.match("~~~~ tex")
    assert m and m.group(1) == "~~~~" and m.group(2) == "tex"
    assert mdmask.FENCE_RE.match("`` not a fence") is None


def test_code_span_closes_only_on_an_equal_run():
    # `a``b` is one span: the inner double run does not close a single one.
    assert mdmask.mask_code_spans("x `a``b` y") == "x " + " " * 6 + " y"
    # ``a`b`` is one span; the plain (`+).+?\1 pattern closed it on `b`.
    assert mdmask.mask_code_spans("x ``a`b`` y") == "x " + " " * 7 + " y"
    # A lone unclosed run masks nothing.
    assert mdmask.mask_code_spans("x `a y") == "x `a y"


def test_code_fill_holds_code_spans_apart_from_spaces():
    masked, _ = mdmask.mask_markdown_line("a `x` <!-- c --> b", False, code_fill="\0")
    assert masked == "a \0\0\0 " + " " * 10 + " b"


def test_paragraph_code_span_crosses_a_line_break():
    text = "x `a\nb` y"
    assert mdmask.PARAGRAPH_CODE_SPAN_RE.sub("C", text) == "x C y"
    assert mdmask.CODE_SPAN_RE.sub("C", text) == text


def test_replace_comments_string_and_function():
    text = "a <!-- x --> b <!-- y\nz --> c <!-- open"
    assert mdmask.replace_comments(text) == "a  b  c <!-- open"
    assert mdmask.replace_comments(text, " ") == "a   b   c <!-- open"
    blanked = mdmask.replace_comments(text, lambda c: "#" * len(c))
    assert len(blanked) == len(text) and blanked.endswith(" c <!-- open")


def test_replace_comments_bang_closer_only_with_bang():
    text = "a <!-- x --!> b --> c"
    assert mdmask.replace_comments(text) == "a  c"
    assert mdmask.replace_comments(text, bang=True) == "a  b --> c"


def test_replace_comments_matches_the_regexes_it_replaces():
    import re

    plain = re.compile("<!--.*?-->", re.S)
    banged = re.compile("<!--.*?--!?>", re.S)
    cases = [
        "", "<!---->", "<!--->", "<!-->", "<!-- a -->x<!-- b",
        "<!-- a --!> b -->", "x <!-- <!-- y --> z -->", "<!--\n-->\n<!--!-->",
    ]
    for text in cases:
        assert mdmask.replace_comments(text, " ") == plain.sub(" ", text), text
        assert mdmask.replace_comments(text, bang=True) == banged.sub("", text), text


def test_a_comment_opener_in_a_code_span_opens_nothing():
    line = "Type `<!--` to begin."
    assert mdmask.mask_markdown_line(line, False) == ("Type " + " " * 6 + " to begin.", False)


def test_a_backtick_in_a_comment_opens_no_span():
    line = "a <!-- the ` mark --> then `x` b"
    masked, still_open = mdmask.mask_markdown_line(line, False)
    assert (masked.split(), len(masked), still_open) == (["a", "then", "b"], len(line), False)


def test_many_comments_and_spans_on_one_line_mask_quickly():
    line = "`a` <!-- b ` c --> " * 5000
    assert mdmask.mask_markdown_line(line, False)[0].strip() == ""


@pytest.mark.parametrize("line, open_, want", [
    ("a <!-- b --> c", False, ("a  c", False)),
    ("a <!-- b", False, ("a ", True)),
    ("b --> c", True, (" c", False)),
    ("b", True, ("", True)),
    ("type `<!--` to open", False, ("type `<!--` to open", False)),
    ("type ``a ` <!--`` here", False, ("type ``a ` <!--`` here", False)),
    ("a <!-- `x` --> c `y`", False, ("a  c `y`", False)),
    ("a <!-- one ` tick --> c ` d", False, ("a  c ` d", False)),
    ("a <!-- ` --> `<!--` <!-- b --> d", False, ("a  `<!--`  d", False)),
    ("a ` b <!-- c", False, ("a ` b ", True)),
    ("--> <!-- x", True, (" ", True)),
])
def test_strip_comments(line, open_, want):
    assert mdmask.strip_comments(line, open_) == want


def test_strip_comments_reads_a_long_line_quickly():
    start = time.monotonic()
    for text in ("<!-- a -->" * 20_000, "`a` " * 40_000, "`a` <!-- `b` --> " * 10_000, "<!-- " * 40_000):
        mdmask.strip_comments(text, False)
    assert time.monotonic() - start < 10


# Each opening as Pandoc 3.10 reads it (`quarto pandoc -t json`), with whether
# the div it opens has the class ``recall`` (gha#3343).
@pytest.mark.parametrize("line, recall", [
    ("::: recall", True), (":::recall", True), ("::: recall :::", True),
    ("::: {.recall}", True), ("::: {.recall}:::", True), ("::: {.recall} :", True),
    ("::: { .recall }", True), ("::: {.recall#b}", True), ("::: {#b .wide .recall}", True),
    ('::: {.recall title="a } b"}', True),
    ("::: recall:::", False), ("::: recall: :::", False), ("::: recall.x", False),
    ("::: recall,", False), ("::: recall}", False), ("::: .recall", False),
    ("::: #recall", False), ("::: {recall}", False), ("::: {.recall.x}", False),
    ("::: {.recall:}", False), ("::: {#b.recall}", False), ("::: wide:::", False),
    ("::: 2col", False), ("::: {}", False), ("::: {.wide", False), ("::: :::", False),
])
def test_div_openings_match_pandoc(line, recall):
    assert mdmask.DIV_OPEN_RE.match(line)
    assert not mdmask.DIV_CLOSE_RE.match(line)
    assert (mdmask.RECALL_DIV_RE.match(line) is not None) is recall


@pytest.mark.parametrize("line", [
    "::: recall x", "::: recall x :::", "::: {.recall} x", "::: {.recall}x",
    "::: recall {.x}", "::: ::: x", "::: ", "::::::", ":: recall", "Text.",
])
def test_lines_that_open_no_div(line):
    assert not mdmask.DIV_OPEN_RE.match(line)


def test_div_patterns_stay_linear():
    lines = [f"::: {{.x}}{' ' * 16000}x", f"::: x{' ' * 16000}x", f"{':' * 16000} x x",
             f"{' ' * 16000}x", f"::: x{':' * 16000} x", f"::: {{{'} ' * 8000}x"]
    start = time.perf_counter()
    for line in lines:
        for pattern in (mdmask.DIV_OPEN_RE, mdmask.DIV_CLOSE_RE, mdmask.RECALL_DIV_RE):
            pattern.match(line)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("lines, joined, used", [
    (['::: {.recall title="R"', "#r}", "Text."], '::: {.recall title="R" #r}', 2),
    (["::: {.a", ".b", ".c}"], "::: {.a .b .c}", 3),
    (["::: {.recall}", "Text."], "::: {.recall}", 1),
    (["::: {.a", "", ".b}"], "::: {.a", 1),
    (["::: {.a", ".b"], "::: {.a", 1),
    (["Text {.a", ".b}"], "Text {.a", 1),
])
def test_join_div_attrs(lines, joined, used):
    """Attributes that go on to later lines are read with the opening (gha#3346)."""
    assert mdmask.join_div_attrs(lines, 0) == (joined, used)
    assert mdmask.DIV_OPEN_RE.match(joined) or used == 1
