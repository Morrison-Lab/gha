"""Tests for preview/pull-request.sh, which finds the pull request being built.

A stub `gh` answers from a JSON file and applies the script's own `--jq`
filter with the real `jq`, so the filter is tested too.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "pull-request.sh"
STUB = """#!/usr/bin/env bash
[ "$1 $2 $3" = "api repos/o/r/pulls/7 --jq" ] || exit 1
[ -s "$STUB_PR" ] || exit 1
exec jq "$4" "$STUB_PR"
"""
PULL = {
    "number": 7, "state": "open",
    "head": {"ref": "fix", "sha": "abc", "repo": {"full_name": "o/r"}},
    "base": {"ref": "main", "sha": "def"},
    "labels": [{"name": "preview:pdf"}, {"name": "clear freezer"}],
}


@pytest.fixture
def run(tmp_path):
    def _run(pull=PULL, **env):
        (tmp_path / "gh").write_text(STUB, encoding="utf-8")
        (tmp_path / "gh").chmod(0o755)
        (tmp_path / "pr.json").write_text(json.dumps(pull) if pull else "", encoding="utf-8")
        out = tmp_path / "out"
        out.write_text("", encoding="utf-8")
        result = subprocess.run(
            ["bash", str(SCRIPT)], capture_output=True, text=True, check=False,
            encoding="utf-8",
            env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
                 "STUB_PR": str(tmp_path / "pr.json"), "GITHUB_OUTPUT": str(out),
                 "GITHUB_REPOSITORY": "o/r", "GITHUB_REF": "refs/heads/fix", **env})
        return result, out.read_text(encoding="utf-8")

    return _run


def outputs(text):
    head, labels = text.split("labels<<__PR_LABELS__\n")
    pairs = dict(line.split("=", 1) for line in head.splitlines())
    pairs["labels"] = json.loads(labels.replace("__PR_LABELS__\n", ""))
    return pairs


def test_a_pull_request_run_uses_its_own_event(run):
    result, text = run(
        pull=None, EVENT_NUMBER="3", EVENT_HEAD_SHA="h", EVENT_BASE_REF="dev",
        EVENT_BASE_SHA="b", EVENT_LABELS='[\n  "preview:docx"\n]')
    assert result.returncode == 0, result.stdout
    assert outputs(text) == {"number": "3", "head-sha": "h", "base-ref": "dev",
                             "base-sha": "b", "labels": ["preview:docx"]}


def test_an_event_without_a_pull_request_writes_empty_facts(run):
    result, text = run(pull=None)
    assert result.returncode == 0, result.stdout
    assert outputs(text) == {"number": "", "head-sha": "", "base-ref": "",
                             "base-sha": "", "labels": []}


def test_a_dispatched_run_reads_the_named_pull_request(run):
    result, text = run(PR_NUMBER="7")
    assert result.returncode == 0, result.stdout
    assert outputs(text) == {"number": "7", "head-sha": "abc", "base-ref": "main",
                             "base-sha": "def", "labels": ["preview:pdf", "clear freezer"]}


@pytest.mark.parametrize(("pull", "env", "message"), [
    (PULL, {"PR_NUMBER": "7", "GITHUB_REF": "refs/heads/main"}, "not the branch of"),
    ({**PULL, "head": {**PULL["head"], "repo": {"full_name": "fork/r"}}}, {"PR_NUMBER": "7"},
     "not the branch of"),
    ({**PULL, "head": {**PULL["head"], "repo": None}}, {"PR_NUMBER": "7"}, "not the branch of"),
    ({**PULL, "state": "closed"}, {"PR_NUMBER": "7"}, "is not open"),
    (None, {"PR_NUMBER": "7"}, "Could not read pull request 7"),
    (PULL, {"PR_NUMBER": "7/../8"}, "must be a pull request number"),
])
def test_a_run_that_cannot_name_its_pull_request_fails(run, pull, env, message):
    result, text = run(pull=pull, **env)
    assert result.returncode == 1
    assert message in result.stdout
    assert text == ""


def test_later_steps_read_the_facts_from_this_step():
    action = (SCRIPT.parent / "action.yml").read_text(encoding="utf-8")
    uses = [line.strip() for line in action.splitlines() if "github.event.pull_request" in line]
    assert len(uses) == 5
    assert all(line.startswith("EVENT_") for line in uses)
