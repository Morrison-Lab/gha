"""Tests for priorsites.py (gha#2473), with git sent to local repositories."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import priorsites  # noqa: E402


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A folder that git reads in place of https://github.com, holding lab/one and lab/two."""
    host = tmp_path / "host"
    for name in ("one", "two"):
        repo = host / "lab" / f"{name}.git"
        repo.mkdir(parents=True)
        (repo / "page.qmd").write_text(name)
        for args in (["init", "-q"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                      "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(repo), *args], check=True)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.file://{host}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", f"{priorsites.GITHUB}/")
    return host


def test_each_site_is_cloned_once(tmp_path, github):
    dirs = priorsites.clone_sites(["lab/two", "lab/one", "lab/two"], tmp_path / "out")
    assert [(Path(d) / "page.qmd").read_text() for d in dirs] == ["two", "one"]


def test_no_sites_is_no_clones(tmp_path):
    assert priorsites.clone_sites([], tmp_path) == []


def test_a_clone_that_fails_says_which(tmp_path, github):
    with pytest.raises(ValueError, match="'lab/none'"):
        priorsites.clone_sites(["lab/one", "lab/none"], tmp_path / "out")


@pytest.mark.parametrize("repo", ["one", "lab/one/two", "../one", "lab/..", "./one", "lab/one;x", "--upload-pack=x/y",
                                  "https://github.com/lab/one", "lab/"])
def test_a_name_that_is_not_owner_and_name_is_refused(tmp_path, github, repo):
    with pytest.raises(ValueError, match="is not owner/name"):
        priorsites.clone_sites(["lab/one", repo], tmp_path / "out")
    assert not (tmp_path / "out").exists()
