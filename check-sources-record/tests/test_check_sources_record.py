"""Unit tests for check-sources-record.

Covers what a new page is (an added file matching `pages`, not a subfile,
not a rename), when it is covered (a row's `covers` names it), the sources
file's validation (header, `kind`, `outcome`, field count, `none found`
rows), the allow pragma and its reason, diff scoping, the skip-not-fallback
guard, and the defaults the action, the reusable workflow and the script
must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_sources_record", _DIR / "check-sources-record.py"
)
assert _spec is not None and _spec.loader is not None
csr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csr)

HEADER = ",".join(csr.COLUMNS) + "\n"
SETS_ROW = ('"Book of Proof","Hammack, Richard",https://example.org/bop,'
            "textbook,CC-BY-NC-ND-4.0,https://example.org/bop,2026-12-04,"
            "link-only,chapters/sets.qmd;chapters/logic.qmd,\n")
NONE_ROW = "none found,,,,,,2026-12-17,,chapters/trees.qmd,\n"


def problems(text):
    return [f.message for f in csr.read_sources("data/sources.csv", text).problems]


# -- the sources file ----------------------------------------------------------

def test_covers_splits_on_semicolons():
    record = csr.read_sources("s.csv", HEADER + SETS_ROW)
    assert record.covered == {"chapters/sets.qmd", "chapters/logic.qmd"}
    assert record.problems == []


def test_none_found_row_covers_its_page_with_empty_kind_and_outcome():
    record = csr.read_sources("s.csv", HEADER + NONE_ROW)
    assert record.covered == {"chapters/trees.qmd"}
    assert record.problems == []


def test_empty_kind_needs_a_none_found_title():
    row = "A,B,https://x.org,,none,https://x.org,2026-12-17,skip,chapters/a.qmd,\n"
    assert any("is not a kind" in m for m in problems(HEADER + row))


def test_bad_outcome_is_reported_with_its_line():
    row = SETS_ROW.replace("link-only", "adapt")
    found = csr.read_sources("s.csv", HEADER + row).problems
    assert [(f.line, "is not a outcome" in f.message) for f in found] == [(2, True)]


def test_wrong_header_is_reported():
    assert any("header must be exactly" in m
               for m in problems("title,url\n" + SETS_ROW))


def test_empty_file_is_reported():
    assert any("(empty file)" in m for m in problems(""))


def test_short_row_is_reported():
    assert any("field(s), not 10" in m for m in problems(HEADER + "a,b\n"))


def test_leading_dot_slash_in_covers_is_dropped():
    row = SETS_ROW.replace("chapters/sets.qmd;", "./chapters/sets.qmd;")
    assert "chapters/sets.qmd" in csr.read_sources("s.csv", HEADER + row).covered


def test_missing_file_covers_nothing_and_has_no_problems():
    assert csr.read_sources("s.csv", None) == csr.Sources(set(), [], [])


# -- the allow pragma ----------------------------------------------------------

def test_allow_needs_a_reason():
    assert csr.allowed("<!-- check-sources-record: allow: index page -->")
    assert not csr.allowed("<!-- check-sources-record: allow: -->")
    assert not csr.allowed(None)


# -- diff scoping --------------------------------------------------------------

def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    _commit(tmp_path, "index.qmd", "Home.\n")
    return tmp_path


def _write(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _commit(repo, name, text):
    _write(repo, name, text)
    _git(repo, "commit", "-q", "-m", "c")


def _run(base, whole=False, pages=csr.DEFAULT_PAGES):
    return csr.run_check(base, pages.split(), csr.DEFAULT_SOURCES, [], whole)


def _paths(report):
    return [f.path for f in report.findings]


def test_new_page_with_no_sources_file_is_reported(repo):
    _write(repo, "chapters/sets.qmd", "Sets.\n")
    report = _run("HEAD")
    assert _paths(report) == ["chapters/sets.qmd"]
    assert "does not exist" in report.findings[0].message


def test_partial_that_another_page_includes_is_not_a_page(repo):
    # gha#2519: psw keeps partials beside its pages, with no leading underscore.
    _commit(repo, "chapters/teaching.qmd", "Old.\n")
    _write(repo, "chapters/teaching.qmd", "Old.\n\n{{< include teaching/arc.qmd >}}\n")
    _write(repo, "chapters/teaching/arc.qmd", "Arc.\n")
    _write(repo, "chapters/teaching/lab.qmd", "A nested page nothing includes.\n")
    _write(repo, "chapters/trees.qmd", "Trees.\n")
    assert _paths(_run("HEAD")) == ["chapters/teaching/lab.qmd", "chapters/trees.qmd"]


def test_commented_out_include_does_not_make_a_partial(repo):
    _commit(repo, "chapters/sets.qmd", "<!-- {{< include trees.qmd >}} -->\n")
    _write(repo, "chapters/trees.qmd", "Trees.\n")
    assert _paths(_run("HEAD")) == ["chapters/trees.qmd"]


def test_chapter_that_a_slides_file_includes_is_still_a_page(repo):
    _write(repo, "slides/sets.qmd", "{{< include /chapters/sets.qmd >}}\n")
    _write(repo, "chapters/sets.qmd", "Sets.\n")
    assert _paths(_run("HEAD")) == ["chapters/sets.qmd"]


HEAD = "---\ntitle: A page about sets\n---\n\n"
KEPT = "A set is a collection of distinct elements.\n"
MOVED = ("The union of two sets holds every element of either.\n"
         "{{< include _subfiles/sets/_exm-union.qmd >}}\n"
         "The [intersection](sets.qmd#def-x) holds the elements of both.\n"
         "A Venn diagram shows both of these operations.\n"
         "Every set has the empty set as a subset.\n")
NEW = "".join(f"Sentence number {i} is about unions only.\n" for i in range(9))


def _split(repo, kept, new, old=HEAD + KEPT + MOVED, subfile=None):
    _commit(repo, "chapters/sets.qmd", old)
    _write(repo, "chapters/sets.qmd", kept)
    _write(repo, "chapters/unions.qmd", new)
    if subfile is not None:
        _write(repo, "chapters/_subfiles/_new.qmd", subfile)
    return _run("HEAD")


def _new_lines(n):
    return "".join(NEW.splitlines(keepends=True)[:n])


def test_page_split_off_an_existing_page_needs_no_row(repo, capsys):
    moved = MOVED.replace("sets.qmd#def-x", "#def-x")
    report = _split(repo, HEAD + KEPT, HEAD + _new_lines(4) + moved)
    assert report.pages == 1 and report.findings == []
    assert "chapters/unions.qmd: split off" in capsys.readouterr().out


def test_partial_claims_the_text_it_took_before_a_copy_does(repo):
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED)
    _write(repo, "chapters/sets.qmd", HEAD + KEPT + "{{< include sets/ops.qmd >}}\n")
    _write(repo, "chapters/sets/ops.qmd", MOVED)
    _write(repo, "chapters/unions.qmd", HEAD + MOVED)
    assert _paths(_run("HEAD")) == ["chapters/unions.qmd"]


def test_page_with_half_its_text_new_is_new(repo):
    report = _split(repo, HEAD + KEPT, HEAD + _new_lines(5) + MOVED)
    assert _paths(report) == ["chapters/unions.qmd"]


def test_page_copied_from_a_page_that_keeps_its_text_is_new(repo):
    report = _split(repo, HEAD + KEPT + MOVED + NEW, HEAD + MOVED)
    assert _paths(report) == ["chapters/unions.qmd"]


def test_split_that_deletes_the_old_page_needs_no_row(repo):
    _commit(repo, "chapters/sets.qmd", HEAD + NEW + MOVED)
    _git(repo, "rm", "-q", "chapters/sets.qmd")
    _write(repo, "chapters/one.qmd", HEAD + NEW)
    _write(repo, "chapters/two.qmd", HEAD + MOVED)
    assert _run("HEAD").findings == []


def test_text_a_renamed_page_keeps_is_not_moved(repo):
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED + NEW)
    _git(repo, "mv", "chapters/sets.qmd", "chapters/set-theory.qmd")
    _write(repo, "chapters/unions.qmd", HEAD + MOVED)
    assert _paths(_run("HEAD")) == ["chapters/unions.qmd"]


def test_one_removed_passage_covers_one_new_page(repo):
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED)
    _write(repo, "chapters/sets.qmd", HEAD + KEPT)
    _write(repo, "chapters/one.qmd", HEAD + MOVED)
    _write(repo, "chapters/two.qmd", HEAD + MOVED + KEPT)
    assert _paths(_run("HEAD")) == ["chapters/two.qmd"]


SHARED = {
    "slide break": "{{< slidebreak >}}\n",
    "display math": "$$\nx = 1\n$$\n",
    "code chunk": "```{python}\nimport numpy as np, pandas as pd\n```\n",
    "longer fence": "````{.r}\n```\nlibrary(dplyr) # load it for later use\n````\n",
    "comment": "<!-- no slide break here, on purpose\nsince the slide is short enough -->\n",
    "div fence": "::: {.callout-note appearance='simple' collapse=true}\n:::\n",
    "heading attributes": "# References {#references .unnumbered .unlisted}\n",
}


@pytest.mark.parametrize("shared", SHARED.values(), ids=SHARED.keys())
def test_lines_that_unrelated_pages_share_are_not_moved_text(repo, shared):
    report = _split(repo, HEAD + KEPT, HEAD + _new_lines(5) + shared * 9,
                    old=HEAD + KEPT + shared * 9)
    assert _paths(report) == ["chapters/unions.qmd"]


def test_a_removed_line_counts_once(repo):
    line = "Solve the exercise before you read on.\n"
    report = _split(repo, HEAD + KEPT, HEAD + _new_lines(2) + line * 6,
                    old=HEAD + KEPT + line)
    assert _paths(report) == ["chapters/unions.qmd"]


def test_a_new_subfile_counts_as_the_new_pages_text(repo):
    include = "{{< include _subfiles/_new.qmd >}}\n"
    report = _split(repo, HEAD + KEPT, HEAD + MOVED + include, subfile=NEW)
    assert _paths(report) == ["chapters/unions.qmd"]


def test_text_moved_into_a_new_subfile_is_moved(repo):
    include = "{{< include _subfiles/_new.qmd >}}\n"
    report = _split(repo, HEAD + KEPT, HEAD + include, subfile=MOVED)
    assert report.findings == []


def test_split_page_counts_its_new_partial_named_without_underscore(repo):
    first, rest = MOVED.split("\n", 1)
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED)
    _write(repo, "chapters/sets.qmd", HEAD + KEPT)
    _write(repo, "chapters/unions.qmd",
           HEAD + first + "\n{{< include part.qmd >}}\n")
    _write(repo, "chapters/part.qmd", rest)
    assert _paths(_run("HEAD")) == []


@pytest.mark.parametrize("target", ["archive/sets.qmd", "chapters/_sets.qmd"])
def test_text_a_page_renamed_out_of_pages_keeps_is_not_moved(repo, target):
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED + NEW)
    _write(repo, target, "")
    _git(repo, "mv", "-f", "chapters/sets.qmd", target)
    _write(repo, "chapters/unions.qmd", HEAD + MOVED)
    assert _paths(_run("HEAD")) == ["chapters/unions.qmd"]


def test_text_an_allowed_page_took_is_spent(repo):
    allow = "<!-- check-sources-record: allow: a syllabus stub -->\n"
    _commit(repo, "chapters/sets.qmd", HEAD + KEPT + MOVED)
    _write(repo, "chapters/sets.qmd", HEAD + KEPT)
    _write(repo, "chapters/unions.qmd", HEAD + MOVED)
    _write(repo, "chapters/zz.qmd", HEAD + allow + MOVED)
    assert _paths(_run("HEAD")) == ["chapters/unions.qmd"]


def test_a_page_with_few_lines_is_new(repo):
    few = "".join(MOVED.splitlines(keepends=True)[:4])
    assert _paths(_split(repo, HEAD + KEPT, HEAD + few)) == ["chapters/unions.qmd"]


@pytest.mark.parametrize("opener", ["```{r}\n", "<!-- a comment left open\n"])
def test_a_page_that_cannot_be_read_to_its_end_is_new(repo, opener):
    report = _split(repo, HEAD + KEPT, HEAD + MOVED + opener + NEW)
    assert _paths(report) == ["chapters/unions.qmd"]


TEXT = "This line has enough words."


@pytest.mark.parametrize("before", [
    "```{r}\nx <- 1\n```",
    "<!-- a note\nover two lines -->",
    "<!--\n```\n-->",
    "```x``` is set.",
    "Write `<!--` first.",
])
def test_prose_after_code_and_comments_is_read(before):
    assert csr.prose_lines([*before.splitlines(), TEXT]) == [TEXT]


def test_a_comment_closed_on_its_line_is_dropped():
    line = "This line <!-- a note --> has enough words."
    assert csr.prose_lines([line]) == [TEXT]


def test_empty_new_page_is_new(repo):
    assert _paths(_split(repo, HEAD + KEPT, "\n")) == ["chapters/unions.qmd"]


def test_lines_deleted_from_a_subfile_do_not_make_a_split(repo):
    _commit(repo, "chapters/_union.qmd", MOVED)
    _write(repo, "chapters/_union.qmd", "Gone.\n")
    _write(repo, "chapters/unions.qmd", MOVED)
    assert _paths(_run("HEAD")) == ["chapters/unions.qmd"]


def test_unreadable_removed_text_warns_and_still_reports(repo, monkeypatch, capsys):
    monkeypatch.setattr(csr, "removed_prose", lambda *args: None)
    report = _split(repo, HEAD + KEPT, HEAD + MOVED)
    assert _paths(report) == ["chapters/unions.qmd"]
    assert "::warning::" in capsys.readouterr().out


def test_new_page_covered_by_a_row_passes(repo):
    _commit(repo, "data/sources.csv", HEADER + SETS_ROW)
    _write(repo, "chapters/sets.qmd", "Sets.\n")
    report = _run("HEAD")
    assert not report.skipped and report.pages == 1 and report.findings == []


def test_new_page_with_no_row_is_reported(repo):
    _commit(repo, "data/sources.csv", HEADER + SETS_ROW)
    _write(repo, "chapters/graphs.qmd", "Graphs.\n")
    report = _run("HEAD")
    assert _paths(report) == ["chapters/graphs.qmd"]
    assert "'chapters/graphs.qmd' in 'covers'" in report.findings[0].message


def test_existing_page_is_grandfathered(repo):
    _commit(repo, "chapters/graphs.qmd", "Graphs.\n")
    _write(repo, "chapters/graphs.qmd", "Graphs, revised.\n")
    assert _run("HEAD").findings == []


def test_subfile_is_not_a_page(repo):
    _write(repo, "chapters/_subfiles/sets/_x_def.qmd", "Def.\n")
    _write(repo, "chapters/_part.qmd", "Part.\n")
    report = _run("HEAD")
    assert report.pages == 0 and report.findings == []


def test_renamed_page_is_not_new(repo):
    _commit(repo, "chapters/old.qmd", "A page long enough to be a rename.\n" * 5)
    _git(repo, "mv", "chapters/old.qmd", "chapters/new.qmd")
    assert _run("HEAD").findings == []


def test_page_outside_pages_pathspec_is_ignored(repo):
    _write(repo, "appendix-a.qmd", "Appendix.\n")
    assert _run("HEAD").pages == 0


def test_allow_pragma_exempts_a_page(repo):
    _write(repo, "chapters/index.qmd",
           "<!-- check-sources-record: allow: lists the modules only -->\n")
    assert _run("HEAD").findings == []


def test_invalid_sources_file_is_reported_when_a_page_is_added(repo):
    _commit(repo, "data/sources.csv", "title,url\n")
    _write(repo, "chapters/sets.qmd", "Sets.\n")
    assert sorted(_paths(_run("HEAD"))) == ["chapters/sets.qmd",
                                            "data/sources.csv"]


def test_invalid_sources_file_is_reported_when_the_pr_edits_it(repo):
    _commit(repo, "data/sources.csv", HEADER + SETS_ROW)
    _write(repo, "data/sources.csv",
           HEADER + SETS_ROW.replace("textbook", "book"))
    assert _paths(_run("HEAD")) == ["data/sources.csv"]


def test_untouched_invalid_sources_file_is_not_reported(repo):
    _commit(repo, "data/sources.csv", "title,url\n")
    _write(repo, "index.qmd", "Home, revised.\n")
    assert _run("HEAD").findings == []


def test_no_base_ref_skips_instead_of_scanning_the_tree(repo):
    _write(repo, "chapters/sets.qmd", "Sets.\n")
    assert _run("").skipped


def test_unresolvable_base_ref_skips(repo):
    assert _run("no-such-ref").skipped


def test_whole_tree_checks_every_page(repo):
    _commit(repo, "data/sources.csv", HEADER + SETS_ROW)
    _commit(repo, "chapters/sets.qmd", "Sets.\n")
    _commit(repo, "chapters/graphs.qmd", "Graphs.\n")
    report = _run("", whole=True)
    assert report.pages == 2 and _paths(report) == ["chapters/graphs.qmd"]


def test_paths_ignore_is_honoured(repo):
    _write(repo, "chapters/drafts/x.qmd", "Draft.\n")
    ignores = csr.diffscope.compile_ignores(["chapters/drafts/**"])
    report = csr.run_check("HEAD", csr.DEFAULT_PAGES.split(),
                           csr.DEFAULT_SOURCES, ignores, False)
    assert report.pages == 0


# -- license notices for adapted NC or SA works -------------------------------

NC_ROW = ('"DMOI","Levin, Oscar",https://example.org/dmoi,textbook,'
          '"CC BY-NC-SA 4.0",https://example.org/dmoi,2026-12-17,'
          "adapt-public,chapters/sets.qmd,\n")
NOTICE = "Adapted from *DMOI* by Oscar Levin, CC BY-NC-SA 4.0.\n"


@pytest.mark.parametrize("license_text,outcome,needed", [
    ("CC BY-NC-SA 4.0", "adapt-public", True),
    ("CC-BY-NC-4.0", "adapt-public", True),
    ("CC BY-SA 4.0", "adapt-public", True),
    ("CC BY 4.0", "adapt-public", False),
    ("CC BY-NC-SA 4.0", "link-only", False),
    ("CC BY-NC-SA 4.0", "adapt-private", False),
    ("Apache-2.0", "adapt-public", False),
    ("Attribution-NonCommercial-ShareAlike 4.0 International",
     "adapt-public", True),
    ("CC BY Non-Commercial 4.0", "adapt-public", True),
    ("CC BY Share Alike 4.0", "adapt-public", True),
    ("CC BY 4.0, data from the sa county office", "adapt-public", False),
    ("CC BY 4.0 (nc state)", "adapt-public", False),
])
def test_which_rows_need_a_notice(license_text, outcome, needed):
    assert csr.needs_notice(outcome, license_text) is needed


def test_adapted_nc_page_without_notice_is_reported(repo):
    _commit(repo, "chapters/sets.qmd", "Sets.\n")
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    report = _run("HEAD")
    assert _paths(report) == ["chapters/sets.qmd"]
    assert "CC BY-NC-SA 4.0" in report.findings[0].message


def test_notice_in_the_page_passes(repo):
    _commit(repo, "chapters/sets.qmd", "Sets.\n" + NOTICE)
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _run("HEAD").findings == []


def test_notice_matches_across_case_and_line_breaks(repo):
    _commit(repo, "chapters/sets.qmd", "Sets.\nAdapted, cc by-nc-sa\n4.0.\n")
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _run("HEAD").findings == []


def test_notice_in_an_included_subfile_passes(repo):
    _commit(repo, "chapters/_subfiles/sets/_x_exm.qmd", NOTICE)
    _commit(repo, "chapters/_subfiles/sets/_x.qmd",
            "{{< include _subfiles/sets/_x_exm.qmd >}}\n")
    _commit(repo, "chapters/sets.qmd",
            "Sets.\n{{< include _subfiles/sets/_x.qmd >}}\n")
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _run("HEAD").findings == []


def test_notice_removed_from_a_subfile_is_reported(repo):
    _commit(repo, "data/sources.csv", HEADER + NC_ROW)
    _commit(repo, "chapters/_subfiles/sets/_x_exm.qmd", NOTICE)
    _commit(repo, "chapters/sets.qmd",
            "{{< include _subfiles/sets/_x_exm.qmd >}}\n")
    _write(repo, "chapters/_subfiles/sets/_x_exm.qmd", "Example.\n")
    assert _paths(_run("HEAD")) == ["chapters/sets.qmd"]


def test_deleting_the_subfile_that_held_the_notice_is_reported(repo):
    _commit(repo, "data/sources.csv", HEADER + NC_ROW)
    _commit(repo, "chapters/_subfiles/sets/_x_exm.qmd", NOTICE)
    _commit(repo, "chapters/sets.qmd",
            "{{< include _subfiles/sets/_x_exm.qmd >}}\n")
    (repo / "chapters/_subfiles/sets/_x_exm.qmd").unlink()
    report = _run("HEAD")
    assert _paths(report) == ["chapters/sets.qmd"]
    assert "cannot be read" in report.findings[0].message


def test_an_include_in_an_unchecked_out_submodule_is_skipped(repo):
    _commit(repo, ".gitmodules",
            '[submodule "latex-macros"]\n'
            "\tpath = latex-macros\n"
            "\turl = https://example.invalid/macros.git\n")
    _commit(repo, "chapters/sets.qmd",
            "{{< include ../latex-macros/macros.qmd >}}\n" + NOTICE)
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _run("HEAD").findings == []


def test_a_submodule_include_does_not_supply_a_missing_notice(repo):
    _commit(repo, ".gitmodules",
            '[submodule "latex-macros"]\n'
            "\tpath = latex-macros\n"
            "\turl = https://example.invalid/macros.git\n")
    _commit(repo, "chapters/sets.qmd",
            "Sets.\n{{< include ../latex-macros/macros.qmd >}}\n")
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _paths(_run("HEAD")) == ["chapters/sets.qmd"]


def test_a_covered_page_that_does_not_exist_is_reported(repo):
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    report = _run("HEAD")
    assert _paths(report) == ["data/sources.csv"]
    assert "does not exist" in report.findings[0].message


def test_allow_pragma_does_not_lift_a_notice(repo):
    _commit(repo, "chapters/sets.qmd",
            "<!-- check-sources-record: allow: index page -->\nSets.\n")
    _write(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _paths(_run("HEAD")) == ["chapters/sets.qmd"]


def test_notice_not_checked_when_the_pr_touches_neither(repo):
    _commit(repo, "chapters/sets.qmd", "Sets.\n")
    _commit(repo, "data/sources.csv", HEADER + NC_ROW)
    _write(repo, "index.qmd", "Home, revised.\n")
    assert _run("HEAD").findings == []


def test_whole_tree_checks_notices(repo):
    _commit(repo, "chapters/sets.qmd", "Sets.\n")
    _commit(repo, "data/sources.csv", HEADER + NC_ROW)
    assert _paths(_run("", whole=True)) == ["chapters/sets.qmd"]


# -- defaults and exit codes ---------------------------------------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-sources-record.yml").read_text(encoding="utf-8")
    assert csr._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("      fail:")[1].split("jobs:")[0]
    for text in (action, workflow):
        assert f"default: '{csr.DEFAULT_PAGES}'" in text
        assert f"default: '{csr.DEFAULT_SOURCES}'" in text
    for name in ("BASE_REF", "WHOLE_TREE", "PAGES", "SOURCES_FILE",
                 "PATHS_IGNORE", "FAIL"):
        assert f"CSR_{name}" in action


def test_main_exit_codes(repo, monkeypatch):
    _commit(repo, "chapters/sets.qmd", "Sets.\n")
    monkeypatch.setenv("CSR_WHOLE_TREE", "true")
    assert csr.main() == 1
    monkeypatch.setenv("CSR_FAIL", "false")
    assert csr.main() == 0
