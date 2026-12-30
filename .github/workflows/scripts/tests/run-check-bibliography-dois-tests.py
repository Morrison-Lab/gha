#!/usr/bin/env python3
"""Offline unit and integration tests for check-bibliography-dois (gha#982).

Validates:
- check-bibliography-dois.R contains retry logic for 5xx/429 and downgrades persistent 5xx to warning
- check-bibliography-dois.R guards top-level execution with sys.nframe() == 0L
- check-bibliography-dois/action.yml is valid composite action
- Reusable workflow .github/workflows/check-bibliography-dois.yml is valid workflow_call
- The repeated-key input is off by default and reaches the script from each workflow
- Executes R unit tests via Rscript if Rscript is available on PATH
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
try:
    import yaml
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

REPO_ROOT = Path(__file__).resolve().parents[4]


def test_r_script_structure():
    failures = []
    r_script_path = REPO_ROOT / "check-bibliography-dois" / "check-bibliography-dois.R"
    if not r_script_path.exists():
        return [f"Missing R script: {r_script_path}"]

    content = r_script_path.read_text(encoding="utf-8")

    # Check for exponential backoff and retry on 5xx and 429
    required_patterns = [
        ("max_attempts", "Function parameter or loop variable max_attempts missing"),
        ("backoff_base_sec", "Exponential backoff parameter backoff_base_sec missing"),
        ("code >= 500 && code <= 599", "5xx range check missing"),
        ("code == 429", "429 rate limit check missing"),
        ("resolver unavailable, not verified", "Warning message for persistent 5xx missing"),
        ("sys.nframe() == 0L", "Guard against executing main on source missing"),
        ("check_bibliography_dois.testing", "Testing option override check missing"),
        ("warnings_count", "Tracking warnings_count missing"),
    ]

    for pattern, msg in required_patterns:
        if pattern not in content:
            failures.append(f"{pattern} not found: {msg}")

    return failures


def test_action_and_workflow_structure():
    failures = []
    action_path = REPO_ROOT / "check-bibliography-dois" / "action.yml"
    if not action_path.exists():
        return [f"Missing composite action: {action_path}"]

    if HAVE_YAML:
        with open(action_path, "r", encoding="utf-8") as f:
            action_data = yaml.safe_load(f)
        if not action_data or action_data.get("runs", {}).get("using") != "composite":
            failures.append("check-bibliography-dois/action.yml is not a composite action")
    else:
        text = action_path.read_text(encoding="utf-8")
        if "using: composite" not in text and "using: 'composite'" not in text:
            failures.append("check-bibliography-dois/action.yml does not declare using: composite")

    wf_path = REPO_ROOT / ".github" / "workflows" / "check-bibliography-dois.yml"
    if not wf_path.exists():
        return [f"Missing reusable workflow: {wf_path}"]

    if HAVE_YAML:
        with open(wf_path, "r", encoding="utf-8") as f:
            wf_data = yaml.safe_load(f)
        on_data = (wf_data.get("on") or wf_data.get(True) or {}) if wf_data else {}
        if not wf_data or "workflow_call" not in on_data:
            failures.append("check-bibliography-dois.yml is not a workflow_call workflow")
        # A self-hosted runner has no sudo for the R setup steps, and the caller
        # may not know its CI_RUNNER variable put the job on one (gha#1901).
        step = wf_data["jobs"]["check-dois"]["steps"][-1]
        toolchain = step["with"]["preinstalled-toolchain"]
        for part in ("inputs.preinstalled-toolchain", "||", "runner.environment == 'self-hosted'"):
            if part not in toolchain:
                failures.append(f"preinstalled-toolchain lacks {part}: {toolchain}")
    else:
        text = wf_path.read_text(encoding="utf-8")
        if "workflow_call:" not in text and "workflow_call" not in text:
            failures.append("check-bibliography-dois.yml does not declare workflow_call")

    return failures


def step_of(path, name):
    """The step called `name` in an action or a one-job workflow, and its file's inputs."""
    data = yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))
    on_data = data.get("on") or data.get(True)
    if on_data:
        [job] = data["jobs"].values()
        steps, inputs = job["steps"], on_data["workflow_call"]["inputs"]
    else:
        steps, inputs = data["runs"]["steps"], data["inputs"]
    [step] = [step for step in steps if step.get("name") == name]
    return step, inputs


def test_repeated_keys_wiring():
    """Every caller-facing file has the input off by default and hands it on."""
    own, suite = "fail-on-repeated-keys", "bib-fail-on-repeated-keys"
    links = [
        (".github/workflows/check-bibliography-dois.yml", "Check bibliography DOIs", own, own),
    ]
    for kind in ("book", "manuscript", "website"):
        links += [
            (f".github/workflows/check-quarto-{kind}.yml", f"Run Quarto {kind} checks", suite, suite),
            (f"check-quarto-{kind}/action.yml", "Check bibliography DOIs", suite, own),
        ]
    failures = []
    for path, name, takes, gives in links:
        step, inputs = step_of(path, name)
        if str(inputs[takes]["default"]).lower() != "false":
            failures.append(f"{path}: {takes} is not off by default")
        if step["with"].get(gives) != f"${{{{ inputs.{takes} }}}}":
            failures.append(f"{path}: {takes} does not reach {gives}")
    return failures + flag_failures(own)


def flag_failures(name):
    """Run the action's own step with a stand-in Rscript that prints its arguments."""
    step, inputs = step_of("check-bibliography-dois/action.yml", "Check bibliography DOIs")
    failures = []
    if inputs[name]["default"] != "false":
        failures.append(f"action.yml: {name} is not off by default")
    if step["env"]["FAIL_ON_REPEATED_KEYS"] != f"${{{{ inputs.{name} }}}}":
        failures.append(f"action.yml: {name} does not reach the step")
    with tempfile.TemporaryDirectory() as tmp:
        stand_in = Path(tmp, "Rscript")
        stand_in.write_text('#!/bin/sh\necho "args: $*"\n', encoding="utf-8")
        stand_in.chmod(0o755)
        Path(tmp, "a.bib").touch()
        for value in ("true", "false"):
            env = dict(
                os.environ,
                PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}",
                GITHUB_ACTION_PATH=str(REPO_ROOT / "check-bibliography-dois"),
                NO_METADATA_CHECK="false",
                INCLUDE_SUBMODULES="false",
                FAIL_ON_REPEATED_KEYS=value,
            )
            proc = subprocess.run(
                ["bash", "-c", step["run"]], cwd=tmp, env=env, capture_output=True, text=True
            )
            given = f"--{name}" in proc.stdout
            if "a.bib" not in proc.stdout.split("args:")[-1] or given != (value == "true"):
                failures.append(f"action.yml: {name}={value} ran with {proc.stdout!r} {proc.stderr!r}")
    return failures


def test_r_unit_tests():
    rscript = shutil.which("Rscript")
    if not rscript:
        print("Rscript not found on PATH; skipping live R test execution.")
        return []

    test_file = REPO_ROOT / "check-bibliography-dois" / "tests" / "test-check-bibliography-dois.R"
    if not test_file.exists():
        return [f"Missing R test file: {test_file}"]

    proc = subprocess.run(
        [rscript, str(test_file)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return [
            f"R unit tests failed (exit code {proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        ]

    print("Live R unit tests passed:\n" + proc.stdout.strip())
    return []


def main():
    all_failures = []
    all_failures.extend(test_r_script_structure())
    all_failures.extend(test_action_and_workflow_structure())
    if HAVE_YAML:
        all_failures.extend(test_repeated_keys_wiring())
    all_failures.extend(test_r_unit_tests())

    if all_failures:
        print(f"FAILED ({len(all_failures)} failure(s)):", file=sys.stderr)
        for fail in all_failures:
            print(f"  - {fail}", file=sys.stderr)
        sys.exit(1)

    print("All check-bibliography-dois offline tests passed.")


if __name__ == "__main__":
    main()
