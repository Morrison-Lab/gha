"""Tests for run-content-checks.py (gha#1848)."""

import importlib.util
import io
import json
import os
import re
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


INSTALL_STEP = "    - shell: bash\n      run: " + rcc.INSTALL + "\n"


def test_a_step_that_installs_the_bundles_requirements_is_allowed(tmp_path):
    text = UNIFORM.replace("  steps:\n", "  steps:\n" + INSTALL_STEP)
    check = rcc.load_check(write_action(tmp_path, "check-x", text))
    assert check is not None and check.script.name == "check-x.py"
    assert (rcc.GHA_ROOT / "content-checks" / "requirements.txt").is_file()


@pytest.mark.parametrize("run", ["python3 -m pip install --quiet pyyaml==6.0.3",
                                 rcc.INSTALL + " sympy",
                                 rcc.INSTALL + " && true"])
def test_any_other_install_step_keeps_a_check_out(tmp_path, run):
    text = UNIFORM.replace("  steps:\n", "  steps:\n" + INSTALL_STEP.replace(rcc.INSTALL, run))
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


@pytest.mark.parametrize("own, setting, expected", [
    ("tests, vendor", {}, "tests, vendor,docs/**"),  # the shared list adds to it
    ("", {}, "docs/**"),  # nothing to add to
    ("tests, vendor", {"paths-ignore": "a/**"}, "a/**"),  # a per-check list replaces it
])
def test_shared_paths_ignore_keeps_a_checks_own_list(tmp_path, own, setting, expected):
    text = UNIFORM.replace(
        "  globs:\n", f"  paths-ignore:\n    default: '{own}'\n  globs:\n", 1).replace(
        "        XX_GLOBS:", "        XX_IGNORE: ${{ inputs.paths-ignore }}\n        XX_GLOBS:", 1)
    check = rcc.load_check(write_action(tmp_path, "check-a", text))
    assert check is not None
    config = {"defaults": {"paths-ignore": "docs/**"}, "checks": {"check-a": setting}}
    runs = rcc.plan({"check-a": check}, config, "", False)
    assert runs[0][1]["paths-ignore"] == expected


def test_bundled_own_ignore_lists_are_comma_separated():
    # plan() joins the lists with a comma, so a list in another form would break.
    lists = {name: check.defaults.get("paths-ignore", "")
             for name, check in rcc.discover().items()}
    assert lists["check-one-function-per-file"]  # the loop has something to test
    for name, own in lists.items():
        assert ":(" not in own and "\n" not in own, name
        assert " " not in own.replace(", ", ","), name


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
    {"checks": {"check-a": {"globs": ["*.md", "*.qmd"]}}},  # a list, not a string
    {"defaults": {"globs": ["*.md", "*.qmd"]}},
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
    for name in ("check-heading-titles", "check-term-links", "check-stub-sections",
                 "check-forward-crossrefs"):
        assert name in checks
    for check in checks.values():
        assert check.script.is_file(), check.script
        assert "base-ref" in check.defaults


def test_website_suite_leaves_bundled_checks_off():
    """A repository that calls the suite and the bundle runs no check twice."""
    root = SCRIPT.parent.parent
    action = (root / "check-quarto-website" / "action.yml").read_text(encoding="utf-8")
    texts = [action]
    workflows = root / ".github" / "workflows"
    # A review of a workflow-editing PR runs on main's copies (gha#765).
    if not (workflows / ".restored-from-default-branch").exists():
        texts.append((workflows / "check-quarto-website.yml").read_text(encoding="utf-8"))
    shared = [
        name
        for name in rcc.discover()
        if f"uses: Morrison-Lab/gha/{name}@" in action
    ]
    assert "check-orphaned-images" in shared
    for name in shared:
        for text in texts:
            default = re.search(
                rf"^ +{name}:\n(?: +(?:description|type): .*\n)+ +default: (.*)$",
                text,
                re.MULTILINE,
            )
            assert default, name
            assert default.group(1).strip("'") == "false", name


def test_reference_page_lists_what_each_other_suite_shares():
    """The page's table names every suite with bundled checks, and all of them."""
    root = SCRIPT.parent.parent
    bundled = rcc.discover()
    shared = {}
    for action in root.glob("*/action.yml"):
        text = action.read_text(encoding="utf-8")
        names = {n for n in bundled if f"uses: Morrison-Lab/gha/{n}@" in text}
        if names:
            shared[action.parent.name] = names
    del shared["check-quarto-website"]  # off by default there, tested above
    page = (root / "website" / "reference" / "content-checks.qmd").read_text(encoding="utf-8")
    rows = re.findall(r"^\| \[`(check-[\w-]+)\.yml`\]\(\S+\) \| (.*) \|$", page, re.MULTILINE)
    listed = {suite: set(re.findall(r"`([\w-]+)`", checks)) for suite, checks in rows}
    assert listed == shared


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


def test_a_check_can_tell_that_the_bundle_runs_it(tmp_path, monkeypatch):
    script = tmp_path / "check-x.py"
    script.write_text("import os, sys\nsys.exit(os.environ.get('CONTENT_CHECKS_BUNDLE') != 'true')\n")
    monkeypatch.setenv("RUN_CHECK_SUMMARY", str(tmp_path / "summary.md"))
    assert rcc.run(rcc.Check("check-x", script, {}), {}) == 0


@pytest.mark.parametrize("rows_file", [None, "", "rows.md"])
def test_a_checks_own_summary_section_follows_the_result_table(tmp_path, monkeypatch, rows_file):
    names = ("check-a", "check-b")
    for name in names:
        script = tmp_path / f"{name}.py"
        script.write_text(
            "import os\n"
            "with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as handle:\n"
            f"    handle.write('### Section of {name}\\n\\n')\n")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.delenv("RUN_CHECK_SUMMARY", raising=False)
    if rows_file is not None:
        monkeypatch.setenv("RUN_CHECK_SUMMARY", rows_file and str(tmp_path / rows_file))
    runs = [(rcc.Check(name, tmp_path / f"{name}.py", {}, {}), {}) for name in names]
    assert rcc.run_all(runs) == []
    table = ("| Check | Result | Exit code |\n| --- | --- | --- |\n"
             "| check-a | pass | 0 |\n| check-b | pass | 0 |\n")
    sections = "\n### Section of check-a\n\n### Section of check-b\n\n"
    if rows_file:
        assert (tmp_path / rows_file).read_text() == table
        assert summary.read_text() == sections
    else:
        assert summary.read_text() == table + sections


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


EXEMPTABLE = UNIFORM.replace(
    "  fail:\n    default: true\n",
    "  fail:\n    default: true\n  exempt:\n    default: 'false'\n").replace(
    "        XX_FAIL: ${{ inputs.fail }}\n",
    "        XX_FAIL: ${{ inputs.fail }}\n        XX_EXEMPT: ${{ inputs.exempt }}\n")


def exemptable_checks(tmp_path, *names):
    out = {}
    for name in names:
        check = rcc.load_check(write_action(tmp_path, name, EXEMPTABLE))
        assert check is not None
        out[name] = check
    return out


def test_label_exempts_only_its_own_check(tmp_path):
    checks = exemptable_checks(tmp_path, "check-pr-concerns", "check-pr-size")
    runs = dict((c.name, v) for c, v in rcc.plan(
        checks, {}, "HEAD^1", False, labels=["Mixed-OK", "docs"]))
    assert runs["check-pr-concerns"]["exempt"] == "true"  # case-insensitive
    assert "exempt" not in runs["check-pr-size"]
    runs = dict((c.name, v) for c, v in rcc.plan(
        checks, {}, "HEAD^1", False, labels=["size-exempt"]))
    assert runs["check-pr-size"]["exempt"] == "true"
    assert "exempt" not in runs["check-pr-concerns"]
    assert checks["check-pr-size"].environment(runs["check-pr-size"])["XX_EXEMPT"] == "true"


def test_no_labels_leaves_checks_unexempt(tmp_path):
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    runs = rcc.plan(checks, {}, "HEAD^1", False)
    assert runs[0][0].environment(runs[0][1])["XX_EXEMPT"] == "false"


def test_config_renames_an_exempt_label(tmp_path):
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    config = {"exempt-labels": {"check-pr-concerns": "split-later"}}
    assert "exempt" not in rcc.plan(checks, config, "", False, labels=["mixed-ok"])[0][1]
    assert rcc.plan(checks, config, "", False, labels=["split-later"])[0][1]["exempt"] == "true"
    with pytest.raises(rcc.ConfigError):
        rcc.plan(checks, {"exempt-labels": {"check-typo": "x"}}, "", False)


def test_a_check_without_an_exempt_input_ignores_labels(tmp_path):
    check = rcc.load_check(write_action(tmp_path, "check-pr-concerns", UNIFORM))
    runs = rcc.plan({"check-pr-concerns": check}, {}, "", False, labels=["mixed-ok"])
    assert "exempt" not in runs[0][1]


def test_end_to_end_mixed_ok_label_lifts_check_pr_concerns(tmp_path):
    """Run the real check-pr-concerns through the bundle on a mixed diff."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")  # phi-allow
    git(repo, "config", "user.name", "t")
    (repo / "README.md").write_text("x\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    (repo / "chapters").mkdir()
    (repo / "chapters" / "new.qmd").write_text("# New\n")
    (repo / "_quarto-website.yml").write_text("project: x\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "mixed")
    config = repo / "cc.yml"
    config.write_text("checks:\n" + "".join(
        f"  {n}: false\n" for n in rcc.discover() if n != "check-pr-concerns"))
    labels = tmp_path / "labels.txt"

    def bundle(text):
        labels.write_text(text)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
        env["RUN_CHECK_SUMMARY"] = str(tmp_path / "summary.md")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--base-ref", "HEAD~1", "--config", str(config),
             "--input-file", f"pr-labels={labels}"],
            cwd=repo, capture_output=True, text=True, env=env)

    proc = bundle('["docs"]')
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "title=check-pr-concerns" in proc.stdout
    proc = bundle('[\n  "docs",\n  "mixed-ok"\n]')
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("config", [
    {"exempt-labels": {"check-a": "x"}},  # check-a declares no exempt input
    {"exempt-labels": {"check-pr-concerns": ""}},  # empty label
    {"exempt-labels": {"check-pr-concerns": None}},  # null label
    {"exempt-labels": {"check-pr-concerns": "  "}},  # blank label
    {"exempt-labels": {"check-pr-concerns": ["mixed-ok"]}},  # a list, not a string
    {"exempt-labels": {"check-pr-concerns": {"label": "x"}}},  # a mapping
    {"exempt-labels": {"check-pr-concerns": False}},  # a boolean
    {"exempt-labels": {"check-pr-concerns": 5}},  # a number
    {"exempt-labels": {123: "x"}},  # a key that is not a check name
    {"exempt-labels": ["check-pr-concerns"]},  # not a mapping
    {"exempt-labels": []},  # an empty list is not a mapping either
    {"exempt-labels": False},
    {"exempt-labels": ""},
])
def test_bad_exempt_labels_are_rejected(tmp_path, config):
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    checks["check-a"] = rcc.load_check(write_action(tmp_path, "check-a", UNIFORM))
    with pytest.raises(rcc.ConfigError):
        rcc.plan(checks, config, "", False)


def test_main_reads_pr_labels_as_json(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(rcc, "discover", lambda: exemptable_checks(tmp_path, "check-pr-size"))
    monkeypatch.setattr(rcc, "plan", lambda *a, **k: seen.append(a[-1]) or [])
    rcc.main(["--config", str(tmp_path / "none.yml"), "--list",
              "--input", 'pr-labels=["docs", "[WIP]", "size-exempt"]'])
    assert seen == [["docs", "[WIP]", "size-exempt"]]


@pytest.mark.parametrize("payload, current, exempt", [
    ("[]", ["mixed-ok"], "true"),  # added after the event
    ('["mixed-ok"]', [], "false"),  # removed after the event
])
def test_main_reads_the_labels_as_they_are_now(tmp_path, monkeypatch, payload, current, exempt):
    """A re-run repeats the event's old labels (gha#3267)."""
    seen = []
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    monkeypatch.setattr(rcc, "discover", lambda: checks)
    monkeypatch.setattr(rcc, "run_all", lambda runs: seen.extend(runs) or [])
    event = tmp_path / "event.json"
    event.write_text('{"pull_request": {"number": 7}}')
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("PR_BODY_TOKEN", "job-token")
    reply = json.dumps({"labels": [{"name": name} for name in current]}).encode()
    monkeypatch.setattr(rcc.prbody.urllib.request, "urlopen",
                        lambda *a, **k: io.BytesIO(reply))
    assert rcc.main(["--config", str(tmp_path / "none.yml"),
                     "--input", f"pr-labels={payload}"]) == 0
    [(check, values)] = seen
    assert check.environment(values)["XX_EXEMPT"] == exempt


def test_parse_labels_reads_a_json_array_whole():
    # The reusable workflow passes toJSON of the payload's label names, so a
    # name holding a comma or a bracket stays one name.
    assert rcc.parse_labels('[\n  "not, mixed-ok",\n  "[WIP]"\n]') == ["not, mixed-ok", "[WIP]"]
    assert rcc.parse_labels('["null"]') == ["null"]
    assert rcc.parse_labels("[]") == []
    assert rcc.parse_labels("null") == []
    assert rcc.parse_labels("") == []


@pytest.mark.parametrize("text", [
    '["docs", 1]', '["docs", null]', "[not json", '{"a": "b"}', '"docs"',
    "docs,mixed-ok",  # a plain list is not the JSON the workflow passes
])
def test_parse_labels_rejects_a_bad_json_value(text):
    with pytest.raises(rcc.ConfigError):
        rcc.parse_labels(text)


def test_a_comma_label_in_json_does_not_lift_a_check(tmp_path):
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    labels = rcc.parse_labels('["not, mixed-ok"]')
    assert "exempt" not in rcc.plan(checks, {}, "", False, labels=labels)[0][1]


def test_read_config_accepts_exempt_labels(tmp_path):
    path = tmp_path / "content-checks.yml"
    path.write_text("exempt-labels:\n  check-pr-concerns: split-later\n")
    config = rcc.read_config(path)
    checks = exemptable_checks(tmp_path, "check-pr-concerns")
    runs = rcc.plan(checks, config, "", False, labels=["split-later"])
    assert runs[0][1]["exempt"] == "true"
