#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Assert the contracts of the pkgdown reusable workflow and its composite.

`_selftest-r-packages.yml` builds a fixture site with `./pkgdown` on a hosted runner. It
cannot run the cluster build or a deploy, so what can go wrong there without a
red check is the YAML: a pull request that deploys, a build on a self-hosted
runner, or a cluster build that falls back to one.

Usage::

    python3 run-pkgdown-workflow-tests.py
    python3 run-pkgdown-workflow-tests.py --self-test
"""

from __future__ import annotations

import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[4]
WORKFLOW = ROOT / ".github" / "workflows" / "pkgdown.yml"
ACTION = ROOT / "pkgdown" / "action.yml"

ON = "inputs.cluster-check || (github.event.repository.private && vars.CI_CLUSTER_CHECK == 'true')"
RUNNER = (
    "inputs.cluster-runs-on || (github.event.repository.private && vars.CI_RUNNER_CLUSTER)"
    " || (github.event.repository.private && vars.CI_RUNNER)"
)
DEPLOY = (
    "inputs.deploy && !startsWith(github.event_name, 'pull_request')"
    " && (github.ref_name == github.event.repository.default_branch || github.ref_type == 'tag')"
)


def check(workflow: str, action: str) -> list[str]:
    """Return the contract violations found in the two files' text."""
    problems = []

    def want(ok: bool, problem: str) -> None:
        if not ok:
            problems.append(problem)

    doc = yaml.safe_load(workflow)
    inputs = doc[True]["workflow_call"]["inputs"]
    build, deploy = doc["jobs"]["build"], doc["jobs"]["deploy"]
    want(inputs["cluster-check"]["default"] is False, "cluster-check must default to false")
    want(build["runs-on"] == f"${{{{ ({ON}) && ({RUNNER}) || 'ubuntu-latest' }}}}",
         "a build off the cluster must run on a hosted runner")
    want(build["permissions"] == {"contents": "read"}, "the build needs exactly contents: read")
    call = next(s for s in build["steps"] if "/pkgdown@" in s.get("uses", ""))["with"]
    want(call["cluster-build"] == f"${{{{ {ON} }}}}",
         "the build must go to the cluster exactly when its runner is the cluster's")
    want("vars.CI_CLUSTER_RPKG_IMAGE " in call["cluster-image"], "cluster-image has no variable fallback")
    want("vars.CI_CLUSTER_RPKG_IMAGE_FILE" in call["cluster-image-file"],
         "cluster-image-file has no variable fallback")
    upload = next(s for s in build["steps"] if "upload-artifact@" in s.get("uses", ""))["with"]
    want(upload.get("include-hidden-files") is True, ".nojekyll would be left out of the site")
    want(deploy["if"] == f"${{{{ {DEPLOY} }}}}", "a pull request or a side branch could deploy")
    want(deploy["needs"] == "build", "the deploy must wait for the build")
    want(deploy["concurrency"]["group"] == "gh-pages-main", "the deploy must share quarto-publish's group")
    want(deploy["env"].get("GIT_CONFIG_KEY_0") == "credential.helper", "the deploy keeps the runner's helper")
    push = next(s for s in deploy["steps"] if "github-pages-deploy-action@" in s.get("uses", ""))["with"]
    want(push["clean"] is False, "a deploy would delete the previews and the development site")
    want(push["force"] is False, "a deploy could overwrite a preview pushed in between")

    steps = yaml.safe_load(action)["runs"]["steps"]
    want(steps[0].get("if") == "runner.environment == 'self-hosted' && inputs.cluster-build != 'true'"
         and "exit 1" in steps[0]["run"], "a self-hosted runner must refuse the build first")
    batch = next(s for s in steps if "/condor-batch@" in s.get("uses", ""))
    want(batch["with"].get("allow-local-fallback") == "false", "a cluster build could fall back to its runner")
    want("${{ inputs." not in batch["with"]["steps"], "an unchecked input reaches the cluster's command line")
    want(all("Rscript .gha-pkgdown/" in line for line in batch["with"]["steps"].splitlines()),
         "a cluster step does not run a script from the checkout")
    for step in steps:
        if any(name in step.get("uses", "") for name in ("r-lib/actions", "/actions/setup-r@")):
            want(step.get("if") == "inputs.cluster-build != 'true'",
                 f"{step['name']} would run on the cluster's runner")
    return problems


def self_test(workflow: str, action: str) -> int:
    """Each mutation of one of the files must make `check` report a problem."""
    mutations = {
        "cluster by default": ("type: boolean\n        default: false", "type: boolean\n        default: true"),
        "self-hosted build": ("vars.CI_RUNNER)) || 'ubuntu-latest'", "vars.CI_RUNNER)) || vars.CI_RUNNER"),
        "no hidden files": ("include-hidden-files: true", "include-hidden-files: false"),
        "pull request deploys": ("!startsWith(github.event_name, 'pull_request') && ", ""),
        "side branch deploys": (" && (github.ref_name == github.event.repository.default_branch || github.ref_type == 'tag')", ""),
        "previews deleted": ("clean: false", "clean: true"),
        "forced push": ("force: false", "force: true"),
        "other group": ("group: gh-pages-main", "group: pkgdown"),
        "helper kept": ("GIT_CONFIG_KEY_0: credential.helper", "GIT_CONFIG_KEY_0: user.name"),
        "no refusal": ("runner.environment == 'self-hosted' && ", ""),
        "local fallback": ("allow-local-fallback: 'false'", "allow-local-fallback: 'true'"),
        "raw path": ("install-website-packages.R ${{ steps.check.outputs.package }}",
                     "install-website-packages.R ${{ inputs.path }}"),
        "R set up for the cluster": ("    - name: Set up R\n      if: inputs.cluster-build != 'true'\n",
                                     "    - name: Set up R\n"),
    }
    failures = 0
    for label, (old, new) in mutations.items():
        if old not in workflow + action:
            print(f"::error::mutation {label!r} did not apply")
            failures += 1
        elif not check(workflow.replace(old, new, 1), action.replace(old, new, 1)):
            print(f"::error::mutation {label!r} was not caught")
            failures += 1
    return failures


def main() -> int:
    workflow, action = WORKFLOW.read_text(), ACTION.read_text()
    problems = check(workflow, action)
    for problem in problems:
        print(f"::error::{problem}")
    failures = len(problems)
    if "--self-test" in sys.argv:
        failures += self_test(workflow, action)
    print(f"{failures} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
