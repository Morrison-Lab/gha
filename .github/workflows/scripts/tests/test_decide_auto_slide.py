"""Tests for decide_auto_slide.py (gha#2292), over a throwaway git repo and a fake API.

Run: python3 -m pytest .github/workflows/scripts/tests/test_decide_auto_slide.py -q
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import decide_auto_slide as das  # noqa: E402

REPO = "o/r"


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Three commits on main; v3 on the first. Returns the three SHAs."""
    sh(tmp_path, "init", "-q", "-b", "main")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",  # phi-allow
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}  # phi-allow
    # setenv, not a replaced os.environ: git runs in a child process, which
    # inherits the real environment, so CI (no git identity) needs these set.
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    shas = []
    for n in range(3):
        sh(tmp_path, "commit", "-q", "--allow-empty", "-m", f"c{n}")
        shas.append(sh(tmp_path, "rev-parse", "HEAD"))
    sh(tmp_path, "tag", "v3", shas[0])
    monkeypatch.chdir(tmp_path)
    return shas


def fake_api(pulls=None, runs=None, total=None):
    """pulls: {sha: [pull dict]}; runs: the check runs on any commit."""
    pulls = pulls or {}
    runs = runs if runs is not None else [{"name": "build", "status": "completed", "conclusion": "success"}]
    seen = []

    def fetch(url):
        seen.append(url)
        if "/pulls" in url:
            sha = url.split("/commits/")[1].split("/")[0]
            return pulls.get(sha, [])
        page_runs = runs if url.endswith("page=1") else []
        return {"check_runs": page_runs, "total_count": len(runs) if total is None else total}

    fetch.seen = seen
    return fetch


def decide(shas, fetch, sha=None, main=None, label="hold-slide"):
    sha = sha or shas[2]
    return das.decide(REPO, sha, main or sha, "v3", label, {"slide", "Dependabot"}, fetch)


def test_green_tip_slides(repo):
    slide, reason = decide(repo, fake_api())
    assert slide, reason


def test_moved_main_holds(repo):
    slide, reason = decide(repo, fake_api(), sha=repo[1], main=repo[2])
    assert not slide and "main has moved" in reason


def test_tag_already_there_holds(repo):
    slide, reason = decide(repo, fake_api(), sha=repo[0])
    assert not slide and "already points" in reason


def test_tag_never_moves_backwards(repo):
    sh(Path.cwd(), "tag", "-f", "v3", repo[2])
    with pytest.raises(RuntimeError, match="not an ancestor"):
        decide(repo, fake_api(), sha=repo[1])


def test_tag_never_moves_sideways(repo):
    sh(Path.cwd(), "checkout", "-q", "-b", "side", repo[0])
    sh(Path.cwd(), "commit", "-q", "--allow-empty", "-m", "side")
    side = sh(Path.cwd(), "rev-parse", "HEAD")
    sh(Path.cwd(), "tag", "-f", "v3", side)
    with pytest.raises(RuntimeError, match="not an ancestor"):
        decide(repo, fake_api())


def test_hold_label_on_any_merged_pr_holds(repo):
    pulls = {repo[1]: [{"number": 7, "labels": [{"name": "hold-slide"}]}]}
    slide, reason = decide(repo, fake_api(pulls=pulls))
    assert not slide and "#7" in reason and "hold-slide" in reason


def test_other_labels_do_not_hold(repo):
    pulls = {repo[1]: [{"number": 7, "labels": [{"name": "bug"}]}]}
    assert decide(repo, fake_api(pulls=pulls))[0]


def test_only_commits_since_the_tag_are_read(repo):
    fetch = fake_api()
    decide(repo, fetch)
    read = {u.split("/commits/")[1].split("/")[0] for u in fetch.seen if "/pulls" in u}
    assert read == {repo[1], repo[2]}


def test_no_tag_reads_only_the_commit(repo):
    sh(Path.cwd(), "tag", "-d", "v3")
    fetch = fake_api()
    assert decide(repo, fetch)[0]
    read = {u.split("/commits/")[1].split("/")[0] for u in fetch.seen if "/pulls" in u}
    assert read == {repo[2]}


@pytest.mark.parametrize(
    "run",
    [
        {"name": "build", "status": "in_progress", "conclusion": None},
        {"name": "build", "status": "completed", "conclusion": "failure"},
        {"name": "build", "status": "completed", "conclusion": "cancelled"},
    ],
)
def test_unfinished_or_red_check_holds(repo, run):
    slide, reason = decide(repo, fake_api(runs=[run]))
    assert not slide and "build is" in reason


def test_exempt_runs_do_not_hold(repo):
    runs = [
        {"name": "slide", "status": "in_progress", "conclusion": None},
        {"name": "Dependabot", "status": "in_progress", "conclusion": None},
        {"name": "build", "status": "completed", "conclusion": "skipped"},
    ]
    assert decide(repo, fake_api(runs=runs))[0]


def test_short_listing_holds(repo):
    slide, reason = decide(repo, fake_api(total=5))
    assert not slide and "cannot judge" in reason


def test_no_check_runs_holds(repo):
    slide, reason = decide(repo, fake_api(runs=[]))
    assert not slide and "cannot judge" in reason


def test_outputs_and_summary(tmp_path, monkeypatch):
    out, summary = tmp_path / "out", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    das.write_outputs(False, "because")
    assert out.read_text() == "slide=false\n"
    assert "Holding the slide: because" in summary.read_text()


@pytest.mark.parametrize("event, newest", [("workflow_run", True), ("schedule", True), ("workflow_dispatch", False)])
def test_automatic_run_judges_the_newest_commit(repo, tmp_path, monkeypatch, event, newest):
    # A run that waited while main moved: its checkout holds only the older commit.
    old = repo[2]
    clone = tmp_path / "clone"
    sh(tmp_path, "clone", "-q", str(tmp_path), str(clone))
    sh(tmp_path, "commit", "-q", "--allow-empty", "-m", "newer")
    tip = sh(tmp_path, "rev-parse", "HEAD")
    workflow = yaml.safe_load((Path(__file__).resolve().parents[2] / "slide-major-tag.yml").read_text())
    step = next(s for s in workflow["jobs"]["slide"]["steps"] if s.get("id") == "target")
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_SHA", old)
    monkeypatch.setenv("RUN_SHA", old)
    subprocess.run(["bash", "-c", step["run"]], cwd=clone, check=True)
    assert out.read_text() == f"sha={tip if newest else old}\nmain-sha={tip}\n"
