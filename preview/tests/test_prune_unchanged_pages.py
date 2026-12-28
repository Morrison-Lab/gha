"""Tests for `preview/prune-unchanged-pages.py` (gha#2307).

The costly error is dropping a page the PR changed, because the preview then
sends its reader to the main site's old copy with nothing to say so. So most
cases pin what must be KEPT, and the failures (no branch, a broken remote)
must keep everything.
"""

from conftest import read_outputs, write

PAGE = "<html><head><style>\n{style}\n</style></head><body><p>{body}</p><img src=\"{stem}_files/fig.svg\"></body></html>"
STYLE = "a { color: red; }\nb { color: blue; }"
REORDERED = "b { color: blue; }\na { color: red; }"


def page(body, stem="one", style=STYLE):
    return PAGE.format(body=body, stem=stem, style=style)


def run_prune(page_pruner, monkeypatch, work, site, **env):
    output_file = site.parent / "github-output.txt"
    output_file.write_text("", encoding="utf-8")
    defaults = {
        "SITE_DIR": str(site),
        "REPO_DIR": str(work),
        "DEPLOYED_REMOTE": "origin",
        "DEPLOYED_BRANCH": "gh-pages",
        "DEPLOYED_SUBDIR": "",
        "NORMALIZE_PATTERNS": "",
        "KEEP": "",
        "GITHUB_OUTPUT": str(output_file),
    }
    for key, value in {**defaults, **env}.items():
        monkeypatch.setenv(key, str(value))
    assert page_pruner.main() == 0
    return read_outputs.parse(output_file.read_text(encoding="utf-8"))


def site_files(site):
    return sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file())


def test_unchanged_page_goes_with_its_files_and_format_siblings(page_pruner, monkeypatch, repo_factory):
    published = {
        "chapters/one.html": page("same"),
        "chapters/one.md": "same",
        "chapters/one_files/fig.svg": "<svg/>",
        "chapters/two.html": page("old", stem="two"),
        "chapters/two_files/fig.svg": "<svg/>",
        "site_libs/x.js": "x",
    }
    work = repo_factory(published=published)
    site = work / "_preview_upload" / "site"
    for relative, content in published.items():
        write(site, relative, content)
    write(site, "chapters/two.html", page("new", stem="two"))

    outputs = run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == [
        "chapters/two.html",
        "chapters/two_files/fig.svg",
        "site_libs/x.js",
    ]
    assert outputs == {"status": "pruned", "pruned-pages": "1", "kept-pages": "1"}


def test_the_list_names_each_dropped_page_and_sibling(page_pruner, monkeypatch, repo_factory, tmp_path):
    """A later check reads it to tell a page left out on purpose from one never rendered."""
    published = {"two.html": page("same"), "one.html": page("same"), "one.md": "same", "new.html": page("old")}
    work = repo_factory(published=published)
    site = work / "site"
    for relative, content in published.items():
        write(site, relative, content)
    write(site, "new.html", page("new"))
    dropped = tmp_path / "dropped.txt"

    run_prune(page_pruner, monkeypatch, work, site, DROPPED_LIST=dropped)

    assert dropped.read_text(encoding="utf-8") == "one.html\none.md\ntwo.html\n"


def test_the_list_is_empty_when_nothing_can_be_compared(page_pruner, monkeypatch, repo_factory, tmp_path):
    work = repo_factory(published={"one.html": page("same")})
    site = work / "site"
    write(site, "one.html", page("same"))
    dropped = tmp_path / "dropped.txt"

    outputs = run_prune(page_pruner, monkeypatch, work, site, DROPPED_LIST=dropped, DEPLOYED_BRANCH="no-such-branch")

    assert outputs["status"] == "skipped"
    assert dropped.read_text(encoding="utf-8") == ""


def test_reordered_style_rules_count_as_unchanged(page_pruner, monkeypatch, repo_factory):
    """custom-callout writes its rules in a different order on each render."""
    work = repo_factory(published={"one.html": page("same")})
    site = work / "site"
    write(site, "one.html", page("same", style=REORDERED))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == []


def test_build_stamp_and_widget_id_count_as_unchanged(page_pruner, monkeypatch, repo_factory):
    published = page("htmlwidget-0123abcd at 2026-12-03T19:00:00Z")
    work = repo_factory(published={"one.html": published})
    site = work / "site"
    write(site, "one.html", page("htmlwidget-ffee9988 at 2026-12-04T01:02:03Z"))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == []


def test_a_changed_line_inside_a_style_block_is_kept(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published={"one.html": page("same")})
    site = work / "site"
    write(site, "one.html", page("same", style="a { color: green; }\nb { color: blue; }"))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["one.html"]


def test_new_page_is_kept(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published={"one.html": page("same")})
    site = work / "site"
    write(site, "new.html", page("brand new", stem="new"))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["new.html"]


def test_files_dir_named_by_a_kept_page_is_kept(page_pruner, monkeypatch, repo_factory):
    published = {"one.html": page("same"), "one_files/fig.svg": "<svg/>"}
    work = repo_factory(published=published)
    site = work / "site"
    write(site, "one.html", page("same"))
    write(site, "one_files/fig.svg", "<svg/>")
    # A changed page that loads the unchanged page's figure.
    write(site, "two.html", page("new", stem="one"))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["one_files/fig.svg", "two.html"]


def test_a_sibling_that_differs_is_kept(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published={"one.html": page("same"), "one.md": "old"})
    site = work / "site"
    write(site, "one.html", page("same"))
    write(site, "one.md", "new")

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["one.md"]


def test_keep_list_and_default_keep_index(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published={"index.html": page("home"), "one.html": page("same")})
    site = work / "site"
    write(site, "index.html", page("home"))
    write(site, "one.html", page("same"))

    monkeypatch.delenv("KEEP", raising=False)
    run_prune(page_pruner, monkeypatch, work, site, KEEP="")

    assert site_files(site) == ["index.html"]


def test_a_listed_page_stays_with_its_changed_data(page_pruner, monkeypatch, repo_factory, capsys):
    # The tree page's HTML matches the published one; only its JSON changed (gha#2475).
    tree = page("same", stem="dependency-tree")
    published = {
        "index.html": page("home"),
        "chapters/dependency-tree.html": tree,
        "chapters/dependency-graph.json": "old",
        "chapters/one.html": page("same"),
    }
    work = repo_factory(published=published)
    site = work / "site"
    for relative, content in published.items():
        write(site, relative, content)
    write(site, "chapters/dependency-graph.json", "new")

    keep = "index.html chapters/dependency-tree.html chapters/gone.html"
    outputs = run_prune(page_pruner, monkeypatch, work, site, KEEP=keep)

    assert site_files(site) == ["chapters/dependency-graph.json", "chapters/dependency-tree.html", "index.html"]
    assert outputs == {"status": "pruned", "pruned-pages": "1", "kept-pages": "2"}
    assert "not in the site: chapters/gone.html" in capsys.readouterr().out


def test_other_previews_are_not_the_published_site(page_pruner, monkeypatch, repo_factory):
    """A page another preview holds is not on the main site, so it stays."""
    work = repo_factory(published={"pr-preview/pr-1/one.html": page("same")})
    site = work / "site"
    write(site, "one.html", page("same"))

    run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["one.html"]


def test_deployed_subdir(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published={"docs/one.html": page("same"), "one.html": page("other")})
    site = work / "site"
    write(site, "one.html", page("same"))

    run_prune(page_pruner, monkeypatch, work, site, DEPLOYED_SUBDIR="docs")

    assert site_files(site) == []


def test_missing_branch_keeps_everything(page_pruner, monkeypatch, repo_factory):
    work = repo_factory(published=None)
    site = work / "site"
    write(site, "one.html", page("same"))

    outputs = run_prune(page_pruner, monkeypatch, work, site)

    assert site_files(site) == ["one.html"]
    assert outputs["status"] == "skipped"


def test_unreachable_remote_keeps_everything_and_says_so(page_pruner, monkeypatch, repo_factory, tmp_path, capsys):
    work = repo_factory(published={"one.html": page("same")})
    site = work / "site"
    write(site, "one.html", page("same"))

    outputs = run_prune(
        page_pruner,
        monkeypatch,
        work,
        site,
        DEPLOYED_REMOTE=f"file://{tmp_path / 'no-such-repo.git'}",
    )

    assert site_files(site) == ["one.html"]
    assert outputs["status"] == "skipped"
    assert "::notice::Kept every page" in capsys.readouterr().out
