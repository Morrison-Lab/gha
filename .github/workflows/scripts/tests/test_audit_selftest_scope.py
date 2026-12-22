"""Tests for audit_selftest_scope.py (gha#2567)."""

import pathlib
import re
import sys

import pytest
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import audit_selftest_scope as scope  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[4]

STEP = """\
      - name: Check the staged page
        uses: ./{action}
        with:
          whole-tree: {value}
"""
NEXT = """\
      # whole-tree-ok: this comment belongs to the next step
      - name: Next
        run: 'true'
"""


@pytest.fixture(autouse=True)
def not_restored(monkeypatch):
    monkeypatch.delenv("GHA_WORKFLOWS_RESTORED", raising=False)


@pytest.fixture
def run(tmp_path, capsys):
    """Write a selftest holding `steps`, audit it, and return (code, output)."""

    def _run(steps, name="_selftest.yml"):
        for action, inputs in (("limited", "globs"), ("pathy", "paths"), ("bare", "fail")):
            (tmp_path / action).mkdir(exist_ok=True)
            (tmp_path / action / "action.yml").write_text(
                f"name: x\ninputs:\n  whole-tree:\n    default: 'false'\n  {inputs}:\n    default: ''\n"
            )
        workflows = tmp_path / ".github" / "workflows"
        workflows.mkdir(parents=True, exist_ok=True)
        (workflows / name).write_text(f"on: push\njobs:\n  demo:\n    steps:\n{steps}")
        code = scope.main(["--root", str(tmp_path)])
        captured = capsys.readouterr()
        return code, captured.out + captured.err

    return _run


def step(action="limited", value="'true'"):
    return STEP.format(action=action, value=value)


@pytest.mark.parametrize("action", ["limited", "pathy"])
@pytest.mark.parametrize("value", ["'true'", "true", "'TRUE'"])
def test_unscoped_step_fails(run, action, value):
    code, out = run(step(action, value))
    assert code == 1
    assert "file=.github/workflows/_selftest.yml,line=5::job 'demo'" in out


def test_content_checks_selftest_is_read_too(run):
    assert run(step(), name="_selftest-content-checks.yml")[0] == 1


@pytest.mark.parametrize("action, key", [("limited", "globs"), ("pathy", "paths")])
def test_a_limit_passes(run, action, key):
    assert run(step(action) + f"          {key}: '_ci-demo/**'\n")[0] == 0


def test_an_input_the_check_does_not_declare_is_no_limit(run):
    assert run(step() + "          paths: '_ci-demo/**'\n")[0] == 1


@pytest.mark.parametrize(
    "value", ["", " ", "*.qmd", "**/*.qmd", ".", "./*.qmd", "_ci-demo/** *.md", "_ci-*/**"]
)
def test_a_pattern_that_starts_anywhere_is_not_a_limit(run, value):
    assert run(step() + f"          globs: '{value}'\n")[0] == 1


def test_paths_ignore_is_not_a_limit(run):
    assert run(step() + "          paths-ignore: 'website/**'\n")[0] == 1


def test_an_allow_comment_with_a_reason_passes(run):
    comment = "        # whole-tree-ok: this repository must be clean\n"
    assert run(step().replace("        with:\n", comment + "        with:\n"))[0] == 0


def test_an_allow_comment_with_no_reason_fails(run):
    comment = "        # whole-tree-ok:\n"
    assert run(step().replace("        with:\n", comment + "        with:\n"))[0] == 1


def test_the_next_steps_comment_does_not_count(run):
    assert run(step() + NEXT)[0] == 1


def test_a_previous_steps_comment_does_not_count(run):
    allowed = step().replace("        with:\n", "        # whole-tree-ok: a reason\n        with:\n")
    code, out = run(allowed + step())
    assert code == 1
    assert "1 unscoped" in out


def test_a_check_with_neither_input_is_counted_not_reported(run):
    code, out = run(step("bare"))
    assert code == 0
    assert "read 1 whole-tree step(s) in 1 file(s); 1 call a check with no globs" in out


def test_other_workflows_are_not_read(run):
    run(step() + "          globs: '_ci-demo/**'\n")
    assert run(step(), name="other.yml")[0] == 0


def test_no_whole_tree_step_is_an_error(run):
    assert run(step(value="'false'"))[0] == 2


def default_globs():
    """Yield each check whose script names its default globs."""
    for script in sorted(ROOT.glob("check-*/check-*.py")):
        match = re.search(r'^_?DEFAULT_GLOBS = "(.*)"$', script.read_text(), re.MULTILINE)
        if match and script.stem == script.parent.name:
            yield pytest.param(script.parent, match[1], id=script.stem)


@pytest.mark.parametrize("check, expected", list(default_globs()))
def test_the_default_globs_reach_the_script(check, expected):
    """The fixture steps set globs, so no step would catch a broken default."""
    action = yaml.safe_load((check / "action.yml").read_text())["inputs"]
    workflow = ROOT / ".github" / "workflows" / f"{check.name}.yml"
    called = yaml.safe_load(workflow.read_text())[True]["workflow_call"]["inputs"]
    assert action["globs"]["default"] == called["globs"]["default"] == expected


def test_a_missing_action_is_an_error(run):
    code, out = run(step("absent"))
    assert code == 2
    assert "could not be examined" in out
