"""Tests for check-generated-files."""

import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir))
SCRIPT = os.path.join(HERE, os.pardir, "check-generated-files.py")

# A generator that writes out/table.md from data.txt.
GENERATOR = "mkdir -p out && sed 's/^/- /' data.txt > out/table.md"


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True,
                   capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    """A repository whose committed out/table.md matches data.txt."""
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "ci@example.invalid")  # phi-allow
    git(tmp_path, "config", "user.name", "CI")
    (tmp_path / "data.txt").write_text("a\nb\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "table.md").write_text("- a\n- b\n")
    (tmp_path / ".gitignore").write_text("build/\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def run(repo, command=GENERATOR, paths="", fail=""):
    env = dict(os.environ, CGF_COMMAND=command, CGF_PATHS=paths, CGF_FAIL=fail)
    return subprocess.run([sys.executable, SCRIPT], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)


def commit(repo):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def test_fresh_output_passes(repo):
    result = run(repo)
    assert result.returncode == 0, result.stdout
    assert "match" in result.stdout


def test_source_edited_without_rerun_fails(repo):
    (repo / "data.txt").write_text("a\nb\nc\n")
    commit(repo)
    result = run(repo)
    assert result.returncode == 1
    assert "::error file=out/table.md::" in result.stdout
    assert "+- c" in result.stdout


def test_hand_edited_output_fails(repo):
    (repo / "out" / "table.md").write_text("- a\n- b\n- typed by hand\n")
    commit(repo)
    result = run(repo)
    assert result.returncode == 1
    assert "out/table.md" in result.stdout


def test_new_untracked_output_fails(repo):
    result = run(repo, command=GENERATOR + " && cp out/table.md out/copy.md")
    assert result.returncode == 1
    assert "::error file=out/copy.md::" in result.stdout


def test_deleted_output_fails(repo):
    result = run(repo, command=GENERATOR + " && rm out/table.md")
    assert result.returncode == 1
    assert "out/table.md" in result.stdout


def test_ignored_output_passes(repo):
    result = run(repo, command=GENERATOR + " && mkdir -p build && touch build/x")
    assert result.returncode == 0, result.stdout


def test_paths_limit_the_comparison(repo):
    command = GENERATOR + " && echo scratch > scratch.txt"
    assert run(repo, command=command).returncode == 1
    assert run(repo, command=command, paths="out").returncode == 0


def test_warn_only_reports_a_warning(repo):
    (repo / "data.txt").write_text("z\n")
    commit(repo)
    result = run(repo, fail="false")
    assert result.returncode == 0
    assert "::warning file=out/table.md::" in result.stdout


@pytest.mark.parametrize("value", ["", "true", "ture", "no"])
def test_fail_is_fail_closed(repo, value):
    (repo / "data.txt").write_text("z\n")
    commit(repo)
    assert run(repo, fail=value).returncode == 1


def test_missing_command_errors(repo):
    result = run(repo, command="  ")
    assert result.returncode == 2
    assert "no `command`" in result.stdout


def test_dirty_tree_before_run_errors(repo):
    (repo / "data.txt").write_text("changed but not committed\n")
    result = run(repo)
    assert result.returncode == 2
    assert "before the generator ran" in result.stdout


def test_failing_generator_errors_even_warn_only(repo):
    result = run(repo, command="exit 3", fail="false")
    assert result.returncode == 2
    assert "exited 3" in result.stdout


def test_defaults_agree():
    """The script, action.yml, and the reusable workflow default to blocking."""
    with open(os.path.join(ROOT, "check-generated-files", "action.yml")) as fh:
        action = fh.read()
    with open(os.path.join(ROOT, ".github", "workflows",
                           "check-generated-files.yml")) as fh:
        workflow = fh.read()
    assert "default: 'true'" in action.split("fail:")[1]
    assert "default: true" in workflow.split("      fail:")[1]
    assert "check-generated-files@v3" in workflow
