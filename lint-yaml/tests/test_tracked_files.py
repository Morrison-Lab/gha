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


def commands_from_the_file(done):
    """How many log lines hold a command that the text INJECTED follows."""
    lines = (done.stdout + "\n" + done.stderr).splitlines()
    return sum(line.lstrip().startswith("::warning::INJECTED")
               or "##[warning]INJECTED" in line and not line.startswith("::") for line in lines)


@pytest.mark.parametrize("key", ["a\\n::warning::INJECTED", "a\\r::warning::INJECTED", "a##[warning]INJECTED"],
                         ids=["break", "return", "old"])
def test_a_key_that_yamllint_quotes_cannot_run_a_command(tmp_path, monkeypatch, key):
    """gha#2930: GitHub runs a log line that starts with a command."""
    repository(tmp_path, monkeypatch)
    (tmp_path / "plain.yml").write_text(f'"{key}": 1\n"{key}": 2\n', encoding="utf-8")
    done = run_script("run-yamllint.py", GITHUB_ACTIONS="true", GITHUB_WORKFLOW="w")
    assert done.returncode == 1
    assert done.stdout.count("INJECTED") == 1
    assert "::error file=plain.yml,line=2,col=1::" in done.stdout.replace("INJECTED", "")
    assert commands_from_the_file(done) == 0


@pytest.mark.parametrize("text", ["::warning::INJECTED", "##[warning]INJECTED"], ids=["start", "old"])
def test_a_config_error_cannot_run_a_command(tmp_path, monkeypatch, text):
    repository(tmp_path, monkeypatch)
    (tmp_path / "bad.yml").write_text(f'rules:\n  "a\\n{text}": enable\n', encoding="utf-8")
    done = run_script("run-yamllint.py", YAMLLINT_CONFIG_FILE="bad.yml")
    assert done.returncode != 0 and "INJECTED" in done.stderr
    assert commands_from_the_file(done) == 0
