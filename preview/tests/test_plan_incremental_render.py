"""Tests for `preview/plan-incremental-render.py`.

The planner may only err toward the full render. Each case that must stay
incremental is paired with one that must not, so a planner that always answers
`full` (or always `incremental`) cannot pass.
"""

import json
import subprocess

import pytest
from conftest import git, write

FULL = "_quarto*.yml\n_extensions/\nfilters/\n*.scss\n*.bib\ntools/\n"
IGNORE = ".github/\nREADME.md\n"


def commit(work, message):
    git(work, "add", "-A")
    git(work, "commit", "-m", message)
    return git_head(work)


def git_head(work):
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, check=True,
        capture_output=True, text=True,
    ).stdout.strip()


def site(work):
    write(work, "_quarto.yml", "project:\n  type: website\n")
    write(work, "chapters/a.qmd", "# A\n\n{{< include _subfiles/a/_part.qmd >}}\n")
    write(work, "chapters/_subfiles/a/_part.qmd", "Part.\n")
    write(work, "chapters/b.qmd", '# B\n\n```{r}\nread.csv("data/b.csv")\n```\n')
    write(work, "chapters/data/b.csv", "x\n1\n")
    write(work, "chapters/c.qmd", "# C\n")
    write(work, "_site/index.html", "x")
    write(work, ".quarto/xref/x", "x")
    return commit(work, "site")


def plan(planner, work, sha, max_pages=15, key=None, page_deps=(), **xref):
    # As `quarto inspect` does on HEAD: a deleted page is not listed.
    inputs = [str(work / f"chapters/{n}.qmd") for n in "abc"
              if (work / f"chapters/{n}.qmd").exists()]
    inspect = work.parent / f"{work.name}-inspect.json"
    inspect.write_text(json.dumps({"files": {"input": inputs}}), encoding="utf-8")
    pruner = planner._load_pruner()
    mode, reason, pages = planner.decide(
        work, key if key is not None else f"quarto-incremental-v2-Linux--{sha}-1",
        inspect, planner.patterns(FULL), planner.patterns(IGNORE),
        max_pages, pruner, page_deps=page_deps, **xref,
    )
    return mode, reason, pages


def test_changed_subfile_renders_its_parent_only(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "chapters/_subfiles/a/_part.qmd", "Part, revised.\n")
    commit(work, "edit subfile")
    assert plan(planner, work, sha)[::2] == ("incremental", ["chapters/a.qmd"])


def test_changed_data_file_renders_the_page_that_reads_it(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "chapters/data/b.csv", "x\n2\n")
    commit(work, "edit data")
    assert plan(planner, work, sha)[::2] == ("incremental", ["chapters/b.qmd"])


def test_changed_script_renders_pages_that_reach_it_through_a_script(planner, repo_factory):
    """b.qmd names load.py; c.qmd names only setup.R, which runs load.py (dds#76)."""
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/b.qmd", '# B\n\n```{r}\npy_run_file("load.py")\n```\n')
    write(work, "chapters/c.qmd", '# C\n\n```{r}\nsource("setup.R")\n```\n')
    write(work, "chapters/setup.R", 'reticulate::py_run_file("load.py")\n')
    write(work, "chapters/load.py", "x = 1\n")
    sha = commit(work, "add scripts")
    write(work, "chapters/load.py", "x = 2\n")
    commit(work, "edit the script both pages reach")
    assert plan(planner, work, sha)[::2] == (
        "incremental", ["chapters/b.qmd", "chapters/c.qmd"])


def test_ignored_path_renders_nothing(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, ".github/workflows/x.yml", "a: 1\n")
    commit(work, "ci")
    assert plan(planner, work, sha)[::2] == ("incremental", [])


def test_config_change_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "_quarto.yml", "project:\n  type: website\n  title: t\n")
    commit(work, "config")
    assert plan(planner, work, sha)[0] == "full"


def test_unreachable_file_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "images/new.png", "png")
    commit(work, "image nobody references")
    assert plan(planner, work, sha)[0] == "full"


def test_deleted_page_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    (work / "chapters/c.qmd").unlink()
    commit(work, "delete page")
    assert plan(planner, work, sha)[0] == "full"


def test_too_many_stale_pages_force_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    for name in "abc":
        write(work, f"chapters/{name}.qmd", f"# {name.upper()} edited\n")
    commit(work, "edit all")
    assert plan(planner, work, sha, max_pages=2)[0] == "full"
    assert plan(planner, work, sha, max_pages=3)[0] == "incremental"


def test_missing_cache_or_bad_key_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    assert plan(planner, work, sha, key="")[0] == "full"
    assert plan(planner, work, sha, key="quarto-incremental-v2-Linux--nosha-1")[0] == "full"
    (work / "_site" / "index.html").unlink()
    (work / "_site").rmdir()
    assert plan(planner, work, sha)[0] == "full"


def plan_without_inspect(planner, work, sha, profile="website"):
    """As a failed `quarto inspect` leaves it: an empty JSON object (gha#1608)."""
    inspect = work.parent / f"{work.name}-inspect-failed.json"
    inspect.write_text("{}", encoding="utf-8")
    return planner.decide(
        work, f"quarto-incremental-v2-Linux--{sha}-1", inspect,
        planner.patterns(FULL), planner.patterns(IGNORE), 15,
        planner._load_pruner(), profile,
    )


def site_with_render_list(work):
    write(work, "_quarto-website.yml",
          "project:\n  render:\n    - chapters/a.qmd\n    - chapters/b.qmd\n"
          "    - chapters/c.qmd\n    - '!chapters/c.qmd'\n")
    return site(work)


def test_failed_inspect_uses_the_profile_render_list(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site_with_render_list(work)
    write(work, "chapters/_subfiles/a/_part.qmd", "Part, revised.\n")
    commit(work, "edit subfile")
    mode, reason, pages = plan_without_inspect(planner, work, sha)
    assert (mode, pages) == ("incremental", ["chapters/a.qmd"])
    assert "of 2" in reason


def test_failed_inspect_without_a_render_list_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "chapters/_subfiles/a/_part.qmd", "Part, revised.\n")
    commit(work, "edit subfile")
    assert plan_without_inspect(planner, work, sha)[0] == "full"
    assert plan_without_inspect(planner, work, sha, profile="")[0] == "full"


def test_changed_nested_subfile_renders_its_page(planner, repo_factory):
    """A subfile included from a subfile with a page-relative path (gha#2002)."""
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/_subfiles/a/_part.qmd",
          "Part.\n\n{{< include _subfiles/a/_fig.qmd >}}\n")
    write(work, "chapters/_subfiles/a/_fig.qmd", "Figure.\n")
    sha = commit(work, "nest a figure")
    write(work, "chapters/_subfiles/a/_fig.qmd", "Figure, revised.\n")
    commit(work, "edit nested subfile")
    assert plan(planner, work, sha)[::2] == ("incremental", ["chapters/a.qmd"])


def test_unreachable_changed_subfile_forces_full(planner, repo_factory):
    """A subfile no page reaches is a gap in the walker, not proof it is unused."""
    work = repo_factory(published=None)
    sha = site(work)
    write(work, "chapters/_subfiles/a/_orphan.qmd", "Nobody includes this.\n")
    commit(work, "add an unreached subfile")
    assert plan(planner, work, sha)[0] == "full"


def knit_child_site(work):
    """Page c reads its subfiles with knit_child() from a built path, which the walker cannot see,
    and page a also includes one of them, so the subfile is reachable (lds#3825)."""
    site(work)
    write(work, "chapters/c.qmd",
          '# C\n\n```{r}\nknitr::knit_child(file.path("_subfiles", "c", paste0("_fig-", "x", ".qmd")))\n```\n')
    write(work, "chapters/_subfiles/c/_fig-x.qmd", "Figure x.\n")
    write(work, "chapters/_subfiles/c/_fig-y.qmd", "Figure y.\n")
    write(work, "chapters/a.qmd",
          "# A\n\n{{< include _subfiles/a/_part.qmd >}}\n\n{{< include _subfiles/c/_fig-x.qmd >}}\n")
    return commit(work, "knit_child site")


DEPS = [("chapters/_subfiles/c/", "chapters/c.qmd")]


def test_declared_dependency_renders_the_page_the_walker_misses(planner, repo_factory):
    """Without the declaration only a re-renders; with it, c does too."""
    work = repo_factory(published=None)
    sha = knit_child_site(work)
    write(work, "chapters/_subfiles/c/_fig-x.qmd", "Figure x, revised.\n")
    commit(work, "edit a knit_child figure")
    assert plan(planner, work, sha)[::2] == ("incremental", ["chapters/a.qmd"])
    assert plan(planner, work, sha, page_deps=DEPS)[::2] == (
        "incremental", ["chapters/a.qmd", "chapters/c.qmd"])


def test_declared_dependency_makes_an_unreached_subfile_incremental(planner, repo_factory):
    """A subfile only knit_child() reads forces the full render unless declared."""
    work = repo_factory(published=None)
    sha = knit_child_site(work)
    write(work, "chapters/_subfiles/c/_fig-y.qmd", "Figure y, revised.\n")
    commit(work, "edit an unreached knit_child figure")
    assert plan(planner, work, sha)[0] == "full"
    assert plan(planner, work, sha, page_deps=DEPS)[::2] == ("incremental", ["chapters/c.qmd"])


def test_planned_pages_lose_their_frozen_results(planner, repo_factory, monkeypatch):
    """The pruner does not read PAGE_DEPENDENCIES, so c's old result would stay."""
    work = repo_factory(published=None)
    sha = knit_child_site(work)
    write(work, "chapters/_subfiles/c/_fig-y.qmd", "Figure y, revised.\n")
    commit(work, "edit an unreached knit_child figure")
    for name in "bc":
        write(work, f"_freeze/chapters/{name}/execute-results/html.json", "{}")
    inspect = work.parent / f"{work.name}-inspect-main.json"
    inspect.write_text(json.dumps({"files": {"input": [
        str(work / f"chapters/{n}.qmd") for n in "abc"]}}), encoding="utf-8")
    for key, value in {
        "PROJECT_DIR": str(work), "INSPECT_JSON": str(inspect),
        "MATCHED_KEY": f"quarto-incremental-v2-Linux--{sha}-1",
        "FULL_PATTERNS": FULL, "IGNORE_PATTERNS": IGNORE,
        "PAGE_DEPENDENCIES": "chapters/_subfiles/c/ chapters/c.qmd",
        "PAGES_FILE": str(work.parent / f"{work.name}-pages.txt"),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    planner.main()
    assert sorted(p.name for p in (work / "_freeze/chapters").iterdir()) == ["b"]


def test_declared_dependency_on_an_unrendered_page_is_skipped(planner, repo_factory):
    """A declaration naming a page the project does not render cannot make a change safe."""
    work = repo_factory(published=None)
    sha = knit_child_site(work)
    write(work, "chapters/_subfiles/c/_fig-y.qmd", "Figure y, revised.\n")
    commit(work, "edit an unreached knit_child figure")
    assert plan(planner, work, sha,
                page_deps=[("chapters/_subfiles/c/", "chapters/gone.qmd")])[0] == "full"


def test_page_dependencies_parse(planner):
    assert planner.page_dependencies("a/ chapters/a.qmd\n\n*.csv  chapters/b.qmd\n") == [
        ("a/", "chapters/a.qmd"), ("*.csv", "chapters/b.qmd")]
    try:
        planner.page_dependencies("only-one-field\n")
    except ValueError:
        pass
    else:
        raise AssertionError("a malformed line was accepted")


def index_text(ids):
    return json.dumps({"ids": {name: [{"page": f"chapters/{page}.qmd"} for page in pages]
                               for name, pages in ids.items()}})


def linked_site(work, c_text, cached):
    """The `site` whose page c refers to other pages' ids, with a cached index."""
    site(work)
    write(work, "chapters/c.qmd", c_text)
    sha = commit(work, "refer to an id")
    if cached is not None:
        write(work, ".quarto/site-xrefs.json", index_text(cached))
    return sha


def plan_after_move(planner, work, sha, fresh, **kwargs):
    """Edit page a, then plan with a command that writes the index `fresh`."""
    write(work, "chapters/a.qmd", "# A, edited\n")
    git(work, "add", "chapters")
    git(work, "commit", "-m", "edit a")
    fresh_file = work.parent / f"{work.name}-fresh.json"
    fresh_file.write_text(index_text(fresh), encoding="utf-8")
    return plan(planner, work, sha,
                xref_command=f'cp "{fresh_file}" "$XREF_INDEX_OUT"', **kwargs)


ONLY_A = ("incremental", ["chapters/a.qmd"])
A_AND_C = ("incremental", ["chapters/a.qmd", "chapters/c.qmd"])


@pytest.mark.parametrize("reference", [
    "See @def-foo.", "See @{def-foo}.", "See [-@def-foo].", "@Def-foo says so.", "[@def-foo; @thm-x]",
    "[a term](#def-foo)", "[a term](a.qmd#def-foo)", "[a term](/chapters/a.html#def-foo)",
])
def test_moved_id_renders_the_page_that_refers_to_it(planner, repo_factory, reference):
    work = repo_factory(published=None)
    sha = linked_site(work, f"# C\n\n{reference}\n", {"def-foo": ["a"]})
    assert plan_after_move(planner, work, sha, {"def-foo": ["b"]})[::2] == A_AND_C


@pytest.mark.parametrize("text", [
    "See @def-foo-bar.", "See @def-other.", "The word def-foo alone.", "[x](a.qmd)",
])
def test_moved_id_leaves_other_pages_alone(planner, repo_factory, text):
    work = repo_factory(published=None)
    sha = linked_site(work, f"# C\n\n{text}\n", {"def-foo": ["a"], "def-other": ["b"]})
    assert plan_after_move(planner, work, sha,
                           {"def-foo": ["b"], "def-other": ["b"]})[::2] == ONLY_A


@pytest.mark.parametrize(("before", "after"), [
    ({}, {"def-foo": ["a"]}),
    ({"def-foo": ["a"]}, {}),
])
def test_new_or_removed_id_renders_the_page_that_refers_to_it(planner, repo_factory,
                                                             before, after):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", before)
    assert plan_after_move(planner, work, sha, after)[::2] == A_AND_C


def test_id_that_stays_renders_no_other_page(planner, repo_factory):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", {"def-foo": ["a"]})
    assert plan_after_move(planner, work, sha, {"def-foo": ["a"]})[::2] == ONLY_A


def test_link_naming_a_page_that_lost_a_shared_id(planner, repo_factory):
    """Pages a and b both hold the id and links go to b, so only a link naming a changes."""
    for text, expected in (("[x](a.qmd#def-foo)", A_AND_C), ("[x](/chapters/a.html#def-foo)", A_AND_C),
                           ("See @def-foo.", ONLY_A),
                           ("[x](b.qmd#def-foo)", ONLY_A)):
        work = repo_factory(published=None)
        sha = linked_site(work, f"# C\n\n{text}\n", {"def-foo": ["b", "a"]})
        assert plan_after_move(planner, work, sha, {"def-foo": ["b"]})[::2] == expected


def test_reference_in_a_subfile_renders_its_page(planner, repo_factory):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\n{{< include _subfiles/c/_part.qmd >}}\n",
                      {"def-foo": ["a"]})
    write(work, "chapters/_subfiles/c/_part.qmd", "See @def-foo.\n")
    git(work, "add", "chapters")
    git(work, "commit", "--amend", "-m", "refer from a subfile")
    sha = git_head(work)
    assert plan_after_move(planner, work, sha, {"def-foo": ["b"]})[::2] == A_AND_C


def test_moved_id_counts_toward_max_pages(planner, repo_factory):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", {"def-foo": ["a"]})
    assert plan_after_move(planner, work, sha, {"def-foo": ["b"]}, max_pages=1)[0] == "full"


def test_index_command_without_a_usable_index_forces_full(planner, repo_factory):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", None)
    assert plan_after_move(planner, work, sha, {"def-foo": ["b"]})[0] == "full"
    write(work, ".quarto/site-xrefs.json", index_text({"def-foo": ["a"]}))
    assert plan(planner, work, sha, xref_command="exit 1")[0] == "full"
    assert plan(planner, work, sha, xref_command="true")[0] == "full"
    same = 'cp .quarto/site-xrefs.json "$XREF_INDEX_OUT"'
    assert plan(planner, work, sha, xref_command=same)[::2] == ONLY_A
    assert plan(planner, work, sha, xref_command=f"{same}; exit 1")[0] == "full"
    assert plan(planner, work, sha,
                xref_command='echo "{}" > "$XREF_INDEX_OUT"')[0] == "full"
    assert plan(planner, work, sha, xref_command=f"false\n{same}")[0] == "full"
    assert plan(planner, work, sha, xref_command=f"false | true\n{same}")[0] == "full"
    null_page = '{"ids": {"def-foo": [{"page": null}]}}'
    assert plan(planner, work, sha,
                xref_command=f"echo '{null_page}' > \"$XREF_INDEX_OUT\"")[0] == "full"
    assert plan(planner, work, sha)[::2] == ONLY_A


def test_index_command_does_not_run_when_no_page_changed(planner, repo_factory):
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", None)
    assert plan(planner, work, sha, xref_command="exit 1")[::2] == ("incremental", [])


def test_reference_in_a_declared_dependency_renders_its_page(planner, repo_factory):
    """Page c knits files the include walker cannot see, one of which includes another."""
    for name, text in (("_part", "See @def-foo.\n"),
                       ("_outer", "{{< include _inner.qmd >}}\n")):
        work = repo_factory(published=None)
        linked_site(work, "# C, which knits its parts\n", {"def-foo": ["a"]})
        write(work, f"chapters/knit/{name}.qmd", text)
        write(work, "chapters/knit/_inner.qmd",
              "See @def-foo.\n" if name == "_outer" else "Nothing.\n")
        git(work, "add", "chapters")
        git(work, "commit", "-m", "add the knitted parts")
        sha = git_head(work)
        moved = {"def-foo": ["b"]}
        pairs = [(f"chapters/knit/{name}.qmd", "chapters/c.qmd"),
                 ("chapters/knit/*", "chapters/unrendered.qmd")]
        assert plan_after_move(planner, work, sha, moved, page_deps=pairs)[::2] == A_AND_C


def test_plan_stores_the_fresh_index(planner, repo_factory):
    """An id that moves and then moves back is a change both times."""
    work = repo_factory(published=None)
    sha = linked_site(work, "# C\n\nSee @def-foo.\n", {"def-foo": ["a"]})
    cached = work / ".quarto/site-xrefs.json"
    moved, back = {"def-foo": ["b"]}, {"def-foo": ["a"]}
    assert plan_after_move(planner, work, sha, moved, max_pages=1)[0] == "full"
    assert cached.read_text(encoding="utf-8") == index_text(back)
    assert plan(planner, work, sha,
                xref_command=f"echo '{index_text(moved)}' > \"$XREF_INDEX_OUT\"")[::2] == A_AND_C
    assert json.loads(cached.read_text(encoding="utf-8")) == json.loads(index_text(moved))
    assert plan(planner, work, sha,
                xref_command=f"echo '{index_text(back)}' > \"$XREF_INDEX_OUT\"")[::2] == A_AND_C
