#!/usr/bin/env python3
"""Validates the bundled repository actions and workflows.

Checks:
- All 6 composite actions exist with valid YAML and runs.using == 'composite'
- All 6 reusable workflows exist with valid YAML and on.workflow_call
- All 6 example files exist in examples/
- All 6 reference pages exist in website/reference/ and are registered in website/_quarto.yml
- Input consistency between composite actions and reusable workflows
- `warn-only` reaches every step that takes `fail`, under the name of its flag
- Each diff base is `HEAD^1` on a pull request when the caller names none
"""

import re
import sys
from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]

BUNDLED_CAPABILITIES = [
    "check-repo-hygiene",
    "check-quarto-website",
    "check-quarto-book",
    "check-quarto-manuscript",
    "check-r-package",
    "check-python-package",
]


# An empty base means "examine every image" there, so it has no default.
NO_DEFAULT_BASE = {"orphaned-images-base-ref"}


def warn_only_failures(cap, steps):
    """Every step whose check takes `fail` reads `warn-only` under its flag.

    `contains()` matches substrings, so no flag may be part of another.
    """
    failures = []
    flags = []
    for step in steps:
        flag = re.match(r"inputs\.([a-z-]+) ", step.get("if", ""))
        callee = re.fullmatch(r"Morrison-Lab/gha/([a-z-]+)@v3", step.get("uses", ""))
        if not flag or not callee:
            continue
        declared = yaml.safe_load((REPO_ROOT / callee[1] / "action.yml").read_text(encoding="utf-8"))
        if "fail" not in declared.get("inputs", {}):
            continue
        fail = str(step.get("with", {}).get("fail", ""))
        if re.fullmatch(r"\$\{\{ inputs\.[a-z-]+-fail \}\}", fail):
            continue
        flags.append(flag[1])
        wanted = f"${{{{ contains(inputs.warn-only, '{flag[1]}') && 'false' || inputs.fail }}}}"
        if fail != wanted:
            failures.append(f"{cap}/action.yml step '{step.get('name')}' ignores warn-only: {fail!r}")
    if not flags:
        failures.append(f"{cap}/action.yml has no step that reads warn-only")
    for one in flags:
        for other in flags:
            if one != other and one in other:
                failures.append(f"{cap}: warn-only name '{other}' also matches '{one}'")
    return failures


def forwarding_failures(cap, action_data, workflow_data):
    """The workflow hands on every input, and the action uses every input."""
    failures = []
    runs = yaml.safe_dump(action_data["runs"], width=float("inf"))
    for name in action_data["inputs"]:
        if not re.search(rf"\binputs\.{name}(?![a-z-])", runs):
            failures.append(f"{cap}/action.yml never uses its input {name}")
    steps = [step for job in workflow_data["jobs"].values() for step in job.get("steps", [])]
    given = next(step["with"] for step in steps if f"/{cap}@" in step.get("uses", ""))
    for name, value in given.items():
        wanted = f"${{{{ inputs.{name} }}}}"
        if name.endswith("-base-ref") and name not in NO_DEFAULT_BASE:
            wanted = (f"${{{{ inputs.{name} || "
                      "(github.event_name == 'pull_request' && 'HEAD^1') || '' }}")
        if value != wanted:
            failures.append(f"{cap}.yml passes {name} as {value!r}, not {wanted!r}")
    return failures


# The sidebar entry that lists every page of website/reference (gha#1862).
REFERENCE_GLOB = r'^ *contents: "reference/\*\.qmd"$'


def test_bundled_actions():
    failures = []
    quarto_yml_path = REPO_ROOT / "website" / "_quarto.yml"
    with open(quarto_yml_path, "r", encoding="utf-8") as f:
        quarto_yml = yaml.safe_load(f)
    quarto_text = quarto_yml_path.read_text(encoding="utf-8")

    for cap in BUNDLED_CAPABILITIES:
        # 1. Action exists and is valid composite
        action_path = REPO_ROOT / cap / "action.yml"
        if not action_path.exists():
            failures.append(f"Missing composite action: {action_path}")
            continue

        with open(action_path, "r", encoding="utf-8") as f:
            action_data = yaml.safe_load(f)

        if not action_data or action_data.get("runs", {}).get("using") != "composite":
            failures.append(f"{cap}/action.yml runs.using is not 'composite'")

        action_inputs = set(action_data.get("inputs", {}).keys())

        # 2. Reusable workflow exists and is workflow_call
        wf_path = REPO_ROOT / ".github" / "workflows" / f"{cap}.yml"
        if not wf_path.exists():
            failures.append(f"Missing reusable workflow: {wf_path}")
            continue

        with open(wf_path, "r", encoding="utf-8") as f:
            wf_data = yaml.safe_load(f)

        on_data = (wf_data.get("on") or wf_data.get(True) or {}) if wf_data else {}
        if not wf_data or "workflow_call" not in on_data:
            failures.append(f"{wf_path} does not declare 'on.workflow_call'")

        wf_inputs = set(
            on_data.get("workflow_call", {}).get("inputs", {}).keys()
        )

        failures += warn_only_failures(cap, action_data["runs"]["steps"])
        failures += forwarding_failures(cap, action_data, wf_data)

        # 3. Input parity check
        missing_in_wf = action_inputs - wf_inputs
        if missing_in_wf:
            failures.append(f"{cap}: action inputs not declared in workflow: {missing_in_wf}")

        # Validate inputs passed by reusable workflow to action.yml
        jobs = wf_data.get("jobs", {}) if wf_data else {}
        for job_name, job_def in jobs.items():
            for step in job_def.get("steps", []):
                uses = step.get("uses", "")
                if uses == f"./{cap}" or uses.startswith(f"Morrison-Lab/gha/{cap}@"):
                    step_with = set(step.get("with", {}).keys())
                    undeclared_wf_with = step_with - action_inputs
                    if undeclared_wf_with:
                        failures.append(
                            f"{wf_path} job '{job_name}' step '{step.get('name')}' "
                            f"passes undeclared inputs to {cap}: {undeclared_wf_with}"
                        )
                    unforwarded_wf_with = action_inputs - step_with
                    if unforwarded_wf_with:
                        failures.append(
                            f"{wf_path} job '{job_name}' step '{step.get('name')}' "
                            f"does not forward declared inputs to {cap}: {unforwarded_wf_with}"
                        )

        if cap in ("check-quarto-website", "check-quarto-book", "check-quarto-manuscript"):
            callee_actions = [
                step.get("uses", "").split("/")[2].split("@")[0]
                for step in action_data.get("runs", {}).get("steps", [])
                if step.get("uses", "").startswith("Morrison-Lab/gha/")
            ]
            for required_step in (
                "check-quarto-links",
                "check-orphaned-images",
                "check-typed-output",
                "check-informal-definitions",
            ):
                if required_step not in callee_actions:
                    failures.append(
                        f"{cap}/action.yml is missing required callee step: {required_step}"
                    )

        # Validate inputs passed by composite action steps to callee actions
        for step in action_data.get("runs", {}).get("steps", []):
            uses = step.get("uses", "")
            if uses.startswith("Morrison-Lab/gha/"):
                # Parse action name: e.g. Morrison-Lab/gha/check-junk-files@v2 -> check-junk-files
                callee_name = uses.split("/")[2].split("@")[0]
                callee_action_path = REPO_ROOT / callee_name / "action.yml"
                if not callee_action_path.exists():
                    callee_action_path = REPO_ROOT / ".github" / "actions" / callee_name / "action.yml"
                if callee_action_path.exists():
                    with open(callee_action_path, "r", encoding="utf-8") as f:
                        callee_data = yaml.safe_load(f)
                    callee_declared_inputs = set(callee_data.get("inputs", {}).keys()) if callee_data else set()
                    step_with = set(step.get("with", {}).keys())
                    undeclared_callee_with = step_with - callee_declared_inputs
                    if undeclared_callee_with:
                        failures.append(
                            f"{cap}/action.yml step '{step.get('name')}' passes undeclared inputs "
                            f"to {callee_name}: {undeclared_callee_with}"
                        )
                else:
                    failures.append(f"{cap}/action.yml step '{step.get('name')}' references unknown callee {callee_name}")

        # 4. Example file exists
        example_path = REPO_ROOT / "examples" / f"{cap}.yml"
        if not example_path.exists():
            failures.append(f"Missing example file: {example_path}")
        else:
            with open(example_path, "r", encoding="utf-8") as f:
                yaml.safe_load(f)

        # 5. Reference page exists
        ref_path = REPO_ROOT / "website" / "reference" / f"{cap}.qmd"
        if not ref_path.exists():
            failures.append(f"Missing reference documentation: {ref_path}")

        # 6. Sidebar registration: by the glob over every reference page, or by name
        ref_entry = f"reference/{cap}.qmd"
        if not re.search(REFERENCE_GLOB, quarto_text, re.M) and ref_entry not in quarto_text:
            failures.append(f"{ref_entry} is not registered in website/_quarto.yml")

        print(f"OK   {cap}: action, workflow, example, and reference doc valid")

    if failures:
        print("\nFailures:")
        for fail in failures:
            print(f"  ::error::{fail}")
        return 1

    print(f"\nAll {len(BUNDLED_CAPABILITIES)} bundled capabilities verified cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(test_bundled_actions())
