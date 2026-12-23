"""Tests for audit_credential_helper.py (gha#2019)."""

import pathlib
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_credential_helper as audit  # noqa: E402

DEPLOY = "JamesIves/github-pages-deploy-action@0123"
PREVIEW = "rossjrw/pr-preview-action@0123"
RESET = {
    "GIT_CONFIG_COUNT": 1,
    "GIT_CONFIG_KEY_0": "credential.helper",
    "GIT_CONFIG_VALUE_0": "",
}
URL = '"https://x-access-token:${T}@github.com/o/r.git"'


def problems(step, job_env=None, env=None):
    doc = {"jobs": {"d": {"steps": [step]}}}
    if job_env is not None:
        doc["jobs"]["d"]["env"] = job_env
    if env is not None:
        doc["env"] = env
    return audit.workflow_problems(pathlib.Path("w.yml"), doc)


@pytest.mark.parametrize("uses", [DEPLOY, PREVIEW, DEPLOY.lower()])
def test_deploy_action_without_reset_is_reported(uses):
    assert len(problems({"uses": uses})) == 1


@pytest.mark.parametrize("level", ["workflow", "job", "step"])
def test_reset_at_any_level_passes(level):
    step = {"uses": DEPLOY}
    if level == "step":
        step["env"] = RESET
    assert not problems(
        step,
        job_env=RESET if level == "job" else None,
        env=RESET if level == "workflow" else None,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"GIT_CONFIG_COUNT": 0},
        {"GIT_CONFIG_COUNT": "${{ inputs.n }}"},
        {"GIT_CONFIG_KEY_0": "user.name"},
        {"GIT_CONFIG_VALUE_0": "cache"},
        {"GIT_CONFIG_VALUE_0": None},
    ],
)
def test_env_that_does_not_reset_is_reported(change):
    assert problems({"uses": DEPLOY}, job_env={**RESET, **change})


def test_step_env_can_undo_the_job_reset():
    step = {"uses": DEPLOY, "env": {"GIT_CONFIG_COUNT": 0}}
    assert problems(step, job_env=RESET)


def test_second_config_entry_can_be_the_reset():
    env = {
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "user.name",
        "GIT_CONFIG_VALUE_0": "x",
        "GIT_CONFIG_KEY_1": "credential.helper",
        "GIT_CONFIG_VALUE_1": "",
    }
    assert not problems({"uses": DEPLOY}, job_env=env)


@pytest.mark.parametrize(
    "script",
    [
        f"git push {URL} HEAD",
        f'git -C "$d" push {URL} HEAD',
        f'git -C "a b" push {URL} HEAD',
        f"git -c user.name=x fetch {URL}",
        f"git clone --quiet \\\n  {URL} d",
        f"git -c credential.helper=cache push {URL}",
        f'url={URL}\nif git clone "$url" d; then :; fi',
        f"git -c credential.helper= fetch {URL}\ngit push {URL}",
    ],
)
def test_token_url_without_reset_is_reported(script):
    assert len(problems({"run": script})) == 1


@pytest.mark.parametrize(
    "script",
    [
        f"git -c credential.helper= push {URL} HEAD",
        f'git -c "credential.helper=" push {URL} HEAD',
        f'git -C "$d" -c credential.helper= push {URL} HEAD',
        f"git -c credential.helper= clone \\\n  {URL} d\ngit config user.name x",
        "git push origin HEAD",
        f"# git push {URL}\ngit push origin HEAD",
    ],
)
def test_safe_scripts_pass(script):
    assert not problems({"run": script})


@pytest.mark.parametrize("options", [
    '-C "a b" -c x=y', "--no-pager -C dir", '-C "$DIR"/sub', '--git-dir="a b"', "-C -- -p",
])
def test_the_command_after_its_options_is_found(options):
    script = f"git {options} push {URL}"
    assert audit.unreset_commands(script) == ["push"]
    assert audit.unreset_commands(script.replace("git", "git -c credential.helper=")) == []


@pytest.mark.parametrize("piece", ["-- -", "-C -- ", '"" -C ', "-c ", "- ", '" ', "git -C x "])
def test_a_long_line_of_options_is_read_quickly(piece):
    script = "https://x-access-token: git " + piece * 2000 + "!"
    start = time.perf_counter()
    audit.unreset_commands(script)
    assert time.perf_counter() - start < 2


def test_token_url_under_a_reset_env_passes():
    assert not problems({"run": f"git push {URL}"}, job_env=RESET)


def test_other_action_passes():
    assert not problems({"uses": "actions/checkout@0123"})


def test_main_reads_workflows_and_actions(tmp_path, capsys):
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "a.yaml").write_text("jobs:\n  a:\n    steps:\n      - run: echo hi\n")
    action = tmp_path / "x" / "action.yml"
    action.parent.mkdir()
    args = ["--workflows-dir", str(workflows), "--root", str(tmp_path)]

    action.write_text("runs:\n  using: node24\n  main: x.js\n")
    assert audit.main(args) == 0
    assert "1 workflow(s) and 1 action(s)" in capsys.readouterr().out

    action.write_text(f"runs:\n  steps:\n    - uses: {DEPLOY}\n")
    assert audit.main(args) == 1

    action.write_text("runs:\n  steps: nope\n")
    assert audit.main(args) == 2

    action.write_text("runs:\n  using: node24\n")
    (workflows / "a.yaml").write_text(
        f"jobs:\n  a:\n    steps:\n      - uses: {DEPLOY}\n"
    )
    assert audit.main(args) == 1
