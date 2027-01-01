"""Tests for audit_claude_action_token.py (gha#3389)."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_claude_action_token as audit  # noqa: E402

NO_TOKEN = (
    "w.yml: job 'run' gives claude-code-action no github_token and has no `id-token: write`"
)
TOKEN = {"github_token": "${{ github.token }}"}


def problems(inputs=None, job=None, top=None, uses="anthropics/claude-code-action@0123"):
    step = {"uses": uses, "with": inputs} if inputs is not None else {"uses": uses}
    doc = {"jobs": {"run": {"steps": [step], **(job or {})}}, **(top or {})}
    return audit.workflow_problems(pathlib.Path("w.yml"), doc)


def test_a_step_with_no_token_is_reported():
    # The state that failed every weekly opposition research run.
    job = {"permissions": {"contents": "read", "issues": "write"}}
    assert problems({"prompt": "x"}, job) == ([NO_TOKEN], 1)
    assert problems(None, job) == ([NO_TOKEN], 1)


@pytest.mark.parametrize("value", ["", None])
def test_an_empty_token_is_reported(value):
    assert problems({"github_token": value})[0] == [NO_TOKEN]


@pytest.mark.parametrize(
    "job, top",
    [
        ({"permissions": {"id-token": "write"}}, None),
        ({"permissions": "write-all"}, None),
        (None, {"permissions": {"id-token": "write"}}),
    ],
)
def test_a_job_that_can_get_an_oidc_token_passes(job, top):
    assert problems({}, job, top) == ([], 1)


@pytest.mark.parametrize(
    "permissions", [{"id-token": "read"}, {"contents": "read"}, {}, "read-all"]
)
def test_the_job_block_replaces_the_workflow_block(permissions):
    top = {"permissions": {"id-token": "write"}}
    assert problems({}, {"permissions": permissions}, top)[0] == [NO_TOKEN]


def test_a_token_passes_without_id_token():
    assert problems(TOKEN, {"permissions": {"contents": "read"}}) == ([], 1)


def test_a_model_input_is_reported():
    found, _ = problems({**TOKEN, "model": "${{ inputs.model }}"})
    assert found == ["w.yml: job 'run' gives claude-code-action a `model` input"]


def test_another_action_is_not_examined():
    assert problems({"model": "x"}, uses="someone/else@0123") == ([], 0)


def write(tmp_path, text):
    (tmp_path / "w.yml").write_text(text, encoding="utf-8")
    return ["--workflows-dir", str(tmp_path)]


def test_main_exit_codes(tmp_path):
    step = "on: push\njobs:\n  run:\n    steps:\n      - uses: {}\n"
    assert audit.main(write(tmp_path, step.format("anthropics/claude-code-action@0123"))) == 1
    # Nothing examined is an error: the audit would otherwise pass on a rename.
    assert audit.main(write(tmp_path, step.format("actions/checkout@0123"))) == 2
    good = step.format("anthropics/claude-code-action@0123") + "        with:\n          github_token: x\n"
    assert audit.main(write(tmp_path, good)) == 0
