"""Tests for `preview/prune-stale-freeze.py`.

The script may only err toward re-executing more. So the cases that matter are
the ones where a stale page would survive: a change reaching a page only
through an include or a data file, and a cache whose source commit cannot be
read. Each is paired with a control that keeps an unrelated page frozen, so a
script that simply wipes everything cannot pass.
"""

import json
import os
import subprocess

import pytest
from conftest import git, write


def commit(work, message):
    git(work, "add", "-A")
    git(work, "commit", "-m", message)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, check=True,
        capture_output=True, text=True,
    ).stdout.strip()


def key_for(sha):
    return f"quarto-freezer-Linux--{sha}-1"


def site(work):
    """A two-page site, both pages frozen, plus a data file one page reads."""
    write(work, "chapters/a.qmd", "# A\n\n{{< include _subfiles/a/_part.qmd >}}\n")
    write(work, "chapters/_subfiles/a/_part.qmd", "Part one.\n")
    write(work, "chapters/b.qmd", '# B\n\n```{r}\nread.csv("data/b.csv")\n```\n')
    write(work, "chapters/data/b.csv", "x\n1\n")
    write(work, "chapters/c.qmd", "# C\n\nSee [A](a.qmd).\n")
    sha = commit(work, "site")
    for page in ("a", "b", "c"):
        write(work, f"_freeze/chapters/{page}/execute-results/html.json", "{}")
    return sha


def run(pruner, monkeypatch, work, key):
    monkeypatch.setenv("PROJECT_DIR", str(work))
    monkeypatch.delenv("FREEZE_DIR", raising=False)
    monkeypatch.setenv("MATCHED_KEY", key)
    assert pruner.main() == 0


def frozen(work):
    root = work / "_freeze" / "chapters"
    if not root.is_dir():
        return set()
    return {path.name for path in root.iterdir()}


def test_changed_subfile_unfreezes_its_parent_only(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    source = site(work)
    write(work, "chapters/_subfiles/a/_part.qmd", "Part one, revised.\n")
    commit(work, "edit subfile")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"b", "c"}


def test_changed_data_file_unfreezes_the_page_that_reads_it(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    source = site(work)
    write(work, "chapters/data/b.csv", "x\n2\n")
    commit(work, "edit data")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "c"}


def test_a_changed_page_whose_name_git_quotes_is_unfrozen(pruner, monkeypatch, repo_factory):
    # Without -z, git lists the first name in quotation marks (gha#2915).
    # The others sort first at the root, where stripping the listing would cut them.
    names = ["chapters/été", "\ttab", " space"]
    work = repo_factory(published=None)
    for name in names:
        write(work, f"{name}.qmd", "# One\n")
    source = site(work)
    for name in names:
        write(work, f"_freeze/{name}/execute-results/html.json", "{}")
    for name in names:
        write(work, f"{name}.qmd", "# Two\n")
        commit(work, "edit one page")
        run(pruner, monkeypatch, work, key_for(source))
        assert not (work / "_freeze" / name).exists()
        write(work, f"{name}.qmd", "# One\n")
        commit(work, "restore the page")

    assert frozen(work) == {"a", "b", "c"}


def test_a_file_reached_through_two_scripts_unfreezes_the_page(
    pruner, monkeypatch, repo_factory
):
    """b.qmd names setup.R, which runs load.py, which reads weights.csv.

    The page names only the first script, so it kept its stale freeze when a
    file further down the chain changed (Morrison-Lab/dds#76). The two scripts
    name each other, so the walk must also stop on a cycle.
    """
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/b.qmd", '# B\n\n```{r}\nsource("../tools/setup.R")\n```\n')
    write(work, "tools/setup.R", 'reticulate::py_run_file("../tools/load.py")\n')
    write(work, "tools/load.py", '# setup.R runs this.\nopen("../tools/weights.csv")\n')
    write(work, "tools/weights.csv", "w\n1\n")
    source = commit(work, "source a script")
    write(work, "tools/weights.csv", "w\n2\n")
    commit(work, "edit the file the scripts read")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "c"}


def test_a_script_that_is_not_utf8_still_links_the_chain(
    pruner, monkeypatch, repo_factory
):
    """R and Python both run a Latin-1 script, so its mentions must count."""
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/b.qmd", '# B\n\n```{r}\nsource("../tools/setup.R")\n```\n')
    write(work, "tools/setup.R", '# r\xe9glage\nread.csv("weights.csv")\n'.encode("latin-1"))
    write(work, "tools/weights.csv", "w\n1\n")
    # A file name that is not UTF-8 must not stop the build either.
    (work / os.fsdecode(b"tools/caf\xe9.R")).write_text("1\n", encoding="utf-8")
    source = commit(work, "source a Latin-1 script")
    write(work, "tools/weights.csv", "w\n2\n")
    commit(work, "edit the file the script reads")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "c"}


def test_a_changed_script_leaves_the_scripts_it_names_alone(
    pruner, monkeypatch, repo_factory
):
    """A control: the walk goes from a file to the scripts that use it, not back."""
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/b.qmd", '# B\n\n```{r}\nsource("../tools/shared.R")\n```\n')
    write(work, "tools/shared.R", "x <- 1\n")
    write(work, "tools/check.py", 'print("reads shared.R")\n')
    source = commit(work, "add a checker no page names")
    write(work, "tools/check.py", 'print("reads shared.R again")\n')
    commit(work, "edit the checker")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "b", "c"}


def test_a_link_to_a_changed_page_does_not_unfreeze_the_linking_page(
    pruner, monkeypatch, repo_factory
):
    """c.qmd links to a.qmd; editing a.qmd must not re-execute c.qmd."""
    work = repo_factory(published=None)
    source = site(work)
    write(work, "chapters/a.qmd", "# A, retitled\n\n{{< include _subfiles/a/_part.qmd >}}\n")
    commit(work, "edit page")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"b", "c"}


def test_unchanged_tree_keeps_everything(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    source = site(work)

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "b", "c"}


def test_source_commit_is_fetched_when_missing(pruner, monkeypatch, repo_factory):
    """CI checks out one commit, so the cache's source commit is usually absent."""
    work = repo_factory(published=None)
    source = site(work)
    git(work, "push", "origin", "main")
    write(work, "chapters/_subfiles/a/_part.qmd", "Part one, revised.\n")
    head = commit(work, "edit subfile")
    git(work, "push", "origin", "main")

    shallow = work.parent / "shallow"
    origin = work.parent.joinpath("origin.git").as_uri()
    git(work.parent, "clone", "--depth=1", origin, str(shallow))
    for page in ("a", "b", "c"):
        write(shallow, f"_freeze/chapters/{page}/execute-results/html.json", "{}")
    probe = subprocess.run(["git", "cat-file", "-e", f"{source}^{{commit}}"], cwd=shallow)
    assert probe.returncode != 0, "the fixture must start without the source commit"
    assert head

    run(pruner, monkeypatch, shallow, key_for(source))

    assert frozen(shallow) == {"b", "c"}


def test_unreachable_source_commit_discards_the_freeze(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    site(work)

    run(pruner, monkeypatch, work, key_for("0" * 40))

    assert not (work / "_freeze").exists()


def test_key_without_a_commit_discards_the_freeze(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    site(work)

    run(pruner, monkeypatch, work, "Linux-quarto-freezer-main-")

    assert not (work / "_freeze").exists()


def test_nothing_restored_is_a_no_op(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    site(work)

    run(pruner, monkeypatch, work, "")

    assert frozen(work) == {"a", "b", "c"}


def test_changed_nested_subfile_unfreezes_its_page(pruner, monkeypatch, repo_factory):
    """A subfile included from a subfile, with a page-relative path (gha#2002).

    `quarto render` resolves that include from the page's directory, so the
    walker must too; resolving it from the including subfile names a file
    that does not exist, and the page kept its stale freeze.
    """
    work = repo_factory(published=None)
    site(work)
    write(work, "chapters/_subfiles/a/_part.qmd",
          "Part one.\n\n{{< include _subfiles/a/_fig.qmd >}}\n")
    write(work, "chapters/_subfiles/a/_fig.qmd", "Figure.\n")
    source = commit(work, "nest a figure")
    write(work, "chapters/_subfiles/a/_fig.qmd", "Figure, revised.\n")
    commit(work, "edit nested subfile")

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"b", "c"}


def test_unparsable_frozen_result_is_dropped(pruner, monkeypatch, repo_factory):
    """A truncated result is dropped; a valid one beside it is kept (gha#2360)."""
    work = repo_factory(published=None)
    source = site(work)
    results = work / "_freeze" / "chapters" / "a" / "execute-results"
    write(work, "_freeze/chapters/a/execute-results/html.json", '{"hash": "ab')
    write(work, "_freeze/chapters/a/execute-results/revealjs.json", '{"hash": "ab"}')

    run(pruner, monkeypatch, work, key_for(source))

    assert not (results / "html.json").exists()
    assert (results / "revealjs.json").exists()
    assert (work / "_freeze/chapters/b/execute-results/html.json").exists()


def test_dropping_a_result_emits_no_annotation(pruner, monkeypatch, repo_factory, capsys):
    """The drop is logged as plain text, not an annotation (gha#2577).

    A gate that counts notices failed Morrison-Lab/vcods#33 on this message.
    """
    work = repo_factory(published=None)
    source = site(work)
    write(work, "_freeze/chapters/a/execute-results/html.json", '{"hash": "ab')

    run(pruner, monkeypatch, work, key_for(source))

    out = capsys.readouterr().out
    assert "Dropping unparsable frozen result" in out
    assert "::notice::Dropping" not in out


GLOSSARY = "chapters/_subfiles/glossary/_fig-*.qmd chapters/glossary.qmd\n"


def glossary_site(work):
    """The two-page site plus a page that reads its figures by a computed path."""
    write(work, "chapters/glossary.qmd", "# Glossary\n\n```{r}\nknit_all()\n```\n")
    write(work, "chapters/_subfiles/glossary/_fig-x.qmd", "Figure.\n")
    write(work, "references.bib", "@book{a}\n")
    source = site(work)
    write(work, "_freeze/chapters/glossary/execute-results/html.json", "{}")
    return source


def test_declared_dependency_unfreezes_its_page(pruner, monkeypatch, repo_factory):
    """gha#2541: a glossary figure and references.bib change together."""
    work = repo_factory(published=None)
    source = glossary_site(work)
    write(work, "chapters/_subfiles/glossary/_fig-x.qmd", "Figure, redrawn.\n")
    write(work, "references.bib", "@book{b}\n")
    commit(work, "edit figure and bibliography")
    monkeypatch.setenv("PAGE_DEPENDENCIES", GLOSSARY)

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "b", "c"}


def test_undeclared_or_unmatched_change_keeps_the_page(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    source = glossary_site(work)
    write(work, "chapters/_subfiles/glossary/_other.qmd", "Not a figure.\n")
    commit(work, "add a file the glob does not match")
    monkeypatch.setenv("PAGE_DEPENDENCIES", GLOSSARY)

    run(pruner, monkeypatch, work, key_for(source))

    assert frozen(work) == {"a", "b", "c", "glossary"}


def test_declared_page_is_relative_to_the_project(pruner, monkeypatch, repo_factory):
    """The glob reads the repository path; the page is inside `path`."""
    work = repo_factory(published=None)
    write(work, "site/glossary.qmd", "# Glossary\n")
    write(work, "site/other.qmd", "# Other\n")
    write(work, "figures/x.qmd", "Figure.\n")
    source = commit(work, "site in a subdirectory")
    for page in ("glossary", "other"):
        write(work, f"site/_freeze/{page}/execute-results/html.json", "{}")
    write(work, "figures/x.qmd", "Figure, redrawn.\n")
    commit(work, "edit figure")
    monkeypatch.setenv("PAGE_DEPENDENCIES", "figures/ glossary.qmd")

    run(pruner, monkeypatch, work / "site", key_for(source))

    assert {p.name for p in (work / "site/_freeze").iterdir()} == {"other"}


def test_malformed_pair_fails(pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    source = glossary_site(work)
    monkeypatch.setenv("PAGE_DEPENDENCIES", "only-one-field")

    with pytest.raises(ValueError, match="only-one-field"):
        run(pruner, monkeypatch, work, key_for(source))
    # A later step may still save the freeze, so none may be left unpruned.
    assert not (work / "site/_freeze").exists()


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_a_failure_halfway_leaves_no_freeze(pruner, monkeypatch, repo_factory, error):
    work = repo_factory(published=None)
    source = site(work)
    write(work, "chapters/data/b.csv", "x\n2\n")
    commit(work, "change")

    def fail(*_args):
        raise error("stop")

    monkeypatch.setattr(pruner, "is_stale", fail)
    with pytest.raises(error):
        run(pruner, monkeypatch, work, key_for(source))
    assert not (work / "_freeze").exists()


def frozen_after(pruner, monkeypatch, work, pages, change):
    """Commit `pages`, freeze them, apply `change`, prune; the pages still frozen."""
    source = commit(work, "site")
    for page in pages:
        write(work, f"_freeze/chapters/{page}/execute-results/html.json", "{}")
    change()
    commit(work, "edit")
    run(pruner, monkeypatch, work, key_for(source))
    return frozen(work)


@pytest.mark.parametrize("use", [
    '```{python}\nprint(open("NEWS.md").read())\n```',
    '```{r}\nreadLines("NEWS.md")\n```',
    "{{< embed NEWS.md >}}",
    '```{r}\nsource("show-news.R")\n```',
])
@pytest.mark.parametrize("deleted", [False, True])
def test_changed_page_file_unfreezes_the_page_that_shows_it(
    pruner, monkeypatch, repo_factory, use, deleted
):
    """gha#2629: `NEWS.md` could be a page, so its name alone counted for nothing."""
    work = repo_factory(published=None)
    write(work, "chapters/NEWS.md", "Old news.\n")
    write(work, "chapters/show-news.R", 'cat(readLines("NEWS.md"))\n')
    write(work, "chapters/shows.qmd", f"# Shows\n\n{use}\n")
    write(work, "chapters/links.qmd", "# Links\n\nSee [the news](NEWS.md).\n")

    def change():
        if deleted:
            (work / "chapters/NEWS.md").unlink()
        else:
            write(work, "chapters/NEWS.md", "New news.\n")

    assert frozen_after(pruner, monkeypatch, work, ("shows", "links"), change) == {"links"}


@pytest.mark.parametrize("statement", [
    "import utils", "import os, tools.utils as u", "from tools import utils", "  from tools.utils import load",
    "from tools import (  # both (of them)\n    other,\n    utils,\n)", "import os, \\\n    utils",
    "import os; import utils", 'importlib.import_module("tools.utils")',
])
@pytest.mark.parametrize("changed", ["tools/utils.py", "data/x.csv"])
def test_changed_module_unfreezes_the_page_that_imports_it(
    pruner, monkeypatch, repo_factory, statement, changed
):
    """The page never writes the module's file name."""
    work = repo_factory(published=None)
    write(work, "tools/utils.py", 'def load():\n    return open("data/x.csv").read()\n')
    write(work, "data/x.csv", "1\n")
    write(work, "chapters/shows.qmd", f"# Shows\n\n```{{python}}\n{statement}\n```\n")
    write(work, "chapters/other.qmd", "# Other\n\nThe utils import nothing.\n")

    def change():
        write(work, changed, "# 2\n")

    assert frozen_after(pruner, monkeypatch, work, ("shows", "other"), change) == {"other"}


@pytest.mark.parametrize("cell", [
    'u <- reticulate::import("utils")', 'reticulate::py_run_string("import utils")',
])
def test_changed_module_unfreezes_the_r_page_that_imports_it(
    pruner, monkeypatch, repo_factory, cell
):
    work = repo_factory(published=None)
    write(work, "utils.py", "x = 1\n")
    write(work, "chapters/shows.qmd", f"# Shows\n\n```{{r}}\n{cell}\n```\n")

    def change():
        write(work, "utils.py", "x = 2\n")

    assert frozen_after(pruner, monkeypatch, work, ("shows",), change) == set()


@pytest.mark.parametrize(("kind", "kept"), [("code", set()), ("markdown", {"shows"})])
def test_a_notebook_counts_by_its_code_cells(pruner, monkeypatch, repo_factory, kind, kept):
    work = repo_factory(published=None)
    write(work, "utils.py", "x = 1\n")
    cell = {"cell_type": kind, "source": ["import os\n", "import utils\n"]}
    write(work, "chapters/shows.ipynb", json.dumps({"cells": [cell]}))

    def change():
        write(work, "utils.py", "x = 2\n")

    assert frozen_after(pruner, monkeypatch, work, ("shows",), change) == kept


def test_changed_data_behind_a_sourced_script_unfreezes_the_page(
    pruner, monkeypatch, repo_factory
):
    """The page names only the script, and the script names the data."""
    work = repo_factory(published=None)
    write(work, "R/load.R", 'x <- read.csv("data/x.csv")\n')
    write(work, "data/x.csv", "1\n")
    write(work, "chapters/shows.qmd", '# Shows\n\n```{r}\nsource("../R/load.R")\n```\n')
    write(work, "chapters/other.qmd", "# Other\n")

    def change():
        write(work, "data/x.csv", "2\n")

    assert frozen_after(pruner, monkeypatch, work, ("shows", "other"), change) == {"other"}
