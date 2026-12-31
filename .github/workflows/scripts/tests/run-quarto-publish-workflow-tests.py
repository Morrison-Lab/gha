#!/usr/bin/env python3
"""Assert load-bearing contracts of the quarto-publish reusable workflow and composite action.

Usage:
    python3 run-quarto-publish-workflow-tests.py
    python3 run-quarto-publish-workflow-tests.py --self-test
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import tempfile

try:
    import yaml
except ImportError:
    print(
        "::error::PyYAML is required to run quarto-publish workflow tests.",
        file=sys.stderr,
    )
    sys.exit(1)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_COMPOSITE = REPO_ROOT / "quarto-publish" / "action.yml"
DEFAULT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "quarto-publish.yml"

EXPECTED_COMPOSITE_INPUTS = (
    "path",
    "setup-r",
    "r-packages",
    "use-renv",
    "install-package",
    "setup-chrome",
    "tinytex",
    "setup-julia",
    "julia-version",
    "apt-packages",
    "output-dir",
    "render-profile",
    "formats",
    "per-file-formats",
    "freeze-cache",
    "deno-v8-options",
    "fail-on-render-warning",
    "allow-render-warnings",
    "forbid-log-patterns",
    "timezone",
)

EXPECTED_WORKFLOW_INPUTS = EXPECTED_COMPOSITE_INPUTS + (
    "checkout-submodules",
    "pre-render-artifact",
    "pre-render-artifact-path",
    "require-pre-render-artifact",
    "post-render-command",
    "deploy",
)


def check_quarto_publish(
    composite_path: pathlib.Path = DEFAULT_COMPOSITE,
    workflow_path: pathlib.Path = DEFAULT_WORKFLOW,
) -> list[str]:
    errors: list[str] = []

    composite_text = composite_path.read_text(encoding="utf-8")
    workflow_text = workflow_path.read_text(encoding="utf-8")

    composite_doc = yaml.safe_load(composite_text)
    workflow_doc = yaml.safe_load(workflow_text)

    # 1. Check composite inputs
    comp_inputs = composite_doc.get("inputs", {})
    for inp in EXPECTED_COMPOSITE_INPUTS:
        if inp not in comp_inputs:
            errors.append(f"quarto-publish/action.yml is missing input '{inp}'")

    # 2. Check workflow inputs
    wf_triggers = workflow_doc.get(True, workflow_doc.get("on", {}))
    wf_call = (
        wf_triggers.get("workflow_call", {})
        if isinstance(wf_triggers, dict)
        else {}
    )
    wf_inputs = wf_call.get("inputs", {})
    for inp in EXPECTED_WORKFLOW_INPUTS:
        if inp not in wf_inputs:
            errors.append(
                f".github/workflows/quarto-publish.yml is missing input '{inp}'"
            )

    # 2b. Only the build job may take the heavy runner variable (gha#1563)
    jobs = workflow_doc.get("jobs", {})
    build_runs_on = str(jobs.get("build", {}).get("runs-on", ""))
    deploy_runs_on = str(jobs.get("deploy", {}).get("runs-on", ""))
    if "vars.CI_RUNNER_HEAVY" not in build_runs_on:
        errors.append("quarto-publish.yml build job does not read CI_RUNNER_HEAVY")
    if "CI_RUNNER_HEAVY" in deploy_runs_on:
        errors.append("quarto-publish.yml deploy job must not read CI_RUNNER_HEAVY")
    # The cluster runner label wins over the heavy one when the org switch is on,
    # and only for the build job, which is the one that renders (gha#2007).
    if not (
        "vars.CI_RUNNER_CLUSTER" in build_runs_on
        and build_runs_on.index("vars.CI_RUNNER_CLUSTER") < build_runs_on.index("vars.CI_RUNNER_HEAVY")
    ):
        errors.append("quarto-publish.yml build job does not read CI_RUNNER_CLUSTER before CI_RUNNER_HEAVY")
    if "CI_RUNNER_CLUSTER" in deploy_runs_on:
        errors.append("quarto-publish.yml deploy job must not read CI_RUNNER_CLUSTER")
    # runs-on, cluster-render and preinstalled-toolchain must apply the org switch
    # under the same exclusions (gha#2009 review).
    guards = (
        "github.event.repository.private",
        "vars.CI_CLUSTER_RENDER == 'true'",
        "!inputs.use-renv",
        "!inputs.setup-chrome",
    )
    switch_exprs = {"runs-on": build_runs_on}
    for step in jobs.get("build", {}).get("steps", []):
        for key in ("cluster-render", "preinstalled-toolchain"):
            value = str((step.get("with") or {}).get(key, ""))
            if "CI_CLUSTER_RENDER" in value:
                switch_exprs[key] = value
    if set(switch_exprs) != {"runs-on", "cluster-render", "preinstalled-toolchain"}:
        errors.append(f"quarto-publish.yml: CI_CLUSTER_RENDER is read only in {sorted(switch_exprs)}")
    for key, value in switch_exprs.items():
        for guard in guards:
            if guard not in value:
                errors.append(f"quarto-publish.yml: {key} applies CI_CLUSTER_RENDER without {guard}")

    # A failed artifact download stays green unless the caller asks otherwise,
    # and a failed build must deploy nothing (gha#2839).
    fetch = next((s for s in jobs.get("build", {}).get("steps", [])
                  if s.get("name") == "Download pre-render artifact"), {})
    if fetch.get("continue-on-error") != "${{ !inputs.require-pre-render-artifact }}":
        errors.append("quarto-publish.yml: the pre-render download must fail only with require-pre-render-artifact")
    if wf_inputs.get("require-pre-render-artifact", {}).get("default") is not False:
        errors.append("quarto-publish.yml: require-pre-render-artifact must default to false")
    if "needs.build.result == 'success'" not in str(jobs.get("deploy", {}).get("if", "")):
        errors.append("quarto-publish.yml: deploy must run only after a successful build")

    # 3. Check default agreement for setup-julia and julia-version
    if (
        str(comp_inputs.get("setup-julia", {}).get("default", "")).lower()
        != "false"
    ):
        errors.append("quarto-publish/action.yml setup-julia default is not 'false'")
    if (
        str(wf_inputs.get("setup-julia", {}).get("default", "")).lower()
        != "false"
    ):
        errors.append(
            ".github/workflows/quarto-publish.yml setup-julia default is not false"
        )
    if str(comp_inputs.get("julia-version", {}).get("default", "")) != "1":
        errors.append("quarto-publish/action.yml julia-version default is not '1'")
    if str(wf_inputs.get("julia-version", {}).get("default", "")) != "1":
        errors.append(
            ".github/workflows/quarto-publish.yml julia-version default is not '1'"
        )

    # 4. Check forwarding in quarto-publish.yml render step
    build_job = workflow_doc.get("jobs", {}).get("build", {})
    steps = build_job.get("steps", [])
    render_step = None
    for step in steps:
        uses = str(step.get("uses", ""))
        if "quarto-publish" in uses:
            render_step = step
            break
    if not render_step:
        errors.append(".github/workflows/quarto-publish.yml missing Render site step")
    else:
        with_args = render_step.get("with", {})
        for inp in EXPECTED_COMPOSITE_INPUTS:
            if inp not in with_args:
                errors.append(
                    f".github/workflows/quarto-publish.yml does not forward input '{inp}' in with:"
                )

    # 5. Ensure Julia setup pairs with julia-actions/cache (gha#974)
    comp_steps = composite_doc.get("runs", {}).get("steps", [])
    julia_setup_step = None
    julia_cache_step = None
    for step in comp_steps:
        uses = str(step.get("uses", ""))
        if "julia-actions/setup-julia" in uses:
            julia_setup_step = step
        elif "julia-actions/cache" in uses:
            julia_cache_step = step

    if not julia_setup_step:
        errors.append("quarto-publish/action.yml missing julia-actions/setup-julia step")
    if not julia_cache_step:
        errors.append(
            "quarto-publish/action.yml is missing julia-actions/cache step (gha#974)"
        )
    else:
        jc_if = str(julia_cache_step.get("if", ""))
        if "inputs.setup-julia == 'true'" not in jc_if:
            errors.append(
                f"quarto-publish/action.yml julia-actions/cache step missing setup-julia condition (got {jc_if!r})"
            )
        cache_name = str(julia_cache_step.get("with", {}).get("cache-name", ""))
        if "inputs.julia-version" not in cache_name:
            errors.append(
                f"quarto-publish/action.yml julia-actions/cache step cache-name must include inputs.julia-version (got {cache_name!r})"
            )
        save_always = str(julia_cache_step.get("with", {}).get("save-always", "")).lower()
        if save_always != "false":
            errors.append(
                "quarto-publish/action.yml julia-actions/cache step must set save-always: false, "
                f"or a cancelled build saves a half-installed depot (got {save_always!r})"
            )
        delete_old = str(julia_cache_step.get("with", {}).get("delete-old-caches", ""))
        if delete_old != "false":
            errors.append(
                f"quarto-publish/action.yml julia-actions/cache step must set delete-old-caches: 'false'; its cleanup cannot find handle_caches.jl from inside a composite (gha#1023, got {delete_old!r})"
            )

    # Recreate Conda.jl's root env dir, which julia-actions/cache does not
    # restore, before JuliaCall loads RCall (gha#1023)
    juliacall_step = next(
        (st for st in comp_steps if st.get("name") == "Set up JuliaCall and its Julia dependencies"),
        None,
    )
    jc_run = str((juliacall_step or {}).get("run", ""))
    mkdir_at = jc_run.find('/conda/3/$(uname -m)"')
    setup_at = jc_run.find("JuliaCall::julia_setup")
    if mkdir_at < 0 or setup_at < 0 or mkdir_at > setup_at:
        errors.append(
            "quarto-publish/action.yml JuliaCall setup step must create <depot>/conda/3/<arch> before julia_setup (gha#1023)"
        )

    errors.extend(check_parallel_jobs(jobs))
    errors.extend(check_post_render(jobs))
    return errors


def run_plan(plan_run: str, formats: str, per_file: str, shards: str,
             incremental: str = "false", post_render: str = "") -> tuple[int, list]:
    """Run the plan job's script; return (exit code, parsed matrix or [])."""
    import json
    import os
    import subprocess

    with tempfile.TemporaryDirectory() as tmpdir:
        out = pathlib.Path(tmpdir) / "out"
        out.write_text("", encoding="utf-8")
        env = {**os.environ, "FORMATS": formats, "PER_FILE_FORMATS": per_file,
               "SHARDS": shards, "INCREMENTAL": incremental, "POST_RENDER_COMMAND": post_render,
               "GITHUB_OUTPUT": str(out)}
        result = subprocess.run(["bash", "-c", plan_run], env=env,
                                capture_output=True, text=True, check=False)
        line = next((ln for ln in out.read_text(encoding="utf-8").splitlines()
                     if ln.startswith("matrix=")), "")
        return result.returncode, json.loads(line[len("matrix="):]) if line else []


def run_merge(merge_run: str, matrix: list, parts: dict) -> tuple[int, dict]:
    """Run the merge job's script over `parts` ({artifact: {path: text}}).

    Return (exit code, {path: text} of the merged site).
    """
    import json
    import os
    import subprocess

    with tempfile.TemporaryDirectory() as tmpdir:
        root = pathlib.Path(tmpdir)
        for artifact, files in parts.items():
            for rel, text in files.items():
                path = root / "_quarto_publish_parts" / artifact / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        env = {**os.environ, "MATRIX": json.dumps(matrix)}
        result = subprocess.run(["bash", "-c", merge_run], cwd=root, env=env,
                                capture_output=True, text=True, check=False)
        site = root / "_quarto_publish_site"
        merged = {p.relative_to(site).as_posix(): p.read_text(encoding="utf-8")
                  for p in site.rglob("*") if p.is_file()} if site.is_dir() else {}
        return result.returncode, merged


def check_merge(merge_run: str, matrix: list) -> list[str]:
    """Pin the merge: first-listed format wins, an idle per-file part is allowed."""
    if len(matrix) != 4:
        return ["merge check needs the four-job plan"]
    html, slides, pf1, _idle = (e["artifact"] for e in matrix)
    parts = {
        html: {"index.html": "page", "search.json": "html", "site_libs/a.js": "a"},
        slides: {"index-slides.html": "deck", "search.json": "slides", "site_libs/b.js": "b"},
        pf1: {"index.pdf": "pdf", "search.json": "pdf"},
    }
    errors: list[str] = []
    code, site = run_merge(merge_run, matrix, parts)
    want = {"index.html": "page", "index-slides.html": "deck", "index.pdf": "pdf",
            "search.json": "html", "site_libs/a.js": "a", "site_libs/b.js": "b"}
    if code != 0 or site != want:
        errors.append(f"merge must keep the first format's copy of a shared path and every part's files "
                      f"(an idle per-file part allowed): exit {code}, {site}")
    missing_format = {k: v for k, v in parts.items() if k != slides}
    if run_merge(merge_run, matrix, missing_format)[0] == 0:
        errors.append("merge must fail when a whole-project format's part is missing")
    return errors


POST_RENDER_INPUT = "${{ inputs.post-render-command }}"


def run_post_render(step: dict, command: str) -> tuple[int, dict, str]:
    """Run the post-render step over a small site.

    Return (exit code, {path: text} of the site, the command's working directory).
    """
    import os
    import subprocess

    with tempfile.TemporaryDirectory() as tmpdir:
        project = pathlib.Path(tmpdir).resolve() / "book"
        site = project / "docs"
        site.mkdir(parents=True)
        (site / "index.html").write_text("page", encoding="utf-8")
        env = {**os.environ, "OUTPUT_DIR": "docs", "POST_RENDER_COMMAND": command}
        result = subprocess.run(["bash", "-c", str(step.get("run", ""))], cwd=project, env=env,
                                capture_output=True, text=True, check=False)
        files = {p.relative_to(site).as_posix(): p.read_text(encoding="utf-8")
                 for p in site.rglob("*") if p.is_file()}
        return result.returncode, files, result.stdout.replace(str(project), "PROJECT").strip()


def check_post_render(jobs: dict) -> list[str]:
    """Pin when the post-render command runs and what it can change (gha#1030)."""
    steps = jobs.get("build", {}).get("steps", [])
    names = [s.get("name") for s in steps]
    name = "Run the post-render command"
    if name not in names:
        return ["build job has no post-render step"]
    errors: list[str] = []
    if not names.index("Render site") < names.index(name) < names.index("Stage rendered site"):
        errors.append("the post-render command must run after the render and before the site is staged")
    step = steps[names.index(name)]
    env = step.get("env", {})
    if (step.get("if"), step.get("working-directory"), env.get("POST_RENDER_COMMAND"), env.get("OUTPUT_DIR")) != (
            "inputs.post-render-command != ''", "${{ inputs.path }}", POST_RENDER_INPUT, "${{ inputs.output-dir }}"):
        errors.append("the post-render step must read post-render-command, path and output-dir, and skip when empty")
    if "continue-on-error" in step or "${{" in str(step.get("run", "")):
        errors.append("the post-render step must fail the build and take no value through interpolation")
    # The command leaves its directory, so only an absolute SITE_DIR still works.
    code, site, out = run_post_render(step, 'pwd\ncd /\necho edited >> "$SITE_DIR/index.html"\n'
                                            'echo new > "$SITE_DIR/extra.html"')
    if (code, site, out) != (0, {"index.html": "pageedited\n", "extra.html": "new\n"}, "PROJECT"):
        errors.append(f"the post-render command must edit the site from `path`: exit {code}, {site}, {out!r}")
    for bad in ("false\ntrue", "false | true", 'echo "$NO_SUCH_VARIABLE"'):
        if run_post_render(step, bad)[0] == 0:
            errors.append(f"the post-render step must fail when a part of the command fails: {bad!r}")
    return errors


def step_run(steps: list, name: str) -> str:
    """Return the `run` script of the step called `name`, or ''."""
    return next((str(s.get("run", "")) for s in steps if s.get("name") == name), "")


def run_freeze_merge(freeze_run: str, matrix: list, parts: dict) -> tuple[int, dict, str]:
    """Run the freeze merge over `parts` ({shard name: {path: text}}).

    Return (exit code, {path: text} of the merged _freeze, step output).
    """
    import json
    import os
    import subprocess

    with tempfile.TemporaryDirectory() as tmpdir:
        root = pathlib.Path(tmpdir)
        for name, files in parts.items():
            for rel, text in files.items():
                path = root / "_quarto_publish_freeze" / f"quarto-publish-freeze-{name}" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        env = {**os.environ, "MATRIX": json.dumps(matrix), "FREEZE_DIR": "site/_freeze",
               "GITHUB_OUTPUT": str(root / "output")}
        result = subprocess.run(["bash", "-c", freeze_run], cwd=root, env=env,
                                capture_output=True, text=True, check=False)
        freeze = root / "site" / "_freeze"
        merged = {p.relative_to(freeze).as_posix(): p.read_text(encoding="utf-8")
                  for p in freeze.rglob("*") if p.is_file()} if freeze.is_dir() else {}
        output = root / "output"
        written = output.read_text(encoding="utf-8").strip() if output.is_file() else ""
        return result.returncode, merged, written


def check_freeze_merge(freeze_run: str, matrix: list) -> list[str]:
    """Pin the freeze merge: first-listed job wins, unparsable results dropped (gha#2360)."""
    if not freeze_run:
        return ["merge job must have a 'Merge the freeze results' step"]
    if len(matrix) != 4:
        return ["freeze merge check needs the four-job plan"]
    html, slides, pf1, _idle = (e["name"] for e in matrix)
    shared = "page/execute-results/html.json"
    broken = "other/execute-results/html.json"
    parts = {
        html: {shared: '{"from": "html"}', "page/figure-html/a.png": "a"},
        slides: {shared: '{"from": "slides"}', broken: '{"from": "sli'},
        pf1: {shared: '{"from": "pdf"}', "page/execute-results/tex.json": '{"from": "pdf"}'},
    }
    code, freeze, output = run_freeze_merge(freeze_run, matrix, parts)
    want = {shared: '{"from": "html"}', "page/figure-html/a.png": "a",
            "page/execute-results/tex.json": '{"from": "pdf"}'}
    if code != 0 or freeze != want:
        return [f"freeze merge must keep the first job's copy, every part's files and no unparsable "
                f"result (an idle part allowed): exit {code}, {freeze}"]
    if output != "files=3":
        return [f"freeze merge must report how many files it holds: {output!r}"]
    # No job staged anything: nothing to save, and no error of its own.
    code, freeze, output = run_freeze_merge(freeze_run, matrix, {})
    if (code, freeze, output) != (0, {}, "files=0"):
        return [f"freeze merge of no parts must report files=0: exit {code}, {freeze}, {output!r}"]
    return []


def check_save_after_failure(jobs: dict) -> list[str]:
    """Pin that a failed render job's results are saved, and its site is not (gha#2331)."""
    errors: list[str] = []
    stage = next((s for s in jobs.get("build", {}).get("steps", [])
                  if s.get("name") == "Stage the freeze results"), {})
    condition = str(stage.get("if", ""))
    if "!cancelled()" not in condition \
            or "(success() || inputs.freeze-cache-save-on-failure)" not in condition:
        errors.append("a failed build job must stage its freeze results under freeze-cache-save-on-failure")
    if (stage.get("with") or {}).get("overwrite") is not True:
        errors.append("a re-run build job must be able to stage its freeze results again (overwrite: true)")
    merge = jobs.get("merge", {})
    condition = " ".join(str(merge.get("if", "")).split())
    if "!cancelled()" not in condition or "needs.plan.result == 'success'" not in condition or (
            "(needs.build.result == 'failure' && inputs.freeze-cache && "
            "inputs.freeze-cache-save-on-failure)") not in condition:
        errors.append("merge job must also run after a failed build job, for the freeze results only")
    for step in merge.get("steps", []):
        if step.get("name") in ("Download the parts", "Merge the parts into one site", "Stage merged site") \
                and step.get("if") != "needs.build.result == 'success'":
            errors.append(f"merge job must not stage a site after a failed build job: {step.get('name')}")
        if step.get("name") == "Save Quarto freeze" \
                and "steps.merge-freeze.outputs.files > 0" not in str(step.get("if", "")):
            errors.append("merge job must not save an empty freeze over the last good one")
    if "needs.build.result == 'success'" not in str(jobs.get("deploy", {}).get("if", "")):
        errors.append("deploy job must stay skipped after a failed build job")
    return errors


FREEZE_KEY = ("quarto-freezer-${{ runner.os }}-${{ hashFiles(format('{0}/renv.lock', inputs.path)) }}"
              "-${{ github.sha }}-${{ github.run_attempt }}")


def check_parallel_jobs(jobs: dict) -> list[str]:
    """Pin the parallel-formats plan, merge order and deploy gate (gha#1420)."""
    errors: list[str] = []
    plan = jobs.get("plan", {})
    if str(plan.get("if", "")) != "inputs.parallel-formats":
        errors.append("quarto-publish.yml plan job must run only with parallel-formats")
    plan_run = str(((plan.get("steps") or [{}])[0]).get("run", ""))
    code, matrix = run_plan(plan_run, "html revealjs", "pdf\n", "2")
    names = [e.get("name") for e in matrix]
    if code != 0 or names != ["html", "revealjs", "per-file-1", "per-file-2"]:
        errors.append(f"plan job made the wrong jobs for 'html revealjs' + pdf x2: {code}, {names}")
    else:
        saves = [e.get("save-cache") for e in matrix]
        if saves != [False, False, False, False]:
            errors.append(f"no parallel build job may save the freeze cache (merge saves the union), got {saves}")
        shard = matrix[3]
        if (shard.get("per-file-shard"), shard.get("skip-project-render"),
                shard.get("per-file-formats")) != ("2/2", "true", "pdf"):
            errors.append(f"plan job's per-file shard entry is wrong: {shard}")
        if len({e.get("artifact") for e in matrix}) != len(matrix):
            errors.append("parallel jobs must upload artifacts with distinct names")
    # A format in both lists keeps its own unsharded job, in formats order,
    # rendering one file at a time (mds#964); the rest are still sharded.
    both_code, both = run_plan(plan_run, "html revealjs", "html\npdf", "2")
    both_names = [e.get("name") for e in both]
    if both_code != 0 or both_names != ["html", "revealjs", "per-file-1", "per-file-2"]:
        errors.append(f"plan job made the wrong jobs for html in both lists: {both_code}, {both_names}")
    else:
        html = both[0]
        if (html.get("formats"), html.get("per-file-formats"), html.get("per-file-shard"),
                html.get("skip-project-render")) != ("", "html", "", "true"):
            errors.append(f"plan job's one-file-at-a-time html entry is wrong: {html}")
        if both[2].get("per-file-formats") != "pdf":
            errors.append(f"plan job sharded a format that has its own job: {both[2]}")
    only_code, only = run_plan(plan_run, "html", "html", "4")
    only_names = [e.get("name") for e in only]
    if only_code != 0 or only_names != ["html"]:
        errors.append(f"plan job made shards with no format left to shard: {only_code}, {only_names}")
    for bad in ("0", "x", ""):
        if run_plan(plan_run, "html", "", bad)[0] == 0:
            errors.append(f"plan job accepted per-file-shards={bad!r}")
    if run_plan(plan_run, "", "", "4")[0] == 0:
        errors.append("plan job accepted no formats and no per-file-formats")
    if run_plan(plan_run, "revealjs html", "", "1")[0] == 0:
        errors.append("plan job accepted html after another format")
    if run_plan(plan_run, "html", "", "1", incremental="true")[0] == 0:
        errors.append("plan job accepted incremental-cache")
    if run_plan(plan_run, "html", "", "1", post_render="true")[0] == 0:
        errors.append("plan job accepted post-render-command")
    if (plan.get("steps") or [{}])[0].get("env", {}).get("POST_RENDER_COMMAND") != POST_RENDER_INPUT:
        errors.append("plan job does not read post-render-command")

    build = jobs.get("build", {})
    shard_expr = str(((build.get("strategy") or {}).get("matrix") or {}).get("shard", ""))
    if "needs.plan.outputs.matrix" not in shard_expr or '"name":"site"' not in shard_expr \
            or '"artifact":"quarto-publish-site"' not in shard_expr:
        errors.append("build job's matrix must fall back to one 'site' entry uploading quarto-publish-site")
    merge_steps = jobs.get("merge", {}).get("steps", [])
    merge_run = step_run(merge_steps, "Merge the parts into one site")
    freeze_run = step_run(merge_steps, "Merge the freeze results")
    save = next((s for s in merge_steps if str(s.get("uses", "")).startswith("actions/cache/save")), None)
    if save is None or str((save.get("with") or {}).get("key", "")) != FREEZE_KEY:
        errors.append(f"merge job must save the merged freeze cache under the composite's key {FREEZE_KEY}")
    download = next((s for s in merge_steps
                     if "quarto-publish-freeze-" in str((s.get("with") or {}).get("pattern", ""))), None)
    if download is None or (download.get("with") or {}).get("merge-multiple"):
        errors.append("merge job must download each freeze part on its own, not with merge-multiple (gha#2360)")
    errors.extend(check_merge(merge_run, matrix))
    errors.extend(check_freeze_merge(freeze_run, matrix))
    errors.extend(check_save_after_failure(jobs))
    deploy = jobs.get("deploy", {})
    if sorted(deploy.get("needs") or []) != ["build", "merge"] \
            or "needs.merge.result != 'failure'" not in str(deploy.get("if", "")):
        errors.append("deploy job must wait for merge and skip when it fails")
    return errors


def replaced(text: str, old: str, new: str) -> str:
    """Replace `old`, failing when the workflow no longer holds it once."""
    if text.count(old) != 1:
        raise ValueError(f"expected one {old!r}, found {text.count(old)}")
    return text.replace(old, new)


def run_self_test() -> int:
    print("Running self-test mutations for quarto-publish...")
    baseline_composite = DEFAULT_COMPOSITE.read_text(encoding="utf-8")
    baseline_workflow = DEFAULT_WORKFLOW.read_text(encoding="utf-8")

    mutations = [
        (
            "ignore a failed pre-render download whatever the caller asks",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(
                "continue-on-error: ${{ !inputs.require-pre-render-artifact }}",
                "continue-on-error: true",
            ),
        ),
        (
            "deploy after a failed build",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("needs.build.result == 'success' && ", ""),
        ),
        (
            "drop the private-repository guard from cluster-render",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(
                "cluster-render: ${{ inputs.cluster-render || (github.event.repository.private && ",
                "cluster-render: ${{ inputs.cluster-render || (",
            ),
        ),
        (
            "read CI_CLUSTER_RENDER as truthy in runs-on",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(
                "runs-on: ${{ inputs.runs-on || (github.event.repository.private && vars.CI_CLUSTER_RENDER == 'true' && ",
                "runs-on: ${{ inputs.runs-on || (github.event.repository.private && vars.CI_CLUSTER_RENDER && ",
            ),
        ),
        (
            "drop setup-julia input in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("setup-julia:", "ignored-julia:"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop julia-version input in quarto-publish.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("julia-version:", "ignored-julia-version:"),
        ),
        (
            "drop setup-julia forwarding in quarto-publish.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(
                "setup-julia: ${{ inputs.setup-julia }}", ""
            ),
        ),
        (
            "drop setup-julia in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("uses: julia-actions/setup-julia", "uses: ignore/setup-julia"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop julia-actions/cache in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("uses: julia-actions/cache", "uses: ignore/cache"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop the conda root env mkdir in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace('/conda/3/$(uname -m)"', '/conda-gone"'),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "re-enable delete-old-caches on the julia cache in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("delete-old-caches: 'false'", "delete-old-caches: 'true'"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop julia-version from julia cache-name in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("julia=${{ inputs.julia-version }};", ""),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop save-always: false from the julia cache step in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("save-always: false", "save-always: true"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "accept html after another format",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('if [ "$fmt" = "html" ]; then', "if false; then"),
        ),
        (
            "let a parallel build job save the freeze cache",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('"skip-project-render": "false", "save-cache": false,',
                                      '"skip-project-render": "false", "save-cache": true,'),
        ),
        (
            "accept incremental-cache under parallel-formats",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('if [ "$INCREMENTAL" = "true" ]; then', "if false; then"),
        ),
        (
            "accept post-render-command under parallel-formats",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '[ -n "$POST_RENDER_COMMAND" ]', "false"),
        ),
        (
            "run the post-render command unasked",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, "        if: inputs.post-render-command != ''\n", ""),
        ),
        (
            "stage the site after a failed post-render command",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, "        if: inputs.post-render-command != ''\n", "        if: inputs.post-render-command != ''\n        continue-on-error: true\n"),
        ),
        (
            "give the post-render command a relative site",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'SITE_DIR=$(cd "$OUTPUT_DIR" && pwd)', 'SITE_DIR=$OUTPUT_DIR'),
        ),
        (
            "carry on after a failed line of the post-render command",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'bash -euo pipefail -c "$POST_RENDER_COMMAND"', 'bash -c "$POST_RENDER_COMMAND"'),
        ),
        (
            "stage the site before the post-render command",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, "      - name: Render site\n", "      - name: Stage rendered site\n        run: true\n\n      - name: Render site\n"),
        ),
        (
            "download the freeze parts with merge-multiple",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("pattern: quarto-publish-freeze-*\n",
                                      "pattern: quarto-publish-freeze-*\n          merge-multiple: true\n"),
        ),
        (
            "keep an unparsable freeze result",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('rm -f "$file"', "true"),
        ),
        (
            "copy the freeze parts in plan order",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("jq -r 'reverse | .[].name'", "jq -r '.[].name'"),
        ),
        (
            "save the merged freeze under another key",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("-${{ github.sha }}-${{ github.run_attempt }}", "-${{ github.sha }}"),
        ),
        (
            "merge the parallel parts in plan order",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("jq -r 'reverse | .[] |", "jq -r '.[] |"),
        ),
        (
            "fail the merge on an idle per-file part",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('if [ "$per_file_only" = "true" ]; then', "if false; then"),
        ),
        (
            "skip a failed job's freeze results",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("(success() || inputs.freeze-cache-save-on-failure)", "success()"),
        ),
        (
            "skip the merge job after a failed build job",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("(needs.build.result == 'success' || (needs.build.result == 'failure' &&",
                                      "(needs.build.result == 'success' || (false &&"),
        ),
        (
            "save an empty freeze",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(" && steps.merge-freeze.outputs.files > 0", ""),
        ),
        (
            "leave the merged freeze's file count out",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace('echo "files=$count"', 'echo "count=$count"'),
        ),
        (
            "stage a site after a failed build job",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("      - name: Stage merged site\n        if: needs.build.result == 'success'\n",
                                      "      - name: Stage merged site\n"),
        ),
        (
            "deploy without waiting for the merge",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("needs: [build, merge]", "needs: build"),
        ),
        (
            "drop setup-julia condition from julia cache in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("inputs.setup-julia == 'true'", "true"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = pathlib.Path(tmpdir)
        c_path = tmppath / "action.yml"
        w_path = tmppath / "quarto-publish.yml"

        for name, c_src, c_content, w_src, w_content in mutations:
            c_path.write_text(c_content, encoding="utf-8")
            w_path.write_text(w_content, encoding="utf-8")
            errors = check_quarto_publish(c_path, w_path)
            if not errors:
                print(f"FAIL: Mutation '{name}' was not caught!", file=sys.stderr)
                return 1
            print(f"OK: Mutation '{name}' caught ({len(errors)} error(s))")

    print("All quarto-publish self-test mutations caught successfully!")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run self-test mutations against temporary copies.",
    )
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from workflow_discovery import skip_if_restored

    if skip_if_restored(DEFAULT_WORKFLOW.parent, "quarto-publish workflow tests"):
        return 0

    errors = check_quarto_publish()
    if errors:
        for err in errors:
            print(f"::error::{err}", file=sys.stderr)
        return 1

    print("OK: All quarto-publish workflow contract checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
