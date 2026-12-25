"""Tests for audit_workflow_size.py: a workflow file over GitHub's limit fails."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import audit_workflow_size as audit  # noqa: E402


@pytest.fixture(autouse=True)
def not_restored(monkeypatch):
    monkeypatch.delenv("GHA_WORKFLOWS_RESTORED", raising=False)


def run(folder):
    return audit.main(["--workflows-dir", str(folder)])


def write(folder, name, size):
    (folder / name).write_bytes(b"#" * size)


def test_a_file_at_the_limit_passes(tmp_path, capsys):
    write(tmp_path, "a.yml", audit.LIMIT_BYTES)
    write(tmp_path, "b.yml", 10)
    assert run(tmp_path) == 0
    assert "examined 2 file(s); the largest is a.yml, 512,000 bytes" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["a.yml", "a.yaml"])
def test_a_file_one_byte_over_fails_and_is_named(tmp_path, capsys, name):
    write(tmp_path, "small.yml", 10)
    write(tmp_path, name, audit.LIMIT_BYTES + 1)
    assert run(tmp_path) == 1
    out = capsys.readouterr().out
    assert f"{name} is 512,001 bytes" in out
    assert "small.yml is" not in out


def test_the_sizes_measured_on_github(tmp_path):
    write(tmp_path, "ran.yml", 511_086)
    write(tmp_path, "refused.yml", 514_985)
    assert [path.name for path, _ in audit.oversized(sorted(tmp_path.iterdir()))] == ["refused.yml"]


def test_an_empty_or_missing_folder_is_an_error(tmp_path):
    assert run(tmp_path) == 2
    assert run(tmp_path / "missing") == 2


def test_restored_workflows_are_skipped(tmp_path, monkeypatch):
    write(tmp_path, "a.yml", audit.LIMIT_BYTES + 1)
    monkeypatch.setenv("GHA_WORKFLOWS_RESTORED", "1")
    assert run(tmp_path) == 0
