"""Tests for `preview/list-per-file-pages.py`, run as the step runs it (lds#4155)."""

import json
import os
import subprocess
import sys

import yaml
from conftest import REPO_ROOT, git, write

SCRIPT = REPO_ROOT / "preview" / "list-per-file-pages.py"


def commit(work, message):
    git(work, "add", "-A")
    git(work, "commit", "-m", message)


def merge_checkout(repo_factory, tmp_path, change, before=None):
    """A depth-1 clone whose `HEAD` merges a PR that ran `change`, as GitHub's is."""
    work = repo_factory(None)
    write(work, "chapters/a.qmd", "# A\n\n{{< include _subfiles/_part.qmd >}}\n")
    write(work, "chapters/_subfiles/_part.qmd", "Part.\n")
    write(work, "chapters/b.qmd", "# B\n")
    write(work, "chapters/sample.qmd", "# Sample\n")
    write(work, "filters/x.lua", "return {}\n")
    if before is not None:
        before(work)
    commit(work, "site")
    git(work, "checkout", "-b", "pr")
    change(work)
    commit(work, "change")
    git(work, "checkout", "main")
    # The base moved on after the PR branched, so only the merge's own parent
    # separates the PR's change from this one.
    write(work, "chapters/b.qmd", "# B, edited on main\n")
    commit(work, "main moves on")
    git(work, "merge", "--no-ff", "-m", "merge", "pr")
    git(work, "push", "origin", "main")
    clone = tmp_path / "clone"
    origin = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=work, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    git(tmp_path, "clone", "--depth=1", origin, str(clone))
    return clone


def list_pages(clone, **env):
    pages = [str(clone / f"chapters/{name}.qmd") for name in ("a", "b", "sample")]
    inspect = write(clone.parent, "inspect.json", json.dumps({"files": {"input": pages}}))
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=clone, capture_output=True, text=True, check=False,
        env={**os.environ, "INSPECT_JSON": str(inspect),
             "SAMPLE_PAGES": "chapters/sample.qmd", **env},
    )
    listed = clone / "_per_file_pages.txt"
    return result, listed.read_text(encoding="utf-8").split() if listed.exists() else None


def test_changed_subfile_lists_its_page_and_the_sample(repo_factory, tmp_path):
    clone = merge_checkout(
        repo_factory, tmp_path,
        lambda work: write(work, "chapters/_subfiles/_part.qmd", "Part, edited.\n"))
    result, listed = list_pages(clone)
    assert result.returncode == 0, result.stderr
    assert listed == ["chapters/a.qmd", "chapters/sample.qmd"]


def test_changed_filter_lists_the_sample_only(repo_factory, tmp_path):
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: write(work, "filters/x.lua", "return {1}\n"))
    assert list_pages(clone)[1] == ["chapters/sample.qmd"]


def test_a_file_that_a_named_script_reads_lists_the_page(repo_factory, tmp_path):
    def before(work):
        write(work, "chapters/a.qmd", '# A\n\n```{r}\nsource("../R/fit.R")\n```\n')
        write(work, "R/fit.R", 'read.csv("cars.csv")\n')
        write(work, "R/cars.csv", "x\n1\n")
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: write(work, "R/cars.csv", "x\n2\n"), before)
    assert list_pages(clone)[1] == ["chapters/a.qmd", "chapters/sample.qmd"]


def test_declared_dependency_lists_its_page(repo_factory, tmp_path):
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: write(work, "filters/x.lua", "return {1}\n"))
    _, listed = list_pages(clone, PAGE_DEPENDENCIES="filters/ chapters/b.qmd")
    assert listed == ["chapters/b.qmd", "chapters/sample.qmd"]


def test_the_cap_limits_the_changed_pages_and_says_so(repo_factory, tmp_path):
    def change(work):
        write(work, "chapters/a.qmd", "# A, edited\n")
        write(work, "chapters/new.qmd", "# New\n")
        write(work, "chapters/_subfiles/_part.qmd", "Part, edited.\n")
        write(work, "chapters/sample.qmd", "# Sample, edited\n")
    clone = merge_checkout(repo_factory, tmp_path, change)
    result, listed = list_pages(clone, MAX_PAGES="1", SAMPLE_PAGES="")
    assert listed == ["chapters/a.qmd"]
    assert "This PR changes 2 pages; only the first 1 are listed." in result.stdout


def test_a_misspelled_sample_page_fails(repo_factory, tmp_path):
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: write(work, "filters/x.lua", "return {1}\n"))
    result, listed = list_pages(clone, SAMPLE_PAGES="chapters/smaple.qmd")
    assert result.returncode == 1 and listed is None
    assert "chapters/smaple.qmd" in result.stdout


def test_a_deleted_page_type_file_lists_the_page_that_reads_it(repo_factory, tmp_path):
    def before(work):
        write(work, "chapters/a.qmd", '# A\n\n```{r}\nreadLines("../NEWS.md")\n```\n')
        write(work, "NEWS.md", "news\n")
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: (work / "NEWS.md").unlink(), before)
    assert list_pages(clone)[1] == ["chapters/a.qmd", "chapters/sample.qmd"]


def test_an_unreadable_page_list_warns(repo_factory, tmp_path):
    clone = merge_checkout(
        repo_factory, tmp_path, lambda work: write(work, "chapters/a.qmd", "# A, edited\n"))
    result, listed = list_pages(clone, INSPECT_JSON=str(tmp_path / "missing.json"))
    assert listed == ["chapters/sample.qmd"]
    assert "::warning::the project's pages could not be listed" in result.stdout


def test_the_cap_keeps_the_pages_whose_own_file_changed(repo_factory, tmp_path):
    def change(work):
        write(work, "chapters/_subfiles/_part.qmd", "Part, edited.\n")
        write(work, "chapters/sample.qmd", "# Sample, edited\n")
    clone = merge_checkout(repo_factory, tmp_path, change)
    assert list_pages(clone, MAX_PAGES="1", SAMPLE_PAGES="")[1] == ["chapters/sample.qmd"]


def test_the_action_passes_the_list_to_both_renders():
    action = yaml.safe_load((REPO_ROOT / "preview" / "action.yml").read_text(encoding="utf-8"))
    steps = action["runs"]["steps"]
    lists = [i for i, step in enumerate(steps) if "list-per-file-pages.py" in step.get("run", "")]
    renders = [i for i, step in enumerate(steps) if "PER_FILE_FORMATS" in step.get("env", {})]
    assert len(lists) == 1 and len(renders) == 2 and lists[0] < min(renders)
    for i in renders:
        assert "_per_file_pages.txt" in steps[i]["env"]["PER_FILE_PAGES"]
        assert "'true'" in steps[i]["env"]["PER_FILE_UNDECLARED"]
