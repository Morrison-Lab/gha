"""Tests for audit_sparse_checkout.py (gha#3332)."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_sparse_checkout as audit  # noqa: E402

MIRROR = 'bash "$GITHUB_ACTION_PATH/../scripts/pick-apt-mirror.sh"'


def checkout(folders, path="_gha"):
    return {
        "uses": "actions/checkout@0123",
        "with": {"path": path, "sparse-checkout": "\n".join(folders)},
    }


def problems(root, *steps, script=MIRROR):
    action = root / "check-foo"
    action.mkdir()
    (action / "action.yml").write_text(f"runs:\n  steps:\n    - run: |\n        {script}\n")
    doc = {"jobs": {"check": {"steps": list(steps)}}}
    return audit.workflow_problems(pathlib.Path("w.yml"), doc, root)


RUN = {"uses": "./_gha/check-foo"}


def test_a_missing_folder_is_reported(tmp_path):
    # The state that stopped the slide check on every site.
    found, examined = problems(tmp_path, checkout(["check-foo", "check-common"]), RUN)
    assert found == ["w.yml: job 'check' runs check-foo, but its sparse-checkout lacks scripts"]
    assert examined == 1


def test_a_missing_action_folder_is_reported(tmp_path):
    found, _ = problems(tmp_path, checkout(["scripts"]), RUN)
    assert found == ["w.yml: job 'check' runs check-foo, but its sparse-checkout lacks check-foo"]


@pytest.mark.parametrize(
    "script",
    [
        MIRROR,
        'bash "${GITHUB_ACTION_PATH}/../scripts/a.sh"',
        'bash "${{ github.action_path }}/../scripts/a.sh"',
    ],
)
def test_each_spelling_of_the_path_is_read(tmp_path, script):
    found, _ = problems(tmp_path, checkout(["check-foo"]), RUN, script=script)
    assert len(found) == 1


@pytest.mark.parametrize(
    "folders, script",
    [
        (["check-foo", "scripts"], MIRROR),
        (["/check-foo/", "/scripts/"], MIRROR),
        (["check-foo"], f"# {MIRROR}"),
        (["check-foo"], 'bash "$GITHUB_ACTION_PATH/run.sh"'),
    ],
)
def test_a_complete_checkout_passes(tmp_path, folders, script):
    assert problems(tmp_path, checkout(folders), RUN, script=script) == ([], 1)


@pytest.mark.parametrize(
    "name, line",
    [
        ("run.mjs", "import { a } from '../check-common/a.mjs';"),
        ("run.py", 'os.path.join(here, os.pardir,\n             "check-common")'),
    ],
)
def test_a_folder_that_a_script_loads_is_reported(tmp_path, name, line):
    steps = [checkout(["check-foo", "scripts"]), RUN]
    assert problems(tmp_path, *steps) == ([], 1)
    (tmp_path / "check-foo" / name).write_text(line + "\n")
    doc = {"jobs": {"check": {"steps": steps}}}
    found, _ = audit.workflow_problems(pathlib.Path("w.yml"), doc, tmp_path)
    assert found[0].endswith("lacks check-common")


@pytest.mark.parametrize("path", ["./_gha", "_gha/"])
def test_the_checkout_path_is_normalised(tmp_path, path):
    found, _ = problems(tmp_path, checkout(["check-foo"], path=path), RUN)
    assert len(found) == 1


def test_a_partial_checkout_with_no_path_is_not_examined(tmp_path):
    caller = {"uses": "actions/checkout@0123", "with": {"sparse-checkout": "docs"}}
    assert problems(tmp_path, caller, RUN) == ([], 0)


def test_a_step_that_is_not_a_checkout_is_ignored(tmp_path):
    other = {**checkout(["check-foo"]), "uses": "other/action@0123"}
    assert problems(tmp_path, other, RUN) == ([], 0)


def test_a_checkout_in_another_job_does_not_count(tmp_path):
    jobs = {"a": {"steps": [checkout(["check-foo"])]}, "b": {"steps": [RUN]}}
    found = audit.workflow_problems(pathlib.Path("w.yml"), {"jobs": jobs}, tmp_path)
    assert found == ([], 0)


def test_a_full_checkout_is_not_examined(tmp_path):
    full = {"uses": "actions/checkout@0123", "with": {"path": "_gha"}}
    assert problems(tmp_path, full, RUN) == ([], 0)


def test_an_action_that_does_not_exist_is_reported(tmp_path):
    gone = {"uses": "./_gha/check-gone"}
    found, _ = problems(tmp_path, checkout(["check-gone"]), gone)
    assert "has no action.yml" in found[0]


def write_tree(root, folders):
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "w.yml").write_text(
        "jobs:\n  a:\n    steps:\n"
        "      - uses: actions/checkout@0123\n"
        f"        with:\n          path: _gha\n          sparse-checkout: {folders}\n"
        "      - uses: ./_gha/check-foo\n"
    )
    action = root / "check-foo"
    action.mkdir()
    (action / "action.yml").write_text(f"runs:\n  steps:\n    - run: {MIRROR}\n")
    return ["--root", str(root), "--workflows-dir", str(workflows)]


@pytest.mark.parametrize("folders, status", [("check-foo", 1), ("check-foo scripts", 0)])
def test_main_exit_status(tmp_path, folders, status):
    assert audit.main(write_tree(tmp_path, folders)) == status


def test_main_refuses_a_tree_with_no_workflows(tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    assert audit.main(["--root", str(tmp_path), "--workflows-dir", str(empty)]) == 2


def test_main_refuses_to_pass_with_nothing_examined(tmp_path):
    (tmp_path / "w.yml").write_text("jobs:\n  a:\n    steps:\n      - run: echo hello\n")
    assert audit.main(["--root", str(tmp_path), "--workflows-dir", str(tmp_path)]) == 2


def test_main_skips_restored_workflows(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "skip_if_restored", lambda *_: True)
    assert audit.main(write_tree(tmp_path, "check-foo")) == 0
