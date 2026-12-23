"""Unit tests for check-exercise-before-result (gha#1242).

A result div (thm, lem, cor, prp) that is added or edited needs an exercise and
its solution just before it (Ezra, 2026-10-26). An exercise that asks for a
result stated above it is flagged too (gha#1996).

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_exercise_before_result", _DIR / "check-exercise-before-result.py"
)
assert _spec is not None and _spec.loader is not None
ceb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ceb)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def bad(root: Path, chapter: str = "ch.qmd"):
    ceb._CACHE.clear()
    blocks = ceb.blocks_of(str(root / chapter), str(root))
    return [(Path(b.path).name, b.kind) for b in ceb.unpaired_results(blocks, ceb._lines_of)]


def chapter(*lines: str) -> str:
    return "\n".join(lines) + "\n"


@pytest.fixture
def tree(tmp_path):
    for kind in ("exr", "sol", "thm", "lem", "exm", "rem"):
        write(tmp_path, f"_sub/_{kind}-a.qmd", f"::: {{#{kind}-a}}\nBody.\n:::\n")
    return tmp_path


def test_a_result_after_exercise_and_solution_passes(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "", "{{< slidebreak >}}", "",
        "{{< include _sub/_sol-a.qmd >}}", "", "{{< slidebreak >}}", "",
        "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == []


def test_a_result_with_no_pair_is_flagged(tree):
    write(tree, "ch.qmd", chapter("{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == [("_thm-a.qmd", "thm")]


def test_an_example_between_solution_and_result_breaks_adjacency(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_exm-a.qmd >}}", "{{< include _sub/_lem-a.qmd >}}"))
    assert bad(tree) == [("_lem-a.qmd", "lem")]


def test_a_heading_between_solution_and_result_breaks_adjacency(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "## Next", "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == [("_thm-a.qmd", "thm")]


def test_a_solution_without_an_exercise_is_flagged(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_sol-a.qmd >}}", "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == [("_thm-a.qmd", "thm")]


def test_only_the_last_pair_counts(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_cor-a.qmd >}}"))
    assert bad(tree) == []


def test_quoted_include_paths_are_followed(tree):
    write(tree, "ch.qmd", chapter(
        '{{< include "_sub/_exr-a.qmd" >}}', "{{< include '_sub/_sol-a.qmd' >}}",
        "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == []


def test_an_id_inside_a_quoted_attribute_is_not_the_divs_kind(tree):
    write(tree, "ch.qmd", chapter(
        '::: {.callout title="See #exr-1" #thm-x}', "Claim.", ":::"))
    assert bad(tree) == [("ch.qmd", "thm")]


def test_an_indented_heading_breaks_adjacency(tree):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "  ## Next", "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == [("_thm-a.qmd", "thm")]


def test_an_unclosed_comment_marker_in_a_fence_hides_nothing(tree):
    write(tree, "ch.qmd", chapter(
        "```html", "<!--", "```", "::: {#thm-x}", "Claim.", ":::", "<!-- note -->"))
    assert bad(tree) == [("ch.qmd", "thm")]


def test_inline_divs_count_as_blocks(tree):
    write(tree, "ch.qmd", chapter(
        "::: {#exr-x}", "Show it.", ":::", "", "::: {#sol-x}", "Done.", ":::", "",
        "::: {#thm-x}", "Claim.", ":::"))
    assert bad(tree) == []
    write(tree, "ch.qmd", chapter("::: {#thm-x}", "Claim.", ":::"))
    assert bad(tree, "ch.qmd")[0][1] == "thm"


def test_allow_marker_exempts_a_result(tree):
    write(tree, "_sub/_thm-a.qmd",
          "::: {#thm-a}\n<!-- check-exercise-before-result: allow -->\nBody.\n:::\n")
    write(tree, "ch.qmd", chapter("{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == []


def test_commented_out_includes_are_ignored(tree):
    write(tree, "ch.qmd", chapter(
        "<!-- {{< include _sub/_exr-a.qmd >}} -->", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_thm-a.qmd >}}"))
    assert bad(tree) == [("_thm-a.qmd", "thm")]


def test_code_fences_are_not_read(tree):
    write(tree, "ch.qmd", chapter(
        "```", "::: {#thm-x}", ":::", "```"))
    assert bad(tree) == []


def test_defaults_agree_between_script_and_action():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    assert ceb._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("fail:")[1]
    assert ceb.DEFAULT_GLOBS == "*.qmd"
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-exercise-before-result.yml").read_text(encoding="utf-8")
    assert "default: true" in workflow.split("fail:")[1]
    assert "default: '*.qmd'" in workflow.split("globs:")[1]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True,
                   stdout=subprocess.DEVNULL)


@pytest.fixture
def repo(tree, monkeypatch):
    write(tree, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_thm-a.qmd >}}", "{{< include _sub/_lem-a.qmd >}}"))
    _git(tree, "init", "-q", "-b", "main")
    _git(tree, "add", ".")
    _git(tree, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tree)
    ceb._CACHE.clear()
    return tree


def test_run_check_ignores_an_unchanged_unpaired_result(repo):
    # _lem-a has no pair, but the PR does not touch it.
    (repo / "_sub" / "_thm-a.qmd").write_text("::: {#thm-a}\nEdited.\n:::\n")
    ceb._CACHE.clear()
    report = ceb.run_check("HEAD", ["*.qmd"], [], False)
    assert report.findings == []


def test_run_check_flags_an_edited_unpaired_result(repo):
    (repo / "_sub" / "_lem-a.qmd").write_text("::: {#lem-a}\nEdited.\n:::\n")
    ceb._CACHE.clear()
    report = ceb.run_check("HEAD", ["*.qmd"], [], False)
    assert [(Path(f.path).name, f.kind) for f in report.findings] == [("_lem-a.qmd", "lem")]


@pytest.fixture
def inline_repo(tree, monkeypatch):
    # A chapter that writes its divs itself, as Morrison-Lab/win's do.
    write(tree, "ch.qmd", chapter(
        "Intro.", "", "::: {#thm-x}", "::: {.note}", "Old claim.", ":::", ":::", "",
        "Between.", "", "::: {#prp-y}", "Other claim.", ":::", "", "End."))
    _git(tree, "init", "-q", "-b", "main")
    _git(tree, "add", ".")
    _git(tree, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tree)
    ceb._CACHE.clear()
    return tree


@pytest.mark.parametrize("old, new, expected", [
    # An edit elsewhere in the chapter leaves its older results alone.
    ("Intro.", "Intro, edited.", []),
    ("Between.", "Between, edited.", []),
    ("End.", "End, edited.", []),
    # An edit inside a div, a nested one included, reports that div only.
    ("Old claim.", "New claim.", [3]),
    ("Other claim.", "New claim.", [11]),
    # The fences belong to the div.
    ("::: {#prp-y}", "::: {#prp-y .big}", [11]),
])
def test_an_inline_result_is_judged_by_its_own_lines(inline_repo, old, new, expected):
    path = inline_repo / "ch.qmd"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    ceb._CACHE.clear()
    report = ceb.run_check("HEAD", ["*.qmd"], [], False)
    assert [f.line for f in report.findings] == expected


def test_a_new_inline_result_in_an_old_chapter_is_flagged(inline_repo):
    path = inline_repo / "ch.qmd"
    path.write_text(path.read_text(encoding="utf-8")
                    + "\n::: {#cor-z}\nNew.\n:::\n", encoding="utf-8")
    ceb._CACHE.clear()
    report = ceb.run_check("HEAD", ["*.qmd"], [], False)
    assert [(f.kind, f.line) for f in report.findings] == [("cor", 17)]


def test_an_unclosed_inline_result_runs_to_the_end_of_the_file(inline_repo):
    path = inline_repo / "ch.qmd"
    path.write_text("::: {#thm-x}\nClaim.\n", encoding="utf-8")
    _git(inline_repo, "commit", "-q", "-am", "unclosed")
    path.write_text("::: {#thm-x}\nClaim.\nMore.\n", encoding="utf-8")
    ceb._CACHE.clear()
    report = ceb.run_check("HEAD", ["*.qmd"], [], False)
    assert [f.line for f in report.findings] == [1]


def test_run_check_whole_tree_reads_every_result(repo):
    report = ceb.run_check("", ["*.qmd"], [], True)
    assert [(Path(f.path).name, f.kind) for f in report.findings] == [("_lem-a.qmd", "lem")]


def test_run_check_skips_an_unresolvable_base(repo):
    assert ceb.run_check("no-such-ref", ["*.qmd"], [], False).skipped


def test_run_check_skips_an_empty_base(repo):
    assert ceb.run_check("", ["*.qmd"], [], False).skipped


# -- An exercise that asks for a result stated above it (gha#1996) ----------


def late(root: Path, *prompt: str, exr: str = "exr-b", result: str = "thm-a"):
    """Ids of the results that an exercise after ``result`` asks for."""
    write(root, "ch.qmd", chapter(
        f"::: {{#{result}}}", "Claim.", ":::", "", f"::: {{#{exr}}}", *prompt, ":::"))
    ceb._CACHE.clear()
    blocks = ceb.blocks_of(str(root / "ch.qmd"), str(root))
    return [found.result for found in ceb.late_exercises(blocks, ceb._lines_of)]


@pytest.mark.parametrize("prompt", [
    "Prove @thm-a.",
    "Prove [@thm-a].",
    "prove @thm-a by induction.",
    "Prove the claim in @thm-a.",
    "Prove part (b) of @thm-a.",
    "Prove the second statement of @thm-a using @def-x.",
    "Show that @thm-a holds.",
    "Show that @thm-a is true for all $n$.",
    "Derive the formula in [the theorem](#thm-a).",
    "Justify [the rule](ch.qmd#thm-a).",
    "Prove @thm-a for every $n$.",
    "Prove @thm-a in general.",
    "Prove that the result in @thm-a holds.",
    "Use @lem-c to prove @thm-a; then stop.",
    "Prove @thm-a, using @def-x.",
])
def test_a_request_to_prove_an_earlier_result_is_flagged(tmp_path, prompt):
    assert late(tmp_path, prompt) == ["thm-a"]


@pytest.mark.parametrize("prompt", [
    "Use @thm-a with $n = 8$.",
    "By @thm-a, the rank is 3. Find the nullity.",
    "Verify @thm-a for this matrix.",
    "Verify @thm-a numerically.",
    "Verify @thm-a by hand for $n = 3$.",
    "Verify @thm-a:",
    "Show @thm-a by simulation in R.",
    "Show that @thm-a holds for $n = 3$.",
    "Show @thm-a using the data in @tbl-y.",
    "Prove @thm-a, taking $n = 3$.",
    "Prove @thm-a (for $n = 3$).",
    "Show @thm-a fails without independence.",
    "Show the formula in @thm-a implies $E[X] = 0$.",
    "Show the result of @thm-a is tight.",
    "Show that @thm-a is true but not tight.",
    "Which definition did we use to prove @thm-a?",
    "Below we prove @thm-a.",
    "Prove @thm-a when $n = 2$.",
    "Prove the converse of @thm-a.",
    "Show that the formula in @thm-a gives the mean when $n = 1$.",
    "Show that this matrix, which meets the condition of @thm-a, is singular.",
    "Prove your guess. Then compare it with @thm-a.",
    "Prove @thm-other.",
    "Improve @thm-a.",
])
def test_practice_with_an_earlier_result_passes(tmp_path, prompt):
    assert late(tmp_path, prompt) == []


def test_a_request_split_over_two_lines_is_flagged(tmp_path):
    assert late(tmp_path, "Now prove", "@thm-a.") == ["thm-a"]


def test_a_request_does_not_run_on_past_a_paragraph_or_a_heading(tmp_path):
    assert late(tmp_path, "What can you prove", "", "@thm-a says more.") == []
    assert late(tmp_path, "#### What to prove", "@thm-a says more.") == []


@pytest.mark.parametrize("hint", [
    ["::: {.callout-tip}", "#### Hint", "First prove @thm-a.", ":::"],
    ['::: {.callout-tip title="Start here"}', "", "::: {.small}", "Prove @thm-a.", ":::",
     "Prove @thm-a.", ":::"],
    ["", "**Hint:** first", "prove @thm-a.", ""],
    ["::: {.solution}", "Now show @thm-a.", ":::"],
    ["::: {#sol-b}", "Now show @thm-a.", ":::"],
    ["<!-- Prove @thm-a. -->"],
    ["```r", "# Prove @thm-a.", "```"],
])
def test_hints_comments_and_code_are_not_the_prompt(tmp_path, hint):
    assert late(tmp_path, "Find the rank.", *hint) == []
    # The text after them is the prompt again.
    assert late(tmp_path, "Find the rank.", *hint, "", "Prove @thm-a.") == ["thm-a"]


@pytest.mark.parametrize("exr", ["exr-a-proof", "exr-a-prove", "exr-prove-a", "exr-proof-of-a"])
def test_an_exercise_named_after_the_proof_of_an_earlier_result_is_flagged(tmp_path, exr):
    assert late(tmp_path, "Prove that $x = y$.", exr=exr) == ["thm-a"]
    assert late(tmp_path, "Prove that $x = y$.", exr=exr, result="thm-b") == []


def test_an_exercise_that_only_shares_the_name_passes(tmp_path):
    assert late(tmp_path, "Find the rank.", exr="exr-a") == []
    assert late(tmp_path, "Find the rank.", exr="exr-a-practice") == []


def test_an_exercise_before_its_result_passes(tmp_path):
    write(tmp_path, "ch.qmd", chapter(
        "::: {#exr-a-proof}", "Prove @thm-a.", ":::", "::: {#thm-a}", "Claim.", ":::"))
    ceb._CACHE.clear()
    blocks = ceb.blocks_of(str(tmp_path / "ch.qmd"), str(tmp_path))
    assert ceb.late_exercises(blocks, ceb._lines_of) == []


def test_allow_marker_exempts_an_exercise(tmp_path):
    marker = "<!-- check-exercise-before-result: allow -->"
    assert late(tmp_path, marker, "Prove @thm-a.") == []


def test_run_check_flags_only_an_edited_late_exercise(repo, monkeypatch, capsys):
    write(repo, "_sub/_exr-a.qmd", "::: {#exr-late}\nProve @lem-a.\n:::\n")
    write(repo, "ch.qmd", chapter(
        "{{< include _sub/_exr-a.qmd >}}", "{{< include _sub/_sol-a.qmd >}}",
        "{{< include _sub/_lem-a.qmd >}}", "", "{{< include _sub/_exr-late.qmd >}}"))
    write(repo, "_sub/_exr-late.qmd", "::: {#exr-late}\nProve @lem-a.\n:::\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "late")
    ceb._CACHE.clear()
    assert ceb.run_check("HEAD", ["*.qmd"], [], False).findings == []
    write(repo, "_sub/_exr-late.qmd", "::: {#exr-late}\nPlease prove @lem-a.\n:::\n")
    ceb._CACHE.clear()
    monkeypatch.setenv("CEB_BASE_REF", "HEAD")
    assert ceb.main() == 1
    out = capsys.readouterr().out
    assert "file=_sub/_exr-late.qmd,line=1::This exercise asks for #lem-a" in out
    assert "0 result div(s) without a preceding exercise-solution pair, and 1 exercise(s)" in out


@pytest.mark.parametrize("between", ["##", "Next part\n=========", "Next part\n---"])
def test_every_form_of_heading_breaks_adjacency(tree, between):
    write(tree, "ch.qmd", f"::: {{#exr-a}}\nX.\n:::\n\n::: {{#sol-a}}\nY.\n:::\n\n{between}\n\n::: {{#thm-a}}\nZ.\n:::\n")
    assert len(bad(tree)) == 1


def test_a_horizontal_rule_is_not_a_heading(tree):
    write(tree, "ch.qmd", "::: {#exr-a}\nX.\n:::\n\n::: {#sol-a}\nY.\n:::\n\n---\n\n::: {#thm-a}\nZ.\n:::\n")
    assert bad(tree) == []


def test_a_quoted_include_path_may_hold_a_space(tree):
    write(tree, "_subfiles/_thm-a b.qmd", "::: {#thm-ab}\nZ.\n:::\n")
    write(tree, "ch.qmd", '{{< include "_subfiles/_thm-a b.qmd" >}}\n')
    assert len(bad(tree)) == 1


def test_a_comment_opener_in_a_code_span_hides_nothing(tree):
    write(tree, "ch.qmd", "Type `<!--` to open a comment.\n\n::: {#thm-a}\nZ.\n:::\n")
    assert len(bad(tree)) == 1


def test_an_escaped_quote_does_not_end_an_attribute(tree):
    write(tree, "ch.qmd", '::: {.note title="a \\" #thm-x b"}\nZ.\n:::\n')
    assert bad(tree) == []
