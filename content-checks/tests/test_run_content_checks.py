"""Tests for run-content-checks.py (gha#1848)."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "run-content-checks.py"
spec = importlib.util.spec_from_file_location("rcc", SCRIPT)
rcc = importlib.util.module_from_spec(spec)
sys.modules["rcc"] = rcc
spec.loader.exec_module(rcc)

UNIFORM = """\
name: x
inputs:
  python-version:
    default: '3.x'
  base-ref:
    default: ''
  whole-tree:
    default: 'false'
  globs:
    default: '*.qmd'
  fail:
    default: true
runs:
  using: composite
  steps:
    - uses: actions/setup-python@abc
    - shell: bash
      env:
        XX_BASE_REF: ${{ inputs.base-ref }}
        XX_WHOLE_TREE: ${{ inputs.whole-tree }}
        XX_GLOBS: ${{ inputs.globs }}
        XX_FAIL: ${{ inputs.fail }}
      run: python3 -u "$GITHUB_ACTION_PATH/check-x.py"
"""


def write_action(root, name, text):
    d = root / name
    d.mkdir()
    (d / "action.yml").write_text(text)
    return d / "action.yml"


def test_uniform_action_is_bundled(tmp_path):
    check = rcc.load_check(write_action(tmp_path, "check-x", UNIFORM))
    assert check is not None
    assert check.script.name == "check-x.py"
    assert check.defaults["fail"] == "true"  # a YAML boolean arrives as text
    env = check.environment({"globs": "*.md"})
    assert env == {"XX_BASE_REF": "", "XX_WHOLE_TREE": "false",
                   "XX_GLOBS": "*.md", "XX_FAIL": "true"}


@pytest.mark.parametrize("change", [
    ("  base-ref:\n    default: ''\n", ""),  # not diff-scoped
    ("- uses: actions/setup-python@abc", "- uses: actions/checkout@abc"),  # another step
    ('run: python3 -u "$GITHUB_ACTION_PATH/check-x.py"',
     'run: pip install foo && python3 -u "$GITHUB_ACTION_PATH/check-x.py"'),  # setup in run
    ("XX_FAIL: ${{ inputs.fail }}", "XX_FAIL: ${{ inputs.fail || 'true' }}"),  # an expression
    ("XX_FAIL: ${{ inputs.fail }}", "XX_FAIL: ${{ inputs.nope }}"),  # undeclared input
])
def test_non_uniform_action_is_not_bundled(tmp_path, change):
    old, new = change
    assert old in UNIFORM
    text = UNIFORM.replace(old, new)
    assert rcc.load_check(write_action(tmp_path, "check-x", text)) is None


def make_checks(tmp_path):
    a = rcc.load_check(write_action(tmp_path, "check-a", UNIFORM))
    b = rcc.load_check(write_action(tmp_path, "check-b", UNIFORM.replace(
        "  globs:\n    default: '*.qmd'\n", "").replace(
        "        XX_GLOBS: ${{ inputs.globs }}\n", "")))
    assert a is not None and b is not None
    return {"check-a": a, "check-b": b}


def test_plan_order_and_precedence(tmp_path):
    checks = make_checks(tmp_path)
    config = {"defaults": {"globs": "*.md", "fail": False},
              "checks": {"check-a": {"fail": "true"}}}
    runs = rcc.plan(checks, config, "HEAD^1", False)
    assert [c.name for c, _ in runs] == ["check-a", "check-b"]
    a, b = runs[0][1], runs[1][1]
    assert a["globs"] == "*.md" and a["fail"] == "true"  # per-check beats defaults
    assert "globs" not in b  # a default goes only where the input exists
    assert b["fail"] == "false"
    assert a["base-ref"] == "HEAD^1" and a["whole-tree"] == "false"


def test_event_input_wins_and_whole_tree(tmp_path):
    checks = make_checks(tmp_path)
    config = {"checks": {"check-a": {"globs": "*.Rmd"}}}
    runs = rcc.plan(checks, config, "", True, {"globs": "*.txt", "pr-body": "x"})
    assert runs[0][1]["globs"] == "*.txt"
    assert "pr-body" not in runs[0][1]
    assert runs[0][1]["whole-tree"] == "true"


def test_turning_a_check_off(tmp_path):
    runs = rcc.plan(make_checks(tmp_path), {"checks": {"check-a": False}}, "", False)
    assert [c.name for c, _ in runs] == ["check-b"]


def test_only_skips_a_check_turned_off_but_refuses_an_unknown_name(
        tmp_path, monkeypatch, capsys):
    checks = make_checks(tmp_path)
    monkeypatch.setattr(rcc, "discover", lambda: checks)
    config = tmp_path / "c.yml"
    config.write_text("checks:\n  check-a: false\n")
    listed = rcc.main(["--config", str(config), "--list",
                       "--only", "check-a", "--only", "check-b"])
    out = capsys.readouterr().out
    assert listed == 0
    assert "turned off by the config: check-a" in out
    assert out.strip().splitlines()[-1] == "check-b"
    assert rcc.main(["--config", str(config), "--list", "--only", "check-typo"]) == 2


@pytest.mark.parametrize("config", [
    {"checks": {"check-typo": False}},  # unknown check
    {"checks": {"check-a": {"globz": "*.md"}}},  # unknown input
    {"checks": {"check-a": {"base-ref": "x"}}},  # reserved input
    {"defaults": {"whole-tree": True}},  # reserved default
    {"checks": {"check-a": "off"}},  # neither false nor a mapping
    {"checks": ["check-a"]},  # not a mapping
])
def test_config_errors(tmp_path, config):
    with pytest.raises(rcc.ConfigError):
        rcc.plan(make_checks(tmp_path), config, "", False)


def test_read_config_rejects_unknown_top_level_key(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text("check:\n  check-a: false\n")
    with pytest.raises(rcc.ConfigError):
        rcc.read_config(path)
    assert rcc.read_config(tmp_path / "missing.yml") == {}


def test_parse_inputs(tmp_path):
    body = tmp_path / "body.md"
    body.write_text("removed-content-ok: moved\n")
    got = rcc.parse_inputs(["a=b=c"], [f"pr-body={body}"])
    assert got == {"a": "b=c", "pr-body": "removed-content-ok: moved\n"}
    for bad in (["noequals"], ["base-ref=x"]):
        with pytest.raises(rcc.ConfigError):
            rcc.parse_inputs(bad, [])


def test_live_discovery_finds_the_lab_checks():
    checks = rcc.discover()
    # Floors, not exact counts, so adding a check does not break the test.
    assert len(checks) >= 90
    for name in ("check-heading-titles", "check-term-links", "check-stub-sections"):
        assert name in checks
    for check in checks.values():
        assert check.script.is_file(), check.script
        assert "base-ref" in check.defaults


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_end_to_end_runs_a_check_on_a_diff(tmp_path):
    """Run the real check-heading-titles through the bundle on a throwaway repo."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")  # phi-allow
    git(repo, "config", "user.name", "t")
    (repo / "page.qmd").write_text("# Page\n\n## Fitting the model\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    config = repo / "cc.yml"
    config.write_text("checks:\n" + "".join(
        f"  {n}: false\n" for n in rcc.discover() if n != "check-heading-titles"))

    def bundle():
        env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
        env["RUN_CHECK_SUMMARY"] = str(tmp_path / "summary.md")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--base-ref", "HEAD~1", "--config", str(config)],
            cwd=repo, capture_output=True, text=True, env=env)

    (repo / "page.qmd").write_text("# Page\n\n## Fitting the model\n\n## What the fit means\n")
    git(repo, "commit", "-qam", "bad heading")
    proc = bundle()
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "title=check-heading-titles" in proc.stdout
    assert "1 check(s) to run" in proc.stdout

    (repo / "page.qmd").write_text("# Page\n\n## Fitting the model\n\n## Reading the fit\n")
    git(repo, "commit", "-qam", "good heading")
    proc = bundle()
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_a_whole_tree_by_default_check_is_diff_scoped(tmp_path):
    text = UNIFORM.replace("  whole-tree:\n    default: 'false'\n",
                           "  diff-scoped:\n    default: 'false'\n").replace(
        "XX_WHOLE_TREE: ${{ inputs.whole-tree }}",
        "XX_DIFF_SCOPED: ${{ inputs.diff-scoped }}")
    check = rcc.load_check(write_action(tmp_path, "check-d", text))
    assert check is not None
    checks = {"check-d": check}
    runs = rcc.plan(checks, {}, "HEAD^1", False)
    assert runs[0][1]["diff-scoped"] == "true"
    assert "whole-tree" not in runs[0][1]
    assert rcc.plan(checks, {}, "", True)[0][1]["diff-scoped"] == "false"
    with pytest.raises(rcc.ConfigError):
        rcc.plan(checks, {"checks": {"check-d": {"diff-scoped": "false"}}}, "", False)
