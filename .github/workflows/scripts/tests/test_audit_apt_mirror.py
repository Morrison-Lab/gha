"""Tests for audit_apt_mirror.py (gha#3322)."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_apt_mirror as audit  # noqa: E402

CHECK = 'bash "$GITHUB_ACTION_PATH/../scripts/pick-apt-mirror.sh"'
INSTALL = "sudo apt-get update\nsudo apt-get install -y racket"


def problems(*scripts):
    doc = {"runs": {"steps": [{"run": script} for script in scripts]}}
    return audit.action_problems(pathlib.Path("action.yml"), doc)


@pytest.mark.parametrize(
    "scripts",
    [
        (CHECK, INSTALL),
        (CHECK, "echo between", INSTALL, INSTALL),
        (f"{CHECK}\n{INSTALL}",),
        ("sudo apt-get update",),
        (f"# {INSTALL.splitlines()[1]}",),
        ('bash "${{ github.action_path }}/../scripts/pick-apt-mirror.sh"', INSTALL),
    ],
)
def test_install_after_the_check_passes(scripts):
    assert problems(*scripts) == []


@pytest.mark.parametrize(
    "scripts",
    [
        (INSTALL,),
        # The order that stalled ifp's publish.
        (INSTALL, CHECK),
        (f"{INSTALL}\n{CHECK}",),
        (f"# {CHECK}\n{INSTALL}",),
        ("sudo apt install racket",),
        ("sudo apt-get -y -q install racket",),
        ("sudo apt-get -o Acquire::Retries=3 install racket",),
        ("sudo apt-get -y \\\n  install racket",),
        ("npx playwright install --with-deps chromium",),
    ],
)
def test_install_before_the_check_is_reported(scripts):
    assert len(problems(*scripts)) == 1


@pytest.mark.parametrize("before, count", [("echo hello", 1), (CHECK, 0)])
def test_the_r_action_needs_the_check_too(before, count):
    steps = [{"run": before}, {"uses": "r-lib/actions/setup-r@0123"}]
    doc = {"runs": {"steps": steps}}
    assert len(audit.action_problems(pathlib.Path("action.yml"), doc)) == count


def test_a_check_in_another_job_does_not_count():
    doc = {
        "jobs": {
            "a": {"steps": [{"run": CHECK}, {"run": INSTALL}]},
            "b": {"steps": [{"uses": "actions/checkout@v7"}, {"run": INSTALL}]},
        }
    }
    found = audit.workflow_problems(pathlib.Path("w.yml"), doc)
    assert len(found) == 1
    assert "job 'b' step 1" in found[0]


def test_main_reads_workflows(tmp_path, capsys):
    (tmp_path / "w.yml").write_text(
        "jobs:\n  a:\n    steps:\n      - run: sudo apt-get install -y racket\n"
    )
    assert audit.main(["--root", str(tmp_path), "--workflows-dir", str(tmp_path)]) == 1
    assert "w.yml: job 'a' step 0" in capsys.readouterr().out


def write_tree(root, install_first):
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "w.yaml").write_text(
        "jobs:\n  a:\n    steps:\n      - run: echo hello\n"
    )
    steps = ["sudo apt-get install -y racket", "bash scripts/pick-apt-mirror.sh"]
    action = root / "publish"
    action.mkdir()
    (action / "action.yml").write_text(
        "runs:\n  using: composite\n  steps:\n"
        + "".join(f"    - run: {s}\n" for s in (steps if install_first else steps[::-1]))
    )
    return ["--root", str(root), "--workflows-dir", str(workflows)]


@pytest.mark.parametrize("install_first, status", [(True, 1), (False, 0)])
def test_main_reads_actions_too(tmp_path, capsys, install_first, status):
    assert audit.main(write_tree(tmp_path, install_first)) == status
    out = capsys.readouterr().out
    assert ("publish/action.yml: step 0" in out) == install_first


def test_main_refuses_a_tree_with_no_workflows(tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    assert audit.main(["--root", str(tmp_path), "--workflows-dir", str(empty)]) == 2
