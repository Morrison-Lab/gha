"""Unit tests for check-hardcoded-values (gha#2334); the script is loaded by path."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_hardcoded_values", _DIR / "check-hardcoded-values.py"
)
assert _spec is not None and _spec.loader is not None
chv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chv)

RULES = set(chv.RULES)
ALLOW = {chv.canonical(v) for v in chv.DEFAULT_ALLOW_VALUES.split()}
FENCE = "`" * 3


def hits(text, executable=True, assigned=None, rules=RULES, min_digits=3):
    lines = text.split("\n")
    page = chv.parse_file(lines)
    found = chv.scan_prose(page.prose, lines, rules, executable,
                           assigned or {}, min_digits, ALLOW)
    return [(f.line, f.rule, f.number) for f in found]


def assigned(code, min_integer=10):
    return chv.assigned_values([("a.qmd", i, line) for i, line in
                                enumerate(code.split("\n"))], min_integer)


# typed-result -------------------------------------------------------------

@pytest.mark.parametrize("text,kw,expected", [
    ("The estimate is 0.523.", {}, ["0.523"]),
    ("The slope is 1.50 per year.", {}, ["1.50"]),  # a trailing zero counts
    ("Use a level of 0.05 and a step of 1.5.", {}, []),
    ("A step of 1.5.", {"min_digits": 2}, ["1.5"]),
    ("The estimate is 0.523.", {"executable": False}, []),  # no code on the page
])
def test_typed_result(text, kw, expected):
    assert hits(text, **kw) == [(1, "typed-result", n) for n in expected]


def test_numbers_in_math_are_not_typed_results():
    assert hits("We get $0.811 - 0.5 = 0.311$ bits.") == []
    assert hits("$$\n\\hat\\beta = 0.523\n$$") == []


def test_inline_code_is_not_read():
    assert hits("The estimate is `r round(est, 3)` and `0.523`.") == []


@pytest.mark.parametrize("text", [
    "See Section 2.10 and Table 12.5.",
    "In equation 3.54 of the book.",
    "[@james2021islr, section 10.1]",
    "Install version 1.2.3 first.",
    "From [here](https://example.org/v/0.523).",
    "A figure {#fig-a width=0.523}.",
    "Watch from 54:15.",
    "Use 1.96 for the interval.",
    "See arXiv:1703.00056 for a proof.",
    "See §11.25 of the book.",
    "Algorithm 12.15 of the book sorts.",
])
def test_masked_contexts_pass(text):
    assert hits(text) == []


@pytest.mark.parametrize("text", [
    "---\ntitle: v 0.523\n---\nText.",
    f"{FENCE}{{r}}\nx <- 0.523\n{FENCE}",
    "<!-- 0.523 -->",
    "## Results 0.523",
    "::: {.callout width=0.523}",
])
def test_unread_regions_pass(text):
    assert hits(text) == []


def test_an_attribute_block_over_several_lines_is_not_read():
    text = ('::: {#fig-a fig-alt="Two curves.\nOne is lowest at 0.693."}\n'
            "The estimate is 0.523.\n:::")
    assert hits(text) == [(3, "typed-result", "0.523")]


@pytest.mark.parametrize("text", [
    "The 0.975 quantile of the normal distribution.",
    "Take the 0.025 and 0.975 [quantiles](a.qmd#def-q).",
    "Take the 0.025, 0.975, and 0.995 quantiles.",
    "The $0.975$ sample quantile is large.",
    "The 0.975-quantile is large.",
    "Its value is $\\quantilef{0.975}$.",
])
def test_a_quantile_level_is_neither_rule(text):
    levels = assigned("a <- 0.975\nb <- 0.025\nc <- 0.995")
    assert hits(text, assigned=levels) == []


def test_a_number_near_a_quantile_is_still_read():
    assert hits("The median is 0.523, a quantile.") == [(1, "typed-result", "0.523")]
    assert hits("The 0.975 quantile is 2.131.") == [(1, "typed-result", "2.131")]


# citations ----------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "The trial found a ratio of 0.523 [@doll1950].",
    "@doll1950 found a ratio of 0.523.",
    "The trial found a ratio of 0.523. [@doll1950]",
    "Doll et al. [-@doll1950] found a ratio of 0.523.",
    "The ratio was 0.523,\nwith an interval from 0.412 to 0.634\n[@doll1950, Table 2].",
    "- The ratio was 0.523\n  in the trial [@doll1950].",
    "@doll1950 [p. 313] found a ratio of 0.523.",
    "The trial [@doll1950] found,\np. 313, a ratio of 0.523.",
    "The trial [@doll1950] found an effect, e.g. a ratio of 0.523.",
    "The trial found a ratio of 0.523.  [@doll1950]",
    "> The trial [@doll1950]\n> found a ratio of 0.523.",
    "@doll1950 found\n<!-- a note -->\na ratio of 0.523.",
])
def test_a_sentence_with_a_citation_holds_no_typed_result(text):
    assert hits(text) == []


@pytest.mark.parametrize("text,line", [
    ("The ratio is 0.523. Smoking is common [@doll1950].", 1),  # the next sentence cites
    ("The ratio is 0.523. @doll1950 disagree.", 1),
    ("Smoking is common [@doll1950].\nThe ratio is 0.523.", 2),
    ("Smoking is common [@doll1950]\n\nThe ratio is 0.523", 3),
    ("- Smoking is common [@doll1950]\n- The ratio is 0.523", 2),
    ("| Smoking [@doll1950] |\n| 0.523 |", 2),
    ("## Smoking [@doll1950]\nThe ratio is 0.523", 2),
    ("> - Smoking is common [@doll1950]\n> - the ratio is 0.523", 2),
    ("> Smoking is common [@doll1950]\n>\n> The ratio is 0.523", 3),
    ("> ## Smoking [@doll1950]\n> The ratio is 0.523", 2),
    ("a. smoking is common [@doll1950]\nb. the ratio is 0.523", 2),
    ("(i) smoking is common [@doll1950]\n(ii) the ratio is 0.523", 2),
    ("|Smoking [@doll1950]|\n|0.523|", 2),
    ("Smoking | [@doll1950]\nRatio | 0.523", 2),
    ("The ratio is 0.523\n[^1]: Smoking is common [@doll1950].", 1),
    ("The ratio is 0.523. glmnet differs [@doll1950].", 1),
    ("Smoking is common [@doll1950]\n::: {.x}\nThe ratio is 0.523\n:::", 3),
    ("The ratio is 0.523 in @fig-ratio.", 1),  # a cross-reference cites no source
    ("The [ratio](@sds:def-ratio) is 0.523.", 1),
    ("The ratio is 0.523 (me@example.org).", 1),  # phi-allow
    ("The [ratio](https://example.org/@me) is 0.523.", 1),
    ("The ratio is 0.523. <!-- [@doll1950] -->", 1),
])
def test_a_number_with_no_citation_in_its_sentence_is_flagged(text, line):
    assert hits(text) == [(line, "typed-result", "0.523")]


def test_a_cited_sentence_still_reports_an_assigned_value():
    values = assigned("n <- 512")
    assert hits("We simulate 512 people, as @doll1950 did.", assigned=values) == [
        (1, "assigned-literal", "512")]


def test_allow_comment_needs_a_reason():
    allowed = "<!-- check-hardcoded-values: allow: quoted from the paper -->\n"
    assert hits(allowed + "The estimate is 0.523.") == []
    assert hits("The estimate is 0.523. " + allowed.strip()) == []
    bare = "<!-- check-hardcoded-values: allow -->\nThe estimate is 0.523."
    assert hits(bare) == [(2, "typed-result", "0.523")]


# assigned-literal ---------------------------------------------------------

def test_assigned_values_reads_statement_level_assignments():
    values = assigned("n_boot <- 512\nalpha = 0.25; k <- 3\nx <<- 1.5e3\n"
                      "y <- f(0.75)\nmean(x, trim = 0.25)\nz == 77")
    assert set(values) == {512.0, 0.25, 1500.0}
    assert values[512.0] == "n_boot (a.qmd:1)"


def test_assigned_values_skip_round_and_small_values():
    assert assigned("a <- 100\nb <- 0.5\nc <- 1.0\nd <- 7\ne <- 15") == {
        15.0: "e (a.qmd:5)"}


def test_assigned_values_ignore_strings_and_comments():
    assert assigned('s <- "x <- 512"\n# n <- 512\nm <- 25  # set') == {
        25.0: "m (a.qmd:3)"}


def test_a_number_repeating_an_assignment_is_flagged():
    values = assigned("n_boot <- 512")
    assert hits("We draw 512 bootstrap samples.", assigned=values) == [
        (1, "assigned-literal", "512")]


def test_assigned_literal_reads_math_and_commas():
    values = assigned("n <- 1512\nlam <- 0.15")
    assert hits("With $n = 1{,}512$? No: 1,512 rows and $\\lambda = 0.15$.",
                assigned=values) == [(1, "assigned-literal", "1,512"),
                                     (1, "assigned-literal", "0.15")]


def test_assigned_literal_is_reported_once_per_line():
    values = assigned("n <- 25")
    assert hits("25 steps, then 25 more.", assigned=values) == [
        (1, "assigned-literal", "25")]


def test_rules_select_what_runs():
    values = assigned("n <- 25")
    text = "25 steps give 0.523."
    assert hits(text, assigned=values, rules={"typed-result"}) == [
        (1, "typed-result", "0.523")]
    assert hits(text, assigned=values, rules={"assigned-literal"}) == [
        (1, "assigned-literal", "25")]


# pages --------------------------------------------------------------------

def test_parse_file_reads_chunks_includes_and_code_files():
    page = chv.parse_file([
        "{{< include _sub.qmd >}}",
        f"{FENCE}{{r}}",
        "#| file: R/setup.R",
        'source(here::here("R", "fit.R"))',
        "n <- 25",
        FENCE,
        f"{FENCE}python",
        "m = 30",
        FENCE,
    ])
    assert page.executable
    assert page.includes == ["_sub.qmd"]
    assert page.code_files == ["R/setup.R", "/R/fit.R"]
    assert [text for _, text in page.code] == [
        "#| file: R/setup.R", 'source(here::here("R", "fit.R"))', "n <- 25"]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True,
                   stdout=subprocess.DEVNULL)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "page.qmd").write_text(
        "{{< include _sub/_exm-a.qmd >}}\n\n{{< include _sub/_exm-b.qmd >}}\n")
    (tmp_path / "_sub").mkdir()
    (tmp_path / "_sub" / "_exm-a.qmd").write_text(
        f"{FENCE}{{r}}\nsource(\"R/a.R\")\n{FENCE}\n\nText.\n")
    (tmp_path / "_sub" / "_exm-b.qmd").write_text(
        f"{FENCE}{{r}}\nk <- 35\n{FENCE}\n\nText.\n")
    (tmp_path / "R").mkdir()
    (tmp_path / "R" / "a.R").write_text("n_boot <- 512\n")
    (tmp_path / "notes.qmd").write_text("Plain notes.\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for name in ("CHV_BASE_REF", "CHV_FAIL", "CHV_WHOLE_TREE", "CHV_GLOBS",
                 "CHV_PATHS_IGNORE", "CHV_RULES", "CHV_MIN_SIGNIFICANT_DIGITS",
                 "CHV_MIN_INTEGER", "CHV_ALLOW_VALUES"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def check(base="HEAD", whole_tree=False):
    report = chv.run_check(base, ["*.qmd"], [], whole_tree, RULES, 3, 10, ALLOW)
    return [(p, f.line, f.rule, f.number) for p, f in report.findings]


def _append(path, text):
    path.write_text(path.read_text() + text)


def test_run_check_reads_a_sourced_file(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "We draw 512 samples.\n")
    assert check() == [("_sub/_exm-a.qmd", 6, "assigned-literal", "512")]


def test_run_check_does_not_read_a_siblings_code(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "We take 35 steps.\n")
    assert check() == []


def test_run_check_reads_an_includers_code(repo):
    _append(repo / "page.qmd", f"\n{FENCE}{{r}}\nn_obs <- 35\n{FENCE}\n")
    _append(repo / "_sub" / "_exm-a.qmd", "We take 35 steps.\n")
    assert check() == [("_sub/_exm-a.qmd", 6, "assigned-literal", "35")]


def test_run_check_reads_typed_results_on_pages_that_run_code(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    _append(repo / "notes.qmd", "The estimate is 0.523.\n")
    assert check() == [("_sub/_exm-a.qmd", 6, "typed-result", "0.523")]


def test_run_check_ignores_an_existing_number(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    _git(repo, "commit", "-q", "-am", "old")
    _append(repo / "_sub" / "_exm-a.qmd", "More text.\n")
    assert check() == []


def test_run_check_exempts_a_moved_line(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    _git(repo, "commit", "-q", "-am", "old")
    (repo / "_sub" / "_exm-a.qmd").write_text(
        "The estimate is 0.523.\n\n" f"{FENCE}{{r}}\nsource(\"R/a.R\")\n{FENCE}\n")
    assert check() == []


def test_run_check_whole_tree_reads_every_file(repo):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    _git(repo, "commit", "-q", "-am", "old")
    assert check("", True) == [("_sub/_exm-a.qmd", 6, "typed-result", "0.523")]


def test_run_check_skips_an_empty_or_unresolvable_base(repo):
    assert chv.run_check("", ["*.qmd"], [], False, RULES, 3, 10, ALLOW).skipped
    assert chv.run_check("no-such-ref", ["*.qmd"], [], False, RULES, 3, 10,
                         ALLOW).skipped


def test_main_warns_by_default_and_fails_with_fail_on(repo, monkeypatch, capsys):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    monkeypatch.setenv("CHV_BASE_REF", "HEAD")
    assert chv.main() == 0
    assert "::warning file=_sub/_exm-a.qmd,line=6::" in capsys.readouterr().out
    monkeypatch.setenv("CHV_FAIL", "true")
    assert chv.main() == 1
    assert "::error file=_sub/_exm-a.qmd,line=6::" in capsys.readouterr().out


def test_main_reads_allow_values(repo, monkeypatch, capsys):
    _append(repo / "_sub" / "_exm-a.qmd", "The estimate is 0.523.\n")
    monkeypatch.setenv("CHV_BASE_REF", "HEAD")
    monkeypatch.setenv("CHV_FAIL", "true")
    monkeypatch.setenv("CHV_ALLOW_VALUES", "0.523")
    assert chv.main() == 0
    assert "No examined line" in capsys.readouterr().out


@pytest.mark.parametrize("name,value", [
    ("CHV_RULES", "typed-results"),
    ("CHV_MIN_SIGNIFICANT_DIGITS", "three"),
    ("CHV_MIN_INTEGER", "2"),
    ("CHV_ALLOW_VALUES", "pi"),
])
def test_main_rejects_bad_settings(repo, monkeypatch, name, value):
    monkeypatch.setenv("CHV_BASE_REF", "HEAD")
    monkeypatch.setenv(name, value)
    assert chv.main() == 2


def test_main_skips_with_no_base(repo, capsys):
    assert chv.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the hardcoded-values")


def test_defaults_agree_between_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-hardcoded-values.yml").read_text(encoding="utf-8")
    assert chv._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1]
    assert "default: false" in workflow.split("      fail:")[1]
    pairs = [("globs:", chv.DEFAULT_GLOBS), ("rules:", chv.DEFAULT_RULES),
             ("min-significant-digits:", str(chv.DEFAULT_MIN_DIGITS)),
             ("min-integer:", str(chv.DEFAULT_MIN_INTEGER)),
             ("allow-values:", chv.DEFAULT_ALLOW_VALUES)]
    for key, default in pairs:
        assert f"default: '{default}'" in action.split(key)[1], key
        assert f"default: '{default}'" in workflow.split(key)[1], key
