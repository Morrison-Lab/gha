"""Unit tests for check-cross-site-links, with no network."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check-cross-site-links.py"
spec = importlib.util.spec_from_file_location("ccsl", SCRIPT)
assert spec is not None and spec.loader is not None
ccsl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ccsl)

LAB = "https://morrison-lab.github.io"
MCS = {
    "ids": {"def-function": "chapters/functions.html", "a-heading": "chapters/sets.html",
            "overview": "index.html", "sec-home": "index.html"},
    # A label that several pages hold is in xrefs, with one of them, and not in ids.
    "xrefs": {"def-listed": {"page": "chapters/sets.html", "number": "2"},
              "def-function": {"page": "chapters/functions.html", "number": "1"}},
}
FULL = f"{LAB}/mcs/chapters/functions.html#def-function"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    fetched = []

    def fetch(site, template):
        fetched.append(site)
        if site == "mcs":
            return MCS
        if site in ("mds", "pds"):
            both = {"def-both": "x.html"}
            return {"ids": {**both, "def-moved": "y.html"} if site == "mds" else both}
        if site == "down":
            raise ccsl.anchor_index.IndexUnavailable("Could not fetch down")
        raise ccsl.anchor_index.NoIndex(f"Could not fetch {site}")

    monkeypatch.setattr(ccsl.anchor_index, "fetch", fetch)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    monkeypatch.delenv("CCSL_INDEX_URL", raising=False)
    ccsl.project.cache_clear()
    ccsl.site_index.cache_clear()
    return fetched


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yml").write_text(
        f"website:\n  site-url: {LAB}/lds\nfilters:\n  - cross-site-xrefs.lua\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def shorts(*lines, keep=None):
    return [f.short for f in ccsl.scan_file(list(lines), keep, "page.qmd")[0]]


def test_a_full_address_is_flagged_with_its_replacement(site):
    found, _ = ccsl.scan_file(["", f"A [`f` function]({FULL}) here."], None, "page.qmd")
    assert [(f.line, f.short, f.moved_to) for f in found] == [(2, "@mcs:def-function", "")]
    message = ccsl.format_message(found[0])
    assert "Replace the address with @mcs:def-function, which" in message
    assert "is now on" not in message


@pytest.mark.parametrize("line, short", [
    (f'[f]({FULL} "A title")', "@mcs:def-function"),
    (f"[f](<{FULL}>)", "@mcs:def-function"),
    (f"text from an earlier line]({FULL}).", "@mcs:def-function"),
    (f"[f](http://Morrison-Lab.github.io/mcs/chapters/functions.html#def-function)", "@mcs:def-function"),
    (f"[f]({LAB}/mcs/chapters/functions#def-function)", "@mcs:def-function"),
    (f"[f]({LAB}/mcs/chapters/sets.html#def-listed)", "@mcs:def-listed"),
    (f"[f]({LAB}/mcs/chapters/sets.html#a-heading)", "@mcs:a-heading"),
    (f"[f]({LAB}/mcs/#sec-home)", "@mcs:sec-home"),
    (f"[key]: {FULL}", "@mcs:def-function"),
    (f"[key]: <{FULL}>", "@mcs:def-function"),
    (f"[^1]: See [f]({FULL}).", "@mcs:def-function"),
])
def test_forms_that_are_flagged(site, line, short):
    assert shorts(line) == [short]


def test_two_links_on_a_line_are_two_findings(site):
    assert shorts(f"[f]({FULL}) and [g]({LAB}/mcs/chapters/sets.html#def-listed)") == [
        "@mcs:def-function", "@mcs:def-listed"]


def test_a_moved_label_is_flagged_with_its_new_page(site):
    found, _ = ccsl.scan_file([f"[f]({LAB}/mcs/chapters/old.html#def-function)"], None, "page.qmd")
    assert found[0].moved_to == "chapters/functions.html"
    assert "is now on chapters/functions.html" in ccsl.format_message(found[0])


@pytest.mark.parametrize("line", [
    "[f](@mcs:def-function)",
    f"[f]({LAB}/mcs/chapters/functions.html)",
    f"[f]({LAB}/mcs/index.html#overview)",               # no hyphen: the filter skips it
    f"[f]({LAB}/mcs/chapters/old.html#a-heading)",       # maybe another page's heading
    f"[f]({LAB}/mcs/chapters/functions.html#def-gone)",  # not in the index
    f"[f]({LAB}/mcs/chapters/old.html#def-listed)",      # several pages hold it
    f"[^1]: {FULL}",                                     # a footnote's text, not a link
    f"[f]({LAB}/mcs/chapters/functions-slides.html#def-function)",
    f"[f]({LAB}/mcs/pr-preview/pr-6/chapters/functions.html#def-function)",
    f"[f]({LAB}/rme/x.html#def-function)",               # the site has no index
    f"[f]({LAB}/lds/chapters/functions.html#def-function)",  # its own site
    f"[f](https://example.com/mcs/chapters/functions.html#def-function)",
    f"`[f]({FULL})`",
    f"<!-- [f]({FULL}) -->",
    f'::: {{#def-x title="An [f]({FULL})"}}',
    f"[f]({FULL}) <!-- check-cross-site-links: allow: shows the address -->",
])
def test_forms_that_pass(site, line):
    assert shorts(line) == []


def test_an_allow_comment_needs_a_reason(site):
    assert shorts(f"[f]({FULL}) <!-- check-cross-site-links: allow -->") == ["@mcs:def-function"]
    assert shorts("<!-- check-cross-site-links: allow: why -->", f"[f]({FULL})") == []


def test_fences_and_front_matter_are_skipped(site):
    assert shorts("---", f'subtitle: "[f]({FULL})"', "---", "```", f"[f]({FULL})", "```") == []


def test_an_unread_index_warns_once_and_a_missing_one_does_not(site, capsys):
    assert shorts(f"[a]({LAB}/down/a.html#def-a)", f"[b]({LAB}/down/a.html#def-b)") == []
    assert capsys.readouterr().out.count("::warning::") == 1
    assert shorts(f"[a]({LAB}/rme/a.html#def-a)") == []
    assert "::warning" not in capsys.readouterr().out


@pytest.mark.parametrize("index, warns", [
    ([], True), ({}, True), ({"ids": [1]}, True), ({"xrefs": MCS["xrefs"]}, True),
    ({"ids": {}, "xrefs": [1]}, False), ({"ids": {}, "xrefs": {"def-function": "a.html"}}, False),
])
def test_an_index_of_another_shape_is_not_used(site, monkeypatch, capsys, index, warns):
    monkeypatch.setattr(ccsl.anchor_index, "fetch", lambda *_args: index)
    assert shorts(f"[f]({FULL})") == []
    assert ("::warning::" in capsys.readouterr().out) == warns


def test_an_old_link_fetches_no_index(site, fresh):
    assert shorts(f"[f]({FULL})", "New text.", keep={2}) == []
    assert fresh == []


@pytest.mark.parametrize("settings, loads", [
    ("filters:\n  - cross-site-xrefs.lua\n", True),
    ("filters:\n  - quarto\n  - Morrison-Lab/qwx  # shared\n", True),
    ("filters:\n  - path: '_extensions/Morrison-Lab/qwx/cross-site-xrefs.lua'\n", True),
    ("filters: [quarto, qwx]\n", True),
    ("filters: [\n  quarto,\n  'qwx'\n]\n", True),
    ("filters:\n- quarto\n- qwx\n", True),
    ("filters:\n  - at: pre-ast\n    path: cross-site-xrefs.lua\n", True),
    ("filters:\n  - {path: cross-site-xrefs.lua, at: pre-ast}\n", True),
    ("format:\n  html:\n    filters:\n      - qwx\n", True),
    ("filters:\n  - quarto\nresources:\n  - cross-site-xrefs.lua\n", False),
    ("project:\n  render:\n    - cross-site-xrefs.lua\n", False),
    ("filters:\n  - _extensions/Morrison-Lab/qwx/a11y.lua\n", False),
    ("filters:\n  # - cross-site-xrefs.lua\n  - quarto\n", False),
    ("project:\n  type: website\n", False),
])
def test_which_settings_load_the_filter(tmp_path, monkeypatch, settings, loads):
    (tmp_path / "_quarto.yml").write_text(settings)
    monkeypatch.chdir(tmp_path)
    assert bool(shorts(f"[f]({FULL})")) == loads


def test_the_yaml_extension_counts_too(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yaml").write_text("filters: [qwx]\n")
    monkeypatch.chdir(tmp_path)
    assert shorts(f"[f]({FULL})") == ["@mcs:def-function"]


def test_the_nearest_project_decides(site):
    inner = site / "handouts"
    inner.mkdir()
    page = [f"[f]({FULL})"]
    assert ccsl.scan_file(page, None, "handouts/page.qmd")[0]
    ccsl.project.cache_clear()
    (inner / "_quarto.yml").write_text("project:\n  type: default\n")
    assert not ccsl.scan_file(page, None, "handouts/page.qmd")[0]
    ccsl.project.cache_clear()
    (inner / "_quarto-web.yml").write_text("filters:\n  - qwx\n")
    assert ccsl.scan_file(page, None, "handouts/page.qmd")[0]


def test_front_matter_or_metadata_can_load_the_filter(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yml").write_text("project:\n  type: website\n")
    monkeypatch.chdir(tmp_path)
    assert shorts("---", "filters:", "  - qwx", "---", f"[f]({FULL})") == ["@mcs:def-function"]
    (tmp_path / "part").mkdir()
    (tmp_path / "part" / "_metadata.yml").write_text("filters:\n  - qwx\n")
    assert ccsl.scan_file([f"[f]({FULL})"], None, "part/page.qmd")[0]


def test_the_repository_name_marks_its_own_site(tmp_path, monkeypatch):
    (tmp_path / "_quarto.yml").write_text("filters:\n  - qwx\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_REPOSITORY", "Morrison-Lab/mcs")
    assert shorts(f"[f]({FULL})") == []


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def run(repo, before, after, **env):
    """Run the script as CI does, on the change from ``before`` to ``after``."""
    (repo / "_quarto.yml").write_text("filters:\n  - qwx\n")
    (repo / "mcs.json").write_text(json.dumps(MCS))
    git(repo, "init", "-q", "-b", "main")
    for pages in (before, after):
        for name, text in pages.items():
            (repo / name).write_text(text)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "x")
    return subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False,
        env={"PATH": os.environ["PATH"], "CCSL_BASE_REF": "HEAD^1",
             "CCSL_INDEX_URL": f"file://{repo}/{{site}}.json", **env})


LINKED = f"See [f]({FULL}) now.\n"


def test_a_new_link_warns_by_default_and_fails_on_request(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    warned = run(tmp_path / "a", {"p.qmd": "Old.\n"}, {"p.qmd": "Old.\n" + LINKED})
    assert warned.returncode == 0 and "::warning file=p.qmd,line=2::" in warned.stdout
    failed = run(tmp_path / "b", {"p.qmd": "Old.\n"}, {"p.qmd": "Old.\n" + LINKED}, CCSL_FAIL="true")
    assert failed.returncode == 1 and "::error file=p.qmd,line=2::" in failed.stdout


@pytest.mark.parametrize("before, after, flagged", [
    # The text stays and only its link is new, or repointed: that is new here.
    ({"p.qmd": "See f now.\n"}, {"p.qmd": LINKED}, True),
    ({"p.qmd": LINKED.replace("functions.html", "old.html")}, {"p.qmd": LINKED}, True),
    # A line moved as it was, or with only its spelling changed, is not.
    ({"p.qmd": "colour " + LINKED}, {"p.qmd": "color " + LINKED}, False),
    ({"p.qmd": LINKED, "q.qmd": "Q.\n"}, {"p.qmd": "P.\n", "q.qmd": "Q.\n" + LINKED}, False),
    # Nor is an old link beside a new line.
    ({"p.qmd": LINKED}, {"p.qmd": LINKED + "More.\n"}, False),
])
def test_what_counts_as_an_added_link(tmp_path, before, after, flagged):
    result = run(tmp_path, before, after, CCSL_FAIL="true")
    assert "Examined" in result.stdout, result.stdout + result.stderr
    assert (result.returncode == 1) == flagged


@pytest.mark.parametrize("line, ident", [
    ("[f](@mcs:def-gone)", "def-gone"),
    ("[f](@mcs:some-gone-heading)", "some-gone-heading"),
    ("By @mcs:def-gone.", "def-gone"),
    ("See [Def. @mcs:thm-gone; -@mcs:def-function, p. 4].", "thm-gone"),
])
def test_a_short_link_to_an_id_the_site_lacks(site, line, ident):
    found, _ = ccsl.scan_file([line], None, "page.qmd")
    assert [(f.site, f.ident, f.holders) for f in found] == [("mcs", ident, [])]
    assert "No lab site has it" in ccsl.format_message(found[0])


def test_a_missing_id_on_other_sites_names_them(site):
    lines = ["[f](@mcs:def-moved) and @mcs:def-both"]
    moved, both = ccsl.scan_file(lines, None, "page.qmd")[0]
    assert "write @mds:def-moved." in ccsl.format_message(moved)
    assert "the one you mean, @mds:def-both and @pds:def-both." in ccsl.format_message(both)


@pytest.mark.parametrize("line", [
    "[f](@mcs:def-function), @mcs:def-function, and [-@mcs:def-listed].",
    "[f](@mcs:a-heading)",
    "[@mcs:some-gone-heading]",       # a citation key, not a Quarto label
    "[f](@none:def-gone)",            # the prefix names no site with an index
    "[f](@down:def-gone)",            # the index could not be read
    "[f](@lds:def-new)",              # its own site, which may add it now
    "me@mcs:def-gone",                # part of a longer word
    "`@mcs:def-gone`",
    "[f](@mcs:def-gone) <!-- check-cross-site-links: allow: mcs#1 adds it -->",
])
def test_short_links_that_pass(site, line):
    assert ccsl.scan_file([line], None, "page.qmd")[0] == []


def test_other_sites_are_read_only_for_a_missing_id(site, fresh):
    ccsl.scan_file(["[f](@mcs:def-function)"], None, "page.qmd")
    assert fresh == ["mcs"]
    ccsl.scan_file(["[f](@mcs:def-gone) and [g](@mcs:def-gone-too)"], None, "page.qmd")
    assert sorted(fresh) == sorted({"mcs", *ccsl.OTHER_SITES})  # each site once
