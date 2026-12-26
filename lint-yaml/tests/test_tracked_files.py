"""Tests for lint-yaml's file listing, through the two scripts that use it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ACTION = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ACTION))
from _pathspec import compile_ignores, tracked_files  # noqa: E402

NAMES = ["plain.yml", "été.yml", 'q"a.yaml', "docs/noël.yml"]


def repository(path, monkeypatch):
    for name in NAMES:
        (path / name).parent.mkdir(exist_ok=True)
        (path / name).write_text("run: |\n" + "  echo hi\n" * 5, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    monkeypatch.chdir(path)


def test_a_name_git_quotes_is_listed_as_it_is_on_disk(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    assert sorted(tracked_files(["*.yml", "*.yaml"], [])) == sorted(NAMES)


def test_an_ignore_pattern_matches_such_a_name(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    listed = tracked_files(["*.yml", "*.yaml"], compile_ignores(["été.yml", "docs"]))
    assert sorted(listed) == ["plain.yml", 'q"a.yaml']


@pytest.mark.parametrize("name", ["::warning::x.yml", "a\n::warning::x.yml", "a##[warning]x.yml"],
                         ids=["start", "break", "old"])
def test_a_name_that_github_could_run_is_refused(tmp_path, monkeypatch, name):
    """gha#2918: the scripts print a name as it is."""
    repository(tmp_path, monkeypatch)
    (tmp_path / name).write_text("a: 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], check=True)
    with pytest.raises(SystemExit, match="Rename this file"):
        tracked_files(["*.yml"], [])


def test_an_empty_listing_is_empty(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    assert tracked_files(["*.toml"], []) == []


def run_script(script, **env):
    return subprocess.run(
        [sys.executable, str(ACTION / script)], capture_output=True, text=True,
        env={**os.environ, "GITHUB_ACTION_PATH": str(ACTION), "PYTHONUTF8": "1", **env},
    )


def test_the_script_length_check_reads_every_name(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    done = run_script("check-script-length.py", SCRIPT_LENGTH_MAX_LINES="2")
    assert done.returncode == 0, done.stderr
    for name in NAMES:
        assert f"  {name}:1: run block is" in done.stdout


def test_yamllint_reads_every_name(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    for name in NAMES:
        (tmp_path / name).write_text("a: 1\na: 2\n", encoding="utf-8")
    done = run_script("run-yamllint.py")
    assert done.returncode == 1, done.stderr
    assert done.stdout.count("duplication of key") == len(NAMES)
