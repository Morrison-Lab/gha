"""Tests for check-deleted-files. Run: python3 -m pytest check-deleted-files/tests/ -q"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-deleted-files.py"
spec = importlib.util.spec_from_file_location("check_deleted_files", SCRIPT)
cdf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cdf)

GLOBS = ["exercises/*/_exr-*.qmd"]
OLD = "exercises/sets/_exr-old.qmd"


def test_a_deleted_kept_file_is_gone():
    assert cdf.gone(f"D\t{OLD}\n", GLOBS) == [OLD]


def test_a_deleted_file_no_glob_matches_is_not_gone():
    assert cdf.gone("D\tnotes/old.qmd\nD\texercises/README.md\n", GLOBS) == []


def test_a_rename_that_stays_kept_keeps_the_file():
    assert cdf.gone(f"R100\t{OLD}\texercises/logic/_exr-new.qmd\n", GLOBS) == []


def test_a_rename_out_of_the_kept_files_counts_as_gone():
    assert cdf.gone(f"R095\t{OLD}\tattic/_exr-old.qmd\n", GLOBS) == [OLD]


def test_added_and_modified_files_are_not_gone():
    assert cdf.gone(f"A\t{OLD}\nM\t{OLD}\n", GLOBS) == []


def test_a_star_matches_a_slash_as_in_a_pathspec():
    deep = "exercises/sets/finite/_exr-x.qmd"
    assert cdf.gone(f"D\t{deep}\n", GLOBS) == [deep]


def test_paths_ignore_skips_a_kept_file(tmp_path):
    res = run(tmp_path, CDF_PATHS_IGNORE="exercises/sets/**")
    assert res.returncode == 0, res.stdout
    assert "0 kept file(s) deleted" in res.stdout


def test_paths_ignore_applies_to_a_rename_s_old_path():
    ignores = cdf.diffscope.compile_ignores(["exercises/sets/**"])
    assert cdf.gone(f"R095\t{OLD}\tattic/_exr-old.qmd\n", GLOBS, ignores) == []


def test_a_ledger_row_names_its_path_with_or_without_backticks():
    rows = ["| Path | Why |", "| --- | --- |",
            f"| `{OLD}` | Copied from a textbook. |",
            "| exercises/logic/_exr-b.qmd | A duplicate of _exr-c. |"]
    assert cdf.recorded(rows) >= {OLD, "exercises/logic/_exr-b.qmd"}


def test_a_row_with_an_empty_reason_does_not_count():
    assert OLD not in cdf.recorded([f"| `{OLD}` |  |", f"| `{OLD}` | --- |"])


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def run(repo, ledger_text=None, **env):
    path = repo / OLD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("::: {#exr-old}\n## Old\n:::\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "rm", "-q", OLD)
    if ledger_text is not None:
        (repo / "DELETED.md").write_text(ledger_text)
        git(repo, "add", "DELETED.md")
    git(repo, "commit", "-q", "-m", "delete")
    full = {**os.environ, "CDF_BASE_REF": "HEAD~1", "CDF_GLOBS": " ".join(GLOBS), **env}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=full,
                          capture_output=True, text=True)


def test_a_deletion_with_no_row_fails(tmp_path):
    res = run(tmp_path)
    assert res.returncode == 1
    assert f"::error file={OLD}::" in res.stdout


def test_a_deletion_with_a_row_passes(tmp_path):
    res = run(tmp_path, f"| Path | Why |\n| --- | --- |\n| `{OLD}` | Copied. |\n")
    assert res.returncode == 0, res.stdout
    assert "0 without a row" in res.stdout


def test_fail_false_warns_and_passes(tmp_path):
    res = run(tmp_path, CDF_FAIL="false")
    assert res.returncode == 0
    assert f"::warning file={OLD}::" in res.stdout


def test_no_globs_examines_nothing(tmp_path):
    res = run(tmp_path, CDF_GLOBS="")
    assert res.returncode == 0
    assert "no globs" in res.stdout


def test_no_base_ref_skips(tmp_path):
    res = run(tmp_path, CDF_BASE_REF="")
    assert res.returncode == 0
    assert "no base-ref" in res.stdout


def test_an_uncommitted_deletion_counts_too(tmp_path):
    run(tmp_path)
    git(tmp_path, "reset", "-q", "--hard", "HEAD~1")
    (tmp_path / OLD).unlink()
    res = run_only(tmp_path, CDF_BASE_REF="HEAD")
    assert res.returncode == 1
    assert f"::error file={OLD}::" in res.stdout


def run_only(repo, **env):
    full = {**os.environ, "CDF_GLOBS": " ".join(GLOBS), **env}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=full,
                          capture_output=True, text=True)


def test_the_action_and_workflow_defaults_match_the_script():
    action = (HERE.parent / "action.yml").read_text()
    workflow = (HERE.parents[1] / ".github/workflows/check-deleted-files.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cdf.DEFAULT_LEDGER}'" in text
        assert "default: ''" in text
    assert "default: 'true'" in action and "default: true" in workflow


def test_an_unreadable_base_skips_with_a_warning(tmp_path):
    res = run(tmp_path, CDF_BASE_REF="no-such-ref")
    assert res.returncode == 0
    assert "::warning::Skipping" in res.stdout
