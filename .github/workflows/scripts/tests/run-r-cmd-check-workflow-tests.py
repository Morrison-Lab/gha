#!/usr/bin/env python3
"""Assert load-bearing contracts of the r-cmd-check reusable workflow.

The reusable workflow wraps r-lib/actions and is not exercised end-to-end
in this repo (gha is not an R package; a 5-way matrix is a real write of
CI time). What can go silently wrong is YAML shape: dropping cache: false
on the hard job, gating that job off pull_request, copying upstream's
head_ref-only concurrency group, omitting error-on from the full matrix,
forwarding it on the hard job, leaving _R_CHECK_CRAN_INCOMING_ unset
(r-lib then forces it false), or skipping Quarto on every ubuntu cell.

This script parses the workflow and the example stub and asserts those
contracts. Mutations that reverse each one are confirmed to fail in
--self-test rather than assumed to.

Usage::

    python3 run-r-cmd-check-workflow-tests.py
    python3 run-r-cmd-check-workflow-tests.py --self-test
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the runner image
    print(
        "::error::PyYAML is required to parse the r-cmd-check workflow "
        "(install it with `python3 -m pip install pyyaml`).",
        file=sys.stderr,
    )
    sys.exit(1)


REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "r-cmd-check.yml"
DEFAULT_EXAMPLE = REPO_ROOT / "examples" / "r-cmd-check.yml"

REQUIRED_INPUTS = (
    "hard",
    "extra-packages",
    "error-on",
    "cran-incoming-remote",
    "force-suggests",
    "stop-on-invalid-numeric-version-inputs",
    "setup-pandoc",
    "install-quarto",
    "setup-julia",
    "julia-version",
    "julia-project",
    "apt-packages",
    "brew-packages",
    "brew-casks",
    "linux-container",
    "checkout-submodules",
    "timeout-minutes",
    "build-args",
)

HARD_EXTRAS = ("knitr", "rcmdcheck", "rmarkdown", "curl", "testthat")


def die(message: str) -> None:
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def load_yaml(path: pathlib.Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def workflow_call_inputs(doc: dict) -> dict:
    # PyYAML 1.1 parses a bare `on:` key as the boolean True.
    triggers = doc.get(True, doc.get("on"))
    if not isinstance(triggers, dict):
        die("workflow has no `on:` mapping")
    call = triggers.get("workflow_call")
    if not isinstance(call, dict):
        die("workflow is not a workflow_call reusable workflow")
    inputs = call.get("inputs")
    if not isinstance(inputs, dict):
        die("workflow_call declares no inputs")
    return inputs


def find_step(job: dict, uses_needle: str) -> dict | None:
    for step in job.get("steps") or []:
        if not isinstance(step, dict):
            continue
        uses = str(step.get("uses") or "")
        if uses_needle in uses:
            return step
    return None


def find_run_step(job: dict, run_needle: str) -> dict | None:
    for step in job.get("steps") or []:
        if not isinstance(step, dict):
            continue
        run = str(step.get("run") or "")
        if run_needle in run:
            return step
    return None


def check_workflow(path: pathlib.Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    doc = load_yaml(path)
    if not isinstance(doc, dict):
        return [f"{path}: not a YAML mapping"]

    if "concurrency" in doc:
        errors.append(
            f"{path}: reusable workflow must not set top-level concurrency "
            "(put a github.ref-keyed group in the caller stub instead; "
            "upstream's github.head_ref group cancelled pushes across branches)"
        )

    if "github.repository_owner" in text:
        errors.append(
            f"{path}: must not restrict github.repository_owner "
            "(IndrajeetPatil/workflows does; this repo is shared)"
        )

    inputs = workflow_call_inputs(doc)
    if "cache" in inputs:
        errors.append(
            f"{path}: cache must not be a workflow_call input; it is "
            "hard-coded false on the hard job so a restored pak cache "
            "cannot silently contain Suggests"
        )
    for name in REQUIRED_INPUTS:
        if name not in inputs:
            errors.append(f"{path}: missing workflow_call input `{name}`")

    error_on = inputs.get("error-on") or {}
    default = error_on.get("default")
    if default != '"note"':
        errors.append(
            f"{path}: error-on default is {default!r}, expected '\"note\"' "
            "to match rpt"
        )

    jobs = doc.get("jobs") or {}
    full = jobs.get("R-CMD-check")
    hard = jobs.get("R-CMD-check-hard")
    if not isinstance(full, dict):
        errors.append(f"{path}: missing job R-CMD-check")
        return errors
    if not isinstance(hard, dict):
        errors.append(f"{path}: missing job R-CMD-check-hard")
        return errors

    full_if = str(full.get("if") or "")
    if "inputs.hard" not in full_if or "!" not in full_if:
        errors.append(
            f"{path}: R-CMD-check job if: must skip when inputs.hard is true "
            f"(got {full_if!r})"
        )

    hard_if = str(hard.get("if") or "")
    if "inputs.hard" not in hard_if or "pull_request" not in hard_if:
        errors.append(
            f"{path}: R-CMD-check-hard job if: must require inputs.hard and "
            f"github.event_name == 'pull_request' (got {hard_if!r})"
        )

    if hard.get("container") not in (None, "", False):
        errors.append(
            f"{path}: R-CMD-check-hard must not set container "
            "(rocker/verse would preinstall Suggests)"
        )

    hard_env = hard.get("env") or {}
    force = hard_env.get("_R_CHECK_FORCE_SUGGESTS_")
    if force not in (False, "false"):
        errors.append(
            f"{path}: hard job must hard-code _R_CHECK_FORCE_SUGGESTS_ false "
            f"(got {force!r})"
        )

    deps = find_step(hard, "setup-r-dependencies")
    if deps is None:
        errors.append(f"{path}: hard job has no setup-r-dependencies step")
        return errors
    with_block = deps.get("with") or {}
    if with_block.get("cache") is not False:
        errors.append(
            f"{path}: hard job setup-r-dependencies must set cache: false "
            f"(got {with_block.get('cache')!r}); a restored cache can contain "
            "Suggests and silently defeat the job"
        )
    dependencies = str(with_block.get("dependencies") or "")
    if "hard" not in dependencies:
        errors.append(
            f"{path}: hard job must pass dependencies: '\"hard\"' "
            f"(got {dependencies!r})"
        )
    extras = str(with_block.get("extra-packages") or "")
    for pkg in HARD_EXTRAS:
        if f"any::{pkg}" not in extras:
            errors.append(
                f"{path}: hard job extra-packages must include any::{pkg}"
            )

    full_deps = find_step(full, "setup-r-dependencies")
    if full_deps is not None:
        full_with = full_deps.get("with") or {}
        if full_with.get("cache") is False:
            errors.append(
                f"{path}: full matrix job must not set cache: false "
                "(that pin is specific to the hard job)"
            )

    if "timeout-minutes" not in full or "timeout-minutes" not in hard:
        errors.append(f"{path}: both jobs must set timeout-minutes")

    hard_check = find_step(hard, "check-r-package")
    if hard_check is None:
        errors.append(f"{path}: hard job has no check-r-package step")
    else:
        hard_check_with = hard_check.get("with") or {}
        if "error-on" in hard_check_with:
            errors.append(
                f"{path}: hard job must omit error-on so r-lib's "
                "default '\"warning\"' applies; forwarding "
                "inputs.error-on (default note) fails the job on "
                "missing-Suggests NOTEs"
            )

    full_check = find_step(full, "check-r-package")
    if full_check is None:
        errors.append(f"{path}: full matrix job has no check-r-package step")
    else:
        full_error_on = str((full_check.get("with") or {}).get("error-on") or "")
        if "inputs.error-on" not in full_error_on:
            errors.append(
                f"{path}: full matrix check-r-package must forward "
                "inputs.error-on (got "
                f"{full_error_on!r}); dropping it silently applies "
                "r-lib's '\"warning\"' default"
            )

    for job_name, job in (("R-CMD-check", full), ("R-CMD-check-hard", hard)):
        incoming = str((job.get("env") or {}).get("_R_CHECK_CRAN_INCOMING_") or "")
        if "inputs.cran-incoming-remote" not in incoming:
            errors.append(
                f"{path}: {job_name} must set _R_CHECK_CRAN_INCOMING_ from "
                "inputs.cran-incoming-remote; r-lib/check-r-package sets "
                "it false when unset, so REMOTE-only cannot enable "
                "incoming checks"
            )
        linkingto = str((job.get("env") or {}).get("PKG_INCLUDE_LINKINGTO") or "")
        if linkingto != "true":
            errors.append(
                f"{path}: {job_name} must set PKG_INCLUDE_LINKINGTO: 'true' "
                f"(got {linkingto!r})"
            )

        julia_cache = find_step(job, "julia-actions/cache")
        if julia_cache is None:
            errors.append(f"{path}: {job_name} has no julia-actions/cache step")
        else:
            jc_if = str(julia_cache.get("if") or "")
            if "inputs.setup-julia" not in jc_if or "inputs.julia-project" not in jc_if:
                errors.append(
                    f"{path}: {job_name} julia-actions/cache step must check "
                    f"inputs.setup-julia and inputs.julia-project (got {jc_if!r})"
                )

        instantiate = find_run_step(job, "using Pkg; Pkg.instantiate()")
        if instantiate is None:
            errors.append(
                f"{path}: {job_name} has no Julia project instantiation step"
            )
        else:
            inst_if = str(instantiate.get("if") or "")
            if "inputs.setup-julia" not in inst_if or "inputs.julia-project" not in inst_if:
                errors.append(
                    f"{path}: {job_name} Julia instantiation step must check "
                    f"inputs.setup-julia and inputs.julia-project (got {inst_if!r})"
                )

        apt_step = find_step(job, "/actions/install-packages@")
        if apt_step is None:
            errors.append(f"{path}: {job_name} has no install-packages step")
        else:
            apt_packages = (apt_step.get("with") or {}).get("apt-packages")
            if apt_packages != "${{ inputs.apt-packages }}":
                errors.append(
                    f"{path}: {job_name} install-packages step must pass "
                    f"inputs.apt-packages (got {apt_packages!r})"
                )
            apt_if = str(apt_step.get("if") or "")
            if "inputs.apt-packages" not in apt_if:
                errors.append(
                    f"{path}: {job_name} install-packages step must check "
                    f"inputs.apt-packages (got {apt_if!r})"
                )
            if job_name == "R-CMD-check":
                if "runner.os == 'Linux'" not in apt_if or "inputs.linux-container == ''" not in apt_if:
                    errors.append(
                        f"{path}: {job_name} install-packages step must check "
                        f"runner.os == 'Linux' and inputs.linux-container == '' (got {apt_if!r})"
                    )

    macos_brew = find_run_step(full, "brew install")
    if macos_brew is None:
        errors.append(f"{path}: full matrix job has no macOS brew install step")
    else:
        brew_if = str(macos_brew.get("if") or "")
        if "runner.os == 'macOS'" not in brew_if or "inputs.brew-packages" not in brew_if or "inputs.brew-casks" not in brew_if:
            errors.append(
                f"{path}: full matrix brew install step must check "
                f"runner.os == 'macOS', inputs.brew-packages, and inputs.brew-casks (got {brew_if!r})"
            )
        brew_run = str(macos_brew.get("run") or "")
        if "brew link gettext --force" not in brew_run or "~/.R/Makevars" not in brew_run:
            errors.append(
                f"{path}: full matrix brew install step must configure gettext force link and ~/.R/Makevars"
            )
        if "' gettext '" not in brew_run:
            errors.append(
                f"{path}: full matrix brew install step must match ' gettext ' with boundary spaces"
            )

    hard_brew = find_run_step(hard, "brew install")
    if hard_brew is not None:
        errors.append(
            f"{path}: hard job must not contain a brew install step (runs on ubuntu only)"
        )

    quarto = find_step(full, "quarto-actions/setup")
    if quarto is None:
        errors.append(f"{path}: full matrix job has no Quarto setup step")
    else:
        qif = str(quarto.get("if") or "")
        if "ubuntu-latest" not in qif or (
            "contains(inputs.linux-container, 'verse')" not in qif
        ):
            errors.append(
                f"{path}: full job Quarto if: must skip ubuntu-latest "
                "only when linux-container contains 'verse' "
                f"(got {qif!r})"
            )

    full_force = str((full.get("env") or {}).get("_R_CHECK_FORCE_SUGGESTS_") or "")
    if "inputs.force-suggests" not in full_force:
        errors.append(
            f"{path}: full matrix job must set _R_CHECK_FORCE_SUGGESTS_ from "
            "inputs.force-suggests; r-lib/check-r-package sets it false when "
            "unset, so omitting the env makes force-suggests: true a no-op"
        )

    errors.extend(check_cluster_job(path, doc))
    errors.extend(check_plan_job(path, doc))
    return errors


CLUSTER_GATE = (
    "inputs.cluster-check || (github.event.repository.private "
    "&& vars.CI_CLUSTER_CHECK == 'true')"
)

DEFAULT_CONFIG_OSES = [
    "macos-latest",
    "windows-latest",
    "ubuntu-latest",
    "ubuntu-latest",
    "ubuntu-latest",
]


def run_plan_script(run: str, config: str, cluster: str) -> list[dict] | None:
    """Run the plan step's Python body and return the config it writes."""
    match = re.search(r"<<'PY'[^\n]*\n(.*?)\n\s*PY\s*$", run, re.S)
    if match is None:
        return None
    body = match.group(1)
    with tempfile.TemporaryDirectory() as tmp:
        script = pathlib.Path(tmp) / "plan.py"
        script.write_text(body + "\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-I", str(script)],
            env={"CONFIG": config, "CLUSTER": cluster},
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if line.startswith("config="):
            return json.loads(line[len("config="):])
    return None


def check_plan_job(path: pathlib.Path, doc: dict) -> list[str]:
    """When the cluster job runs, the matrix must drop its ubuntu cells (gha#1640)."""
    errors: list[str] = []
    jobs = doc.get("jobs") or {}
    plan = jobs.get("plan")
    full = jobs.get("R-CMD-check") or {}
    if not isinstance(plan, dict):
        return [f"{path}: no plan job to drop the Linux cells the cluster job covers"]
    if "!inputs.hard" not in str(plan.get("if") or ""):
        errors.append(f"{path}: plan job must skip when inputs.hard is true")
    if plan.get("permissions") != {}:
        errors.append(f"{path}: plan job must hold no permissions")
    if CLUSTER_GATE not in str(plan.get("runs-on") or ""):
        errors.append(
            f"{path}: plan job must run where the cluster job runs when the "
            "cluster job is on, so it costs no hosted minutes"
        )

    step = find_run_step(plan, "<<'PY'")
    if step is None:
        return errors + [f"{path}: plan job has no Python step"]
    env = step.get("env") or {}
    if str(env.get("CLUSTER")) != "${{ " + CLUSTER_GATE + " }}":
        errors.append(
            f"{path}: plan step CLUSTER must be the cluster job's own gate "
            f"(got {env.get('CLUSTER')!r})"
        )
    if str(env.get("CONFIG")) != "${{ inputs.config }}":
        errors.append(f"{path}: plan step CONFIG must be inputs.config")

    config = json.dumps(
        [{"os": os_name, "r": "release"} for os_name in DEFAULT_CONFIG_OSES]
    )
    run = str(step.get("run") or "")
    kept = run_plan_script(run, config, "true")
    if kept is None or [c["os"] for c in kept] != DEFAULT_CONFIG_OSES[:2]:
        errors.append(
            f"{path}: with the cluster job on, the plan must keep only the "
            f"macOS and Windows cells (got {kept!r})"
        )
    unchanged = run_plan_script(run, config, "false")
    if unchanged is None or [c["os"] for c in unchanged] != DEFAULT_CONFIG_OSES:
        errors.append(
            f"{path}: with the cluster job off, the plan must keep every cell "
            f"(got {unchanged!r})"
        )

    if full.get("needs") != "plan":
        errors.append(f"{path}: R-CMD-check must need the plan job")
    matrix = str(((full.get("strategy") or {}).get("matrix") or {}).get("config"))
    if matrix != "${{ fromJSON(needs.plan.outputs.config) }}":
        errors.append(
            f"{path}: R-CMD-check matrix must read the plan's config "
            f"(got {matrix!r})"
        )
    if "needs.plan.outputs.config != '[]'" not in str(full.get("if") or ""):
        errors.append(
            f"{path}: R-CMD-check must skip when the plan leaves no cells, "
            "since an empty matrix fails the job"
        )
    return errors


def check_cluster_job(path: pathlib.Path, doc: dict) -> list[str]:
    """The opt-in cluster job must stay off by default and run condor-batch (gha#1640)."""
    errors: list[str] = []
    inputs = workflow_call_inputs(doc)
    if (inputs.get("cluster-check") or {}).get("default") is not False:
        errors.append(f"{path}: input cluster-check must default to false")
    job = (doc.get("jobs") or {}).get("R-CMD-check-cluster")
    if not isinstance(job, dict):
        return errors + [f"{path}: no R-CMD-check-cluster job"]
    cond = str(job.get("if") or "")
    expected = (
        "${{ (inputs.cluster-check || (github.event.repository.private "
        "&& vars.CI_CLUSTER_CHECK == 'true')) && !inputs.hard }}"
    )
    if cond != expected:
        errors.append(
            f"{path}: cluster job if: must require cluster-check (or a private "
            f"repository's CI_CLUSTER_CHECK) and not hard "
            f"(got {cond!r})"
        )
    step = find_step(job, "actions/condor-batch@")
    if step is None:
        errors.append(f"{path}: cluster job has no condor-batch step")
    elif "vars.CI_CLUSTER_RPKG_IMAGE }}" not in str((step.get("with") or {}).get("image")):
        errors.append(f"{path}: cluster job image must fall back to CI_CLUSTER_RPKG_IMAGE")
    if (inputs.get("cluster-head") or {}).get("default") != "":
        errors.append(f"{path}: input cluster-head must default to empty (gha#1518)")
    return errors


def check_example(path: pathlib.Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    doc = load_yaml(path)
    if not isinstance(doc, dict):
        return [f"{path}: not a YAML mapping"]

    if "@v3" not in text:
        errors.append(f"{path}: caller stub must pin @v3")

    jobs = doc.get("jobs") or {}
    if "R-CMD-check" not in jobs:
        errors.append(f"{path}: missing caller job R-CMD-check")
    if "R-CMD-check-hard" not in jobs:
        errors.append(f"{path}: missing caller job R-CMD-check-hard")
    else:
        hard = jobs["R-CMD-check-hard"]
        with_block = hard.get("with") or {}
        if with_block.get("hard") is not True:
            errors.append(
                f"{path}: R-CMD-check-hard must pass hard: true "
                f"(got {with_block.get('hard')!r})"
            )

    concurrency = doc.get("concurrency") or {}
    group = str(concurrency.get("group") or "")
    if not group:
        errors.append(
            f"{path}: caller stub should set concurrency.group keyed on "
            "github.ref (not github.head_ref alone)"
        )
    elif "github.head_ref" in group and "github.ref" not in group:
        errors.append(
            f"{path}: concurrency.group uses github.head_ref with no "
            "github.ref fallback; that is the IndrajeetPatil/workflows bug "
            f"(got {group!r})"
        )
    elif "github.ref" not in group:
        errors.append(
            f"{path}: concurrency.group must include github.ref "
            f"(got {group!r})"
        )

    return errors


def run_checks(workflow: pathlib.Path, example: pathlib.Path) -> int:
    errors = check_workflow(workflow) + check_example(example)
    if errors:
        for err in errors:
            print(f"::error::{err}", file=sys.stderr)
        print(
            f"::error::{len(errors)} r-cmd-check workflow contract(s) failed",
            file=sys.stderr,
        )
        return 1
    print(f"OK   {workflow.relative_to(REPO_ROOT)}")
    print(f"OK   {example.relative_to(REPO_ROOT)}")
    return 0


def expect(label: str, code: int, should_pass: bool, stderr: str, needle: str | None = None) -> int:
    passed = code == 0
    if passed != should_pass:
        print(
            f"::error::{label}: expected {'pass' if should_pass else 'failure'}, "
            f"got exit {code}\n{stderr}",
            file=sys.stderr,
        )
        return 1
    if needle and needle not in stderr:
        print(
            f"::error::{label}: expected output to mention {needle!r}\n{stderr}",
            file=sys.stderr,
        )
        return 1
    print(f"OK   {label}")
    return 0


def run_self_test(workflow: pathlib.Path, example: pathlib.Path) -> int:
    print("Running run-r-cmd-check-workflow-tests offline unit tests...")
    failures = 0

    # 1. The real files pass.
    failures += expect(
        "real workflow and example pass",
        run_checks(workflow, example),
        True,
        "",
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        wf = tmp_path / "r-cmd-check.yml"
        ex = tmp_path / "example.yml"
        shutil.copy(workflow, wf)
        shutil.copy(example, ex)

        # 2. cache: false -> true on the hard job must fail.
        mutated = wf.read_text(encoding="utf-8")
        # Mutate the YAML key, not the header comment that also says
        # "cache: false". A first-occurrence replace of that phrase
        # would rewrite the comment, leave the job untouched, and
        # pass while the guard was live.
        yaml_key = "          cache: false"
        if yaml_key not in mutated:
            print(
                "::error::self-test: fixture workflow has no indented "
                "`cache: false` YAML key to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(yaml_key, "          cache: true", 1))
        mutated_hard = find_step(
            (load_yaml(wf).get("jobs") or {}).get("R-CMD-check-hard") or {},
            "setup-r-dependencies",
        )
        if (mutated_hard or {}).get("with", {}).get("cache") is not True:
            print(
                "::error::self-test: cache mutation did not flip the YAML key "
                "(it likely rewrote a comment instead)",
                file=sys.stderr,
            )
            return 1
        errors = check_workflow(wf)
        failures += expect(
            "cache: true on the hard job fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "cache: false",
        )
        wf.write_text(mutated)

        # 3. Dropping the pull_request gate must fail.
        no_pr = re.sub(
            r"github\.event_name == 'pull_request'",
            "true",
            mutated,
            count=1,
        )
        wf.write_text(no_pr)
        errors = check_workflow(wf)
        failures += expect(
            "hard job without pull_request gate fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "pull_request",
        )
        wf.write_text(mutated)

        # 4. Example concurrency keyed on head_ref alone must fail.
        ex_text = ex.read_text(encoding="utf-8")
        bad_group = ex_text.replace(
            "r-cmd-check-${{ github.ref }}",
            "${{ github.workflow }}-${{ github.head_ref }}",
        )
        if bad_group == ex_text:
            print(
                "::error::self-test: example has no github.ref concurrency group to mutate",
                file=sys.stderr,
            )
            return 1
        ex.write_text(bad_group)
        errors = check_example(ex)
        failures += expect(
            "head_ref-only concurrency group fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "head_ref",
        )

        # 5. Forwarding inputs.error-on on the hard job must fail.
        omit_marker = (
            "          # Omit error-on: r-lib's default '\"warning\"' keeps missing-Suggests\n"
            "          # NOTEs from failing the job that exists to tolerate them.\n"
            "          build_args: ${{ inputs.build-args }}"
        )
        if omit_marker not in mutated:
            print(
                "::error::self-test: fixture workflow has no hard-job "
                "error-on omission comment to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(
            mutated.replace(
                omit_marker,
                "          error-on: ${{ inputs.error-on }}\n"
                "          build_args: ${{ inputs.build-args }}",
                1,
            )
        )
        errors = check_workflow(wf)
        failures += expect(
            "hard job forwarding error-on fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "error-on",
        )
        wf.write_text(mutated)

        # 6. Dropping error-on from the full matrix Check step must fail.
        full_error_on = (
            "          error-on: ${{ inputs.error-on }}\n"
            "          build_args: ${{ inputs.build-args }}"
        )
        if full_error_on not in mutated:
            print(
                "::error::self-test: fixture workflow has no full-matrix "
                "error-on forwarding to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(
            mutated.replace(
                full_error_on,
                "          build_args: ${{ inputs.build-args }}",
                1,
            )
        )
        errors = check_workflow(wf)
        failures += expect(
            "full matrix omitting error-on fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "inputs.error-on",
        )
        wf.write_text(mutated)

        # 7. Dropping _R_CHECK_CRAN_INCOMING_ on the full job must fail.
        incoming_line = (
            "      _R_CHECK_CRAN_INCOMING_: ${{ inputs.cran-incoming-remote }}\n"
        )
        if incoming_line not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "_R_CHECK_CRAN_INCOMING_ env line to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(incoming_line, "", 1))
        errors = check_workflow(wf)
        failures += expect(
            "full job without _R_CHECK_CRAN_INCOMING_ fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "_R_CHECK_CRAN_INCOMING_",
        )
        wf.write_text(mutated)

        # 8. Quarto skip on every ubuntu cell (rpt's os != ubuntu-latest)
        # must fail; last round's verse-only skip is load-bearing.
        verse_quarto = (
            "        if: inputs.install-quarto && !(matrix.config.os == "
            "'ubuntu-latest' && contains(inputs.linux-container, 'verse'))"
        )
        rpt_quarto = (
            "        if: inputs.install-quarto && "
            "matrix.config.os != 'ubuntu-latest'"
        )
        if verse_quarto not in mutated:
            print(
                "::error::self-test: fixture workflow has no verse-gated "
                "Quarto if: to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(verse_quarto, rpt_quarto, 1))
        errors = check_workflow(wf)
        failures += expect(
            "Quarto skip on all ubuntu cells fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "verse",
        )
        wf.write_text(mutated)

        # 9. Quarto skip on verse images on every OS (verse without
        # ubuntu-latest) must fail; a 'verse' substring is not enough.
        verse_any_os = (
            "        if: inputs.install-quarto && "
            "!contains(inputs.linux-container, 'verse')"
        )
        wf.write_text(mutated.replace(verse_quarto, verse_any_os, 1))
        errors = check_workflow(wf)
        failures += expect(
            "Quarto skip on verse images on every OS fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "ubuntu-latest",
        )
        wf.write_text(mutated)

        # 10. Dropping _R_CHECK_FORCE_SUGGESTS_ from the full job must fail.
        force_line = (
            "      _R_CHECK_FORCE_SUGGESTS_: ${{ inputs.force-suggests }}\n"
        )
        if force_line not in mutated:
            print(
                "::error::self-test: fixture workflow has no full-job "
                "_R_CHECK_FORCE_SUGGESTS_ env line to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(force_line, "", 1))
        errors = check_workflow(wf)
        failures += expect(
            "full job without _R_CHECK_FORCE_SUGGESTS_ fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "inputs.force-suggests",
        )
        wf.write_text(mutated)

        # 11. Dropping PKG_INCLUDE_LINKINGTO from the full job must fail.
        linkingto_line = '      PKG_INCLUDE_LINKINGTO: "true"\n'
        if linkingto_line not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "PKG_INCLUDE_LINKINGTO env line to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(linkingto_line, "", 1))
        errors = check_workflow(wf)
        failures += expect(
            "job without PKG_INCLUDE_LINKINGTO fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "PKG_INCLUDE_LINKINGTO",
        )
        wf.write_text(mutated)

        # 12. Dropping julia-actions/cache step must fail.
        # Match any pin: Dependabot bumps the SHA and its version comment.
        cache_match = re.search(
            r"      - name: Cache Julia packages\n"
            r"        if: inputs\.setup-julia && inputs\.julia-project != ''\n"
            r"        uses: julia-actions/cache@[0-9a-f]{40} +# v[0-9.]+\n",
            mutated,
        )
        cache_step = cache_match.group(0) if cache_match else ""
        if not cache_step:
            print(
                "::error::self-test: fixture workflow has no "
                "julia-actions/cache step to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(cache_step, "", 1))
        errors = check_workflow(wf)
        failures += expect(
            "job without julia-actions/cache fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "julia-actions/cache",
        )
        wf.write_text(mutated)

        # 13. Dropping Julia instantiation step must fail.
        inst_marker = "      - name: Instantiate Julia project\n"
        if inst_marker not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "Instantiate Julia project step to mutate",
                file=sys.stderr,
            )
            return 1
        # Remove the first occurrence of the step (full matrix job)
        inst_step_end = 'Pkg.instantiate(); Pkg.precompile()"\n'
        idx_start = mutated.find(inst_marker)
        idx_end = mutated.find(inst_step_end, idx_start) + len(inst_step_end)
        wf.write_text(mutated[:idx_start] + mutated[idx_end:])
        errors = check_workflow(wf)
        failures += expect(
            "job without Julia instantiation fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "Julia project instantiation step",
        )
        wf.write_text(mutated)

        # 14. Dropping the install-packages step must fail.
        apt_marker = "      - name: Install apt packages\n"
        if apt_marker not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "Install apt packages step to mutate",
                file=sys.stderr,
            )
            return 1
        apt_step_end = "apt-packages: ${{ inputs.apt-packages }}\n"
        idx_start = mutated.find(apt_marker)
        idx_end = mutated.find(apt_step_end, idx_start) + len(apt_step_end)
        wf.write_text(mutated[:idx_start] + mutated[idx_end:])
        errors = check_workflow(wf)
        failures += expect(
            "job without install-packages fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "install-packages step",
        )
        wf.write_text(mutated)

        # 15. Dropping macOS brew install step must fail.
        brew_marker = "      - name: Install macOS system dependencies\n"
        if brew_marker not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "Install macOS system dependencies step to mutate",
                file=sys.stderr,
            )
            return 1
        brew_step_end = "brew install --cask $BREW_CASKS\n          fi\n"
        idx_start = mutated.find(brew_marker)
        idx_end = mutated.find(brew_step_end, idx_start) + len(brew_step_end)
        wf.write_text(mutated[:idx_start] + mutated[idx_end:])
        errors = check_workflow(wf)
        failures += expect(
            "job without macOS brew install fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "macOS brew install step",
        )
        wf.write_text(mutated)

        # 16. Breaking gettext token match in brew step must fail.
        gettext_token = "' gettext '"
        if gettext_token not in mutated:
            print(
                "::error::self-test: fixture workflow has no "
                "' gettext ' token to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(gettext_token, "' gettextBROKEN '", 1))
        errors = check_workflow(wf)
        failures += expect(
            "brew step without exact ' gettext ' match fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "' gettext '",
        )
        wf.write_text(mutated)

        # 17. A cluster job that is no longer gated on cluster-check must fail.
        gate = (
            "if: ${{ (inputs.cluster-check || (github.event.repository.private "
            "&& vars.CI_CLUSTER_CHECK == 'true')) && !inputs.hard }}"
        )
        if gate not in mutated:
            print(
                "::error::self-test: fixture workflow has no cluster job gate to mutate",
                file=sys.stderr,
            )
            return 1
        wf.write_text(mutated.replace(gate, "if: ${{ !inputs.hard }}", 1))
        errors = check_workflow(wf)
        failures += expect(
            "cluster job without the cluster-check gate fails",
            1 if errors else 0,
            False,
            "\n".join(errors),
            "cluster-check",
        )
        wf.write_text(mutated)

        # 18-22. The plan job that drops the ubuntu cells (gha#1640).
        plan_mutations = [
            (
                "matrix reading inputs.config again fails",
                "config: ${{ fromJSON(needs.plan.outputs.config) }}",
                "config: ${{ fromJSON(inputs.config) }}",
                "plan's config",
            ),
            (
                "plan that keeps the ubuntu cells fails",
                'startswith("ubuntu")',
                'startswith("nothing")',
                "macOS and Windows",
            ),
            (
                "plan CLUSTER drifting from the cluster gate fails",
                "CLUSTER: ${{ inputs.cluster-check || (github.event.repository.private && vars.CI_CLUSTER_CHECK == 'true') }}",
                "CLUSTER: ${{ inputs.cluster-check }}",
                "cluster job's own gate",
            ),
            (
                "R-CMD-check without the empty-matrix skip fails",
                "if: ${{ !inputs.hard && needs.plan.outputs.config != '[]' }}",
                "if: ${{ !inputs.hard }}",
                "empty matrix",
            ),
            (
                "plan job on a hosted runner whatever the cluster gate fails",
                "runs-on: ${{ (inputs.cluster-check || (github.event.repository.private && vars.CI_CLUSTER_CHECK == 'true')) && (",
                "runs-on: ${{ false && (",
                "no hosted minutes",
            ),
        ]
        for label, old, new, needle in plan_mutations:
            if mutated.count(old) != 1:
                print(
                    f"::error::self-test: fixture workflow has {mutated.count(old)} "
                    f"copies of {old!r} to mutate, expected 1",
                    file=sys.stderr,
                )
                return 1
            wf.write_text(mutated.replace(old, new, 1))
            errors = check_workflow(wf)
            failures += expect(label, 1 if errors else 0, False, "\n".join(errors), needle)
            wf.write_text(mutated)

    if failures:
        print(
            f"::error::{failures} r-cmd-check workflow self-test case(s) failed",
            file=sys.stderr,
        )
        return 1
    print("All r-cmd-check workflow self-test cases passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workflow", type=pathlib.Path, default=DEFAULT_WORKFLOW)
    parser.add_argument("--example", type=pathlib.Path, default=DEFAULT_EXAMPLE)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test(args.workflow, args.example)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from workflow_discovery import skip_if_restored

    if skip_if_restored(args.workflow.parent, "r-cmd-check workflow tests"):
        return 0

    return run_checks(args.workflow, args.example)


if __name__ == "__main__":
    sys.exit(main())
