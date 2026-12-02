"""Unit tests for check-common/diffscope.py (gha#1856)."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import diffscope  # noqa: E402


DIFF = """\
diff --git a/a.qmd b/a.qmd
--- a/a.qmd
+++ b/a.qmd
@@ -2 +2,2 @@
-old text
+new text
+++ not a header
"""


def test_parse_diff_reads_added_lines_and_deleted_texts():
    added, deleted = diffscope.parse_diff(DIFF)
    assert added == {"a.qmd": {2: "new text", 3: "++ not a header"}}
    assert deleted == {"old text"}


def test_a_deleted_file_adds_nothing():
    diff = "--- a/gone.qmd\n+++ /dev/null\n@@ -1 +0,0 @@\n-bye\n"
    added, deleted = diffscope.parse_diff(diff)
    assert added == {}
    assert deleted == {"bye"}


def test_parse_renames_keeps_only_renames():
    status = "R100\told.qmd\tnew.qmd\nM\tother.qmd\n"
    assert diffscope.parse_renames(status) == [("old.qmd", "new.qmd")]


def test_an_include_that_follows_a_rename_is_moved():
    deleted = {"{{< include _old.qmd >}}"}
    renames = [("ch/_old.qmd", "ch/_new.qmd")]
    assert diffscope.is_repointed_include("{{< include _new.qmd >}}", deleted, renames)
    assert not diffscope.is_repointed_include("{{< include _other.qmd >}}", deleted, renames)


def test_an_include_needs_a_matching_deleted_line():
    renames = [("ch/_old.qmd", "ch/_new.qmd")]
    assert not diffscope.is_repointed_include("{{< include _new.qmd >}}", set(), renames)


def test_an_include_rooted_with_a_slash_is_moved():
    deleted = {"{{< include mds/_subfiles/a/_x.qmd >}}"}
    assert diffscope.is_repointed_include(
        "{{< include /mds/_subfiles/a/_x.qmd >}}", deleted, [])
    assert diffscope.is_repointed_include(
        "{{< include mds/_subfiles/a/_x.qmd >}}",
        {"{{< include /mds/_subfiles/a/_x.qmd >}}"}, [])
    assert not diffscope.is_repointed_include(
        "{{< include /mds/_subfiles/a/_y.qmd >}}", deleted, [])
    assert not diffscope.is_repointed_include(
        "{{< include /mds/_subfiles/a/_x.qmd >}}", set(), [])


def test_globs_and_bare_directories_ignore_paths():
    ignores = diffscope.compile_ignores(["vendor", "**/*.md"])
    assert diffscope.ignored("vendor/x.qmd", ignores)
    assert diffscope.ignored("docs/deep/a.md", ignores)
    assert diffscope.ignored("a.md", ignores)
    assert not diffscope.ignored("vendors/x.qmd", ignores)
    assert not diffscope.ignored("a.qmd", ignores)


def test_split_list_takes_commas_and_newlines():
    assert diffscope.split_list(" a, b\n\nc ,") == ["a", "b", "c"]


def test_env_flag(monkeypatch):
    monkeypatch.delenv("DS_FLAG", raising=False)
    assert diffscope.env_flag("DS_FLAG", True) is True
    monkeypatch.setenv("DS_FLAG", " Yes ")
    assert diffscope.env_flag("DS_FLAG", False) is True
    monkeypatch.setenv("DS_FLAG", "false")
    assert diffscope.env_flag("DS_FLAG", True) is False


def test_read_lines(tmp_path):
    page = tmp_path / "p.qmd"
    page.write_text("one\ntwo\n", encoding="utf-8")
    assert diffscope.read_lines(str(page)) == ["one", "two"]
    assert diffscope.read_lines(str(tmp_path / "missing.qmd")) is None


def test_run_git_returns_none_on_failure(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    assert diffscope.run_git(["rev-parse", "--is-inside-work-tree"]) == "true\n"
    assert diffscope.run_git(["rev-parse", "no-such-ref"]) is None


def test_unquote_git_path():
    assert diffscope.unquote_git_path('"b/ch/q\\"u.qmd"') == 'b/ch/q"u.qmd'
    assert diffscope.unquote_git_path('"b/a\\\\b\\tc.qmd"') == "b/a\\b\tc.qmd"
    assert diffscope.unquote_git_path('"b/\\303\\251.qmd"') == "b/\u00e9.qmd"
    assert diffscope.unquote_git_path("b/plain.qmd") == "b/plain.qmd"


def _two_file_commit(root):
    def git(*args):
        subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.invalid",  # phi-allow
                        "-c", "user.name=t", *args], check=True)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "init")
    (root / "b").mkdir()
    (root / "b" / 'q"u.qmd').write_text("x\n")
    (root / "b" / "plain.qmd").write_text("y\n")
    git("add", "-A")
    git("commit", "-q", "-m", "add")


def test_parse_diff_reads_quoted_paths_from_git(tmp_path, monkeypatch):
    _two_file_commit(tmp_path)
    monkeypatch.chdir(tmp_path)
    added, _ = diffscope.parse_diff(diffscope.run_git(["diff", "-U0", "HEAD~1"]))
    assert sorted(added) == ["b/plain.qmd", 'b/q"u.qmd']


def test_run_git_ignores_prefix_settings(tmp_path, monkeypatch):
    _two_file_commit(tmp_path)
    monkeypatch.chdir(tmp_path)
    for setting in ("'diff.mnemonicPrefix=true'", "'diff.noprefix=true'"):
        monkeypatch.setenv("GIT_CONFIG_PARAMETERS", setting)
        added, _ = diffscope.parse_diff(diffscope.run_git(["diff", "-U0", "HEAD~1"]))
        assert sorted(added) == ["b/plain.qmd", 'b/q"u.qmd'], setting


def test_parse_renames_reads_quoted_paths_from_git(tmp_path, monkeypatch):
    _two_file_commit(tmp_path)
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "mv", 'b/q"u.qmd', 'b/r"e.qmd'], check=True)
    status = diffscope.run_git(["diff", "--name-status", "-M", "--cached", "HEAD"])
    assert diffscope.parse_renames(status) == [('b/q"u.qmd', 'b/r"e.qmd')]


def test_git_paths_lists_quoted_names_unquoted(tmp_path, monkeypatch):
    # A plain ls-files prints "b/q\"u.qmd" even under core.quotepath=false (gha#1923).
    _two_file_commit(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert diffscope.git_paths(["ls-files", "--", "*.qmd"]) == ["b/plain.qmd", 'b/q"u.qmd']
    assert sorted(diffscope.git_paths(["diff", "--name-only", "HEAD~1", "HEAD"])) == [
        "b/plain.qmd", 'b/q"u.qmd']


def test_git_paths_is_none_when_git_fails(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert diffscope.git_paths(["ls-files"]) is None


def test_git_paths_of_an_empty_listing_is_empty(tmp_path, monkeypatch):
    _two_file_commit(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert diffscope.git_paths(["ls-files", "--", "*.nothing"]) == []


LINK_DIFF = """\
diff --git a/a.qmd b/a.qmd
--- a/a.qmd
+++ b/a.qmd
@@ -1,4 +1,4 @@
-See the [hyperplane](old.qmd#def-hyperplane) here.
-A point lies in it.
-Plot ![a figure](old.png) now.
-Words that change.
+See the [hyperplane](new.qmd#def-hyperplane) here.
+A [point](vectors.qmd#def-point) lies in it.
+Plot ![a figure](new.png) now.
+Words that changed.
"""


def test_a_line_whose_only_change_is_its_links_is_moved():
    added, deleted = diffscope.parse_diff(LINK_DIFF)
    lines = added["a.qmd"]
    assert lines[1] in deleted  # retargeted link (gha#2133)
    assert lines[2] in deleted  # existing word wrapped in a link
    assert lines[3] not in deleted  # an image change is content
    assert lines[4] not in deleted  # changed prose is new


def test_link_free_forms_stay_out_of_the_deleted_set_itself():
    _, deleted = diffscope.parse_diff(LINK_DIFF)
    assert "See the hyperplane here." not in set(deleted)
    assert len(set(deleted)) == 4


@pytest.mark.parametrize(
    "old, new",
    [
        # balanced parentheses in the destination
        (
            "[closure](https://en.wikipedia.org/wiki/Closure_(topology)) x",
            "[closure](c.qmd#def-c) x",
        ),
        # a single-quoted title
        ("[term](a.qmd 'title') x", "[term](b.qmd 'title') x"),
        # a parenthesized title
        ("[term](a.qmd (title)) x", "[term](b.qmd (title)) x"),
        # a linked image whose link target moves
        ("[![alt](img.png)](a.qmd#id)", "[![alt](img.png)](b.qmd#id)"),
        # two links on one line
        ("See [a](x.qmd) and [b](y.qmd).", "See [a](z.qmd) and [b](w.qmd)."),
        # a link unwrapped back to plain prose
        ("See [x](a.qmd) y.", "See x y."),
    ],
)
def test_link_forms_that_only_relink_are_moved(old, new):
    deleted = diffscope.DeletedTexts()
    deleted.add(old)
    assert new in deleted


def test_a_linked_image_with_a_new_image_is_not_moved():
    deleted = diffscope.DeletedTexts({"[![alt](a.png)](p.qmd)"})
    assert "[![alt](b.png)](p.qmd)" not in deleted


def test_in_place_union_indexes_the_link_free_forms():
    deleted = diffscope.DeletedTexts()
    deleted |= {"See [x](a.qmd) y."}
    assert isinstance(deleted, diffscope.DeletedTexts)
    assert "See [x](b.qmd) y." in deleted


def test_spelling_only_lines_ignores_link_only_changes():
    assert diffscope.spelling_only_lines(LINK_DIFF) == {"a.qmd": set()}


@pytest.mark.parametrize("old,new", [
    (r"$$\E[Y \mid X = x]$$", r"$$\condE{Y}{X = x}$$"),
    (r"$\Pr(A \mid B)$", r"$\condPr{A}{B}$"),
    (r"$\{x \mid x > 0\}$", r"$\setbuild{x}{x > 0}$"),
    (r"$f(y \mid x)$", r"$f(y \given x)$"),
])
def test_a_mid_rewrite_reads_as_moved(old, new):
    deleted = diffscope.DeletedTexts()
    deleted.add(old)
    assert new in deleted


def test_a_mid_rewrite_with_changed_content_is_not_moved():
    deleted = diffscope.DeletedTexts()
    deleted.add(r"$\E[Y \mid X = x]$")
    assert r"$\condE{Z}{X = x}$" not in deleted
    assert r"$\E[Y] + 1$" not in deleted


@pytest.mark.parametrize("new", [
    r"$\condVar{Y}{X = x}$",
    r"$\Pr(Y \given X = x)$",
])
def test_a_mid_rewrite_that_changes_the_operator_is_not_moved(new):
    deleted = diffscope.DeletedTexts()
    deleted.add(r"$\E[Y \mid X = x]$")
    assert new not in deleted
