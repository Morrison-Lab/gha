"""Unit tests for check-common/diffscope.py (gha#1856)."""

import json
import os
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


def run_flag(name, value, actions=""):
    """The stderr of a run that reads one flag twice and then ends."""
    code = f"import diffscope; [diffscope.env_flag({name!r}, False) for _ in range(2)]"
    env = {**os.environ, name: value, "GITHUB_ACTIONS": actions,
           "PYTHONPATH": str(Path(diffscope.__file__).parent)}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          encoding="utf-8", check=True)
    assert done.stdout == ""
    return done.stderr


def test_whole_tree_run_reminds_once():
    assert run_flag("DS_WHOLE_TREE", "true") == diffscope.SWEEP_REMINDER + "\n"


def test_no_reminder_without_whole_tree():
    assert run_flag("DS_WHOLE_TREE", "false") == ""
    assert run_flag("DS_FAIL", "true") == ""


def test_no_reminder_in_a_workflow():
    assert run_flag("DS_WHOLE_TREE", "true", actions="true") == ""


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


@pytest.mark.parametrize("old, new, moved", [
    ("  A list item's line.", "A list item's line.", True),
    ("    See [x](a.qmd) y.", "  See [x](b.qmd) y.", True),
    # An indented line can nest a list or a div that stood alone.
    ("- An item.", "  - An item.", False),
    ("  - An item.", "\t- An item.", False),
    ("  A line.", "Another line.", False),
])
def test_a_line_that_only_lost_indentation_is_moved(old, new, moved):
    assert (new in diffscope.DeletedTexts({old})) == moved


@pytest.mark.parametrize("copies", [["    x", "x"], ["x", "    x"]])
def test_the_deepest_copy_of_a_deleted_line_decides(copies):
    deleted = diffscope.DeletedTexts()
    for text in copies:
        deleted.add(text)
    assert "  x" in deleted
    assert "      x" not in deleted


def test_a_linked_image_with_a_new_image_is_not_moved():
    deleted = diffscope.DeletedTexts({"[![alt](a.png)](p.qmd)"})
    assert "[![alt](b.png)](p.qmd)" not in deleted


def test_in_place_union_indexes_the_link_free_forms():
    deleted = diffscope.DeletedTexts()
    deleted |= {"See [x](a.qmd) y."}
    assert isinstance(deleted, diffscope.DeletedTexts)
    assert "See [x](b.qmd) y." in deleted


def test_deleted_by_file_keeps_each_file_and_every_copy():
    diff = ("--- a/old.qmd\n+++ b/new.qmd\n@@ -1,3 +1 @@\n-x\n-x\n--- y\n+z\n"
            "--- /dev/null\n+++ b/made.qmd\n@@ -0,0 +1 @@\n+w\n"
            "--- a/dropped.qmd\n+++ /dev/null\n@@ -1 +0,0 @@\n-v\n")
    assert diffscope.deleted_by_file(diff) == [
        ("old.qmd", "new.qmd", ["x", "x", "-- y"]),
        (None, "made.qmd", []),
        ("dropped.qmd", None, ["v"])]


def test_spelling_only_lines_ignores_link_only_changes():
    assert diffscope.spelling_only_lines(LINK_DIFF) == {"a.qmd": set()}


def test_drop_ignored(monkeypatch):
    wanted = {"a.qmd": {1}, "reports/b.qmd": {2}, "x/outtakes/c.qmd": None}
    monkeypatch.delenv("X_IGNORE", raising=False)
    assert diffscope.drop_ignored(wanted, "X_IGNORE") == wanted
    monkeypatch.setenv("X_IGNORE", "reports, **/outtakes/**")
    assert diffscope.drop_ignored(wanted, "X_IGNORE") == {"a.qmd": {1}}
    assert diffscope.drop_ignored(None, "X_IGNORE") is None


@pytest.fixture
def merge_ref(tmp_path, monkeypatch):
    """A checkout of a pull request's merge ref whose event has a stale base."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]  # phi-allow
        return subprocess.run(["git", "-C", str(repo), *identity, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(name):
        (repo / name).write_text(name, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", name)
        return git("rev-parse", "HEAD")

    git("init", "-q", "-b", "main")
    stale = commit("one.md")
    git("checkout", "-q", "-b", "pr")
    head = commit("pr.md")
    git("checkout", "-q", "main")
    tip = commit("two.md")
    git("merge", "-q", "--no-ff", "-m", "merge", "pr")
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"base": {"sha": stale}, "head": {"sha": head}}}),
                     encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.chdir(repo)
    return git, stale, tip


def test_current_base_swaps_the_events_base_for_the_first_parent(merge_ref):
    _, stale, tip = merge_ref
    assert diffscope.current_base(stale) == tip


@pytest.mark.parametrize("ref", ["", "all", "HEAD^1", "main~1"])
def test_current_base_keeps_any_other_ref(merge_ref, ref):
    assert diffscope.current_base(ref) == ref


def test_current_base_keeps_the_ref_off_the_merge_ref(merge_ref):
    git, stale, _ = merge_ref
    git("checkout", "-q", "pr")
    assert diffscope.current_base(stale) == stale


@pytest.mark.parametrize("event", ["", "{}", "[]", "not json"])
def test_current_base_keeps_the_ref_outside_a_pull_request(merge_ref, tmp_path, monkeypatch, event):
    path = tmp_path / "other.json"
    path.write_text(event, encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    assert diffscope.current_base(merge_ref[1]) == merge_ref[1]
    monkeypatch.delenv("GITHUB_EVENT_PATH")
    assert diffscope.current_base(merge_ref[1]) == merge_ref[1]


@pytest.mark.parametrize("script, reads", [
    ("check-typos/check-typos.py", 'current_base(os.environ.get("TYPOS_BASE_REF"'),
    ("check-informal-definitions/check-informal-definitions.py", "current_base(args.base_ref"),
])
def test_each_check_whose_callers_pass_the_events_base_uses_current_base(script, reads):
    root = Path(__file__).resolve().parents[2]
    assert reads in (root / script).read_text(encoding="utf-8")
