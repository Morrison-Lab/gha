"""Unit tests for check-merge-drops.

Each case builds a small throwaway git repository (``tmp_path``; nothing is
committed here) holding one conflicting merge, resolves it a particular way,
and asserts what the check reports. The three resolutions the check exists to
tell apart are:

- keeping one side of the whole file, dropping the other side's paragraph
  (reported);
- a clean hunk-by-hunk resolution keeping both sides (not reported);
- the dropped paragraph moved to another file by the merge (not reported).

check-merge-drops.py isn't an importable module name (the hyphen), so load it
by path -- same pattern as check-new-line-breaks/tests.
"""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_MOD_PATH = _DIR / "check-merge-drops.py"
_spec = importlib.util.spec_from_file_location("check_merge_drops", _MOD_PATH)
assert _spec is not None and _spec.loader is not None, f"Could not load {_MOD_PATH}"
cmd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cmd)

INTRO = "# Chapter\n\nThe opening paragraph of the chapter, shared by both sides.\n"
MAIN_PARA = (
    "Main adds a history paragraph about where this method came from,\n"
    "who first described it, and why it is still taught today.\n"
)
BRANCH_PARA = (
    "The branch adds a worked example that walks through the method\n"
    "step by step on a small data set.\n"
)
MAIN_LINE = "Main adds a history paragraph about where this method came from,"


def _git(repo: Path, *args: str, check: bool = True) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",  # phi-allow
        "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",  # phi-allow
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=check, capture_output=True, text=True
    ).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _conflicting_merge(repo: Path) -> str:
    """Branch and main each append a paragraph at the same spot; start the merge.

    Returns the base commit. Leaves the repo mid-merge on ``feature`` with
    ``chapter.qmd`` conflicted, for the caller to resolve and commit.
    """
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "chapter.qmd", INTRO)
    _write(repo, "notes.md", "# Notes\n\nNothing here yet, just a placeholder line.\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-qb", "feature")
    _write(repo, "chapter.qmd", INTRO + "\n" + BRANCH_PARA)
    _git(repo, "commit", "-qam", "branch example")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "chapter.qmd", INTRO + "\n" + MAIN_PARA)
    _git(repo, "commit", "-qam", "main history")
    _git(repo, "checkout", "-q", "feature")
    _git(repo, "merge", "-q", "main", check=False)  # conflicts, by construction
    assert "chapter.qmd" in _git(repo, "diff", "--name-only", "--diff-filter=U")
    return base


def _commit_merge(repo: Path) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "Merge main into feature")


def _find(repo: Path, base: str, **kw):
    kw.setdefault("globs", ["*.md", "*.qmd"])
    kw.setdefault("ignores", [])
    kw.setdefault("min_length", cmd._DEFAULT_MIN_LENGTH)
    result = cmd.find_drops(base, "HEAD", cwd=str(repo), **kw)
    assert result is not None
    return result


# ── the three acceptance cases ───────────────────────────────────────────────

def test_one_sided_resolution_is_reported(tmp_path):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")  # keep the branch's whole file
    _commit_merge(tmp_path)
    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert len(drops) == 1
    drop = drops[0]
    assert drop.parent_index == 2 and drop.path == "chapter.qmd"
    assert MAIN_LINE in drop.lines
    assert len(drop.lines) == 2


def test_hunk_by_hunk_resolution_is_not_reported(tmp_path):
    base = _conflicting_merge(tmp_path)
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + BRANCH_PARA + "\n" + MAIN_PARA)
    _commit_merge(tmp_path)
    drops, examined, _ = _find(tmp_path, base)
    assert examined == 1
    assert drops == []


def test_paragraph_moved_to_another_file_is_not_reported(tmp_path):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _write(tmp_path, "notes.md", "# Notes\n\n" + MAIN_PARA)
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert drops == []


# ── what else must not be reported ───────────────────────────────────────────

def test_rewrapped_paragraph_is_not_reported(tmp_path):
    base = _conflicting_merge(tmp_path)
    rewrapped = " ".join(MAIN_PARA.split()).replace(" who first", "\nwho first")
    rewrapped = rewrapped.replace("method came", "method\ncame")
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + BRANCH_PARA + "\n" + rewrapped + "\n")
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert drops == []


def test_reworded_line_is_a_near_twin_unless_similarity_is_one(tmp_path):
    base = _conflicting_merge(tmp_path)
    reworded = MAIN_PARA.replace("history paragraph", "short history note")
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + BRANCH_PARA + "\n" + reworded)
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert drops == []
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [[MAIN_LINE]]


def test_short_lines_are_skipped(tmp_path):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base, min_length=500)
    assert drops == []


def test_paths_ignore_and_globs_exclude_the_file(tmp_path):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)
    ignores = cmd.diffscope.compile_ignores(["chapter.qmd"])
    assert _find(tmp_path, base, ignores=ignores)[0] == []
    assert _find(tmp_path, base, globs=["*.md"])[0] == []


def test_non_merge_commits_are_not_examined(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "a.md", "A line long enough to be checked by the tool.\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "one")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _write(tmp_path, "a.md", "")
    _git(tmp_path, "commit", "-qam", "delete it")
    drops, examined, _ = _find(tmp_path, base)
    assert (drops, examined) == ([], 0)


# ── main(): skips, exit codes, report ────────────────────────────────────────

def test_main_warns_only_by_default_and_fails_when_asked(tmp_path, capsys, monkeypatch):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert cmd.main(["--base", base, "-C", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "::warning title=Merge dropped content::" in out
    assert MAIN_LINE in summary.read_text()
    assert cmd.main(["--base", base, "-C", str(tmp_path), "--fail"]) == 1
    assert "::error title=Merge dropped content::" in capsys.readouterr().out


def test_main_env_fail_true_blocks(tmp_path, monkeypatch):
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)
    monkeypatch.setenv("MERGE_DROPS_FAIL", "true")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert cmd.main(["--base", base, "-C", str(tmp_path)]) == 1


@pytest.mark.parametrize("base", ["", "0000000000000000000000000000000000000000"])
def test_main_skips_without_a_base(base, capsys, monkeypatch):
    monkeypatch.delenv("MERGE_DROPS_BASE_REF", raising=False)
    assert cmd.main(["--base", base]) == 0
    assert "::warning::Skipping the merge-drops check" in capsys.readouterr().out


def test_main_skips_an_unknown_base(tmp_path, capsys):
    _git(tmp_path, "init", "-q", "-b", "main")
    assert cmd.main(["--base", "no-such-ref", "-C", str(tmp_path)]) == 0
    assert "could not list merges" in capsys.readouterr().out


# ── diff parsing ─────────────────────────────────────────────────────────────

def test_added_line_starting_with_plus_plus_space_is_content_not_a_header():
    diff = (
        "diff --git a/x.md b/x.md\n"
        "--- a/x.md\n"
        "+++ b/x.md\n"
        "@@ -0,0 +1,2 @@\n"
        "+++ looks like a header but is content\n"
        "+second line\n"
    )
    assert cmd.parse_added_lines(diff) == {
        "x.md": ["++ looks like a header but is content", "second line"]
    }


def test_deleted_file_contributes_no_added_lines():
    diff = "diff --git a/x.md b/x.md\n--- a/x.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-gone\n"
    assert cmd.parse_added_lines(diff) == {}


@pytest.mark.parametrize("name", ["my notes.md", 'q"a.md'])
def test_a_name_git_marks_in_the_header_is_read_as_it_is(tmp_path, name):
    # git ends the header of a name with a space in a tab, and quotes one
    # that holds a double quotation mark (gha#2892).
    _git(tmp_path, "init", "-q")
    _write(tmp_path, name, INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    _write(tmp_path, name, INTRO + BRANCH_PARA)
    _git(tmp_path, "commit", "-qam", "add a paragraph")
    diff = cmd._git(["diff", "-U0", "HEAD~1", "HEAD"], cwd=str(tmp_path))
    assert cmd.parse_added_lines(diff) == {name: BRANCH_PARA.splitlines()}


# ── defaults agree across the script and both YAML files ─────────────────────

def _yaml_default(path: Path, name: str) -> str:
    """Read ``name``'s ``default:`` with a line scan (only pytest is installed in CI)."""
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.strip() == f"{name}:":
            indent = len(line) - len(line.lstrip())
            for follow in lines[i + 1:]:
                if follow.strip() and len(follow) - len(follow.lstrip()) <= indent:
                    break
                if follow.strip().startswith("default:"):
                    return follow.split("default:", 1)[1].strip().strip("'\"")
    raise AssertionError(f"{path}: no default for {name}")


@pytest.mark.parametrize("path", [
    _DIR / "action.yml",
    _DIR.parent / ".github" / "workflows" / "check-merge-drops.yml",
])
def test_yaml_defaults_agree_with_the_script(path):
    assert _yaml_default(path, "globs") == cmd._DEFAULT_GLOBS
    assert _yaml_default(path, "min-length") == str(cmd._DEFAULT_MIN_LENGTH)
    assert float(_yaml_default(path, "similarity")) == cmd._DEFAULT_SIMILARITY
    assert _yaml_default(path, "fail") == str(cmd._DEFAULT_FAIL).lower()


# ── findings from issue #966 ────────────────────────────────────────────────

def test_near_twin_does_not_mask_dropped_line_from_other_branch(tmp_path):
    """A line from another branch with similar wording must not hide a dropped line."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "chapter.qmd", INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    _git(tmp_path, "checkout", "-qb", "feature")
    _write(tmp_path, "chapter.qmd", INTRO + "\nBranch two adds this unique paragraph about topic two here.\n")
    _git(tmp_path, "commit", "-qam", "branch two")

    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "chapter.qmd", INTRO + "\nBranch one adds this unique paragraph about topic one here.\n")
    _git(tmp_path, "commit", "-qam", "branch one")

    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "main", check=False)
    # Resolve by keeping branch two's file, dropping branch one's addition:
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)

    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert len(drops) == 1
    assert "Branch one adds this unique paragraph about topic one here." in drops[0].lines


def _stacked_squash_merge(tmp_path, upper_rewrites: bool) -> str:
    """A lower PR is squash-merged into main; the upper branch then merges main.

    The upper branch was stacked on the lower one, so it already holds the
    lower PR's line. When ``upper_rewrites`` is true it rewrote that line, and
    the merge keeps the rewrite; otherwise it never had the line at all.
    """
    lower_line = "The rule is c of x equals the indicator of x at least the cutoff."
    upper_line = "The rule is classrulef of x equals the indicator of x at least the cutoff."
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "chapter.qmd", INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-qb", "upper")
    if upper_rewrites:
        _write(tmp_path, "chapter.qmd", INTRO + "\n" + lower_line + "\n")
        _git(tmp_path, "commit", "-qam", "lower PR")
        _write(tmp_path, "chapter.qmd", INTRO + "\n" + upper_line + "\n")
    else:
        _write(tmp_path, "chapter.qmd", INTRO + "\n" + upper_line + "\n")
    _git(tmp_path, "commit", "-qam", "upper PR")
    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + lower_line + "\n")
    _git(tmp_path, "commit", "-qam", "lower PR, squashed")
    _git(tmp_path, "checkout", "-q", "upper")
    _git(tmp_path, "merge", "-q", "main", check=False)
    _git(tmp_path, "checkout", "--ours", "chapter.qmd")
    _commit_merge(tmp_path)
    return base


def test_line_the_kept_side_already_rewrote_is_not_reported(tmp_path):
    """Main's squashed line was rewritten on the kept side's own history (lds#3828)."""
    base = _stacked_squash_merge(tmp_path, upper_rewrites=True)
    drops, examined, _ = _find(tmp_path, base, similarity=1.0)
    assert examined == 1
    assert drops == []


def test_line_the_kept_side_never_had_is_still_reported(tmp_path):
    """Control: the same merge, but the kept side never held main's line."""
    base = _stacked_squash_merge(tmp_path, upper_rewrites=False)
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [
        ["The rule is c of x equals the indicator of x at least the cutoff."]]


def _list_merge(tmp_path, main_line: str, feature_line: str) -> str:
    """Base lists two tools; main and feature each rewrite the list line."""
    head = "# Tools\n\nThe intro line of the tools page, shared by both sides.\n\n"
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "tools.md", head + "Checkers (`alpha.py`, `beta.py`, `gamma.py`),\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-qb", "feature")
    _write(tmp_path, "tools.md", head + feature_line + "\n")
    _git(tmp_path, "commit", "-qam", "feature list")
    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "tools.md", head + main_line + "\n")
    _git(tmp_path, "commit", "-qam", "main list")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "main", check=False)
    _git(tmp_path, "checkout", "--ours", "tools.md")
    _commit_merge(tmp_path)
    return base


def test_line_superseded_by_a_longer_version_is_not_reported(tmp_path):
    """Main adds one item; the feature side's line already has it plus one more."""
    base = _list_merge(
        tmp_path,
        main_line="Checkers (`alpha.py`, `beta.py`, `order.py`, `gamma.py`),",
        feature_line="Checkers (`alpha.py`, `beta.py`, `order.py`, `preview.py`, `gamma.py`),",
    )
    drops, examined, _ = _find(tmp_path, base, similarity=1.0)
    assert examined == 1
    assert drops == []


def test_kept_line_missing_a_word_of_the_dropped_line_is_reported(tmp_path):
    """The kept line lacks the item main added, so main's item was lost."""
    base = _list_merge(
        tmp_path,
        main_line="Checkers (`alpha.py`, `beta.py`, `order.py`, `gamma.py`),",
        feature_line="Checkers (`alpha.py`, `beta.py`, `preview.py`, `delta.py`, `gamma.py`),",
    )
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [["Checkers (`alpha.py`, `beta.py`, `order.py`, `gamma.py`),"]]


def _keep_feature_merge(tmp_path, base_text: str, main_text: str, feature_text: str) -> str:
    """Base, main and feature versions of one file; the merge keeps feature's."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "notes.md", base_text)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-qb", "feature")
    _write(tmp_path, "notes.md", feature_text)
    _git(tmp_path, "commit", "-qam", "feature edit")
    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "notes.md", main_text)
    _git(tmp_path, "commit", "-qam", "main edit")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "main", check=False)
    _git(tmp_path, "checkout", "--ours", "notes.md")
    _commit_merge(tmp_path)
    return base


def test_unchanged_longer_line_elsewhere_does_not_supersede(tmp_path):
    """A base line nobody touched holds the dropped words, but only by chance."""
    shared = "# Notes\n\nalpha one beta two gamma three delta four epsilon five\n\n"
    dropped = "alpha beta gamma delta epsilon"
    base = _keep_feature_merge(
        tmp_path,
        base_text=shared + "The closing line, shared by both sides.\n",
        main_text=shared + dropped + "\n\nThe closing line, shared by both sides.\n",
        feature_text=shared + "The closing line, edited on the feature side.\n",
    )
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [[dropped]]


def test_short_dropped_line_is_never_superseded(tmp_path):
    """Three words recur inside unrelated longer lines, so they are not exempt."""
    shared = "# Notes\n\nThe opening line, shared by both sides.\n"
    dropped = "alphabetical betamaxes gammarays"
    base = _keep_feature_merge(
        tmp_path,
        base_text=shared,
        main_text=shared + dropped + "\n",
        feature_text=shared + "alphabetical one betamaxes two gammarays three\n",
    )
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [[dropped]]


def test_has_superset_allows_one_contiguous_insertion():
    """The dropped words must be a prefix plus a suffix of the longer line."""
    assert cmd.has_superset("a b c d", {"a b x c d"})
    assert cmd.has_superset("a b c d", {"x y a b c d"})
    assert cmd.has_superset("a b c d", {"a b c d x y"})
    assert not cmd.has_superset("a b c d", {"a x b c y d"})  # two separate insertions
    assert not cmd.has_superset("a b c d", {"d c b a x y"})
    assert not cmd.has_superset("a b c d", {"a b c d"})  # not strictly longer


def test_has_superset_rejects_an_inserted_negation():
    """An inserted negation reverses the line, so the longer line does not cover it."""
    assert not cmd.has_superset("The check must pass here", {"The check must not pass here"})
    assert not cmd.has_superset("Run the step with the cache", {"Run the step, never with the cache"})


FILLER = [f"Unchanged filler line number {n} of the notes." for n in range(1, 9)]


def test_longer_line_in_another_hunk_does_not_supersede(tmp_path):
    """A longer line the other side added far away is not a counterpart."""
    dropped = "Checkers alpha beta gamma delta"
    top, rest = FILLER[:2], FILLER[2:]
    base = _keep_feature_merge(
        tmp_path,
        base_text="\n".join(["# Notes", *top, *rest]) + "\n",
        # Both sides retitle the page, so the merge conflicts and keeps one side.
        main_text="\n".join(["# Notes (main)", *top, dropped, *rest]) + "\n",
        feature_text="\n".join(["# Notes (feature)", *top, *rest, "Checkers alpha beta extra gamma delta"]) + "\n",
    )
    drops, _, _ = _find(tmp_path, base, similarity=1.0)
    assert [d.lines for d in drops] == [[dropped]]


def test_octopus_merge_three_parents_drops_reported(tmp_path):
    """An octopus merge attributing drops to parents 2 and 3."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "base.qmd", INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    # Parent 1: adds p1.qmd
    _git(tmp_path, "checkout", "-qb", "p1")
    _write(tmp_path, "p1.qmd", "# P1\n\nP1 adds this first paragraph here.\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "p1")
    p1 = _git(tmp_path, "rev-parse", "HEAD")

    # Parent 2: adds p2.qmd
    _git(tmp_path, "checkout", "-qb", "p2", base)
    _write(tmp_path, "p2.qmd", "# P2\n\nP2 adds this second paragraph here.\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "p2")
    p2 = _git(tmp_path, "rev-parse", "HEAD")

    # Parent 3: adds p3.qmd
    _git(tmp_path, "checkout", "-qb", "p3", base)
    _write(tmp_path, "p3.qmd", "# P3\n\nP3 adds this third paragraph here.\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "p3")
    p3 = _git(tmp_path, "rev-parse", "HEAD")

    # Create octopus merge on p1, merging p2 and p3 but discarding their files
    _git(tmp_path, "checkout", "-q", "p1")
    p1_tree = _git(tmp_path, "rev-parse", "p1^{tree}")
    merge_sha = _git(tmp_path, "commit-tree", p1_tree, "-p", p1, "-p", p2, "-p", p3, "-m", "Octopus merge")
    _git(tmp_path, "reset", "--hard", merge_sha)

    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert len(drops) == 2
    by_parent = {d.parent_index: d for d in drops}
    assert 2 in by_parent and 3 in by_parent
    assert by_parent[2].path == "p2.qmd"
    assert "P2 adds this second paragraph here." in by_parent[2].lines
    assert by_parent[3].path == "p3.qmd"
    assert "P3 adds this third paragraph here." in by_parent[3].lines


def test_paragraph_split_into_bullets_is_not_reported(tmp_path):
    """A paragraph split into a bulleted list during merge resolution is not a drop."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _write(tmp_path, "chapter.qmd", INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    _git(tmp_path, "checkout", "-qb", "feature")
    long_para = "You must check the following items: first the data, second the code, and third the output.\n"
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + long_para)
    _git(tmp_path, "commit", "-qam", "add long para")

    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "other.md", "# Other\n\nUnrelated main change.\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "main update")

    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "--no-commit", "main")
    # Resolution splits long_para into bullets in chapter.qmd inside the merge:
    bulleted = (
        "You must check the following items:\n"
        "- first the data,\n"
        "- second the code,\n"
        "- and third the output.\n"
    )
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + bulleted)
    _commit_merge(tmp_path)

    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert drops == []


HEADED = "## Residuals under a canonical link\n"


def _moved_heading_merge(repo: Path, page: str) -> str:
    """Feature adds the HEADED section; the merge moves it out to ``page``."""
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, "chapter.qmd", INTRO)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-qb", "feature")
    _write(repo, "chapter.qmd", INTRO + "\n" + HEADED)
    _git(repo, "commit", "-qam", "add section")

    _git(repo, "checkout", "-q", "main")
    _write(repo, "other.md", "# Other\n\nUnrelated main change.\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "main update")

    _git(repo, "checkout", "-q", "feature")
    _git(repo, "merge", "-q", "--no-commit", "main")
    _write(repo, "chapter.qmd", INTRO)
    _write(repo, "page.qmd", page)
    _git(repo, "add", "-A")
    _commit_merge(repo)
    return base


@pytest.mark.parametrize("marks", ["#", "##", "####"])
def test_heading_moved_to_another_level_is_not_reported(tmp_path, marks):
    """A section moved to its own page changes level, and nothing is lost (rme#1632)."""
    base = _moved_heading_merge(tmp_path, f"{marks} Residuals under a canonical link\n")
    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert drops == []


def test_heading_text_in_a_sentence_does_not_hide_a_dropped_heading(tmp_path):
    """Only a heading stands in for a heading: the same words in prose do not."""
    base = _moved_heading_merge(tmp_path, "Residuals under a canonical link sum to zero.\n")
    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 1 and unreadable == []
    assert [d.lines for d in drops] == [[HEADED.strip()]]


# ── a kept deletion (modify/delete resolved as delete) ───────────────────────

RENAME_BASE = "".join(
    f"Line {n} of the long chapter, holding enough words to compare by bytes.\n"
    for n in range(1, 11)
)


def _modify_delete_merge(repo: Path, path: str = "chapter.qmd", deleter: str = "feature",
                         base_text: str = INTRO, rename_to: str = "",
                         renamed_text: str = "") -> str:
    """One side deletes (or renames) ``path``; the other appends MAIN_PARA to it.

    ``deleter`` names the side that deletes: ``feature`` (the merge's first
    parent) or ``main`` (its second). With ``rename_to``, that side moves the
    file there and writes ``renamed_text`` into it instead of deleting it.
    Returns the base commit. Leaves the repo mid-merge on ``feature``, with
    ``path`` conflicted.
    """
    modifier = "main" if deleter == "feature" else "feature"
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, path, base_text)
    _write(repo, "notes.md", "# Notes\n\nNothing here yet, just a placeholder line.\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "branch", "feature")
    _git(repo, "checkout", "-q", deleter)
    if rename_to:
        _git(repo, "mv", path, rename_to)
        _write(repo, rename_to, renamed_text)
        _git(repo, "add", "-A")
    else:
        _git(repo, "rm", "-q", path)
    _git(repo, "commit", "-qm", "move the chapter elsewhere")
    _git(repo, "checkout", "-q", modifier)
    _write(repo, path, base_text + "\n" + MAIN_PARA)
    _git(repo, "commit", "-qam", "main history")
    _git(repo, "checkout", "-q", "feature")
    # modify/delete, by construction; a detected rename may merge cleanly instead
    _git(repo, "merge", "-q", "--no-commit", "main", check=False)
    if not rename_to:
        assert path in _git(repo, "diff", "--name-only", "--diff-filter=U")
    return base


def _drop_the_renamed_file_paragraph(repo: Path, path: str, rename_to: str,
                                     renamed_text: str) -> None:
    """Resolve as the rename alone: no ``path``, and ``rename_to`` without MAIN_PARA."""
    _git(repo, "rm", "-qf", "--ignore-unmatch", path)
    _write(repo, rename_to, renamed_text)
    _commit_merge(repo)


@pytest.mark.parametrize("path, deleter", [
    ("chapter.qmd", "feature"),  # lds#2678: the merge kept the branch's deletion
    ("chapters/_subfiles/chapter.qmd", "main"),  # main (parent 2) deletes
    ("my chapter.qmd", "feature"),  # gha#2892: the name in the diff ended in a tab
])
def test_kept_deletion_is_not_reported(tmp_path, path, deleter):
    base = _modify_delete_merge(tmp_path, path=path, deleter=deleter)
    _git(tmp_path, "rm", "-q", path)
    _commit_merge(tmp_path)
    drops, examined, unreadable = _find(tmp_path, base)
    assert (drops, examined, unreadable) == ([], 1, [])


def test_kept_modification_that_drops_the_paragraph_is_reported(tmp_path):
    # Same conflict, resolved by keeping the file but without main's paragraph.
    base = _modify_delete_merge(tmp_path)
    _write(tmp_path, "chapter.qmd", INTRO)
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert len(drops) == 1 and drops[0].path == "chapter.qmd"
    assert MAIN_LINE in drops[0].lines


def test_file_deleted_only_by_the_merge_is_reported(tmp_path):
    # Both parents still have chapter.qmd; the merge alone deletes it.
    base = _conflicting_merge(tmp_path)
    _git(tmp_path, "rm", "-qf", "chapter.qmd")
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    by_parent = {d.parent_index: d for d in drops}
    assert set(by_parent) == {1, 2}
    assert MAIN_LINE in by_parent[2].lines


def test_skip_is_per_path(tmp_path):
    # The merge keeps one file's deletion and also drops a file nobody deleted.
    base = _modify_delete_merge(tmp_path)
    _git(tmp_path, "rm", "-q", "chapter.qmd")
    _git(tmp_path, "commit", "-qm", "Merge main into feature")
    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "notes.md", "# Notes\n\n" + MAIN_PARA)
    _git(tmp_path, "commit", "-qam", "main notes")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "--no-commit", "-s", "ours", "main")
    _commit_merge(tmp_path)
    drops, examined, unreadable = _find(tmp_path, base)
    assert examined == 2 and unreadable == []
    assert [d.path for d in drops] == ["notes.md"]
    assert MAIN_LINE in drops[0].lines


def test_detected_rename_that_drops_the_paragraph_is_reported(tmp_path):
    # The branch renames the file with light edits; the merge keeps only the
    # renamed copy, without main's paragraph. A rename is not a deletion.
    renamed = RENAME_BASE.replace("Line 1 ", "Line one ")
    base = _modify_delete_merge(tmp_path, base_text=RENAME_BASE,
                                rename_to="moved.qmd", renamed_text=renamed)
    _drop_the_renamed_file_paragraph(tmp_path, "chapter.qmd", "moved.qmd", renamed)
    drops, _, _ = _find(tmp_path, base)
    assert [d.path for d in drops] == ["chapter.qmd"]
    assert MAIN_LINE in drops[0].lines


@pytest.mark.parametrize("kept_lines, reported", [(4, True), (1, False)])
def test_heavily_edited_rename(tmp_path, kept_lines, reported):
    # 4 of 10 lines kept sits below git's default 50% but above the check's
    # 30%, so the rename still pairs and the drop is reported. 1 of 10 is the
    # documented limit: it reads as a deletion, so nothing is reported.
    lines = RENAME_BASE.splitlines(keepends=True)
    renamed = "".join(lines[:kept_lines]) + "".join(
        f"Rewritten text number {n}, different from the original lines.\n"
        for n in range(10 - kept_lines)
    )
    base = _modify_delete_merge(tmp_path, base_text=RENAME_BASE,
                                rename_to="moved.qmd", renamed_text=renamed)
    _drop_the_renamed_file_paragraph(tmp_path, "chapter.qmd", "moved.qmd", renamed)
    as_deleted = _git(tmp_path, "diff", "--name-only", "--diff-filter=D", "-M", base, "HEAD^1")
    assert as_deleted == "chapter.qmd", "fixture must sit below git's default threshold"
    drops, _, _ = _find(tmp_path, base)
    assert [d.path for d in drops] == (["chapter.qmd"] if reported else [])


def test_merge_that_moves_the_file_and_drops_the_paragraph_is_reported(tmp_path):
    # main deletes chapter.qmd; the branch adds a paragraph; the merge moves
    # the branch's copy to elsewhere.qmd without that paragraph. Not a kept
    # deletion: the merge renamed the file itself.
    base = _modify_delete_merge(tmp_path, deleter="main", base_text=RENAME_BASE)
    _git(tmp_path, "rm", "-qf", "chapter.qmd")
    _write(tmp_path, "elsewhere.qmd", RENAME_BASE)
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert [(d.path, d.parent_index) for d in drops] == [("chapter.qmd", 1)]
    assert MAIN_LINE in drops[0].lines


@pytest.mark.parametrize("rename_to", ["moved.qmd", "chapter.py"])
def test_rename_delete_resolved_as_delete_is_reported(tmp_path, rename_to):
    # The documented gap: the renaming side deleted nothing, so the skip
    # does not arm, and main's paragraph is reported.
    # chapter.py is outside the globs: with them as a pathspec, git would drop
    # it before pairing renames, and the rename would read as a deletion.
    renamed = RENAME_BASE.replace("Line 1 ", "Line one ")
    base = _modify_delete_merge(tmp_path, base_text=RENAME_BASE,
                                rename_to=rename_to, renamed_text=renamed)
    _git(tmp_path, "rm", "-qf", "--ignore-unmatch", "chapter.qmd", rename_to)
    _commit_merge(tmp_path)
    drops, _, _ = _find(tmp_path, base)
    assert "chapter.qmd" in [d.path for d in drops]
    assert any(MAIN_LINE in d.lines for d in drops if d.path == "chapter.qmd")


def test_rename_limit_does_not_turn_a_rename_into_a_deletion(tmp_path):
    # With diff.renameLimit=1 and two renames, git stops pairing them unless
    # the check lifts the limit; the rename would then read as a deletion.
    renamed = RENAME_BASE.replace("Line 1 ", "Line one ")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "diff.renameLimit", "1")
    _write(tmp_path, "chapter.qmd", RENAME_BASE)
    _write(tmp_path, "other.txt", RENAME_BASE.replace("Line", "Row"))
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-qb", "feature")
    _git(tmp_path, "mv", "chapter.qmd", "moved.qmd")
    _write(tmp_path, "moved.qmd", renamed)
    _git(tmp_path, "mv", "other.txt", "other2.txt")
    _write(tmp_path, "other2.txt",
           RENAME_BASE.replace("Line", "Row").replace("Row 1 ", "Row one "))
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "move two files")
    _git(tmp_path, "checkout", "-q", "main")
    _write(tmp_path, "chapter.qmd", RENAME_BASE + "\n" + MAIN_PARA)
    _git(tmp_path, "commit", "-qam", "main history")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "--no-commit", "main", check=False)
    _drop_the_renamed_file_paragraph(tmp_path, "chapter.qmd", "moved.qmd", renamed)
    drops, _, _ = _find(tmp_path, base)
    assert [d.path for d in drops] == ["chapter.qmd"]


@pytest.mark.parametrize("path", [":chapter.qmd", ":(top)chapter.qmd", "chapter[old].qmd"])
def test_a_name_that_reads_as_a_pathspec_is_found(tmp_path, path):
    # Without --literal-pathspecs git takes a leading ":" as pathspec magic, so
    # the file would look absent from the merge and arm the skip.
    _git(tmp_path, "init", "-q")
    _write(tmp_path, path, INTRO)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    assert cmd._exists("HEAD", path, str(tmp_path)) is True
    assert cmd._exists("HEAD", "x" + path, str(tmp_path)) is False


@pytest.mark.parametrize("failing", ["exists", "deletion-list", "moved"])
def test_a_git_failure_marks_the_merge_unreadable(tmp_path, monkeypatch, failing):
    base = _modify_delete_merge(tmp_path)
    _git(tmp_path, "rm", "-q", "chapter.qmd")
    _commit_merge(tmp_path)
    real = cmd._git
    if failing == "exists":
        monkeypatch.setattr(cmd, "_exists", lambda *a, **k: None)
    else:
        flag = "--diff-filter=D" if failing == "deletion-list" else "--diff-filter=R"
        monkeypatch.setattr(cmd, "_git", lambda args, cwd=None: (
            None if flag in args else real(args, cwd=cwd)))
    drops, _, unreadable = _find(tmp_path, base)
    assert drops == [] and len(unreadable) == 1


def _remove_loose_object(repo: Path, sha: str) -> None:
    (repo / ".git" / "objects" / sha[:2] / sha[2:]).unlink()


@pytest.mark.parametrize("missing", ["blob", "tree"])
def test_an_unreadable_object_marks_the_merge_unreadable(tmp_path, missing):
    # A clone missing the merge's copy of the file read it as empty, so every
    # line either side added there was reported as dropped (Morrison-Lab/lds#3319,
    # on a cluster job whose checkout arrived incomplete, Morrison-Lab/lds#3285).
    base = _conflicting_merge(tmp_path)
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + BRANCH_PARA + "\n" + MAIN_PARA)
    _commit_merge(tmp_path)
    assert _find(tmp_path, base)[0] == []
    spec = "HEAD:chapter.qmd" if missing == "blob" else "HEAD^{tree}"
    _remove_loose_object(tmp_path, _git(tmp_path, "rev-parse", spec))
    drops, examined, unreadable = _find(tmp_path, base)
    assert drops == [] and examined == 1
    assert unreadable == [_git(tmp_path, "rev-parse", "HEAD")]


def test_a_submodule_entry_is_not_an_unreadable_blob(tmp_path):
    base = _conflicting_merge(tmp_path)
    _write(tmp_path, "chapter.qmd", INTRO + "\n" + BRANCH_PARA + "\n" + MAIN_PARA)
    _git(tmp_path, "add", "-A")
    head = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "update-index", "--add", "--cacheinfo", f"160000,{head},vendored")
    _git(tmp_path, "commit", "-qm", "Merge main into feature")
    drops, _, unreadable = _find(tmp_path, base)
    assert drops == [] and unreadable == []


# ── both sides rewrote one line, and the merge combined the edits (#2844) ────

RATIO_BASE = "  the [ratio statistic](old.qmd#def-ratio) is 8.0,"
RATIO_MAIN = "  the [ratio statistic](new.qmd#def-ratio) is 8.0,"
RATIO_FEATURE = '  the [ratio statistic](old.qmd#def-ratio) is `r sprintf("%.1f", 2 * (fit[2] - fit[1]))`,'
RATIO_BOTH = RATIO_FEATURE.replace("old.qmd", "new.qmd")


def _line_merge(repo: Path, base: str, main: str, feature: str, merged: str) -> str:
    """Each side has its own version of one line; the merge writes ``merged``."""
    head = "# Notes\n\nThe opening line, shared by both sides.\n\n"
    sha = _keep_feature_merge(repo, head + base + "\n", head + main + "\n", head + feature + "\n")
    _write(repo, "notes.md", head + merged + "\n")
    _git(repo, "commit", "-qa", "--amend", "--no-edit")
    return sha


def _dropped(repo: Path, base: str, **kw):
    return [line for drop in _find(repo, base, **kw)[0] for line in drop.lines]


def test_line_holding_both_sides_edits_is_not_reported(tmp_path):
    """Feature computes a typed number, main moves the link, the merge does both."""
    base = _line_merge(tmp_path, RATIO_BASE, RATIO_MAIN, RATIO_FEATURE, RATIO_BOTH)
    # Too different for the rewording test, so only the edit comparison can pass it.
    assert not cmd.has_near_twin(cmd.normalise(RATIO_MAIN), {cmd.normalise(RATIO_BOTH)}, 0.6)
    assert _dropped(tmp_path, base) == []


def test_line_that_lost_one_sides_edit_is_reported(tmp_path):
    """Control: the merge keeps feature's line, so main's new link is gone."""
    base = _line_merge(tmp_path, RATIO_BASE, RATIO_MAIN, RATIO_FEATURE, RATIO_FEATURE)
    assert _dropped(tmp_path, base) == [cmd.normalise(RATIO_MAIN)]


def test_word_that_only_the_merge_removed_is_reported(tmp_path):
    """Main's edit is there, but the merge dropped a word neither side touched."""
    base = _line_merge(tmp_path, RATIO_BASE, RATIO_MAIN, RATIO_FEATURE,
                       RATIO_BOTH.replace(") is ", ") "))
    assert _dropped(tmp_path, base) == [cmd.normalise(RATIO_MAIN)]


def test_line_that_only_one_side_rewrote_is_reported(tmp_path):
    """Feature left the line alone and added its own version below, so only the merge lost 8.0."""
    below = "\nThe closing line, edited on the feature side.\n" + RATIO_FEATURE
    following = "\nThe closing line, shared by both sides."
    base = _line_merge(tmp_path, RATIO_BASE + following, RATIO_MAIN + following,
                       RATIO_BASE + below, RATIO_BOTH + below)
    assert _dropped(tmp_path, base) == [cmd.normalise(RATIO_MAIN)]


@pytest.mark.parametrize("base_line, main_line, feature_line", [
    ("Retry 5 times on failure, and wait 30 seconds between calls.",
     "Retry 30 times on failure, and wait 30 seconds between calls.",
     "Retry 5 times on failure, and then `r backoff_policy(kind)` Retry 30 ms later."),
    ("Results are reported for every cohort in the study",
     "Results are reported for every cohort in the trial",
     "Results from the trial `r tag(x)` are reported for every cohort in the study `r y(x)`"),
    ("Workers may restart the queue after a crash has been logged.",
     "Workers may not restart the queue after a crash has been logged.",
     "Workers may restart the queue after a crash; you may not `r verb(queue)` it twice."),
    ("You must delete the cache; you must not delete the source files.",
     "You must delete the cache; you must delete the source files.",
     "You must delete the cache; you must not delete the source `data/` directory tree at all."),
])
def test_keeping_one_side_whole_is_reported(tmp_path, base_line, main_line, feature_line):
    """Main's new words also stand elsewhere in the kept line, but its edit is gone."""
    base = _line_merge(tmp_path, base_line, main_line, feature_line, feature_line)
    assert _dropped(tmp_path, base) == [main_line]


def test_similar_neighboring_rows_are_not_paired(tmp_path):
    """Main's first row equals the merge of the second rows, but its own edit is gone."""
    feature = ("Use fifteen entries on each screen of the report instead.\n"
               "Set the maximum to 20 items per screen.")
    main = ["Set the limit to 20 items per screen.", "Set the limit to 40 items per screen."]
    base = _line_merge(
        tmp_path, "Set the limit to 10 items per page.\nSet the limit to 20 items per page.",
        "\n".join(main), feature, feature)
    assert _dropped(tmp_path, base) == main


def test_line_lost_in_one_of_two_places_is_reported(tmp_path):
    """The same line stands twice, and the merge combined the edits only once."""
    def twice(first, second):
        return f"{first}\n\nA paragraph between them.\n\n{second}"
    base = _line_merge(tmp_path, twice(RATIO_BASE, RATIO_BASE), twice(RATIO_MAIN, RATIO_MAIN),
                       twice(RATIO_FEATURE, RATIO_FEATURE), twice(RATIO_BOTH, RATIO_FEATURE))
    assert _dropped(tmp_path, base) == [cmd.normalise(RATIO_MAIN)]


def test_combined_lines_reads_any_other_parent(monkeypatch):
    """The other edit of an octopus merge may come from any other parent."""
    def rewrite(*new):
        return [cmd.Hunk(3, 4, list(new), ["a b c d e", "f g h i"])]
    own, merged = rewrite("a b x c d e", "f g h Z"), rewrite("a b x c d F", "f g h i")
    others = [[], rewrite("a b c d F", "f g h i")]
    line = "a b x c d e"
    assert cmd.combined_lines(own, others, merged, [line]) == [line]
    assert cmd.combined_lines(own, [[], []], merged, [line]) == []
    # A line nobody asked about costs no `git merge-file` run.
    monkeypatch.setattr(cmd, "combine_edits", lambda *_: pytest.fail("ran git merge-file"))
    assert cmd.combined_lines(own, others, merged, []) == []


def test_copy_of_a_line_added_where_no_line_stood_is_reported(tmp_path):
    """One copy was combined, but the merge lost the one that main added below."""
    closing = "\n\nThe closing line, shared by both sides."
    base = _line_merge(tmp_path, RATIO_BASE + closing, f"{RATIO_MAIN}{closing}\n{RATIO_MAIN}",
                       RATIO_FEATURE + closing, RATIO_BOTH + closing)
    assert _dropped(tmp_path, base) == [cmd.normalise(RATIO_MAIN)]


def test_line_edits_skips_a_hunk_that_changes_the_number_of_lines():
    hunks = [cmd.Hunk(2, 3, ["a", "b"], ["c", "d"]), cmd.Hunk(7, 7, ["e", "f"], ["g"])]
    assert cmd.line_edits(hunks) == {2: (["c"], ["a"]), 3: (["d"], ["b"])}


@pytest.mark.parametrize("new, other, merged", [
    ("a b x c d e", "a b c d F", "a b x c d F"),
    ("x a b c d e", "a b c d F", "x a b c d F"),  # an edit at the start
    ("a b c d e x", "F b c d e", "F b c d e x"),  # an edit at the end
    ("a c d e", "a b c d F", "a c d F"),          # a deletion
    ("a b x c d e", "a b y c d e", None),         # two edits at one place
    ("a B c d e", "a b C d e", None),             # no unchanged word between
    ("a B c d e", "a b c D e", "a B c D e"),      # one unchanged word between
])
def test_combine_edits(new, other, merged):
    combined = cmd.combine_edits("a b c d e".split(), new.split(), other.split())
    assert combined == (merged and merged.split())


# ── opting a merge out in a commit message (#2844) ───────────────────────────

REASON = "the link pointed at a page that is gone"


def _main_on_one_sided_merge(repo: Path, monkeypatch, marker: str) -> int:
    """Exit code with ``--fail`` when ``marker`` stands in the merge and in a later commit."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    base = _line_merge(repo, RATIO_BASE, RATIO_MAIN, RATIO_FEATURE, RATIO_FEATURE)
    _git(repo, "commit", "-q", "--amend", "-m", f"Merge\n\n{marker}")
    marker = marker.replace("SHA", _git(repo, "rev-parse", "--short=12", "HEAD"))
    _git(repo, "commit", "-q", "--allow-empty", "-m", f"Subject\n\n{marker}")
    return cmd.main(["--base", base, "-C", str(repo), "--fail"])


def test_named_merge_is_allowed_and_listed(tmp_path, monkeypatch, capsys):
    assert _main_on_one_sided_merge(tmp_path, monkeypatch, f"merge-drop-ok: SHA {REASON}") == 0
    out = capsys.readouterr().out
    assert "::error" not in out and "::warning" not in out
    assert f"Allowed by `merge-drop-ok`: {REASON}" in out
    assert cmd.normalise(RATIO_MAIN) in out


@pytest.mark.parametrize("marker", [
    f"merge-drop-ok: {REASON}",               # names no merge
    f"merge-drop-ok: 0123456789ab {REASON}",  # names another commit
    "merge-drop-ok: SHA",                     # gives no reason
    "merge-drop-ok: <merge sha> <reason>",    # the template itself
    "merge-drop-ok: SHA <reason>",            # the warning's template, copied
    f"Write merge-drop-ok: SHA {REASON}",     # quoted inside a sentence
])
def test_marker_that_does_not_name_the_merge_and_a_reason_is_ignored(
        tmp_path, monkeypatch, capsys, marker):
    assert _main_on_one_sided_merge(tmp_path, monkeypatch, marker) == 1
    assert "merge-drop-ok: " in capsys.readouterr().out.split("::error", 1)[1]


def test_marker_covers_only_the_merge_it_names(tmp_path, monkeypatch, capsys):
    """A later merge that drops something else still fails."""
    assert _main_on_one_sided_merge(tmp_path, monkeypatch, f"merge-drop-ok: SHA {REASON}") == 0
    first = _git(tmp_path, "rev-parse", "HEAD^{/Subject}^1")
    lost = "A second paragraph that main adds after the first merge."
    _git(tmp_path, "checkout", "-q", "main")
    with (tmp_path / "notes.md").open("a", encoding="utf-8") as notes:
        notes.write(f"\n{lost}\n")
    _git(tmp_path, "commit", "-qam", "second main edit")
    _git(tmp_path, "checkout", "-q", "feature")
    _git(tmp_path, "merge", "-q", "-s", "ours", "main", "-m", "second merge")
    capsys.readouterr()
    base = _git(tmp_path, "merge-base", f"{first}^1", f"{first}^2")
    assert cmd.main(["--base", base, "-C", str(tmp_path), "--fail"]) == 1
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::error")]
    assert len(errors) == 1 and "(second merge)" in errors[0]
