"""Tests for check-example-placement. Run: python3 -m pytest check-example-placement/tests/ -q"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-example-placement.py"
spec = importlib.util.spec_from_file_location("check_example_placement", SCRIPT)
cep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cep)

ALLOW = "<!-- check-example-placement: allow: a survey page -->"


def div(ident, body="Text."):
    return f"::: {{#{ident}}}\n{body}\n:::\n"


def scan(tmp_path, page, **files):
    (tmp_path / "chapters" / "_subfiles").mkdir(parents=True, exist_ok=True)
    (tmp_path / "chapters" / "page.qmd").write_text(page)
    for name, text in files.items():
        (tmp_path / "chapters" / "_subfiles" / f"_{name}.qmd").write_text(text)
    findings = cep.page_findings(cep.read_pages(tmp_path, ["chapters/page.qmd"]), set(cep.RULES))
    return [(f.rule, f.id) for f in findings]


def test_a_definition_and_its_example_pass(tmp_path):
    assert scan(tmp_path, div("def-a") + "\n" + div("exm-a")) == []


@pytest.mark.parametrize("kind", ["def", "thm", "lem", "cor", "prp"])
def test_each_kind_needs_an_example(tmp_path, kind):
    assert scan(tmp_path, div(f"{kind}-a") + "\nProse.\n") == [("missing-example", f"{kind}-a")]


def test_an_exercise_counts_as_the_example(tmp_path):
    assert scan(tmp_path, div("thm-a") + "\n" + div("exr-a")) == []


def test_an_exercise_is_not_enough_for_a_definition(tmp_path):
    page = div("def-a") + "\n" + div("def-b") + "\n" + div("exr-a") + "\n" + div("sol-a") + "\nProse.\n"
    assert scan(tmp_path, page) == [("exercise-only-definition", "def-a"),
                                    ("exercise-only-definition", "def-b")]
    assert scan(tmp_path, ALLOW + "\n" + div("def-a") + "\n" + div("exr-a")) == []


def test_an_example_on_either_side_of_the_exercise_is_enough(tmp_path):
    exercise = div("exr-a") + "\n" + div("sol-a") + "\n"
    example = div("exm-a", "By @def-a, yes.") + "\n"
    assert scan(tmp_path, div("def-a") + "\n" + exercise + example) == []
    assert scan(tmp_path, div("def-a") + "\n" + example + exercise) == []


@pytest.mark.parametrize("between", [
    "::: {.proof}\nSo it holds.\n:::\n",
    "::: proof\nSo it holds.\n:::\n",
    "::: notes\nSay this.\n:::\n",
    "::: {.callout-note}\nA note.\n:::\n",
    "::: {.videos}\nWatch.\n:::\n",
    div("rem-a"),
    "::: {#fig-a}\n![](a.svg)\n\nA figure.\n:::\n",
    "![A figure.](a.svg){#fig-a}\n",
    "![A long\ncaption.](a.svg){#fig-a}\n",
    "![Of $x^{2}$.](a.svg){#fig-a fig-alt=\"set {a}\"}\n",
    "[![A figure.](a.svg)](b.html){#fig-a}\n",
    "```{r}\n#| label: fig-a\nplot(1)\n```\n",
    "<!-- a comment\n\nover lines -->\n",
    "{{< slidebreak >}}\n",
    "---\n",
    "* * *\n",
])
def test_supporting_content_may_come_between(tmp_path, between):
    assert scan(tmp_path, div("thm-a") + "\n" + between + "\n" + div("exm-a")) == []


@pytest.mark.parametrize("between", ["Prose.\n", "## Heading\n", "```r\nx <- 1\n```\n", div("tbl-a"),
                                     "{{< video x.mp4 >}}\n", "Heading\n---\n"])
def test_other_content_may_not(tmp_path, between):
    assert ("missing-example", "thm-a") in scan(
        tmp_path, div("thm-a") + "\n" + between + "\n" + div("exm-a"))


def test_a_slide_rule_between_included_subfiles_may_come_between(tmp_path):
    page = ("{{< include _subfiles/_a.qmd >}}\n\n---\n\n"
            "{{< include _subfiles/_b.qmd >}}\n")
    assert scan(tmp_path, page, a=div("def-a"), b=div("exm-a")) == []


def test_adjacent_definitions_share_an_example_but_theorems_do_not(tmp_path):
    assert scan(tmp_path, "\n".join([div("def-a"), div("def-b"), div("exm-a")])) == []
    assert scan(tmp_path, "\n".join([div("thm-a"), div("thm-b"), div("exm-a")])) == [
        ("missing-example", "thm-a")]


def test_nested_divs_stay_in_their_parent(tmp_path):
    page = ":::: {#def-a}\n::: {.panel-tabset}\n### R\n:::\nMore.\n::::\n\n" + div("exm-a")
    assert scan(tmp_path, page) == []


def test_a_fence_in_a_code_block_is_not_a_div(tmp_path):
    page = div("def-a", "```\n:::\n```\n") + "\n" + div("exm-a")
    assert scan(tmp_path, page) == []


@pytest.mark.parametrize("page", [
    div("exm-a"),
    "Prose.\n\n" + div("exm-a"),
    div("exr-a") + "\n" + div("sol-a") + "\n" + div("exm-a"),
    # The exercise, not the definition before it, comes last.
    div("def-a") + "\n" + div("exr-a") + "\n" + div("sol-a") + "\n" + div("exm-a"),
    # The result is in another section, or in a sibling subsection.
    div("thm-a") + "\n" + div("exr-b") + "\n## Next\n\n" + div("exm-a"),
    "## S\n\n### One\n\n" + div("thm-a") + "\n" + div("exr-b") + "\n### Two\n\n" + div("exm-a"),
    # The exercise sits in a tabset.
    div("def-a") + "\n" + div("exm-b") + "\n:::: {.panel-tabset}\n" + div("exr-a") + "::::\n\n" + div("exm-a"),
    # Neither a data set nor a remark is something to illustrate.
    div("dat-a") + "\n" + div("rem-a") + "\n" + div("exm-a"),
])
def test_an_example_of_nothing_is_stray(tmp_path, page):
    assert scan(tmp_path, page) == [("stray-example", "exm-a")]


@pytest.mark.parametrize("page", [
    div("exr-a") + "\n" + div("exm-a", "By @def-elsewhere, yes."),
    div("exr-a") + "\n" + div("exm-a", "By [it](page.qmd#thm-b), yes."),
    div("exr-a") + "\n" + ALLOW + "\n" + div("exm-a"),
    # Prose, a figure, a data set, and another example may come between.
    div("def-a") + "\n" + div("exm-b") + "\nProse.\n\n" + div("dat-a") + "\n" + div("exm-a"),
    # A subsection belongs to its parent's definition.
    "## S\n\n" + div("def-a") + "\n" + div("exm-b") + "\n### Two\n\n" + div("exm-a"),
    # The definition sits in a tabset or a callout.
    ":::: {.callout-note}\n" + div("def-a") + "::::\n\n" + div("exm-a"),
])
def test_an_example_of_something_is_not_stray(tmp_path, page):
    assert scan(tmp_path, page) == []


def test_the_finding_names_the_subfile_line(tmp_path):
    scan(tmp_path, "{{< include _subfiles/_a.qmd >}}\n", a="\n" + div("def-a"))
    findings = cep.page_findings(cep.read_pages(tmp_path, ["chapters/page.qmd"]), set(cep.RULES))
    assert [(f.source, f.line) for f in findings] == [("chapters/_subfiles/_a.qmd", 2)]


def test_an_example_that_links_an_earlier_definition_is_misplaced(tmp_path):
    page = "\n".join([div("def-a"), div("def-b"), div("exm-a", "By @def-a, yes.")])
    assert scan(tmp_path, page) == [("misplaced-example", "exm-a")]
    page = "\n".join([div("def-a"), div("def-b"), div("exm-a", "By [a](#def-a), yes.")])
    assert scan(tmp_path, page) == [("misplaced-example", "exm-a")]


@pytest.mark.parametrize("body", [
    "By @def-b, yes.",
    "By @def-a and @def-b, yes.",
    "By @def-a, as in @exm-z, yes.",
    "By `@def-a`, yes.",
    "By @def-elsewhere, yes.",
    "By @mcs:def-a, yes.",
    "By [a](https://x.org/p.html#def-a), yes.",
])
def test_these_examples_are_placed_well(tmp_path, body):
    assert scan(tmp_path, "\n".join([div("def-a"), div("def-b"), div("exm-a", body)])) == []


def test_an_example_after_an_unrelated_definition_is_not_misplaced(tmp_path):
    page = "\n".join([div("def-a"), div("exm-z"), "Prose.\n", div("def-b"), div("exm-a", "By @def-a.")])
    assert scan(tmp_path, page) == []


def orphans(tmp_path, before, after):
    for side, text in (("old", before), ("new", after)):
        (tmp_path / side).mkdir()
        (tmp_path / side / "page.qmd").write_text(text)
    old, new = (cep.read_pages(tmp_path / side, ["page.qmd"]) for side in ("old", "new"))
    return [f.id for f in cep.orphan_examples(old, new)]


A, B = div("def-a") + "\n" + div("exm-a") + "\n", div("thm-b") + "\n"
E = div("exm-b")


@pytest.mark.parametrize("before, after", [
    (B + E, E),
    (A + "## Two\n\n" + B + E, A + "## Two\n\n" + E),
    (A + B + E, A + E),
    (B + "Prose leads in.\n\n" + E, "Prose leads in.\n\n" + E),
    (B + E, E + "\n" + B),
    (B + div("exm-b", "By @thm-b."), "<!--\n" + B + "-->\n" + div("exm-b", "By @thm-b.")),
    (B + div("exm-b", "By @mcs:def-z."), div("exm-b", "By @mcs:def-z.")),
    # It follows a definition now, but links another one, as before.
    (div("def-c") + "\n" + A + B + div("exm-b", "By @def-c."), div("def-c") + "\n" + A + div("exm-b", "By @def-c.")),
    (B + E, div("exm-b", "By @fig-z and @exm-z.")),
])
def test_an_example_that_lost_its_partner_is_an_orphan(tmp_path, before, after):
    assert orphans(tmp_path, before, after) == ["exm-b"]


@pytest.mark.parametrize("before, after", [
    (B + E, B + "New prose.\n\n## New heading\n\n" + E),       # still before it
    (B + E, div("thm-renamed") + "\n" + E),                     # renamed
    (B + E, div("exm-b", "By [B](https://x.org/p.html#thm-b).")),  # links where it went
    (B + E, A + div("exm-b", "By @def-a.")),                    # says what it illustrates now
    (A + B + div("exm-b", "By @def-a."), A + div("exm-b", "By @def-a.") + "\n" + B),  # moved to the one it links
    (E, E),                                                     # never had one
    (B + "## Two\n\n" + E, "## Two\n\n" + E),                  # nor here
    (B + E, "New.\n\n" + div("exm-new")),                      # a new example
    (B + E, ALLOW + "\n" + E),
    (B + E, "::: {.panel-tabset}\n" + B + ":::\n\n" + E),       # wrapped in a tabset
])
def test_these_examples_are_not_orphans(tmp_path, before, after):
    assert orphans(tmp_path, before, after) == []


@pytest.mark.parametrize("before", [
    "---\n\nAfter a rule.\n\n",
    "---\ntitle: x\n---\n\n",
    "Use `<!--` here.\n\n",
    "```x``` is code\n\n",
    "::: this is prose\n\n",
])
def test_these_lines_hide_nothing_after_them(tmp_path, before):
    assert scan(tmp_path, before + div("thm-a")) == [("missing-example", "thm-a")]


def test_a_rule_at_the_top_of_a_subfile_hides_nothing(tmp_path):
    page = "{{< include _subfiles/_a.qmd >}}\n\n---\n\n" + div("thm-b")
    assert scan(tmp_path, page, a="---\n\n" + div("thm-a")) == [
        ("missing-example", "thm-a"), ("missing-example", "thm-b")]


def test_an_indented_div_is_code(tmp_path):
    assert scan(tmp_path, "Prose.\n\n    ::: {#def-code}\n    x\n    :::\n") == []


def test_the_allow_comment_needs_a_reason(tmp_path):
    assert scan(tmp_path, ALLOW + "\n" + div("def-a")) == []
    assert scan(tmp_path, "Prose.\n" + ALLOW + "\n\n" + div("def-a")) == []
    assert scan(tmp_path, div("def-a", ALLOW + "\nText.")) == []
    bare = "<!-- check-example-placement: allow: -->"
    assert scan(tmp_path, bare + "\n" + div("def-a")) == [("missing-example", "def-a")]


def test_the_allow_comment_covers_one_block(tmp_path):
    page = ALLOW + "\n" + div("thm-a") + "\n" + div("thm-b")
    assert scan(tmp_path, page) == [("missing-example", "thm-b")]


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def run(repo, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("CEP_")}
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env={**clean, **env},
                          capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    sub = tmp_path / "chapters" / "_subfiles"
    sub.mkdir(parents=True)
    (sub / "_thm.qmd").write_text(div("thm-a"))
    (sub / "_exm.qmd").write_text(div("exm-a"))
    (tmp_path / "chapters" / "page.qmd").write_text(
        "{{< include _subfiles/_thm.qmd >}}\n\n{{< include _subfiles/_exm.qmd >}}\n\n"
        + div("def-old") + "\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def commit(repo, name, text):
    (repo / "chapters" / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


def page_text(repo):
    return (repo / "chapters" / "page.qmd").read_text()


def test_only_new_findings_are_reported(repo):
    commit(repo, "page.qmd", page_text(repo) + "\n" + div("thm-new"))
    code, out = run(repo, CEP_BASE_REF="HEAD~1")
    assert code == 0
    assert "#thm-new" in out and "#def-old" not in out
    assert "::warning file=chapters/page.qmd" in out
    assert run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true")[0] == 1


def test_only_a_new_definition_needs_more_than_an_exercise(repo):
    # def-old had nothing after it at the base, so the exercise makes it no worse.
    commit(repo, "page.qmd", page_text(repo) + "\n" + div("exr-a") + "\n" + div("def-new")
           + "\n" + div("exr-b"))
    code, out = run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true")
    assert code == 1
    assert "exercise-only-definition: Only an exercise follows #def-new" in out
    assert "#def-old" not in out
    narrow = run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true",
                 CEP_RULES="exercise-only-definition")
    assert narrow[0] == 1 and "#def-old" not in narrow[1]
    assert run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true", CEP_RULES="missing-example")[0] == 0


def test_a_commented_out_include_strands_its_example(repo):
    commit(repo, "page.qmd", page_text(repo).replace(
        "{{< include _subfiles/_thm.qmd >}}", "<!-- {{< include _subfiles/_thm.qmd >}} -->"))
    _, out = run(repo, CEP_BASE_REF="HEAD~1")
    assert "file=chapters/_subfiles/_exm.qmd,line=1::orphan-example: #exm-a" in out


def test_a_new_example_led_into_by_prose_is_not_an_orphan(repo):
    commit(repo, "page.qmd", page_text(repo) + "\nProse.\n\n" + div("exm-new"))
    assert "exm-new" not in run(repo, CEP_BASE_REF="HEAD~1")[1]


def test_a_new_stray_example_warns_even_with_fail(repo):
    commit(repo, "page.qmd", page_text(repo) + "\n## More\n\n" + div("exr-b") + "\n" + div("exm-new"))
    code, out = run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true")
    assert code == 0
    assert "::warning file=chapters/page.qmd" in out and "stray-example: #exm-new follows the exercise #exr-b" in out


def titled(ident, title):
    return div(ident, f"#### {title}\n\nText.") + "\n"


@pytest.mark.parametrize("title", [
    "Frequency and relative frequency",
    "Numerical example: frequency and relative frequency of three rolls",
    "A frequency, and the relative frequency",
    "Frequencies and relative frequencies",
])
def test_one_example_for_two_definitions_is_joint(tmp_path, title):
    page = titled("def-a", "Frequency") + titled("def-b", "Relative frequency (proportion)")
    assert scan(tmp_path, page + titled("exm-a", title)) == [("joint-example", "exm-a")]
    assert scan(tmp_path, page + ALLOW + "\n" + titled("exm-a", title)) == []


@pytest.mark.parametrize("title", [
    "The frequency of one roll",
    "Relative frequency",
    "Frequency as a relative frequency",
    "Frequency and time",
])
def test_a_title_that_joins_no_two_definitions_passes(tmp_path, title):
    page = titled("def-a", "Frequency") + titled("def-b", "Relative frequency")
    assert scan(tmp_path, page + titled("exm-a", title)) == []


def test_a_list_of_three_definitions_is_joint(tmp_path):
    page = titled("def-a", "Walk") + titled("def-b", "Trail") + titled("def-c", "Path")
    assert scan(tmp_path, page + titled("exm-a", "Walks, trails and paths")) == [("joint-example", "exm-a")]


def test_a_comparison_after_each_definition_has_its_own_example_passes(tmp_path):
    page = (titled("def-a", "Walk") + titled("exm-a", "A walk of three edges")
            + titled("def-b", "Trail") + titled("exm-b", "A trail of three edges"))
    assert scan(tmp_path, page + titled("exm-c", "A walk and a trail")) == []


def test_an_example_of_a_third_definition_is_not_joint(tmp_path):
    page = (titled("def-a", "Precision") + titled("exm-a", "Seven of ten")
            + titled("def-b", "Recall") + titled("exr-b", "Find it") + titled("def-c", "Macro-averaging"))
    found = scan(tmp_path, page + titled("exm-c", "Macro-averaged precision and recall"))
    assert ("joint-example", "exm-c") not in found


def test_a_definition_of_and_is_not_a_name_in_a_title(tmp_path):
    page = titled("def-and", "And") + titled("exm-and", "One pair") + titled("def-a", "Proposition")
    assert scan(tmp_path, page + titled("exm-a", "Propositions, and a sentence that is none")) == []


def test_an_example_that_one_page_places_is_not_stray(tmp_path):
    (tmp_path / "_exm.qmd").write_text(div("exm-a"))
    include = "\n{{< include _exm.qmd >}}\n"
    (tmp_path / "a.qmd").write_text(div("def-a") + include)
    (tmp_path / "b.qmd").write_text(div("exr-b") + include)
    pages = cep.read_pages(tmp_path, ["a.qmd", "b.qmd"])
    assert cep.page_findings(pages, set(cep.RULES)) == []


def test_an_old_example_behind_a_new_exercise_is_not_stray(repo):
    commit(repo, "page.qmd", page_text(repo).replace(
        "{{< include _subfiles/_exm.qmd >}}", div("exr-b") + "\n{{< include _subfiles/_exm.qmd >}}"))
    assert "stray-example" not in run(repo, CEP_BASE_REF="HEAD~1")[1]


def test_a_removed_example_leaves_its_theorem_without_one(repo):
    commit(repo, "page.qmd", page_text(repo).replace("{{< include _subfiles/_exm.qmd >}}\n", ""))
    assert "missing-example: No example follows #thm-a" in run(repo, CEP_BASE_REF="HEAD~1")[1]


def test_an_example_shared_with_a_page_without_its_theorem_is_not_new(repo):
    commit(repo, "other.qmd", "Prose.\n\n{{< include _subfiles/_exm.qmd >}}\n")
    commit(repo, "third.qmd", "Prose.\n")
    code, out = run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true")
    assert code == 0 and "::" not in out


def test_a_renamed_page_reports_nothing(repo):
    git(repo, "mv", "chapters/page.qmd", "chapters/moved.qmd")
    git(repo, "commit", "-qm", "rename")
    code, out = run(repo, CEP_BASE_REF="HEAD~1", CEP_FAIL="true")
    assert code == 0 and "::" not in out


def test_it_skips_without_a_base(repo):
    code, out = run(repo, CEP_FAIL="true")
    assert code == 0 and "Skipping" in out and "::warning" not in out
    code, out = run(repo, CEP_FAIL="true", CEP_BASE_REF="nope")
    assert code == 0 and "::warning::Skipping" in out


def test_whole_tree_and_the_inputs_that_narrow_it(repo):
    whole = {"CEP_WHOLE_TREE": "true", "CEP_FAIL": "true"}
    assert run(repo, **whole)[0] == 1
    assert run(repo, **whole, CEP_RULES="orphan-example")[0] == 0
    assert run(repo, **whole, CEP_PATHS_IGNORE="chapters")[0] == 0
    assert run(repo, **whole, CEP_GLOBS="other/*.qmd")[0] == 0
    code, out = run(repo, **whole, CEP_RULES="typo")
    assert code == 2 and "unknown rule" in out


def test_declared_defaults_agree():
    root = HERE.parent.parent
    for path in ("check-example-placement/action.yml",
                 ".github/workflows/check-example-placement.yml"):
        text = (root / path).read_text()
        assert f"default: '{cep.DEFAULT_GLOBS}'" in text, path
        fail = text.split("\n      fail:\n" if "workflows" in path else "\n  fail:\n")[1]
        default = next(x for x in fail.splitlines() if x.strip().startswith("default:"))
        assert default.split(":")[1].strip().strip("'") == str(cep._DEFAULT_FAIL).lower(), path
