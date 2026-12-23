"""Tests for what gha#1927 brought over from Morrison-Lab/gla's copy.

Covers the block rules (reference definitions, underlined headings, tables
without leading pipes, indented code, fences, blockquotes), deletions from
ignored files, the GitLab Code Quality report, and the command-line flags.

Each skip is paired with a near miss that must still be read as prose,
because a skip that is too wide hides prose without any sign of it.
"""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

_MOD_PATH = Path(__file__).resolve().parent.parent / "check-new-line-breaks.py"
_spec = importlib.util.spec_from_file_location("check_new_line_breaks", _MOD_PATH)
assert _spec is not None and _spec.loader is not None, f"Could not load {_MOD_PATH}"
nlb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nlb)

prose = nlb.prose_line_numbers


# ── Link reference definitions ───────────────────────────────────────────────

@pytest.mark.parametrize("line", [
    "[a]: https://x.org",
    '[a]: https://x.org "One. Two."',
    "[a b]: <https://x.org/c d> 'One. Two.'",
    "   [a]: x.md (One. Two.)",
])
def test_reference_definition_is_not_prose(line):
    assert prose(f"{line}\n") == set()


@pytest.mark.parametrize("line", [
    "[^1]: One. Two.",
    "[^1]: https://x.org",
    "[a]: One. Two.",
    "[a]: x.md and more. Two.",
    "[a](x.md): One. Two.",
    "    - [a]: One. Two.",
])
def test_near_reference_definition_is_prose(line):
    assert prose(f"- item\n\n{line}\n") == {1, 3}


def test_reference_definitions_run_together_with_a_title_on_its_own_line():
    text = '[a]: x.md\n  "One. Two."\n[b]: y.md\n[c]: z.md "T. U."\nProse. More.\n'
    assert prose(text) == {5}


def test_only_one_title_line_belongs_to_a_definition():
    text = '[a]: x.md\n  "One. Two."\n  "Three. Four."\n'
    assert prose(text) == {3}


def test_a_title_line_without_a_definition_is_prose():
    assert prose('  "One. Two."\n') == {1}


def test_reference_definition_cannot_interrupt_a_paragraph():
    assert prose('Prose.\n[a]: x.md "One. Two."\n') == {1, 2}


# ── Underlined headings ──────────────────────────────────────────────────────

@pytest.mark.parametrize("rule", ["===", "---", "--", "="])
def test_underlined_heading_is_not_prose(rule):
    assert 3 not in prose(f"Intro.\n\nOne. Two.\n{rule}\n\nEnd.\n")


def test_last_line_of_a_paragraph_over_a_rule_is_prose():
    assert {1, 2} <= prose("One. Two.\nThree. Four.\n---\n")


def test_text_and_a_rule_apart_is_prose():
    assert prose("One. Two.\n\n---\n") == {1}


# ── Tables without leading pipes ─────────────────────────────────────────────

def test_table_without_leading_pipes_is_a_table():
    tables = set()
    text = "Intro.\n\na. B | c\n--- | :--:\nd. E | f\ng | h. I\n\nEnd. More | x.\n"
    assert prose(text, tables) == {1, 8}
    assert tables == {3, 4, 5, 6}


def test_a_line_without_a_pipe_ends_the_table():
    assert prose("a | b\n--- | ---\nc | d\nOne. Two.\n") == {4}


def test_a_pipe_in_prose_is_not_a_table():
    text = "One | two. Three.\nFour | five. Six.\n"
    assert prose(text) == {1, 2}


def test_a_table_cannot_start_inside_a_paragraph():
    assert 2 in prose("Prose.\nOne. Two | three\n--- | ---\n")


def test_first_line_with_a_pipe_is_prose():
    assert prose("One. Two | three.\n") == {1}


# ── Indented code ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("indent", ["    ", "\t", "  \t"])
def test_indented_code_is_not_prose(indent):
    text = f"Intro.\n\n{indent}one. two; three\n{indent}Four. Five.\n\n{indent}Six. Seven.\n\nEnd.\n"
    assert prose(text) == {1, 8}


def test_indented_line_in_a_paragraph_is_prose():
    assert prose("Intro.\n    One. Two.\n") == {1, 2}


@pytest.mark.parametrize("marker", [
    "- item", "1. item", "10) item", "(a) item", "(@x) item", "[^1]: Note.",
    "Term\n:   Meaning.", "+ item",
])
def test_indented_paragraph_under_a_marker_is_prose(marker):
    text = f"{marker}\n\n    One. Two.\n"
    assert len(text.split("\n")) - 1 in prose(text)


def test_a_marker_in_display_math_starts_no_list():
    assert prose("$$\n- a\n$$\n\n    One. Two.\n") == set()


def test_a_paragraph_ends_the_list_an_indented_line_could_belong_to():
    assert prose("- item\n\nIntro.\n\n    One. Two.\n") == {1, 3}


def test_a_comment_opener_in_indented_code_hides_nothing():
    assert prose("Intro.\n\n    <!-- open\n\nOne. Two.\n") == {1, 5}


# ── Fences ───────────────────────────────────────────────────────────────────

def test_a_fence_line_with_an_info_string_does_not_close():
    assert prose("```\n```r\nOne. Two.\n```\nEnd.\n") == {5}


def test_a_shorter_or_different_fence_does_not_close():
    assert prose("````\n```\n~~~~\nOne. Two.\n`````\nEnd.\n") == {6}


@pytest.mark.parametrize("text, last", [
    ("- item\n\n  ```\n  code\n      ```\n\nOne. Two.\n", 7),
    ("```\ncode\n    ```\n\nOne. Two.\n", 5),
    ("```\ncode\n\t```\n\nOne. Two.\n", 5),
    ("```\n    ```\nOne. Two.\n```\nEnd.\n", 5),
])
def test_a_deeply_indented_closer_does_not_hide_the_rest(text, last):
    assert last in prose(text)


def test_a_fence_never_closed_does_not_hide_the_rest():
    assert prose("```r\nOne. Two.\n~~~\nEnd.\n") == {2, 4}
    assert prose("````\nOne. Two.\n```\nEnd.\n") == {2, 4}
    assert prose("```\nOne. Two.\n````\nEnd.\n") == {4}


def test_a_comment_never_closed_does_not_hide_the_rest():
    assert 3 in prose("<!-- open\n\nOne. Two.\n")
    assert 2 in prose("> <!-- open\n> One. Two.\n")
    assert prose("--> a\n\n<!-- b\nOne. Two. -->\nEnd.\n") == {1, 5}


def test_a_tab_after_a_quote_marker_is_not_indented_code():
    assert prose(">\tOne. Two.\n") == {1}
    assert prose(">\n>\tOne. Two.\n") == {2}
    assert prose("> >\tOne. Two.\n") == {1}
    assert prose(">\t\tone. two.\n") == set()


def test_a_shallower_underline_makes_no_heading_in_a_nested_quote():
    assert prose("> > One. Two.\n> ---\n") == {1}
    assert prose("> > One. Two.\n> > ---\n") == set()


def test_a_delimiter_row_of_another_width_starts_no_table():
    assert prose("One. Two a|b\n|---|\n") == {1}
    assert prose("One. Two a|b\n---|---\n") == set()


def test_an_indented_fence_in_a_list_closes_at_its_own_indent():
    assert prose("- item\n\n    ```\n    One. Two.\n    ```\n\nEnd.\n") == {1, 7}


def test_a_line_opening_with_a_code_span_opens_no_fence():
    assert prose("``` a ``` is code. Two.\nThree. Four.\n") == {1, 2}


def test_a_comment_opener_inside_a_fence_hides_nothing():
    assert prose("```html\n<!-- open\n```\nOne. Two.\n") == {4}


# ── Blockquotes ──────────────────────────────────────────────────────────────

def test_blocks_in_a_quote_are_skipped_as_outside_one():
    tables = set()
    text = (
        "> # One. Two.\n>\n> | a. B | c |\n> |---|---|\n>\n>     d. E\n>\n"
        "> ````\n> ```\n> F. G.\n> ````\n> Prose. More.\n\nEnd.\n"
    )
    assert prose(text, tables) == {12, 14}
    assert tables == {3, 4}


def test_a_quoted_rule_is_not_frontmatter():
    assert prose("> ---\n> One. Two.\n> ---\n") == {2}


def test_an_unclosed_block_in_a_quote_ends_with_the_quote():
    assert 4 in prose("> <!-- open\n> text\n\nOne. Two.\n")


def test_quote_markers_inside_a_paragraph_hide_no_prose():
    """Pandoc reads these lines as part of the paragraph."""
    assert prose("Intro.\n> # One. Two.\n") == {1, 2}


def test_nested_quote_prose_is_read():
    assert prose("> > One. Two.\n>> Three. Four.\n") == {1, 2}


def test_deeply_nested_quote_is_read_quickly():
    assert prose(">" * 20000 + " One. Two.\n") == {1}


def test_a_comparison_in_display_math_is_not_a_quote():
    assert prose("$$\nx\n> 0; y\n$$\n\nOne. Two.\n") == {6}


# ── A diff's ignored files, the report and the flags ─────────────────────────

LINE = "One sentence here. Another one here."


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repository whose second commit moves LINE from old.md to new.md."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@t.com")  # phi-allow: synthetic address
    git("config", "user.name", "t")
    (tmp_path / "old.md").write_text(f"Kept.\n{LINE}\n")
    git("add", "-A")
    git("commit", "-qm", "base")
    (tmp_path / "old.md").write_text("Kept.\n")
    (tmp_path / "new.md").write_text(f"{LINE}\n")
    git("add", "-A")
    git("commit", "-qm", "move")
    monkeypatch.chdir(tmp_path)
    # Setting each variable first makes monkeypatch undo what the flags write.
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "CLAUSE_BREAKS",
                 "CLAUSE_MIN_LENGTH", "CLAUSE_MARKERS", "CLAUSE_MARKER_MIN_BEFORE",
                 "TABLE_CELLS", "SCOPE", "CODEQUALITY_REPORT"):
        monkeypatch.setenv(f"NLB_{name}", "")
    return tmp_path


def test_a_moved_line_is_exempt(repo):
    assert nlb.main(["--base-ref", "HEAD~1"]) == 0


def test_a_line_deleted_from_an_ignored_file_exempts_nothing(repo):
    assert nlb.main(["--base-ref", "HEAD~1", "--paths-ignore", "old.md"]) == 1


def test_flags_override_the_environment(repo, monkeypatch):
    monkeypatch.setenv("NLB_BASE_REF", "HEAD~1")
    monkeypatch.setenv("NLB_PATHS_IGNORE", "old.md")
    assert nlb.main() == 1
    assert nlb.main(["--no-fail"]) == 0
    assert nlb.main(["--fail"]) == 1
    assert nlb.main(["--globs", "old.md"]) == 0


@pytest.mark.parametrize("argv", [
    ["--scope", "all"], ["--clause-min-length", "-1"], ["--clause-min-length", "x"],
    ["--clause-marker-min-before", "-1"],
    ["--base", "HEAD~1"], ["--unknown"],
])
def test_a_bad_flag_is_an_error(repo, argv):
    with pytest.raises(SystemExit) as stopped:
        nlb.main(argv)
    assert stopped.value.code == 2


def test_every_variable_has_a_flag(capsys):
    with pytest.raises(SystemExit):
        nlb.main(["--help"])
    shown = capsys.readouterr().out
    for name in ("base-ref", "globs", "paths-ignore", "fail", "no-fail", "clause-breaks",
                 "no-clause-breaks", "clause-min-length", "clause-markers", "no-clause-markers",
                 "clause-marker-min-before", "table-cells",
                 "no-table-cells", "scope", "codequality-report"):
        assert f"--{name}" in shown


def _report(repo, *argv):
    code = nlb.main(["--paths-ignore", "old.md", "--codequality-report", "out/cq.json", *argv])
    return code, json.loads((repo / "out" / "cq.json").read_text(encoding="utf-8"))


def test_codequality_report_lists_each_finding(repo):
    (repo / "new.md").write_text(f"{LINE}\n{LINE}\n")
    code, report = _report(repo, "--base-ref", "HEAD~1")
    assert code == 1
    assert [r["location"] for r in report] == [
        {"path": "new.md", "lines": {"begin": n}} for n in (1, 2)]
    assert report[0]["check_name"] == "semantic-line-breaks/sentence"
    assert LINE in report[0]["description"]
    assert report[0]["severity"] == "minor"
    assert report[0]["fingerprint"] != report[1]["fingerprint"]


def test_codequality_fingerprint_survives_a_line_shift(repo):
    _, before = _report(repo, "--base-ref", "HEAD~1")
    (repo / "new.md").write_text(f"New first line.\n{LINE}\n")
    _, after = _report(repo, "--base-ref", "HEAD~1")
    assert after[0]["location"]["lines"]["begin"] == 2
    assert after[0]["fingerprint"] == before[0]["fingerprint"]


def test_codequality_severity_is_info_when_not_blocking(repo):
    code, report = _report(repo, "--base-ref", "HEAD~1", "--no-fail")
    assert code == 0
    assert [r["severity"] for r in report] == ["info"]


def test_a_clause_marker_never_blocks_the_report_either(repo):
    line = "The estimate is noisy in small samples because the variance is large"
    (repo / "new.md").write_text(f"{line}\n")
    code, report = _report(repo, "--base-ref", "HEAD~1", "--clause-markers")
    assert code == 0
    assert [(r["check_name"], r["severity"]) for r in report] == [
        ("semantic-line-breaks/clause-marker", "info")]
    assert _report(repo, "--base-ref", "HEAD~1", "--clause-markers",
                   "--clause-marker-min-before", "60") == (0, [])


@pytest.mark.parametrize("argv", [
    ["--base-ref", "HEAD"], ["--base-ref", "no-such-ref"], ["--base-ref", ""],
])
def test_codequality_report_is_empty_when_nothing_is_found_or_checked(repo, argv):
    (repo / "out").mkdir()
    (repo / "out" / "cq.json").write_text("stale")
    assert _report(repo, *argv) == (0, [])
