"""Unit tests for check-table-captions (gha#1948).

Covers what counts as a table (pipe, grid, indented, quoted, and printed by a
chunk), each way to caption one, the allow comment and its reason, the diff
scoping, and the defaults the action, the workflow, and the script agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_table_captions", _DIR / "check-table-captions.py")
assert _spec is not None and _spec.loader is not None
ctc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ctc)

PIPE = "| a | b |\n|---|--:|\n| 1 | 2 |\n"
GRID = "+---+---+\n| a | b |\n+===+===+\n| 1 | 2 |\n+---+---+\n"


def flagged(text: str, keep=None):
    return [f.line for f in ctc.scan_file(text.split("\n"), keep)[0]]


def chunk(code: str, engine: str = "r") -> str:
    return f"```{{{engine}}}\n{code}\n```\n"


@pytest.mark.parametrize("text, line", [
    ("Text.\n\n" + PIPE, 3),
    ("Text.\n\n" + GRID, 3),
    ("a | b\n--|--\n1 | 2\n", 1),
    ("- item\n\n    | a | b |\n    |---|---|\n    | 1 | 2 |\n", 3),
    ("> | a | b |\n> |---|---|\n> | 1 | 2 |\n", 1),
    ("::: {#exm-x}\n" + PIPE + ":::\n", 2),
    (PIPE + "\n: A caption with no label.\n", 1),
    ("::: {#tbl-x}\n" + PIPE + ":::\n", 2),
    ("a | b\n--+--\n1 | 2\n", None),
    ("|a|b|\n|-+-|\n|1|2|\n", 1),
    (PIPE + "\n: {#tbl-x}\n", 1),
    (PIPE + "\n: One. {#tbl-x}\n\n" + PIPE, 7),
    ('::: {#fig-x tbl-cap="The values."}\n' + PIPE + ":::\n", 2),
])
def test_a_markdown_table_with_no_numbered_caption_is_flagged(text, line):
    assert flagged(text) == ([line] if line else [])


@pytest.mark.parametrize("text", [
    "::: {#tbl-x}\n" + PIPE + "\nThe two values.\n:::\n",
    "::: {#tbl-x}\n\n" + GRID + "\nThe two values.\n\n:::\n",
    "::: {#tbl-x}\n:::: {.table-responsive}\n" + PIPE + "::::\n\nThe two values.\n:::\n",
    "::: {#fig-x}\n" + PIPE + "\nThe two values.\n:::\n",
    '::: {#tbl-x tbl-cap="The two values."}\n' + PIPE + ":::\n",
    PIPE + "\n: The two values. {#tbl-x}\n",
    PIPE + ": The two values. {#tbl-x}\n",
    PIPE + "\n: The two values,\nby group. {#tbl-x}\n",
    PIPE + ": Values of $P(A|B)$. {#tbl-x}\n",
    PIPE + '\n: The two values. {.striped #tbl-x tbl-colwidths="[50,50]"}\n',
    "> ::: {#tbl-x}\n> | a | b |\n> |---|---|\n> | 1 | 2 |\n>\n> The values.\n> :::\n",
    "Table: The two values. {#tbl-x}\n\n" + PIPE,
    "```\n" + PIPE + "```\n",
    "<!--\n" + PIPE + "-->\n",
    "The set $|A| | B$.\n\n---\n\nText.\n",
    "Text with a | bar.\n---\n",
    "<!-- check-table-captions: allow: a layout table -->\n" + PIPE,
])
def test_these_markdown_tables_pass(text):
    assert flagged(text) == []


def test_an_allow_comment_needs_a_reason():
    assert flagged("<!-- check-table-captions: allow: -->\n" + PIPE) == [2]


@pytest.mark.parametrize("engine, code", [
    ("r", "knitr::kable(d)"),
    ("r", "d |>\n  gt::gt()"),
    ("r", "gtsummary::tbl_summary(d)"),
    ("r", "#| label: tbl-x\nkable(d)"),
    ("r", "#| label: values\n#| tbl-cap: The values.\nkable(d)"),
    ("r", "#| label: values\nkable(d, caption = 'The values.')"),
    ("python", "print(d.to_markdown())"),
    ("r", "kbl(d)"),
    ("r", "flextable::flextable(d)"),
    ("r", "DT::datatable(d)"),
    ("r", "x <- 1\nkable(\n  d\n)"),
    ("r", "#| label: tbl-x\nkable(d, caption = NULL)"),
    ("r", "#| label: tbl-x\nggplot(d) + labs(caption = 'x')\nkable(d)"),
])
def test_a_chunk_that_prints_a_table_is_flagged(engine, code):
    assert flagged(chunk(code, engine)) == [1]


@pytest.mark.parametrize("text", [
    chunk("#| label: tbl-x\n#| tbl-cap: The values.\nkable(d)"),
    chunk("#| label: tbl-x\nkable(d, caption = 'The values.')"),
    '```{r tbl-x, tbl.cap="The values."}\nkable(d)\n```\n',
    "::: {#tbl-x}\n" + chunk("kable(d)") + "\nThe values.\n:::\n",
    chunk("#| eval: false\nkable(d)"),
    chunk("#| include: false\nkable(d)"),
    chunk("#| output: false\nkable(d)"),
    chunk("#| results: hide\nkable(d)"),
    chunk("#| eval: false # not yet\nkable(d)"),
    "```{r, eval=F}\nkable(d)\n```\n",
    chunk("#| label: tbl-x\n#| tbl-cap:\n#|   - The values.\nkable(d)"),
    "> ```{r}\n> #| label: tbl-x\n> #| tbl-cap: The values.\n> kable(d)\n> ```\n",
    chunk("x <- kable(d)"),
    chunk("x <- d |>\n  kable()"),
    chunk("message('use kable(d) here')"),
    chunk("gt(a, b)", "python"),
    chunk("# kable(d) prints it"),
    chunk("x <- length(d)"),
    chunk("target(d)"),
    "```r\nkable(d)\n```\n",
    "<!-- check-table-captions: allow: shown in the div that includes this -->\n" + chunk("kable(d)"),
])
def test_these_chunks_pass(text):
    assert flagged(text) == []


def test_a_long_caption_line_is_read_fast():
    text = PIPE + "\n: " + "{#tbl-" * 20000 + "\n"
    start = time.monotonic()
    assert flagged(text) == [1]
    assert time.monotonic() - start < 5


def test_only_a_table_with_an_added_line_is_reported():
    text = PIPE + "\nText.\n\n" + PIPE
    assert flagged(text, {9}) == [7]
    assert flagged(text, {5}) == []


@pytest.mark.parametrize("fail, code", [(None, 1), ("false", 0)])
def test_main_exit_code(tmp_path, monkeypatch, capsys, fail, code):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.qmd").write_text(PIPE)
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "add", "a.qmd"], check=True)
    monkeypatch.setenv("CTC_WHOLE_TREE", "true")
    if fail:
        monkeypatch.setenv("CTC_FAIL", fail)
    assert ctc.main() == code
    assert "file=a.qmd,line=1" in capsys.readouterr().out


def test_defaults_agree():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github" / "workflows" / "check-table-captions.yml").read_text()
    assert ctc._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1]
    assert "default: true" in workflow.split("      fail:")[1]
    for text in (action, workflow):
        assert f"default: '{ctc.DEFAULT_GLOBS}'" in text
