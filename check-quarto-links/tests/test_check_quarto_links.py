"""Unit tests for check-quarto-links.

The fixtures are throwaway git repositories built in ``tmp_path`` per case,
never committed, so no other selftest job's repo-wide scan sweeps up a dead
link on purpose.

The cases worth keeping if this is ever trimmed are the NEGATIVE ones,
because each pins a decision that is silent when reversed:

  * a link inside a fenced code block, a code span or an HTML comment is not
    a link
  * a subfile's link is resolved from the page that includes it, and a
    `_`-prefixed file nothing includes is skipped rather than resolved from
    its own directory
  * an escaped include (``{{</* include */>}}``) includes nothing
  * `fail: yes` still blocks (fail-closed)

check-quarto-links.py is not an importable module name (the hyphen), so it
is loaded by path, the same pattern check-new-line-breaks/tests uses.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
_MOD_PATH = _HERE.parent / "check-quarto-links.py"
_ACTION_YML = _HERE.parent / "action.yml"
_WORKFLOW_YML = _HERE.parent.parent / ".github" / "workflows" / "check-quarto-links.yml"
_spec = importlib.util.spec_from_file_location("check_quarto_links", _MOD_PATH)
assert _spec is not None and _spec.loader is not None
ql = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ql)


def _repo(tmp_path: Path, files: dict) -> Path:
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def _findings(tmp_path, monkeypatch, files, exts=".qmd, .md, .Rmd, .ipynb", partials=(), externals=(), fragments=False):
    _repo(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    tracked = ql.tracked_files(ql.DEFAULT_GLOBS.split(), [])
    return [
        (f.path, f.line, f.target)
        for f in ql.find_dead_links(
            Path("."), tracked, ql.parse_extensions(exts),
            check_fragments=fragments,
            partials=ql.diffscope.compile_ignores(partials),
            externals=ql.diffscope.compile_ignores(externals))
    ]


def test_dead_link_is_flagged_with_its_line(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": "# A\n\nSee [B](b.qmd) and [gone](old-name.qmd).\n",
        "b.qmd": "# B\n",
    })
    assert got == [("a.qmd", 3, "old-name.qmd")]


def test_link_split_across_lines_reports_the_target_line(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": "# A\n\nSee [the old\nname](old.qmd#sec) here.\n",
    })
    assert got == [("a.qmd", 4, "old.qmd#sec")]


def test_code_and_comments_are_not_links(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "# A\n\n"
            "```markdown\n[x](gone1.qmd)\n```\n\n"
            "~~~~\n[x](gone2.qmd)\n~~~~\n\n"
            "Inline `[x](gone3.qmd)` span.\n\n"
            "<!-- [x](gone4.qmd) -->\n"
            "<!--\n[x](gone5.qmd)\n-->\n"
            "Real [x](gone6.qmd).\n"
        ),
    })
    assert got == [("a.qmd", 17, "gone6.qmd")]


def test_a_shorter_fence_does_not_close_a_longer_one(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": "````\n```\n[x](inside.qmd)\n```\n````\n[x](outside.qmd)\n",
    })
    assert got == [("a.qmd", 6, "outside.qmd")]


def test_urls_anchors_and_other_file_types_are_not_checked(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "[u](https://example.org/x.qmd) [m](mailto:a@example.org) "  # phi-allow
            "[h](#sec) [p](//cdn.example.org/x.md) ![i](missing.png) "
            "[s]({{< meta page >}}.qmd) [d](folder/)\n"
        ),
    })
    assert got == []


def test_reference_definitions_html_and_percent_encoding(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "[ref]: gone-ref.qmd\n"
            "[^1]: A footnote, not a link to.qmd\n"
            '<a href="gone-html.qmd">x</a>\n'
            "[ok](my%20page.qmd) [angle](<my page.qmd>)\n"
        ),
        "my page.qmd": "# p\n",
    })
    assert got == [("a.qmd", 1, "gone-ref.qmd"), ("a.qmd", 3, "gone-html.qmd")]


def test_subfile_links_resolve_from_the_including_page(tmp_path, monkeypatch):
    # The layout Morrison-Lab/mln uses: chapters include
    # _subfiles/<chapter>/_x.qmd, whose links are written relative to the
    # chapter, not to the subfile.
    got = _findings(tmp_path, monkeypatch, {
        "chapters/a.qmd": "{{< include _subfiles/a/_x.qmd >}}\n",
        "chapters/b.qmd": "# B\n",
        "chapters/_subfiles/a/_x.qmd": "See [B](b.qmd) and [gone](gone.qmd).\n",
    })
    assert got == [("chapters/_subfiles/a/_x.qmd", 1, "gone.qmd")]


def test_nested_includes_resolve_from_every_ancestor(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "chapters/a.qmd": "{{< include _sub/_outer.qmd >}}\n",
        "chapters/_sub/_outer.qmd": "{{< include _inner.qmd >}}\n",
        "chapters/_sub/_inner.qmd": "[B](b.qmd)\n",
        "chapters/b.qmd": "# B\n",
    })
    assert got == []


def test_nested_include_links_resolve_from_the_top_level_page_only(tmp_path, monkeypatch):
    # Quarto resolves everything an included file contains from the
    # top-level page's directory, so a target that exists only beside the
    # intermediate subfile is still dead.
    got = _findings(tmp_path, monkeypatch, {
        "chapters/a.qmd": "{{< include _sub/_outer.qmd >}}\n",
        "chapters/_sub/_outer.qmd": "{{< include _sub/_inner.qmd >}}\n",
        "chapters/_sub/_inner.qmd": "[B](b.qmd)\n",
        "chapters/_sub/b.qmd": "# only beside the subfiles\n",
    })
    assert got == [("chapters/_sub/_inner.qmd", 1, "b.qmd")]


def test_a_subfile_must_resolve_from_every_page_that_includes_it(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a/page.qmd": "{{< include ../_shared/_x.qmd >}}\n",
        "b/page.qmd": "{{< include ../_shared/_x.qmd >}}\n",
        "_shared/_x.qmd": "[sibling](sibling.qmd)\n",
        "a/sibling.qmd": "# only under a/\n",
    })
    assert got == [("_shared/_x.qmd", 1, "sibling.qmd")]


_UNPREFIXED = {
    "chapters/page.qmd": "{{< include page/part.qmd >}}\n",
    "chapters/page/part.qmd": "[other](other.qmd)\n",
    "chapters/other.qmd": "# other\n",
}


def test_unprefixed_subfile_also_resolves_from_its_own_directory(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, _UNPREFIXED)
    assert got == [("chapters/page/part.qmd", 1, "other.qmd")]


def test_partial_globs_resolve_an_unprefixed_subfile_from_the_including_page(tmp_path, monkeypatch):
    # Without the glob the same link is the false positive above.
    got = _findings(tmp_path, monkeypatch, _UNPREFIXED, partials=["chapters/*/**"])
    assert got == []


def test_a_partial_glob_does_not_hide_a_genuinely_dead_link(tmp_path, monkeypatch):
    texts = dict(_UNPREFIXED)
    texts["chapters/page/part.qmd"] = "[gone](gone.qmd)\n"
    got = _findings(tmp_path, monkeypatch, texts, partials=["chapters/*/**"])
    assert got == [("chapters/page/part.qmd", 1, "gone.qmd")]


# Both live psw links that prompted gha#2950.
_NEVER_BUILT = {
    "chapters/note-units.qmd": "{{< include note-units/finish-units.qmd >}}\n",
    "chapters/note-units/finish-units.qmd": "[one](notation/one-operation-per-step.qmd#sec-one)\n",
    "chapters/defining-terms.qmd": "[macros](notation/shared-macros.qmd)\n",
    "chapters/notation.qmd": (
        "{{< include notation/one-operation-per-step.qmd >}}\n\n{{< include notation/shared-macros.qmd >}}\n"),
    "chapters/notation/one-operation-per-step.qmd": "# One {#sec-one}\n",
    "chapters/notation/shared-macros.qmd": "# Macros\n",
}


def test_a_link_to_a_partial_glob_match_is_flagged(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, _NEVER_BUILT, partials=["chapters/*/**"])
    assert sorted(got) == [
        ("chapters/defining-terms.qmd", 1, "notation/shared-macros.qmd"),
        ("chapters/note-units/finish-units.qmd", 1, "notation/one-operation-per-step.qmd#sec-one"),
    ]


def test_main_names_the_pages_that_include_a_never_built_target(tmp_path, monkeypatch, capsys):
    files = {f"p{n}.qmd": "{{< include _x.qmd >}}\n" for n in range(5)}
    files.update({"a.qmd": "[x](_x.qmd)\n\n[o](_orphan.qmd)\n", "_x.qmd": "x\n", "_orphan.qmd": "o\n"})
    _repo(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    assert ql.main() == 1
    out = capsys.readouterr().out
    assert out.count("title=Link to a page that is never built::") == 2
    assert "Link the page that includes it: p0.qmd, p1.qmd, p2.qmd (and 2 more)." in out
    assert "No page includes it" in out


@pytest.mark.parametrize("files, externals", [
    # GitHub opens the file itself from a README.
    ({"README.md": "[x](_x.qmd)\n", "_x.qmd": "x\n"}, []),
    # A filter repoints the target.
    ({"a.qmd": "[x](_x.qmd)\n", "_x.qmd": "x\n"}, ["_x.qmd"]),
    # An outtake that no page includes is not built, so its links are not read.
    ({"_old.qmd": "[x](_x.qmd)\n", "_x.qmd": "x\n"}, []),
    # A built page in a plain directory.
    ({"a.qmd": "[x](sub/x.qmd)\n", "sub/x.qmd": "x\n"}, []),
])
def test_what_is_not_a_link_to_a_never_built_page(tmp_path, monkeypatch, files, externals):
    assert _findings(tmp_path, monkeypatch, files, externals=externals) == []


def test_a_never_built_target_from_two_pages_is_reported_once(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": "{{< include _s/_l.qmd >}}\n",
        "b/b.qmd": "{{< include ../_s/_l.qmd >}}\n",
        "_s/_l.qmd": "[x](/_x.qmd)\n",
        "_x.qmd": "x\n",
    })
    assert got == [("_s/_l.qmd", 1, "/_x.qmd")]


_EXTERNAL = {
    "chapters/page.qmd": "[a](algebra.qmd#def-x) and [b](../linear-algebra.qmd#def-y)\n",
}


def test_a_missing_page_is_reported_without_external_targets(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, _EXTERNAL)
    assert [t for _, _, t in got] == ["algebra.qmd#def-x", "../linear-algebra.qmd#def-y"]


def test_external_targets_skip_a_missing_page_a_filter_repoints(tmp_path, monkeypatch):
    # `../` and `./` are stripped before matching, so one glob covers both spellings.
    got = _findings(tmp_path, monkeypatch, _EXTERNAL,
                    externals=["algebra.qmd", "linear-algebra.qmd"])
    assert got == []


def test_external_targets_do_not_hide_other_dead_links(tmp_path, monkeypatch):
    texts = {"chapters/page.qmd": "[a](algebra.qmd) [g](gone.qmd)\n"}
    got = _findings(tmp_path, monkeypatch, texts, externals=["algebra.qmd"])
    assert got == [("chapters/page.qmd", 1, "gone.qmd")]


def test_an_existing_page_is_still_checked_when_it_matches_external_targets(tmp_path, monkeypatch):
    # The skip applies only to a page that is absent; a local page keeps its anchor check.
    texts = {
        "chapters/page.qmd": "[a](algebra.qmd#nope)\n",
        "chapters/algebra.qmd": "# Algebra {#sec-algebra}\n",
    }
    got = _findings(tmp_path, monkeypatch, texts, externals=["algebra.qmd"], fragments=True)
    assert got == [("chapters/page.qmd", 1, "algebra.qmd#nope")]


def test_quoted_include_path_with_a_space(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "chapters/a.qmd": '{{< include "_sub/my part.qmd" >}}\n',
        "chapters/_sub/my part.qmd": "[gone](gone.qmd)\n",
    })
    assert got == [("chapters/_sub/my part.qmd", 1, "gone.qmd")]


def test_indented_code_block_is_not_prose_but_a_list_continuation_is(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "Some text.\n"
            "\n"
            "    Example: [x](in-code.qmd)\n"
            "\n"
            "    still code [y](in-code-too.qmd)\n"
            "More text.\n"
            "\n"
            "- A list item.\n"
            "\n"
            "    A continuation paragraph [z](in-list.qmd).\n"
        ),
    })
    assert got == [("a.qmd", 10, "in-list.qmd")]


def test_escaped_brackets_and_blockquoted_code_are_not_links(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "\\[not a link\\](gone1.qmd)\n"
            "> Example:\n"
            "> ```markdown\n"
            "> [x](gone2.qmd)\n"
            "> ```\n"
            "[a link ending in an escaped backslash\\\\](gone3.qmd)\n"
            "> A quoted [real link](gone4.qmd).\n"
        ),
    })
    assert got == [("a.qmd", 6, "gone3.qmd"), ("a.qmd", 7, "gone4.qmd")]


def test_unincluded_partial_is_skipped_and_escaped_include_includes_nothing(tmp_path, monkeypatch):
    # An outtake kept for reuse: its include is escaped and commented out,
    # so Quarto never renders it and its links resolve from nowhere.
    got = _findings(tmp_path, monkeypatch, {
        "chapters/a.qmd": "<!-- {{</* include outtakes/_old.qmd */>}} -->\n",
        "chapters/outtakes/_old.qmd": "[B](b.qmd)\n",
        "chapters/b.qmd": "# B\n",
    })
    assert got == []


def test_root_relative_links_resolve_from_the_quarto_project(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "site/_quarto.yml": "project:\n  type: website\n",
        "site/about.qmd": "# About\n",
        "site/docs/page.qmd": "[a](/about.qmd) [b](/gone.qmd)\n",
    })
    assert got == [("site/docs/page.qmd", 1, "/gone.qmd")]


def test_target_extensions_limit_what_is_checked(tmp_path, monkeypatch):
    files = {"a.qmd": "[x](gone.md) [y](gone.qmd)\n"}
    got = _findings(tmp_path, monkeypatch, files, exts=".qmd")
    assert got == [("a.qmd", 1, "gone.qmd")]


def test_long_line_is_linear(tmp_path, monkeypatch):
    blob = "![](data:image/png;base64," + "A" * 2_000_000 + ")\n"
    start = time.monotonic()
    got = _findings(tmp_path, monkeypatch, {"a.qmd": blob + "[x](gone.qmd)\n"})
    assert got == [("a.qmd", 2, "gone.qmd")]
    assert time.monotonic() - start < 20


# -- the env var -> main() -> exit code path --------------------------------

def _main(tmp_path, monkeypatch, files, **env) -> int:
    _repo(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    for key in ("QL_GLOBS", "QL_TARGET_EXTENSIONS", "QL_PATHS_IGNORE", "QL_FAIL"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return ql.main()


_DEAD = {"a.qmd": "[x](gone.qmd)\n", "vendor/b.md": "[y](gone.md)\n"}


def _missing(tmp_path, monkeypatch, files, partials=()):
    repo = _repo(tmp_path, files)
    monkeypatch.chdir(repo)
    tracked = set(ql.diffscope.git_paths(["ls-files"]))
    pages = sorted(f for f in tracked if f.endswith((".qmd", ".md")))
    return [(f.path, f.line, f.target) for f in ql.find_missing_includes(Path("."), pages, tracked, partials)]


def test_an_include_of_a_missing_file_is_flagged_with_its_line(tmp_path, monkeypatch):
    files = {"index.qmd": "# A\n\n{{< include _gone.qmd >}}\n{{< include _here.qmd >}}\n", "_here.qmd": "x\n"}
    assert _missing(tmp_path, monkeypatch, files) == [("index.qmd", 3, "_gone.qmd")]


def test_a_generated_ignored_include_is_flagged_even_where_it_exists(tmp_path, monkeypatch):
    # Morrison-Lab/ai-config#4848: the page renders only where the generator has run.
    files = {"chapters/defs.qmd": "{{< include _subfiles/_list.qmd >}}\n", ".gitignore": "_list.qmd\n"}
    repo = _repo(tmp_path, files)
    (repo / "chapters" / "_subfiles").mkdir()
    (repo / "chapters" / "_subfiles" / "_list.qmd").write_text("x\n")
    monkeypatch.chdir(repo)
    found = ql.find_missing_includes(Path("."), ["chapters/defs.qmd"], {"chapters/defs.qmd", ".gitignore"})
    assert [f.target for f in found] == ["chapters/_subfiles/_list.qmd"]


def test_a_nested_include_is_followed_from_the_page(tmp_path, monkeypatch):
    files = {"ch/a.qmd": "{{< include _s/_b.qmd >}}\n", "ch/_s/_b.qmd": "{{< include _s/_c.qmd >}}\n",
             "ch/_s/_c.qmd": "{{< include _s/_gone.qmd >}}\n"}
    assert _missing(tmp_path, monkeypatch, files) == [("ch/_s/_c.qmd", 1, "ch/_s/_gone.qmd")]


@pytest.mark.parametrize("files", [
    {"a.qmd": "{{</* include _gone.qmd */>}}\n"},                      # escaped: printed, not expanded
    {"_outtake.qmd": "{{< include _gone.qmd >}}\n", "a.qmd": "x\n"},  # no page renders it
    {"a.qmd": "Write `{{< include _gone.qmd >}}` alone on a line.\n"},  # Quarto leaves it as text
    {"README.md": "{{< include _gone.qmd >}}\n"},                    # Quarto does not read it
    {"a.qmd": "{{< include macros/m.qmd >}}\n",
     ".gitmodules": '[submodule "macros"]\n\tpath = macros\n\turl = x\n'},
])
def test_what_is_not_a_missing_include(tmp_path, monkeypatch, files):
    assert _missing(tmp_path, monkeypatch, files) == []


@pytest.mark.parametrize("text, line", [
    ("```\n{{< include _gone.qmd >}}\n```\n", 2),
    ("<!--\n{{< include _gone.qmd >}}\n-->\n", 2),
])
def test_quarto_expands_an_include_in_a_fence_or_a_comment(tmp_path, monkeypatch, text, line):
    assert _missing(tmp_path, monkeypatch, {"a.qmd": text}) == [("a.qmd", line, "_gone.qmd")]


def test_an_include_through_a_symbolic_link_is_in_git(tmp_path, monkeypatch):
    # acc, lads and vcods include their own files as `acc/_subfiles/...`.
    (tmp_path / "acc").symlink_to(".")
    files = {"a.qmd": "{{< include acc/_s/_b.qmd >}}\n{{< include acc/_s/_gone.qmd >}}\n", "_s/_b.qmd": "x\n"}
    assert _missing(tmp_path, monkeypatch, files) == [("a.qmd", 2, "acc/_s/_gone.qmd")]


@pytest.mark.parametrize("fail, want", [("true", 1), ("false", 0)])
def test_main_reports_a_missing_include(tmp_path, monkeypatch, capsys, fail, want):
    assert _main(tmp_path, monkeypatch, {"a.qmd": "{{< include _gone.qmd >}}\n"}, QL_FAIL=fail) == want
    out = capsys.readouterr().out
    assert "title=Include of a file not in git::_gone.qmd" in out and "No links to missing" not in out


def test_main_fails_on_a_finding_by_default(tmp_path, monkeypatch, capsys):
    assert _main(tmp_path, monkeypatch, _DEAD) == 1
    out = capsys.readouterr().out
    assert "::error file=a.qmd,line=1," in out
    assert "Examined 2 file(s)" in out


@pytest.mark.parametrize("value,expected", [("false", 0), (" FALSE ", 0), ("yes", 1), ("true", 1)])
def test_fail_is_read_fail_closed(tmp_path, monkeypatch, value, expected):
    assert _main(tmp_path, monkeypatch, _DEAD, QL_FAIL=value) == expected


def test_paths_ignore_skips_source_files(tmp_path, monkeypatch, capsys):
    assert _main(tmp_path, monkeypatch, _DEAD, QL_PATHS_IGNORE="a.qmd, vendor") == 0
    assert "Examined 0 file(s)" in capsys.readouterr().out


def test_clean_tree_passes(tmp_path, monkeypatch):
    assert _main(tmp_path, monkeypatch, {"a.qmd": "[b](b.qmd)\n", "b.qmd": "# b\n"}) == 0


# -- defaults declared in three places must agree ---------------------------

# Parsed with a regex rather than a YAML library on purpose: the selftest job
# installs only pytest.

def _declared_default(path: Path, name: str) -> str:
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.strip() == f"{name}:":
            indent = len(line) - len(line.lstrip())
            for body in lines[i + 1:]:
                if body.strip() and len(body) - len(body.lstrip()) <= indent:
                    break
                if body.strip().startswith("default:"):
                    return body.split("default:", 1)[1].strip().strip("'")
    raise AssertionError(f"no default for {name} in {path}")


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
@pytest.mark.parametrize("name,script_default", [
    ("globs", ql.DEFAULT_GLOBS),
    ("target-extensions", ql.DEFAULT_TARGET_EXTENSIONS),
])
def test_declared_defaults_match_the_script(path, name, script_default):
    assert _declared_default(path, name) == script_default


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
def test_declared_check_fragments_default_is_off(path):
    # The script reads QL_CHECK_FRAGMENTS as off unless it is exactly "true".
    assert _declared_default(path, "check-fragments") == "false"
    assert ql.DEFAULT_CHECK_FRAGMENTS == "false"


@pytest.mark.parametrize("path", [_ACTION_YML, _WORKFLOW_YML])
def test_declared_fail_default_is_blocking(path):
    assert _declared_default(path, "fail") == "true"


def _fragment_findings(tmp_path, monkeypatch, files):
    _repo(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    tracked = ql.tracked_files(ql.DEFAULT_GLOBS.split(), [])
    return [
        (f.path, f.line, f.fragment)
        for f in ql.find_dead_links(
            Path("."), tracked, ql.parse_extensions(".qmd"), check_fragments=True)
    ]


def test_moved_anchor_is_flagged_when_fragments_are_checked(tmp_path, monkeypatch):
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "# A\n\nSee [d](b.qmd#def-x) and [ok](c.qmd#def-y).\n",
        "b.qmd": "# B\n",
        "c.qmd": "# C\n\n{{< include _c/_y.qmd >}}\n",
        "_c/_y.qmd": "::: {#def-y}\nY\n:::\n",
    })
    assert got == [("a.qmd", 3, "def-x")]


def test_page_with_asis_chunk_is_not_checked_for_fragments(tmp_path, monkeypatch):
    # A results: asis chunk writes headings at render time, so its ids are unknowable.
    # c.qmd is the control: the same link to a page without such a chunk is flagged.
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#gl-x) [2](c.qmd#gl-x)\n",
        "b.qmd": "# B\n\n```{r}\n#| results: asis\ncat('## x {#gl-x}')\n```\n",
        "c.qmd": "# C\n",
    })
    assert got == [("a.qmd", 1, "gl-x")]


def test_fragment_forms_that_define_an_id_are_accepted(tmp_path, monkeypatch):
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#my-heading) [2](b.qmd#custom) [3](b.qmd#tbl-t) [4](b.qmd#h)\n",
        "b.qmd": (
            "# My heading\n\n## Other {#custom}\n\n```{r}\n#| label: tbl-t\n```\n\n"
            '<div id="h"></div>\n'
        ),
    })
    assert got == []


def test_underscore_and_repeated_headings_define_their_ids(tmp_path, monkeypatch):
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#my_function) [2](b.qmd#examples-1) [3](b.qmd#examples-2)\n",
        "b.qmd": "## my_function\n\n## Examples\n\n## Examples\n",
    })
    assert got == [("a.qmd", 1, "examples-2")]


def test_heading_html_comment_is_left_out_of_its_id(tmp_path, monkeypatch):
    # Pandoc ids these headings plain-and-simple and two-words (gha#2852).
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#plain-and-simple) [2](b.qmd#two-words) [3](b.qmd#plain-and-simple-a-comment)\n",
        "b.qmd": "## Plain and simple <!-- a comment -->\n\n## Two <!-- x --> words\n",
    })
    assert got == [("a.qmd", 1, "plain-and-simple-a-comment")]


# Each page's headings, with the ids in Pandoc's HTML for them.
@pytest.mark.parametrize("page, ids", [
    ("# A b {#x}\n\n# A b\n\n# A b {.unnumbered}\n", {"x", "a-b", "a-b-1"}),
    ("# T {.c #x k=\"a b\"}\n\n# U {- #y}\n", {"x", "y"}),
    ("# T (note) {#x}\n\n# U <!-- c --> {#y}\n\n## V ## {#z}\n", {"x", "y", "z"}),
    ("# T {#1x}\n\n# U {#\u00e9x}\n", {"1x", "\u00e9x"}),
    # An own id is taken, so the automatic ones are numbered past it.
    ("# A {#a}\n\n# A\n", {"a", "a-1"}),
    ("# A {#a-1}\n\n# A\n\n# A\n", {"a-1", "a", "a-2"}),
    # The block belongs to the span, link, or code it follows.
    ("# [text]{#x}\n", {"x", "text"}),
    ("# [text](u){#x}\n", {"x", "text"}),
    ("# `code`{#x}\n", {"x", "code"}),
    ("# <http://a.com>{#x}\n", {"x", "httpa.com"}),
    ("# T {#x #y}\n", {"y"}),
    # blank_non_prose() blanks these headings, which are real.
    ("```a``` is code.\n\n# Real heading\n", {"real-heading"}),
    ("Use `<!--` to open.\n\n# Real heading\n\nand `-->` to close.\n", {"real-heading"}),
])
def test_page_ids_match_pandoc(tmp_path, page, ids):
    assert ql.page_ids("b.qmd", {"b.qmd": page}, tmp_path, {"b.qmd"}) == ids


# Headings with the id in Pandoc's output for each (gha#3452).
@pytest.mark.parametrize("title, auto_id", [
    ("Student--teacher training", "studentteacher-training"),
    ("You should be able to...", "you-should-be-able-to"),
    ("wait ... then", "wait-then"),
    ("The bridges of K&ouml;nigsberg", "the-bridges-of-k\u00f6nigsberg"),
    # Pandoc reads hyphens in threes, then a pair; one left over stays.
    ("A --- B", "a-b"),
    ("A ---- B", "a---b"),
    ("A ----- B", "a-b"),
    ("A - B", "a---b"),
    ("a....b", "a.b"),
    # Code, math, and escaped characters stay as typed.
    ("Use `a--b` now", "use-a--b-now"),
    ("a ``b--`c--d`` e--f", "a-b--c--d-ef"),
    ("Use `a&amp;b` now", "use-aampb-now"),
    ("$x...y$ z--w", "x...y-zw"),
    ("$$x--y$$ z--w", "x--y-zw"),
    # So does the text of a bare web or mail address.
    ("See <https://a.com/x--y> c--d", "see-httpsa.comx--y-cd"),
    ("Ask <a--b@c.org> e--f", "ask-a--bc.org-ef"),  # phi-allow (a made-up address)
    (r"a\--b", "a--b"),
    (r"a\...b", "a...b"),
    # Each `$` here is a price, and the lone backtick opens no code.
    ("x 10$ -- 20$", "x-10-20"),
    ("a $5--$6", "a-56"),
    ("a $5 -- $ b", "a-5-b"),
    ("`a--b d", "ab-d"),
    ("AT&amp;T rule", "att-rule"),
    ("a&nbsp;b", "a-b"),
    ("a &mdash; b", "a-b"),
    ("x &#8211; y &#x2013; z", "x-y-z"),
    ("a&notanentity;b", "anotanentityb"),
    ("[a--b](x--y.qmd) c", "ab-c"),
    # An id starts at the first letter, accented or not.
    ("2. \u00c9tude", "\u00e9tude"),
    ("&#246; x", "\u00f6-x"),
    ("\u00bd cup", "cup"),
    ("\u2163 kings", "kings"),
])
def test_heading_auto_id_matches_pandoc(title, auto_id):
    assert ql.heading_auto_id(title) == auto_id


@pytest.mark.parametrize("title, own_id", [
    ("T {.wide#sec-x}", "sec-x"),
    ("T {#x#y}", "y"),
    ("T {#x.b}", "x.b"),
    ('T {k="v"#x}', "x"),
])
def test_own_id_that_touches_another_attribute(title, own_id):
    assert ql.heading_own_id(title) == own_id


def test_long_run_of_classes_is_read_in_linear_time():
    # A pattern that can split this run in many ways would never finish.
    assert ql.heading_own_id("T {" + ".a" * 2000 + "!}") is None


def test_id_that_touches_the_class_of_a_div_is_defined(tmp_path):
    page = "::: {.wide#sec-x}\ntext\n:::\n"
    assert ql.page_ids("b.qmd", {"b.qmd": page}, tmp_path, {"b.qmd"}) == {"sec-x"}


def test_hash_inside_an_attribute_value_is_not_an_own_id():
    assert ql.heading_ids(['T {k="#x"}', "U {k='a #y'}", "V {k=#z}"]) == {"t", "u", "v"}


@pytest.mark.parametrize("title", ["T {#x, y}", "T {#x/y}", "T {the #1 choice}"])
def test_block_that_pandoc_reads_as_text_sets_no_id(title):
    assert ql.heading_own_id(title) is None


def test_link_to_the_automatic_id_of_a_heading_with_its_own_id_is_flagged(tmp_path, monkeypatch):
    # psw#1218 linked to #scientific-figures, which passed (gha#3451).
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#scientific-figures) [2](b.qmd#sec-scientific-figures)\n",
        "b.qmd": "{{< include _b/_figures.qmd >}}\n",
        "_b/_figures.qmd": "# Scientific figures {#sec-scientific-figures}\n",
    })
    assert got == [("a.qmd", 1, "scientific-figures")]


def test_id_in_an_attribute_block_spanning_lines_is_defined(tmp_path, monkeypatch):
    got = _fragment_findings(tmp_path, monkeypatch, {
        "a.qmd": "[1](b.qmd#fig-x) [2](b.qmd#sec-y)\n",
        "b.qmd": '![cap](x.png){#fig-x .plate\nfig-alt="long"}\n\n## Y {.unnumbered #sec-y}\n',
    })
    assert got == []


def test_fragments_are_not_checked_by_default(tmp_path, monkeypatch):
    got = _findings(tmp_path, monkeypatch, {
        "a.qmd": "[d](b.qmd#def-x)\n",
        "b.qmd": "# B\n",
    })
    assert got == []


# -- anchors on published sites (QL_SITE_URLS, gha#1034) ---------------------

_SITE = "https://lab.example/pds/"


def _site_findings(tmp_path, monkeypatch, files, pages, prefixes=(_SITE,)):
    _repo(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    tracked = ql.tracked_files(ql.DEFAULT_GLOBS.split(), [])
    fetched = []

    def fetch(url):
        fetched.append(url)
        return pages.get(url)

    found, unreadable, n = ql.find_dead_site_anchors(Path("."), tracked, prefixes, fetch)
    return [(f.path, f.line, f.fragment, f.base) for f in found], unreadable, fetched


def test_missing_anchor_on_a_listed_site_is_flagged(tmp_path, monkeypatch):
    # The lds#2509 case: the page defines def-random-variable, not def-random.
    page = _SITE + "random-variables.html"
    got, unreadable, _ = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": f"A [random]({page}#def-random) and [rv]({page}#def-random-variable).\n",
    }, {page: {"def-random-variable", "def-range"}})
    assert got == [("a.qmd", 1, "def-random", page)]
    assert unreadable == []


def test_each_page_is_fetched_once(tmp_path, monkeypatch):
    page = _SITE + "p.html"
    _, _, fetched = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": f"[1]({page}#x) [2]({page}#y)\n",
        "b.qmd": f"[3]({page}#x)\n",
    }, {page: {"x", "y"}})
    assert fetched == [page]


def test_unlisted_sites_and_links_without_fragments_are_not_fetched(tmp_path, monkeypatch):
    got, _, fetched = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": (
            "[1](https://other.example/p.html#x) [2](https://lab.example/pds/p.html)\n"
            "[3](https://lab.example/pdsx/p.html#x) [4](local.qmd#x)\n"
        ),
        "local.qmd": "# L\n",
    }, {})
    assert got == [] and fetched == []


def test_unfetchable_page_is_unchecked_not_dead(tmp_path, monkeypatch):
    page = _SITE + "gone.html"
    got, unreadable, _ = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": f"[1]({page}#x)\n",
    }, {})
    assert got == [] and unreadable == [page]


def test_site_links_in_code_and_comments_are_not_checked(tmp_path, monkeypatch):
    page = _SITE + "p.html"
    _, _, fetched = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": f"`[1]({page}#x)`\n\n<!-- [2]({page}#y) -->\n\n```\n[3]({page}#z)\n```\n",
    }, {page: set()})
    assert fetched == []


def test_encoded_fragment_and_html_href_are_checked(tmp_path, monkeypatch):
    page = _SITE + "p.html"
    got, _, _ = _site_findings(tmp_path, monkeypatch, {
        "a.qmd": f'[1]({page}#sec%2Dok) <a href="{page}#gone">2</a>\n',
    }, {page: {"sec-ok"}})
    assert got == [("a.qmd", 1, "gone", page)]


def test_fetch_page_ids_reads_ids_from_a_served_page(tmp_path):
    import http.server
    import threading

    (tmp_path / "p.html").write_text('<div id="def-x"></div><a name="old"></a><p id=\'y\'>')
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(  # noqa: E731
        *a, directory=str(tmp_path), **k)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        assert ql.fetch_page_ids(base + "p.html") == {"def-x", "old", "y"}
        assert ql.fetch_page_ids(base + "missing.html") is None
    finally:
        server.shutdown()


def test_main_reports_a_dead_site_anchor(tmp_path, monkeypatch, capsys):
    page = _SITE + "p.html"
    monkeypatch.setattr(ql, "fetch_page_ids", lambda url: {"x"})
    files = {"a.qmd": f"[1]({page}#gone)\n"}
    monkeypatch.delenv("QL_SITE_URLS", raising=False)
    assert _main(tmp_path, monkeypatch, files) == 0
    assert _main(tmp_path, monkeypatch, files, QL_SITE_URLS=_SITE) == 1
    out = capsys.readouterr().out
    assert "title=Link to a missing anchor::" in out
    assert "which the published page " + page in out
    assert "Fetched 1 page(s)" in out


def test_declared_site_urls_default_is_empty():
    root = _MOD_PATH.parent.parent
    for rel in ("check-quarto-links/action.yml", ".github/workflows/check-quarto-links.yml"):
        text = (root / rel).read_text()
        after = text.split("site-urls:", 1)[1]
        default = re.search(r"default:\s*(.*)", after).group(1).strip()
        assert default == "''", rel
