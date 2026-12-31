#!/usr/bin/env python3
"""Assert load-bearing contracts of the preview reusable workflow and composite action.

Usage:
    python3 run-preview-workflow-tests.py
    python3 run-preview-workflow-tests.py --self-test
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:
    print(
        "::error::PyYAML is required to run preview workflow tests.",
        file=sys.stderr,
    )
    sys.exit(1)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_COMPOSITE = REPO_ROOT / "preview" / "action.yml"
DEFAULT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "preview.yml"
DEFAULT_EXAMPLE = REPO_ROOT / "examples" / "preview.yml"
RENDER_SCRIPT_NAME = "render-site.sh"

EXPECTED_COMPOSITE_INPUTS = (
    "pr_number",
    "path",
    "r-version",
    "apt-packages",
    "use-renv",
    "r-packages",
    "install-package",
    "setup-chrome",
    "tinytex",
    "setup-julia",
    "julia-version",
    "submodules",
    "render-profile",
    "output-dir",
    "formats",
    "per-file-jobs",
    "per-file-without-label",
    "fail-on-render-warning",
    "allow-render-warnings",
    "forbid-log-patterns",
    "timezone",
    "detect-changed-chapters",
    "changed-chapters-banner",
    "changed-chapters-glob",
    "deployed-branch",
    "deployed-subdir",
    "changed-chapters-normalize-patterns",
    "banner-index",
    "prune-unchanged-pages",
    "prune-keep-pages",
    "post-render-command",
)

EXPECTED_WORKFLOW_INPUTS = EXPECTED_COMPOSITE_INPUTS + (
    "extra-preview-labels",
    "parallel-formats",
)

# The build job's inputs that a part leaves out: those of the steps that read
# the html and Word files, and those the plan job refuses.
BUILD_ONLY_INPUTS = {
    "detect-changed-chapters", "changed-chapters-banner", "highlight-changes",
    "changed-chapters-glob", "max-elements-for-pairwise", "banner-index",
    "docx-tracked-changes", "docx-tracked-changes-glob", "skip-formats",
    "incremental", "incremental-xref-index-command", "incremental-xref-index",
    "post-render-command",
}
# The inputs whose value differs between the build job and a part.
SPLIT_INPUTS = {"tinytex", "formats", "per-file-formats"}


def run_plan(plan_run: str, formats: str, per_file: str = "", **env: str) -> tuple[int, list]:
    """Run the plan job's script; return (exit code, parsed matrix or [])."""
    with tempfile.TemporaryDirectory() as tmpdir:
        out = pathlib.Path(tmpdir) / "out"
        out.write_text("", encoding="utf-8")
        # A dispatched run asks GitHub for the labels of the pull request.
        gh = pathlib.Path(tmpdir) / "gh"
        gh.write_text('#!/usr/bin/env bash\n[ "$2" = repos/o/r/issues/7/labels ] || exit 1\n'
                      'printf "%s\\n" $STUB_LABELS\n', encoding="utf-8")
        gh.chmod(0o755)
        full_env = {
            **os.environ, "PATH": f"{tmpdir}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "", "FORMATS": formats, "PER_FILE_FORMATS": per_file,
            "WITHOUT_LABEL": "false", "SKIP_DOCX": "true", "SKIP_FORMATS": "",
            "INCREMENTAL": "false", "DOCX_TRACKED_CHANGES": "false", "POST_RENDER_COMMAND": "",
            "HAS_LABEL_PDF": "false", "HAS_LABEL_DOCX": "false",
            "HAS_LABEL_REVEALJS": "false", "GITHUB_OUTPUT": str(out), **env,
        }
        result = subprocess.run(["bash", "-c", plan_run], env=full_env,
                                capture_output=True, text=True, check=False)
        line = next((ln for ln in out.read_text(encoding="utf-8").splitlines()
                     if ln.startswith("matrix=")), "")
        return result.returncode, json.loads(line[len("matrix="):]) if line else []


def part(name: str, formats: str = "", per_file: str = "", tinytex: bool = False) -> dict:
    return {"name": name, "formats": formats, "per-file-formats": per_file, "tinytex": tinytex}


def check_plan(plan_run: str) -> list[str]:
    """Pin which jobs each formats list, label and option plans."""
    slides = part("revealjs", "revealjs")
    pdfs = part("per-file", per_file="pdf", tinytex=True)
    planned = [
        ("html docx revealjs", "pdf", {"WITHOUT_LABEL": "true"}, [slides, pdfs]),
        ("html docx revealjs", "pdf", {"HAS_LABEL_PDF": "true"}, [slides, pdfs]),
        ("html docx revealjs", "pdf", {"PR_NUMBER": "7", "STUB_LABELS": "other preview:pdf"}, [slides, pdfs]),
        ("html docx revealjs", "pdf", {"PR_NUMBER": "7", "STUB_LABELS": "preview:pdfs"}, [slides]),
        ("html docx revealjs", "pdf", {}, [slides]),
        ("html\n  pdf\n", "", {}, [part("pdf", "pdf", tinytex=True)]),
        ("html", "revealjs", {"HAS_LABEL_REVEALJS": "true"}, [part("per-file", per_file="revealjs")]),
        ("html", "docx", {}, []),
        ("html", "docx pdf", {"SKIP_DOCX": "false"}, [part("per-file", per_file="docx")]),
        ("html", "docx", {"HAS_LABEL_DOCX": "true"}, [part("per-file", per_file="docx")]),
        ("html docx", "", {}, []),
    ]
    errors = []
    for formats, per_file, env, want in planned:
        code, got = run_plan(plan_run, formats, per_file, **env)
        if code != 0 or got != want:
            errors.append(f"plan for formats={formats!r} per-file={per_file!r} {env}: exit {code}, {got}")
    refused = [
        ("", "", {}), ("default", "", {}), ("revealjs html", "", {}), ("html default", "", {}),
        ("html revealjs revealjs", "", {}), ("html", "html", {}),
        ("html revealjs", "", {"INCREMENTAL": "true"}), ("html revealjs", "", {"SKIP_FORMATS": "pdf"}),
        ("html", "docx", {"DOCX_TRACKED_CHANGES": "true"}),
        ("html revealjs", "", {"POST_RENDER_COMMAND": "true"}),
    ]
    for formats, per_file, env in refused:
        if run_plan(plan_run, formats, per_file, **env)[0] == 0:
            errors.append(f"plan must refuse formats={formats!r} per-file={per_file!r} {env}")
    return errors


def run_merge(merge_run: str, matrix: list, artifacts: dict) -> tuple[int, dict]:
    """Run the merge script over `artifacts` ({directory: {path: text}}); return (exit code, merged files)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = pathlib.Path(tmpdir)
        for directory, files in artifacts.items():
            for rel, text in files.items():
                path = root / directory / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
        result = subprocess.run(["bash", "-c", merge_run], cwd=root,
                                env={**os.environ, "MATRIX": json.dumps(matrix)},
                                capture_output=True, text=True, check=False)
        merged = root / "_preview_merged"
        return result.returncode, {
            p.relative_to(merged).as_posix(): p.read_text(encoding="utf-8")
            for p in merged.rglob("*") if p.is_file()
        }


def check_merge(merge_run: str) -> list[str]:
    """Pin the merge: html's copy wins, then the first-listed part's; metadata comes from the build."""
    matrix = [part("revealjs", "revealjs"), part("typst", "typst"), part("per-file", per_file="pdf")]
    slides, typst = ("_preview_parts/pr-preview-part-" + n for n in ("revealjs", "typst"))
    artifacts = {
        "_preview_build": {"site/a.html": "page", "site/search.json": "html", "meta/number": "7"},
        slides: {"site/a-slides.html": "deck", "site/search.json": "slides", "site/x.css": "slides",
                 "meta/number": "part"},
        typst: {"site/a.pdf": "pdf", "site/x.css": "typst"},
        # A part whose pages declare none of its formats holds metadata only.
        "_preview_parts/pr-preview-part-per-file": {"meta/number": "part"},
    }
    want = {"site/a.html": "page", "site/search.json": "html", "site/a-slides.html": "deck",
            "site/a.pdf": "pdf", "site/x.css": "slides", "meta/number": "7"}
    errors = []
    code, got = run_merge(merge_run, matrix, artifacts)
    if code != 0 or got != want:
        errors.append(f"merge kept the wrong files: exit {code}, {got}")
    listed = {**artifacts, "_preview_build": {**artifacts["_preview_build"], "meta/dropped-pages.txt": "c.html\nb.html\n"},
              slides: {**artifacts[slides], "meta/dropped-pages.txt": "b-slides.html\n"}}
    code, got = run_merge(merge_run, matrix, listed)
    if code != 0 or got != {**want, "meta/dropped-pages.txt": "b-slides.html\nb.html\nc.html\n"}:
        errors.append(f"merge must join the lists of dropped pages: exit {code}, {got}")
    without_slides = {k: v for k, v in artifacts.items() if k != slides}
    if run_merge(merge_run, matrix, without_slides)[0] == 0:
        errors.append("merge must fail when a planned part is missing")
    return errors


def check_parallel(jobs: dict) -> list[str]:
    """Pin the jobs that `parallel-formats` adds beside `build` (gha#2907)."""
    missing = {"plan", "parts", "merge"} - set(jobs)
    if missing:
        return [f".github/workflows/preview.yml is missing the jobs {sorted(missing)}"]
    build, plan, parts, merge = (jobs[n] for n in ("build", "plan", "parts", "merge"))
    errors = []
    build_if = " ".join(str(build.get("if", "")).split())
    plan_if = " ".join(str(plan.get("if", "")).split())
    if plan_if != f"inputs.parallel-formats && github.event.action != 'closed' && {build_if}":
        errors.append("the plan job's `if` must be parallel-formats, an open PR, and the build job's `if`")
    if "needs" in build:
        errors.append("the build job must not wait for the plan job, which most callers skip")
    if parts.get("needs") != "plan" or parts.get("if") != "needs.plan.outputs.matrix != '[]'":
        errors.append("the parts job must run only when the plan job lists a part")
    if merge.get("needs") != ["plan", "build", "parts"] or "if" in merge:
        errors.append("the merge job must need every render job to pass")
    for key in ("runs-on", "timeout-minutes", "permissions"):
        if parts.get(key) != build.get(key):
            errors.append(f"the parts job's {key} differs from the build job's")
    build_with = build["steps"][0]["with"]
    parts_with = parts["steps"][0]["with"]
    if set(parts_with) != (set(build_with) - BUILD_ONLY_INPUTS) | {"part"}:
        errors.append(
            "the parts job forwards other inputs than the build job, less BUILD_ONLY_INPUTS: "
            f"{sorted(set(parts_with) ^ ((set(build_with) - BUILD_ONLY_INPUTS) | {'part'}))}")
    for name in set(parts_with) & set(build_with) - SPLIT_INPUTS:
        if parts_with[name] != build_with[name]:
            errors.append(f"the parts job forwards a different {name} than the build job")
    want = {
        "tinytex": "${{ inputs.tinytex && !inputs.parallel-formats }}",
        "formats": "${{ inputs.parallel-formats && (contains(inputs.formats, 'docx') && 'html docx' || 'html') "
                   "|| inputs.formats }}",
        "per-file-formats": "${{ !inputs.parallel-formats && inputs.per-file-formats || '' }}",
    }
    for name, value in want.items():
        if build_with.get(name) != value:
            errors.append(f"the build job must pass {name} as {value}")
    upload = merge["steps"][-1]["with"]
    if upload.get("name") != "pr-preview-site" or upload.get("overwrite") is not True:
        errors.append("the merge job must replace the pr-preview-site artifact")
    plan_step = next(s for s in plan["steps"] if s.get("id") == "plan")
    if plan_step["env"].get("POST_RENDER_COMMAND") != "${{ inputs.post-render-command }}":
        errors.append("the plan job must read post-render-command, which it refuses")
    plan_run = plan_step["run"]
    merge_run = next(s["run"] for s in merge["steps"] if "run" in s)
    return errors + check_plan(plan_run) + check_merge(merge_run)


def load_yaml(path: pathlib.Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def check_preview(
    composite_path: pathlib.Path = DEFAULT_COMPOSITE,
    workflow_path: pathlib.Path = DEFAULT_WORKFLOW,
) -> list[str]:
    errors: list[str] = []

    composite_text = composite_path.read_text(encoding="utf-8")
    render_script_path = composite_path.parent / RENDER_SCRIPT_NAME
    render_script_text = (
        render_script_path.read_text(encoding="utf-8")
        if render_script_path.exists()
        else ""
    )
    workflow_text = workflow_path.read_text(encoding="utf-8")

    composite_doc = yaml.safe_load(composite_text)
    workflow_doc = yaml.safe_load(workflow_text)

    # 1. Check composite inputs
    comp_inputs = composite_doc.get("inputs", {})
    for inp in EXPECTED_COMPOSITE_INPUTS:
        if inp not in comp_inputs:
            errors.append(f"preview/action.yml is missing input '{inp}'")
    if "extra-preview-labels" in comp_inputs:
        errors.append(
            "preview/action.yml should not declare extra-preview-labels (workflow-level only)"
        )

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
                f".github/workflows/preview.yml is missing input '{inp}'"
            )

    # 3. Check default agreement for tinytex, formats, and extra-preview-labels
    if (
        str(comp_inputs.get("tinytex", {}).get("default", "")).lower()
        != "false"
    ):
        errors.append("preview/action.yml tinytex default is not 'false'")
    if (
        str(wf_inputs.get("tinytex", {}).get("default", "")).lower()
        != "false"
    ):
        errors.append(".github/workflows/preview.yml tinytex default is not false")
    if comp_inputs.get("formats", {}).get("default", None) != "":
        errors.append("preview/action.yml formats default is not empty string")
    if wf_inputs.get("formats", {}).get("default", None) != "":
        errors.append(
            ".github/workflows/preview.yml formats default is not empty string"
        )
    if wf_inputs.get("extra-preview-labels", {}).get("default", None) != "[]":
        errors.append(
            ".github/workflows/preview.yml extra-preview-labels default is not '[]'"
        )

    # 4. Check forwarding in preview.yml step
    build_job = workflow_doc.get("jobs", {}).get("build", {})
    if "vars.CI_RUNNER_HEAVY" not in str(build_job.get("runs-on", "")):
        errors.append(".github/workflows/preview.yml build job does not read CI_RUNNER_HEAVY")
    # The cluster runner label wins over the heavy one when the org switch is on (gha#2007).
    preview_runs_on = str(build_job.get("runs-on", ""))
    if not (
        "vars.CI_RUNNER_CLUSTER" in preview_runs_on
        and preview_runs_on.index("vars.CI_RUNNER_CLUSTER") < preview_runs_on.index("vars.CI_RUNNER_HEAVY")
    ):
        errors.append(".github/workflows/preview.yml build job does not read CI_RUNNER_CLUSTER before CI_RUNNER_HEAVY")
    # runs-on, cluster-render and preinstalled-toolchain must apply the org switch
    # under the same exclusions, or a labelled PR lands on a submit-only runner
    # without the cluster render (gha#2009 review).
    guards = (
        "github.event.repository.private",
        "vars.CI_CLUSTER_RENDER == 'true'",
        "!inputs.use-renv",
        "!inputs.setup-chrome",
        "'preview:runner'",
    )
    switch_exprs = {"runs-on": preview_runs_on}
    for step in build_job.get("steps", []):
        for key in ("cluster-render", "preinstalled-toolchain"):
            value = str((step.get("with") or {}).get(key, ""))
            if "CI_CLUSTER_RENDER" in value:
                switch_exprs[key] = value
    if set(switch_exprs) != {"runs-on", "cluster-render", "preinstalled-toolchain"}:
        errors.append(f".github/workflows/preview.yml: CI_CLUSTER_RENDER is read only in {sorted(switch_exprs)}")
    for key, value in switch_exprs.items():
        for guard in guards:
            if guard not in value:
                errors.append(f".github/workflows/preview.yml: {key} applies CI_CLUSTER_RENDER without {guard}")
    steps = build_job.get("steps", [])
    build_step = None
    for step in steps:
        if step.get("id") == "build" or "preview" in str(step.get("uses", "")):
            build_step = step
            break
    if not build_step:
        errors.append(".github/workflows/preview.yml missing Build preview step")
    else:
        with_args = build_step.get("with", {})
        for inp in EXPECTED_COMPOSITE_INPUTS:
            if inp not in with_args:
                errors.append(
                    f".github/workflows/preview.yml does not forward input '{inp}' in with:"
                )

    # 5. Check TinyTeX OR conditions in composite action
    setup_tinytex_marker = (
        "tinytex: ${{ inputs.tinytex == 'true' || "
        "contains(fromJSON(steps.pull-request.outputs.labels), 'preview:pdf') || "
        "contains(inputs.formats, 'pdf') || "
        "(inputs.per-file-without-label == 'true' && "
        "contains(inputs.per-file-formats, 'pdf')) }}"
    )
    if setup_tinytex_marker not in composite_text:
        errors.append(
            "preview/action.yml Quarto setup step does not have complete OR condition for tinytex"
        )

    # The install runs for the preview:pdf label, or when pdf is wanted
    # (tinytex or formats) and skip-formats does not drop it (gha#1529).
    pkg_tinytex_markers = (
        "contains(fromJSON(steps.pull-request.outputs.labels), 'preview:pdf') ||",
        "!contains(inputs.skip-formats, 'pdf')",
        "inputs.tinytex == 'true' || contains(inputs.formats, 'pdf')",
    )
    if not all(marker in composite_text for marker in pkg_tinytex_markers):
        errors.append(
            "preview/action.yml TinyTeX packages step missing complete OR condition for tinytex"
        )

    # 6. Check render site logic handles formats input
    if "FORMATS: ${{ inputs.formats }}" not in composite_text:
        errors.append("preview/action.yml Render step missing FORMATS env var")
    if "TINYTEX: ${{ inputs.tinytex }}" not in composite_text:
        errors.append("preview/action.yml Render step missing TINYTEX env var")
    if 'elif [ "$FORMATS" = "default" ]; then' not in render_script_text:
        errors.append(
            f"preview/{RENDER_SCRIPT_NAME} missing bare render handler for formats: 'default'"
        )

    # 7. Check symmetric label handling in preview.yml
    job_if = build_job.get("if", "")
    if (
        "github.event.action != 'labeled'" not in job_if
        or "github.event.action != 'unlabeled'" not in job_if
    ):
        errors.append(
            ".github/workflows/preview.yml build job 'if' condition is not symmetric for labeled/unlabeled"
        )
    if "contains(fromJSON(inputs.extra-preview-labels), github.event.label.name)" not in job_if:
        errors.append(
            ".github/workflows/preview.yml build job 'if' condition does not parse extra-preview-labels with fromJSON"
        )

    # 7b. A label the build does not read gets its own concurrency group, and
    # the group's label list matches the `if:` list (gha#1998). The build's
    # runs-on reads preview:runner, so that label is a build label too.
    group = str((build_job.get("concurrency") or {}).get("group", ""))
    label_list_re = re.compile(r"fromJSON\('(\[[^']*\])'\)")
    if_lists = label_list_re.findall(job_if)
    group_lists = label_list_re.findall(group)
    if len(if_lists) != 1 or len(group_lists) != 1:
        errors.append(
            ".github/workflows/preview.yml build job 'if' and concurrency group must each hold one fromJSON label list"
        )
    else:
        if_labels = sorted(yaml.safe_load(if_lists[0]))
        group_labels = sorted(yaml.safe_load(group_lists[0]))
        if if_labels != group_labels:
            errors.append(
                ".github/workflows/preview.yml build job 'if' labels "
                f"{if_labels} differ from its concurrency group labels {group_labels}"
            )
        if "preview:runner" not in if_labels:
            errors.append(
                ".github/workflows/preview.yml build-label list omits preview:runner, which runs-on reads"
            )
    if "contains(fromJSON(inputs.extra-preview-labels), github.event.label.name)" not in group:
        errors.append(
            ".github/workflows/preview.yml build concurrency group does not read extra-preview-labels"
        )
    if "format('-label-{0}', github.run_id)" not in group:
        errors.append(
            ".github/workflows/preview.yml build concurrency group gives an unrelated label no group of its own"
        )

    # 7c. The parallel jobs (gha#2907)
    errors.extend(check_parallel(workflow_doc.get("jobs", {})))

    # 8. Ensure TinyTeX repository is not repointed via tlmgr_repo (gha#907)
    if "tlmgr_repo" in composite_text:
        errors.append(
            "preview/action.yml should not repoint TinyTeX repository with tlmgr_repo (gha#907)"
        )

    # 9. Ensure Julia setup pairs with julia-actions/cache (gha#974)
    steps = composite_doc.get("runs", {}).get("steps", [])
    julia_cache_step = None
    for step in steps:
        uses = str(step.get("uses", ""))
        if "julia-actions/cache" in uses:
            julia_cache_step = step
            break

    if not julia_cache_step:
        errors.append(
            "preview/action.yml is missing julia-actions/cache step (gha#974)"
        )
    else:
        jc_if = str(julia_cache_step.get("if", ""))
        if "inputs.setup-julia == 'true'" not in jc_if or "github.event.action != 'closed'" not in jc_if:
            errors.append(
                f"preview/action.yml julia-actions/cache step missing setup-julia and event condition (got {jc_if!r})"
            )
        cache_name = str(julia_cache_step.get("with", {}).get("cache-name", ""))
        if "inputs.julia-version" not in cache_name:
            errors.append(
                f"preview/action.yml julia-actions/cache step cache-name must include inputs.julia-version (got {cache_name!r})"
            )
        save_always = str(julia_cache_step.get("with", {}).get("save-always", "")).lower()
        if save_always != "false":
            errors.append(
                "preview/action.yml julia-actions/cache step must set save-always: false, "
                f"or a cancelled build saves a half-installed depot (got {save_always!r})"
            )
        delete_old = str(julia_cache_step.get("with", {}).get("delete-old-caches", ""))
        if delete_old != "false":
            errors.append(
                f"preview/action.yml julia-actions/cache step must set delete-old-caches: 'false'; its cleanup cannot find handle_caches.jl from inside a composite (gha#1023, got {delete_old!r})"
            )

    # Recreate Conda.jl's root env dir, which julia-actions/cache does not
    # restore, before JuliaCall loads RCall (gha#1023)
    juliacall_step = next(
        (st for st in steps if st.get("name") == "Set up JuliaCall and its Julia dependencies"),
        None,
    )
    jc_run = str((juliacall_step or {}).get("run", ""))
    mkdir_at = jc_run.find('/conda/3/$(uname -m)"')
    setup_at = jc_run.find("JuliaCall::julia_setup")
    if mkdir_at < 0 or setup_at < 0 or mkdir_at > setup_at:
        errors.append(
            "preview/action.yml JuliaCall setup step must create <depot>/conda/3/<arch> before julia_setup (gha#1023)"
        )

    return errors


def replaced(text: str, old: str, new: str) -> str:
    """Replace `old`, failing when the workflow no longer holds it once."""
    if text.count(old) != 1:
        raise ValueError(f"expected one {old!r}, found {text.count(old)}")
    return text.replace(old, new)


def run_self_test() -> int:
    print("Running self-test mutations...")
    baseline_composite = DEFAULT_COMPOSITE.read_text(encoding="utf-8")
    baseline_script = (DEFAULT_COMPOSITE.parent / RENDER_SCRIPT_NAME).read_text(
        encoding="utf-8"
    )
    script_mutations = {
        "drop default bare render handler": baseline_script.replace(
            'elif [ "$FORMATS" = "default" ]; then', "elif false; then"
        ),
    }
    baseline_workflow = DEFAULT_WORKFLOW.read_text(encoding="utf-8")

    mutations = [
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
            "drop tinytex OR condition in Quarto setup",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("inputs.tinytex == 'true' || ", ""),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop formats input in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            re.sub(
                r"\s+formats:\s*\n\s+description:[^\n]+\n\s+type: string\n\s+default: ''",
                "",
                baseline_workflow,
            ),
        ),
        (
            "drop per-file-without-label from the Quarto setup's tinytex condition",
            DEFAULT_COMPOSITE,
            baseline_composite.replace(
                "contains(inputs.formats, 'pdf') || (inputs.per-file-without-label == 'true' && "
                "contains(inputs.per-file-formats, 'pdf')) }}",
                "contains(inputs.formats, 'pdf') }}",
            ),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop tinytex forwarding in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("tinytex: ${{ inputs.tinytex && !inputs.parallel-formats }}", ""),
        ),
        (
            "break tinytex default in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("default: 'false'", "default: 'true'", 1),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop default bare render handler",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "asymmetric label condition in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("github.event.action != 'unlabeled'", "true"),
        ),
        (
            "drop fromJSON parsing for extra-preview-labels in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("fromJSON(inputs.extra-preview-labels)", "inputs.extra-preview-labels"),
        ),
        (
            "drift the concurrency group's label list from the if: list in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(
                "!contains(fromJSON('[\"clear freezer\", \"preview:pdf\", ",
                "!contains(fromJSON('[\"preview:pdf\", ",
            ),
        ),
        (
            "drop preview:runner from both build-label lists in preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace(', "preview:runner"]', "]"),
        ),
        (
            "drop the per-run label group from preview.yml",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            baseline_workflow.replace("format('-label-{0}', github.run_id)", "''"),
        ),
        (
            "declare extra-preview-labels on action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("fail-on-render-warning:", "extra-preview-labels:\n    default: ''\n  fail-on-render-warning:"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "repoint tinytex repository with tlmgr_repo",
            DEFAULT_COMPOSITE,
            baseline_composite.replace(
                'Rscript -e "tinytex::tlmgr_install',
                'Rscript -e "tinytex::tlmgr_repo(\'https://example.com\')"\n        Rscript -e "tinytex::tlmgr_install',
            ),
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
            "drop setup-julia condition from julia cache in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("inputs.setup-julia == 'true'", "true"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            "drop closed condition from julia cache in action.yml",
            DEFAULT_COMPOSITE,
            baseline_composite.replace("github.event.action != 'closed'", "true"),
            DEFAULT_WORKFLOW,
            baseline_workflow,
        ),
        (
            'give the plan job a narrower label list than the build job',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'contains(fromJSON(\'["clear freezer", "preview:pdf", "preview:docx", "preview:revealjs", "preview:runner"]\'), github.event.label.name) ||\n      (inputs.extra-preview-labels != \'\' && inputs.extra-preview-labels != \'[]\' && contains(fromJSON(inputs.extra-preview-labels), github.event.label.name)))\n    runs-on: ${{ inputs.runs-on || (github.event.repository.private && vars.CI_RUNNER) ||', 'false)\n    runs-on: ${{ inputs.runs-on || (github.event.repository.private && vars.CI_RUNNER) ||'),
        ),
        (
            'render every format in the build job under parallel-formats',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, "formats: ${{ inputs.parallel-formats && (contains(inputs.formats, 'docx') && 'html docx' || 'html') || inputs.formats }}", 'formats: ${{ inputs.formats }}'),
        ),
        (
            'drop skip-docx from the parts job',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'formats: ${{ matrix.part.formats }}\n          skip-docx: ${{ inputs.skip-docx }}\n', 'formats: ${{ matrix.part.formats }}\n'),
        ),
        (
            'accept parallel-formats with incremental',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '[ "$INCREMENTAL" = "true" ]', 'false'),
        ),
        (
            'accept parallel-formats with post-render-command',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '[ -n "$POST_RENDER_COMMAND" ]', 'false'),
        ),
        (
            'give the plan job no post-render-command',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '          POST_RENDER_COMMAND: ${{ inputs.post-render-command }}\n', ''),
        ),
        (
            'keep post-render-command from the composite',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '          post-render-command: ${{ inputs.post-render-command }}\n', ''),
        ),
        (
            'accept a repeated format',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '|| [ -n "$repeated" ]', ''),
        ),
        (
            'plan the per-file PDFs without their label',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '[ "$WITHOUT_LABEL" = "true" ] || continue ;;\n              docx', 'true ;;\n              docx'),
        ),
        (
            'let the last-listed part win a shared file',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, "jq -r 'reverse | .[].name'", "jq -r '.[].name'"),
        ),
        (
            "let a part's files replace the build job's",
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, '          cp -a _preview_build/. _preview_merged/\n', '          cp -an _preview_build/. _preview_merged/\n'),
        ),
        (
            'merge without a missing part',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'echo "::error::The job for $name uploaded no preview part."\n              exit 1', 'continue'),
        ),
        (
            'upload the merged preview beside the old one',
            DEFAULT_COMPOSITE,
            baseline_composite,
            DEFAULT_WORKFLOW,
            replaced(baseline_workflow, 'retention-days: 1\n          overwrite: true', 'retention-days: 1'),
        ),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = pathlib.Path(tmpdir)
        c_path = tmppath / "action.yml"
        w_path = tmppath / "preview.yml"
        s_path = tmppath / RENDER_SCRIPT_NAME

        for name, c_src, c_content, w_src, w_content in mutations:
            c_path.write_text(c_content, encoding="utf-8")
            w_path.write_text(w_content, encoding="utf-8")
            script_content = script_mutations.get(name, baseline_script)
            s_path.write_text(script_content, encoding="utf-8")
            errors = check_preview(c_path, w_path)
            if not errors:
                print(
                    f"::error::Mutation '{name}' did not trigger any errors!",
                    file=sys.stderr,
                )
                return 1
            print(f"OK: Mutation '{name}' caught ({len(errors)} error(s))")

    print("All self-test mutations caught successfully!")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--self-test", action="store_true", help="Run mutation self-tests"
    )
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from workflow_discovery import skip_if_restored

    if skip_if_restored(DEFAULT_WORKFLOW.parent, "preview workflow tests"):
        return 0

    errors = check_preview()
    if errors:
        for err in errors:
            print(f"::error::{err}", file=sys.stderr)
        return 1

    print("OK: All preview workflow contract checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
