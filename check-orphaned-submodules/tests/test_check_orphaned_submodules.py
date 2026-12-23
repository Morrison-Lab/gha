"""Tests for check-orphaned-submodules.py (gha#2671), in throwaway git repositories."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "check-orphaned-submodules" / "check-orphaned-submodules.py"
COMMIT = "1" * 40


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def add_gitlink(repo, path):
    """Record a submodule at `path`, as `git add` of a clone does."""
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{COMMIT},{path}")


def write_modules(repo, text):
    (repo / ".gitmodules").write_text(text, encoding="utf-8")
    git(repo, "add", ".gitmodules")


def entry(path, name=None, url="https://example.org/x"):
    return f'[submodule "{name or path}"]\n\tpath = {path}\n\turl = {url}\n'


def check(repo, **env):
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={**os.environ, "ORPHSUB_TARGET": str(repo), **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("160000\n")
    git(tmp_path, "add", "a.txt")
    return tmp_path


def test_a_repository_with_no_submodules_passes(repo):
    done = check(repo)
    assert (done.returncode, done.stdout) == (0, "Examined 0 submodule(s); 0 orphaned.\n")


def test_a_listed_submodule_passes(repo):
    add_gitlink(repo, "lib/macros")
    write_modules(repo, entry("lib/macros", name="my.macros"))
    done = check(repo)
    assert (done.returncode, done.stdout) == (0, "Examined 1 submodule(s); 0 orphaned.\n")


def test_no_gitmodules_file_at_all_fails(repo):
    add_gitlink(repo, "clone")
    done = check(repo)
    assert done.returncode == 1
    assert "::error file=clone::Submodule clone is not listed in .gitmodules" in done.stdout


def test_only_the_missing_one_is_reported(repo):
    add_gitlink(repo, "listed")
    add_gitlink(repo, "listed-too")
    write_modules(repo, entry("listed"))
    done = check(repo)
    assert done.returncode == 1
    assert done.stdout.count("::error") == 1
    assert "Submodule listed-too is" in done.stdout


def test_the_path_counts_not_the_name(repo):
    add_gitlink(repo, "old")
    write_modules(repo, entry("new", name="old"))
    assert check(repo).returncode == 1


@pytest.mark.parametrize("url", ["url = ", ""])
def test_an_entry_with_no_url_fails(repo, url):
    add_gitlink(repo, "lib")
    write_modules(repo, f'[submodule "lib"]\n\tpath = lib\n\t{url}\n')
    done = check(repo)
    assert done.returncode == 1
    assert "Submodule lib has no url" in done.stdout


def test_the_index_is_read_not_the_working_file(repo):
    add_gitlink(repo, "lib")
    (repo / ".gitmodules").write_text(entry("lib"))
    assert check(repo).returncode == 1
    git(repo, "add", ".gitmodules")
    (repo / ".gitmodules").unlink()
    assert check(repo).returncode == 0


def test_a_listed_path_with_no_gitlink_passes(repo):
    write_modules(repo, entry("gone"))
    assert check(repo).returncode == 0


def test_a_path_with_a_trailing_slash_fails_as_it_does_in_git(repo):
    add_gitlink(repo, "lib")
    write_modules(repo, entry("lib/"))
    done = subprocess.run(["git", "-C", str(repo), "submodule", "update", "--init"],
                          capture_output=True, text=True, check=False)
    assert "No url found for submodule path 'lib' in .gitmodules" in done.stderr
    assert check(repo).returncode == 1


def test_unusual_paths(repo):
    add_gitlink(repo, "a b,c:é")
    done = check(repo)
    assert "::error file=a b%2Cc%3Aé::" in done.stdout
    write_modules(repo, '[submodule "x"]\n\tpath = "a b,c:é"\n\turl = u\n')
    assert check(repo).returncode == 0


@pytest.mark.parametrize(("value", "status"), [(" False ", 0), ("no", 1), ("", 1)])
def test_only_false_turns_the_failure_into_a_warning(repo, value, status):
    add_gitlink(repo, "clone")
    done = check(repo, ORPHSUB_FAIL=value)
    assert done.returncode == status
    assert ("::warning " if status == 0 else "::error ") in done.stdout


def test_what_cannot_be_read_is_an_error(repo, tmp_path_factory):
    write_modules(repo, "[submodule\n")
    assert check(repo).returncode == 1
    assert check(tmp_path_factory.mktemp("no-repo")).returncode == 1


def test_the_action_and_the_workflow_block_by_default():
    action = (SCRIPT.parent / "action.yml").read_text()
    workflow = (ROOT / ".github/workflows/check-orphaned-submodules.yml").read_text()
    assert re.search(r"  fail:\n(?:    .*\n)*?    default: 'true'", action)
    assert re.search(r"      fail:\n(?:        .*\n)*?        default: true", workflow)
