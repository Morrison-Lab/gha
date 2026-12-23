"""A publish's plan falls back to the full render where a preview's need not (gha#1989).

Each case that must render everything is paired with the same edit in a
preview, or with a body edit, so a planner that always answers `full` fails.
"""

import json
import subprocess
import sys
import time

import pytest
from conftest import git, write

CONFIG = "project:\n  type: website\n"
PAGES = {
    "index.qmd": "---\ntitle: Home\n---\n\nHome.\n",
    "a.qmd": "---\ntitle: A\ndescription: First\n---\n\nAlpha.\n",
    "b.qmd": "# B\n\nBeta.\n\n## Part\n",
    "aa-list.qmd": "---\ntitle: List\nlisting:\n  contents: [a.qmd]\n---\n",
}


@pytest.fixture()
def site(repo_factory):
    """A committed project with the state a publish restores, and its commit."""
    work = repo_factory(published=None)
    write(work, "_quarto.yml", CONFIG)
    for name, text in PAGES.items():
        write(work, name, text)
    write(work, "_site/index.html", "x")
    write(work, "_site/gone.html", "x")
    write(work, ".quarto/xref/x", "x")
    write(work, ".gitignore", "_site/\n.quarto/\n_incremental_pages.txt\n_freeze/\n")
    return work, commit(work)


def commit(work):
    git(work, "add", "-A")
    git(work, "commit", "-m", "edit")
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=work, check=True,
                          capture_output=True, text=True).stdout.strip()


def run_main(planner, monkeypatch, work, sha, kind="website", **env):
    """Run the script's main() as the publish does; return the mode and pages."""
    inspect = work.parent / "inspect.json"
    inspect.write_text(json.dumps({
        "files": {"input": [str(path) for path in sorted(work.glob("*.qmd"))]},
        "config": {"project": {"type": kind}},
    }), encoding="utf-8")
    output = work.parent / "output"
    output.write_text("", encoding="utf-8")
    settings = {
        "PROJECT_DIR": str(work), "INSPECT_JSON": str(inspect),
        "MATCHED_KEY": f"quarto-incremental-v2-Linux--{sha}-1" if sha else "",
        "FULL_PATTERNS": "_quarto*.yml", "IGNORE_PATTERNS": ".github/",
        "WHOLE_SITE": "true", "GITHUB_OUTPUT": str(output), **env,
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    planner.main()
    mode = output.read_text(encoding="utf-8").splitlines()[0].removeprefix("mode=")
    pages = (work / "_incremental_pages.txt").read_text(encoding="utf-8").splitlines()
    return mode, pages


def test_body_edit_renders_the_page_and_then_the_listing(planner, site, monkeypatch):
    work, sha = site
    write(work, "a.qmd", PAGES["a.qmd"].replace("Alpha", "Gamma"))
    commit(work)
    # `aa-list.qmd` sorts first, but reads `a.qmd`, so it renders last.
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", ["a.qmd", "aa-list.qmd"])


@pytest.mark.parametrize(("contents", "planned"), [
    ('"*.qmd"', ["a.qmd"]),
    # A listing that names the page shows its content, and renders after it.
    ('["a.qmd"]', ["a.qmd", "aa-list.qmd"]),
])
def test_preview_renders_only_a_listing_that_names_the_page(planner, site, monkeypatch,
                                                            contents, planned):
    work, _ = site
    write(work, "aa-list.qmd", PAGES["aa-list.qmd"].replace("[a.qmd]", contents))
    sha = commit(work)
    write(work, "a.qmd", PAGES["a.qmd"].replace("Alpha", "Gamma"))
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="") == ("incremental", planned)


def test_preview_renders_a_page_whose_code_reads_a_changed_file(planner, site, monkeypatch):
    """gha#2629: `NEWS.md` is no page, and only the code of `news.qmd` reads it."""
    work, _ = site
    write(work, "NEWS.md", "Old.\n")
    write(work, "news.qmd", '---\ntitle: News\n---\n\n```{r}\nreadLines("NEWS.md")\n```\n')
    write(work, "about.qmd", "---\ntitle: About\n---\n\nSee [the news](NEWS.md).\n")
    sha = commit(work)
    write(work, "NEWS.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="") == ("incremental", ["news.qmd"])


def test_no_changed_page_renders_nothing(planner, site, monkeypatch):
    work, sha = site
    write(work, ".github/workflows/other.yml", "on: push\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", [])


@pytest.mark.parametrize(("name", "before", "after"), [
    ("a.qmd", "title: A", "title: Z"),
    ("a.qmd", "description: First", "description: Second"),
    ("b.qmd", "# B", "# Z"),
])
def test_changed_title_or_front_matter_renders_everything(planner, site, monkeypatch,
                                                          name, before, after):
    work, sha = site
    write(work, name, PAGES[name].replace(before, after))
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="")[0] == "incremental"
    assert run_main(planner, monkeypatch, work, sha) == ("full", [])


@pytest.mark.parametrize(("name", "before", "after"), [
    ("b.qmd", "## Part", "## Section"),
    # The title is in the YAML, so a `#` line is a comment or a section.
    ("a.qmd", "Alpha.", "# A comment in a chunk\n"),
])
def test_other_headings_stay_incremental(planner, site, monkeypatch, name, before, after):
    work, sha = site
    write(work, name, PAGES[name].replace(before, after))
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", [name, "aa-list.qmd"])


@pytest.mark.parametrize("use", [
    "{{< embed src.qmd#shown >}}",
    '{{< embed "src.qmd#shown" echo=true >}}',
    '```{r}\nreadLines("src.qmd")\n```',
    'It has `r length(readLines(here::here("src.qmd")))` lines.',
    '```{r}\nsource("read.R")\n```',
    '- ```{r}\n  readLines("src.qmd")\n  ```',
    '````{python}\nopen("src.qmd")\n````',
    '`{r} readLines("src.qmd")`',
    '```{.markdown include="src.qmd"}\n```',
    '<script>\nfetch("src.qmd")\n</script>',
    '<object data="src.qmd"></object>',
])
def test_a_page_that_shows_a_changed_one_renders_too(planner, site, monkeypatch, use):
    """`src.qmd` is a page here, and `read.R` reads it for the last case."""
    work, _ = site
    write(work, "read.R", 'x <- readLines("src.qmd")\n')
    write(work, "src.qmd", "---\ntitle: Source\n---\n\nOld.\n")
    write(work, "uses.qmd", f"---\ntitle: Uses\n---\n\n{use}\n")
    sha = commit(work)
    write(work, "src.qmd", "---\ntitle: Source\n---\n\nNew.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == (
        "incremental", ["src.qmd", "uses.qmd", "aa-list.qmd"])


def test_code_after_an_index_is_no_link(planner, site, monkeypatch):
    work, _ = site
    write(work, "NEWS.md", "Old.\n")
    write(work, "uses.qmd", "---\ntitle: Uses\n---\n\n`r readers[[1]](here::here('NEWS.md'))`\n")
    write(work, "more.qmd", "---\ntitle: More\n---\n\n`r readers[[1]](dir, 'NEWS.md')`\n")
    sha = commit(work)
    write(work, "NEWS.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == (
        "incremental", ["more.qmd", "uses.qmd", "aa-list.qmd"])


@pytest.mark.parametrize("changed", ["load.R", "words.txt"])
def test_a_script_loaded_by_package_name_renders_everything(planner, site, monkeypatch, changed):
    """`a.qmd` only mentions the files, and `b.qmd` reads them unseen."""
    work, _ = site
    write(work, "load.R", 'text <- readLines("words.txt")\n')
    write(work, "words.txt", "old\n")
    write(work, "a.qmd", PAGES["a.qmd"] + f"\nThe words are in `{changed}`.\n")
    write(work, "b.qmd", PAGES["b.qmd"] + "\n```{r}\nlibrary(site)\n```\n")
    sha = commit(work)
    write(work, changed, "# new\n")
    commit(work)
    pair = f"{changed} b.qmd"
    assert run_main(planner, monkeypatch, work, sha, PAGE_DEPENDENCIES=pair) == (
        "incremental", ["a.qmd", "b.qmd", "aa-list.qmd"])
    # The full render empties the output, so it comes last.
    assert run_main(planner, monkeypatch, work, sha, PAGE_DEPENDENCIES="")[0] == "full"


def test_a_script_named_only_in_prose_is_not_known_to_be_used(planner, site, monkeypatch):
    """`b.qmd` runs `load.R` through a package; `a.qmd` only writes its name."""
    work, _ = site
    write(work, "load.R", 'text <- readLines("words.txt")\n')
    write(work, "words.txt", "old\n")
    write(work, "a.qmd", PAGES["a.qmd"] + "\nSee `load.R`.\n")
    write(work, "b.qmd", PAGES["b.qmd"] + "\n```{r}\nlibrary(site)\n```\n")
    sha = commit(work)
    write(work, "words.txt", "new\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha)[0] == "full"


def test_a_preview_leaves_a_page_that_mentions_a_file_in_prose(planner, site, monkeypatch):
    """gha's own pages mention README.md, and each once made the others stale."""
    work, _ = site
    write(work, "README.md", "Old.\n")
    write(work, "a.qmd", PAGES["a.qmd"] + "\nSee `README.md` and `b.qmd`.\n")
    write(work, "b.qmd", PAGES["b.qmd"] + "\nAs README.md says.\n")
    sha = commit(work)
    write(work, "README.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="false") == ("incremental", [])


def test_data_behind_an_imported_module_reaches_the_page(planner, site, monkeypatch):
    work, _ = site
    write(work, "utils.py", 'text = open("words.txt").read()\n')
    write(work, "words.txt", "old\n")
    write(work, "b.qmd", PAGES["b.qmd"] + "\n```{python}\nimport utils\n```\n")
    sha = commit(work)
    write(work, "words.txt", "new\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", ["b.qmd", "aa-list.qmd"])


def test_a_file_named_only_by_repository_scripts_under_a_dot_directory(planner, site, monkeypatch):
    work, _ = site
    write(work, ".github/scripts/lint.py", 'open("words.txt")\n')
    write(work, "words.txt", "old\n")
    write(work, "a.qmd", PAGES["a.qmd"] + '\n`r readLines("words.txt")`\n')
    sha = commit(work)
    write(work, "words.txt", "new\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", ["a.qmd", "aa-list.qmd"])


@pytest.mark.parametrize("link", [
    "See [the source](src.qmd#shown).",
    'See [the source](src.qmd "Source").',
    "See [the source](<src.qmd>).",
    '<a href="src.qmd">Source</a>',
    "See other-src.qmd.",
    "See [the source][n].\n\n[n]: src.qmd",
    "The text is in `src.qmd`.",
    "```\nsrc.qmd\n```",
    "Take it\nfrom the read module.",
])
def test_a_page_that_only_links_to_a_changed_one_does_not(planner, site, monkeypatch, link):
    work, _ = site
    write(work, "read.py", 'open("src.qmd")\n')
    write(work, "src.qmd", "---\ntitle: Source\n---\n\nOld.\n")
    write(work, "uses.qmd", f"---\ntitle: Uses\n---\n\n{link}\n")
    sha = commit(work)
    write(work, "src.qmd", "---\ntitle: Source\n---\n\nNew.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", ["src.qmd", "aa-list.qmd"])


@pytest.mark.parametrize(("edited", "text"), [
    ("nb/plot.ipynb", '{"cells": [1]}'),
    ("nb/_part.qmd", "New.\n"),
    ("nb/points.csv", "2\n"),
])
def test_a_change_behind_an_embedded_file_outside_the_render_list(planner, site, monkeypatch,
                                                                  edited, text):
    """The embedded files are no pages, so only `uses.qmd` shows the change."""
    work, _ = site
    write(work, "nb/plot.ipynb", '{"cells": []}')
    write(work, "nb/more.qmd", '{{< include _part.qmd >}}\n\n`r read.csv("points.csv")`\n')
    write(work, "nb/_part.qmd", "Old.\n")
    write(work, "nb/points.csv", "1\n")
    # Another page reads the data itself, so the file is known to be read.
    write(work, "own.qmd", '---\ntitle: Own\n---\n\n`r read.csv("nb/points.csv")`\n')
    write(work, "uses.qmd", "---\ntitle: Uses\n---\n\n"
                            "{{< embed nb/plot.ipynb#p >}}\n\n{{< embed nb/more.qmd#q >}}\n")
    sha = commit(work)
    write(work, edited, text)
    commit(work)
    mode, pages = run_main(planner, monkeypatch, work, sha)
    own = ["own.qmd"] if edited.endswith(".csv") else []
    assert (mode, pages) == ("incremental", [*own, "uses.qmd", "aa-list.qmd"])


def test_the_path_picks_one_of_two_files_with_the_same_name(planner, site, monkeypatch):
    work, _ = site
    for name in ("one", "two"):
        write(work, f"{name}/notes.md", "Old.\n")
        write(work, f"{name}.qmd", f"---\ntitle: T\n---\n\n{{{{< embed {name}/notes.md >}}}}\n")
    write(work, "any.qmd", '---\ntitle: T\n---\n\n`r read(dir, "notes.md")`\n')
    sha = commit(work)
    write(work, "one/notes.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == (
        "incremental", ["any.qmd", "one.qmd", "aa-list.qmd"])


@pytest.mark.parametrize("use", [
    'file.path(d, "README.md")', 'paste0(d, "/README.md")', 'paste0(d, "kg/README.md")',
])
def test_a_built_directory_is_not_hidden_by_a_file_at_the_root(planner, site, monkeypatch, use):
    work, _ = site
    write(work, "README.md", "Root.\n")
    write(work, "pkg/README.md", "Old.\n")
    write(work, "uses.qmd", f"---\ntitle: Uses\n---\n\n`r readLines({use})`\n")
    sha = commit(work)
    write(work, "pkg/README.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha) == ("incremental", ["uses.qmd", "aa-list.qmd"])


def test_a_page_type_file_no_page_names_renders_everything(planner, site, monkeypatch):
    """`list.files("notes")` names no file, so the planner can't tell who reads it."""
    work, _ = site
    write(work, "notes/today.md", "Old.\n")
    sha = commit(work)
    write(work, "notes/today.md", "New.\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="") == ("incremental", [])
    assert run_main(planner, monkeypatch, work, sha)[0] == "full"


def test_new_page_renders_everything(planner, site, monkeypatch):
    work, sha = site
    write(work, "new.qmd", "---\ntitle: New\n---\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="") == ("incremental", ["new.qmd"])
    assert run_main(planner, monkeypatch, work, sha)[0] == "full"


def test_book_renders_everything(planner, site, monkeypatch):
    work, sha = site
    write(work, "a.qmd", PAGES["a.qmd"].replace("Alpha", "Gamma"))
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, kind="book", WHOLE_SITE="")[0] == "incremental"
    assert run_main(planner, monkeypatch, work, sha, kind="book")[0] == "full"


def test_project_type_without_inspect(planner, tmp_path):
    write(tmp_path, "_quarto.yml", 'project:\n  type: "book"\n')
    assert planner.project_type({}, tmp_path) == "book"
    assert planner.project_type(None, tmp_path) == "book"


@pytest.mark.parametrize(("changed", "mode"), [("publish.yml", "full"), ("other.yml", "incremental")])
def test_only_the_calling_workflow_forces_the_full_render(planner, site, monkeypatch, changed, mode):
    work, sha = site
    write(work, f".github/workflows/{changed}", "on: push\n")
    commit(work)
    ref = "owner/repo/.github/workflows/publish.yml@refs/heads/main"
    assert run_main(planner, monkeypatch, work, sha, CALLER_WORKFLOW=ref)[0] == mode


def test_full_render_starts_from_an_empty_output(planner, site, monkeypatch):
    work, sha = site
    write(work, "_quarto.yml", CONFIG + "# x\n")
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, WHOLE_SITE="")[0] == "full"
    assert (work / "_site/gone.html").exists()
    assert run_main(planner, monkeypatch, work, sha)[0] == "full"
    assert not (work / "_site").exists()
    assert not (work / ".quarto").exists()


def test_without_a_restored_cache_nothing_is_removed(planner, site, monkeypatch):
    work, _ = site
    assert run_main(planner, monkeypatch, work, "")[0] == "full"
    assert (work / "_site/gone.html").exists()


@pytest.mark.parametrize("output_dir", [".", "..", "../elsewhere"])
def test_start_over_never_leaves_the_project(planner, tmp_path, output_dir):
    write(tmp_path, "project/keep.qmd", "x")
    write(tmp_path, "elsewhere/keep.txt", "x")
    planner.start_over((tmp_path / "project").resolve(), output_dir)
    assert (tmp_path / "project/keep.qmd").exists()
    assert (tmp_path / "elsewhere/keep.txt").exists()


def test_output_dir_is_read_from_the_cache(planner, site, monkeypatch):
    work, sha = site
    write(work, "a.qmd", PAGES["a.qmd"].replace("Alpha", "Gamma"))
    commit(work)
    assert run_main(planner, monkeypatch, work, sha, OUTPUT_DIR="docs")[0] == "full"
    write(work, "docs/index.html", "x")
    write(work, ".quarto/xref/x", "x")
    assert run_main(planner, monkeypatch, work, sha, OUTPUT_DIR="docs")[0] == "incremental"


@pytest.mark.parametrize("page", [
    "For $0<x \\le 1$ we have:\n\n```{r}\nx = y[y > 0]\nreadLines('NEWS.md')\n```\n",
    "If a <b then:\n\n```{r}\nx |> f()\nreadLines('NEWS.md')\n```\n",
    "When a <b holds.\n\nWe count `r sum(y > 0) + length(readLines('NEWS.md'))`.\n",
    "The set {a = b.\n\nWe count `r f({1}) + length(readLines('NEWS.md'))`.\n",
    "\ufeff---\ninclude-before-body: NEWS.md\n---\n",
    "<img alt=\"a > b\" src=\"NEWS.md\">\n",
    "![](x.png){alt=\"{a}\" data-src=\"NEWS.md\"}\n",
    "``r f$`a b`('NEWS.md')``\n",
    "```{python}\ns = \"\"\"\n    ```\n\"\"\"\nopen('NEWS.md')\n```\n",
    "- ```{r}\n  readLines('NEWS.md')\n  ```\n",
    "~~~{r}\n```\nreadLines('NEWS.md')\n~~~\n",
])
def test_code_beside_any_prose_is_read(planner, page):
    """Prose, markup, and quoted marks around a page's code don't hide it."""
    assert "NEWS.md" in sys.modules["_named_files"].page_code(page)


@pytest.mark.parametrize("page", [
    "See NEWS.md, where $0<x$ and $y>0$.\n",
    "```{r}\nx <- 1\n```\n\nSee NEWS.md.\n",
    "```\nNEWS.md\n```\n",
    "Set `file` in NEWS.md, not `{r}`.\n",
])
def test_a_name_in_prose_is_not_code(planner, page):
    assert "NEWS.md" not in sys.modules["_named_files"].page_code(page)


@pytest.mark.parametrize("tail, end", [("#" * 5000, None), ("a, # (b)\nc, " * 2000, None), ("a, # b)\n  c)", 26)])
def test_an_unclosed_import_is_read_quickly(planner, tail, end):
    text = "from x import (" + tail
    start = time.perf_counter()
    match = sys.modules["_named_files"].IMPORT_RE.match(text)
    assert time.perf_counter() - start < 2
    assert match.end(1) == (end or len(text))
