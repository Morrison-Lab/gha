"""Contract tests for preview/action.yml's changed-chapters wiring.

Ensures that the composite action and its caller reusable workflow agree on
input names, types, step IDs, and output forwarding.
"""

import os
import pathlib
import subprocess
import sys

import pytest

try:
    import yaml
except ImportError as exc:
    raise RuntimeError(
        "PyYAML is required to parse the composite "
        "(install it with `python3 -m pip install pyyaml`)."
    ) from exc

from conftest import write

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

sys.path.insert(0, str(REPO_ROOT / ".github" / "workflows" / "scripts"))
from workflow_discovery import is_workflows_restored  # noqa: E402

DETECT_STEP = "Detect chapters changed since the published render"
BANNER_STEP = "Add the changed-chapters banner to the preview home page"
HIGHLIGHT_STEP = "Highlight rendered HTML changes in modified chapters"
DOCX_INSTALL_STEP = "Install Python dependencies for DOCX tracked changes"
DOCX_STEP = "Create DOCX tracked changes"
RENDER_STEP = "Render Quarto site"
STAGE_STEP = "Stage site for upload"
PRUNE_STEP = "Drop pages that match the published site"
POST_RENDER_STEP = "Run the post-render command"
UPLOAD_STEP = "Upload preview artifact"

DETECT_STEP_ID = "changed-chapters"
DOCX_STEP_ID = "docx-tracked-changes"

DETECT_OUTPUTS = {
    "changed-chapters",
    "any-changed",
    "detection-status",
    "skip-reason",
}

DOCX_OUTPUTS = {
    "docx-status",
    "docx-skip-reason",
    "docx-tracked-changes-files",
    "any-docx-changed",
}

NEW_INPUTS = (
    "detect-changed-chapters",
    "changed-chapters-banner",
    "highlight-changes",
    "changed-chapters-glob",
    "deployed-branch",
    "deployed-subdir",
    "changed-chapters-normalize-patterns",
    "max-elements-for-pairwise",
    "banner-index",
    "prune-keep-pages",
    "docx-tracked-changes",
    "docx-tracked-changes-glob",
    "post-render-command",
)


@pytest.fixture(scope="module")
def action():
    return yaml.safe_load((REPO_ROOT / "preview" / "action.yml").read_text(encoding="utf-8"))


def workflow_call(document):
    triggers = document.get("on", document.get(True))
    assert triggers is not None, "workflow has no trigger block"
    return triggers["workflow_call"]


@pytest.fixture(scope="module")
def workflow():
    workflows_dir = REPO_ROOT / ".github" / "workflows"
    if is_workflows_restored(workflows_dir):
        pytest.skip(".github/workflows/ was restored from default branch (gha#598, gha#765)")
    path = workflows_dir / "preview.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_a_private_repository_never_builds_a_fork_pr(workflow):
    # The build job runs on the caller's runner, which for a private repository
    # is a lab runner or the cluster (gha#1653).
    condition = workflow["jobs"]["build"]["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert "!github.event.repository.private" in condition


@pytest.fixture(scope="module")
def steps(action):
    return action["runs"]["steps"]


def step_named(steps, name):
    for step in steps:
        if step.get("name") == name:
            return step
    raise KeyError(f"no step named {name!r}")


def step_with_id(steps, step_id):
    for step in steps:
        if step.get("id") == step_id:
            return step
    raise KeyError(f"no step with id {step_id!r}")


def index_of(steps, name):
    for idx, step in enumerate(steps):
        if step.get("name") == name:
            return idx
    raise KeyError(f"no step named {name!r}")


def test_every_new_input_defaults_to_safe_value(action):
    for name in NEW_INPUTS:
        assert name in action["inputs"], f"{name} missing from inputs"
        default = action["inputs"][name]["default"]
        if name in (
            "detect-changed-chapters",
            "changed-chapters-banner",
            "highlight-changes",
            "docx-tracked-changes",
        ):
            assert default == "false"
        elif name == "changed-chapters-glob":
            assert default == "chapters/*.html"
        elif name == "docx-tracked-changes-glob":
            assert default == "chapters/*.docx"
        elif name == "deployed-branch":
            assert default == "gh-pages"


def test_every_declared_output_has_a_description(action):
    for name in action["outputs"]:
        assert action["outputs"][name].get("description"), f"{name} missing description"


def test_every_output_resolves_to_the_changed_chapters_step(action):
    for name in DETECT_OUTPUTS:
        assert (
            action["outputs"][name]["value"]
            == f"${{{{ steps.{DETECT_STEP_ID}.outputs.{name} }}}}"
        )
    for name in DOCX_OUTPUTS:
        assert (
            action["outputs"][name]["value"]
            == f"${{{{ steps.{DOCX_STEP_ID}.outputs.{name} }}}}"
        )


def test_step_id_matches_the_output_references(steps):
    assert step_with_id(steps, DETECT_STEP_ID)["name"] == DETECT_STEP
    assert step_with_id(steps, DOCX_STEP_ID)["name"] == DOCX_STEP


@pytest.mark.parametrize(
    ("step_name", "required"),
    [
        (
            DETECT_STEP,
            {
                "RENDERED_DIR",
                "CHAPTER_GLOB",
                "DEPLOYED_BRANCH",
                "DEPLOYED_SUBDIR",
                "NORMALIZE_PATTERNS",
            },
        ),
        (
            BANNER_STEP,
            {
                "RENDERED_DIR",
                "BANNER_INDEX",
                "CHANGED_CHAPTERS",
                "DETECTION_STATUS",
                "SKIP_REASON",
            },
        ),
        (
            HIGHLIGHT_STEP,
            {
                "RENDERED_DIR",
                "CHANGED_CHAPTERS",
                "DETECTION_STATUS",
                "SKIP_REASON",
                "CHAPTER_GLOB",
                "DEPLOYED_BRANCH",
                "DEPLOYED_SUBDIR",
                "NORMALIZE_PATTERNS",
                "MAX_ELEMENTS_FOR_PAIRWISE",
            },
        ),
        (
            DOCX_STEP,
            {
                "RENDERED_DIR",
                "DOCX_GLOB",
                "DEPLOYED_BRANCH",
                "DEPLOYED_SUBDIR",
            },
        ),
    ],
)
def test_every_env_key_the_scripts_read_is_supplied(steps, step_name, required):
    assert set(step_named(steps, step_name)["env"]) == required


@pytest.mark.parametrize("step_name", [DETECT_STEP, BANNER_STEP, HIGHLIGHT_STEP, DOCX_STEP])
def test_rendered_dir_uses_both_the_path_and_the_output_dir(steps, step_name):
    rendered_dir = step_named(steps, step_name)["env"]["RENDERED_DIR"]
    assert "inputs.path" in rendered_dir
    assert "inputs.output-dir" in rendered_dir


def test_the_banner_and_highlight_imply_the_comparison(steps):
    """`changed-chapters-banner` or `highlight-changes` or `docx-tracked-changes` alone must still run the detection."""
    condition = " ".join(step_named(steps, DETECT_STEP)["if"].split())
    assert "inputs.detect-changed-chapters == 'true'" in condition
    assert "inputs.changed-chapters-banner == 'true'" in condition
    assert "inputs.highlight-changes == 'true'" in condition
    assert "||" in condition


def test_the_banner_step_is_gated_on_its_own_input_only(steps):
    condition = " ".join(step_named(steps, BANNER_STEP)["if"].split())
    assert "inputs.changed-chapters-banner == 'true'" in condition
    assert "inputs.detect-changed-chapters" not in condition


def test_the_docx_step_is_gated_on_its_own_input(steps):
    condition = " ".join(step_named(steps, DOCX_STEP)["if"].split())
    assert "inputs.docx-tracked-changes == 'true'" in condition


@pytest.mark.parametrize("step_name", [DETECT_STEP, BANNER_STEP, HIGHLIGHT_STEP, DOCX_INSTALL_STEP, DOCX_STEP])
def test_steps_stand_down_on_the_closed_event(steps, step_name):
    """Every other step in this composite skips the PR-closed (preview removal)
    path; a step that did not would run with no checkout."""
    assert "github.event.action != 'closed'" in step_named(steps, step_name)["if"]


def test_step_execution_order_before_staging(steps):
    """Staging copies the rendered tree into the upload directory, so modifications
    written afterwards never reach the artifact."""
    assert index_of(steps, RENDER_STEP) < index_of(steps, DETECT_STEP)
    assert index_of(steps, DETECT_STEP) < index_of(steps, BANNER_STEP)
    assert index_of(steps, BANNER_STEP) < index_of(steps, HIGHLIGHT_STEP)
    assert index_of(steps, HIGHLIGHT_STEP) < index_of(steps, DOCX_STEP)
    assert index_of(steps, DOCX_STEP) < index_of(steps, STAGE_STEP)


@pytest.mark.parametrize("step_name", [DETECT_STEP, BANNER_STEP, HIGHLIGHT_STEP, DOCX_STEP])
def test_no_value_reaches_the_run_body_through_interpolation(steps, step_name):
    assert "${{" not in step_named(steps, step_name)["run"]


def test_the_post_render_command_edits_what_the_upload_holds(steps):
    """After the pruning, which would take a banner on every page for a change (gha#1030)."""
    order = [index_of(steps, name) for name in (STAGE_STEP, PRUNE_STEP, POST_RENDER_STEP, UPLOAD_STEP)]
    assert order == sorted(order)
    # A command that renders writes `_freeze` and `.quarto` in the project too.
    saves = [i for i, step in enumerate(steps) if str(step.get("uses", "")).startswith("actions/cache/save@")]
    assert len(saves) == 2
    assert max(saves) < index_of(steps, POST_RENDER_STEP)
    assert step_named(steps, UPLOAD_STEP)["with"]["path"] == "_preview_upload/"


def test_the_post_render_step_reads_its_inputs(steps):
    step = step_named(steps, POST_RENDER_STEP)
    assert step["if"] == "github.event.action != 'closed' && inputs.post-render-command != ''"
    assert step["working-directory"] == "${{ inputs.path }}"
    assert "continue-on-error" not in step
    assert step["env"] == {
        "POST_RENDER_COMMAND": "${{ inputs.post-render-command }}",
        "CHANGED_CHAPTERS": f"${{{{ steps.{DETECT_STEP_ID}.outputs.changed-chapters }}}}",
        "DETECTION_STATUS": f"${{{{ steps.{DETECT_STEP_ID}.outputs.detection-status }}}}",
    }


def run_post_render(steps, tmp_path, command):
    """Run the post-render step's script from a project in a subdirectory."""
    write(tmp_path, "_preview_upload/site/index.html", "page")
    write(tmp_path, "book/_site/index.html", "page")
    env = {
        **os.environ,
        "GITHUB_WORKSPACE": str(tmp_path),
        "POST_RENDER_COMMAND": command,
        "CHANGED_CHAPTERS": '["chapters/02"]',
        "DETECTION_STATUS": "compared",
    }
    script = step_named(steps, POST_RENDER_STEP)["run"]
    return subprocess.run(
        ["bash", "-c", script], cwd=tmp_path / "book", env=env, capture_output=True, text=True, check=False
    )


def test_the_post_render_command_edits_the_staged_copy_only(steps, tmp_path):
    result = run_post_render(
        steps, tmp_path, 'pwd\necho "$DETECTION_STATUS $CHANGED_CHAPTERS" > "$SITE_DIR/index.html"'
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(tmp_path / "book")
    staged = tmp_path / "_preview_upload" / "site" / "index.html"
    assert staged.read_text(encoding="utf-8") == 'compared ["chapters/02"]\n'
    # `_site` is what the incremental cache holds.
    assert (tmp_path / "book" / "_site" / "index.html").read_text(encoding="utf-8") == "page"


@pytest.mark.parametrize("command", ["false\ntrue", "false | true", 'echo "$NO_SUCH_VARIABLE"'])
def test_a_failing_post_render_command_fails_the_build(steps, tmp_path, command):
    assert run_post_render(steps, tmp_path, command).returncode != 0


def test_the_reusable_workflow_forwards_every_new_input(workflow, action):
    build = workflow["jobs"]["build"]["steps"][0]
    for name in NEW_INPUTS:
        assert name in action["inputs"], f"{name} missing from the composite"
        assert name in workflow_call(workflow)["inputs"], f"{name} missing from the workflow"
        assert name in build["with"], f"{name} not forwarded to the composite"


def test_the_reusable_workflow_surfaces_every_output(workflow, action):
    build_step = workflow["jobs"]["build"]["steps"][0]
    assert build_step["id"] == "build"

    job_outputs = workflow["jobs"]["build"]["outputs"]
    workflow_outputs = workflow_call(workflow)["outputs"]
    for name in action["outputs"]:
        assert f"steps.build.outputs.{name} " in job_outputs[name] + " "
        assert f"jobs.build.outputs.{name} " in workflow_outputs[name]["value"] + " "


def test_pruning_always_keeps_the_home_page(steps):
    # A caller that lists its own pages must not lose index.html, which its 404.html reads.
    keep = step_with_id(steps, "prune-unchanged-pages")["env"]["KEEP"]
    assert keep.split(" ", 1) == ["index.html", "${{ inputs.prune-keep-pages }}"]


TIMEZONE_STEP = "Set time zone"


@pytest.mark.parametrize("composite", ["preview", "quarto-publish"])
def test_timezone_defaults_empty_and_is_forwarded(composite):
    action = yaml.safe_load((REPO_ROOT / composite / "action.yml").read_text(encoding="utf-8"))
    assert action["inputs"]["timezone"]["default"] == ""
    step = step_named(action["runs"]["steps"], TIMEZONE_STEP)
    assert step["if"].endswith("inputs.timezone != ''")
    assert step["env"]["TIMEZONE"] == "${{ inputs.timezone }}"
    assert "${{" not in step["run"]


@pytest.mark.parametrize("composite", ["preview", "quarto-publish"])
def test_timezone_is_set_after_setup_r_and_before_the_render(composite):
    # r-lib/actions/setup-r exports TZ=UTC, so a TZ written to GITHUB_ENV
    # before it never reaches the render.
    steps = yaml.safe_load((REPO_ROOT / composite / "action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
    names = [step.get("name", "") for step in steps]
    tz = names.index(TIMEZONE_STEP)
    setup_r = [i for i, step in enumerate(steps) if "Morrison-Lab/gha/.github/actions/setup-r@" in step.get("uses", "")]
    render = [i for i, name in enumerate(names) if name.startswith("Render Quarto")]
    assert setup_r and render
    assert max(setup_r) < tz < min(render)


@pytest.mark.parametrize("composite", ["preview", "quarto-publish"])
@pytest.mark.parametrize(
    ("value", "exported"),
    [
        ("America/Los_Angeles", "TZ=America/Los_Angeles\n"),
        ("UTC\nPATH", None),
        ("UTC\rPATH", None),
        ("A=B", None),
    ],
)
def test_timezone_step_exports_tz_and_rejects_unsafe_values(composite, value, exported, tmp_path):
    import subprocess

    action = yaml.safe_load((REPO_ROOT / composite / "action.yml").read_text(encoding="utf-8"))
    run = step_named(action["runs"]["steps"], TIMEZONE_STEP)["run"]
    env_file = tmp_path / "github_env"
    env_file.write_text("")
    result = subprocess.run(
        ["bash", "-c", run],
        env={"TIMEZONE": value, "GITHUB_ENV": str(env_file), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    if exported is None:
        assert result.returncode != 0
        assert "::error::" in result.stdout
        assert env_file.read_text() == ""
    else:
        assert result.returncode == 0, result.stderr
        assert env_file.read_text() == exported


BINARY_STEP = "Prefer Posit Package Manager binaries"
INSTALL_STEP = "Install R dependencies"


def test_r_package_binaries_are_preferred_between_setup_r_and_the_install(steps):
    # setup-r writes ~/.Rprofile, and the install resolves with whatever it holds.
    setup_r = [i for i, s in enumerate(steps) if "Morrison-Lab/gha/.github/actions/setup-r@" in s.get("uses", "")]
    assert setup_r
    assert max(setup_r) < index_of(steps, BINARY_STEP) < index_of(steps, INSTALL_STEP)
    step = step_named(steps, BINARY_STEP)
    assert "${{" not in step["run"]
    assert "closed" in step["if"]


def test_r_package_cache_is_saved_even_when_the_job_fails(steps):
    # Saving only on success meant a build cancelled at its time limit never
    # cached its packages (gha#1174).
    assert step_named(steps, INSTALL_STEP)["with"]["cache"] == "always"


def test_pdfs_rendered_without_a_label_get_latex(action):
    steps = {step.get("name"): step for step in action["runs"]["steps"]}
    wanted = "(inputs.per-file-without-label == 'true' && contains(inputs.per-file-formats, 'pdf'))"
    assert wanted in steps["Set up Quarto"]["with"]["tinytex"]
    assert wanted in steps["Install TinyTeX packages required for PDF rendering"]["if"]


def test_the_binary_step_runs_its_script_when_the_install_does(steps):
    step = step_named(steps, BINARY_STEP)
    assert step["run"].endswith("/scripts/prefer-posit-binaries.sh\"")
    install = step_named(steps, INSTALL_STEP)
    assert "runner.os == 'Linux'" in step["if"]
    # Same gating as the install it prepares, so a renv or no-package caller is untouched.
    for clause in ("inputs.use-renv != 'true'", "inputs.r-packages != ''"):
        assert clause in step["if"] and clause in install["if"]


def test_r_package_consumers_read_the_code_link_step(steps):
    # Every step that installs or ships r-packages reads the list from the
    # step that adds downlit and xml2 for code-link (gha#2372), and that step
    # runs whenever any of them does, so none reads an empty output.
    producer = step_named(steps, "Add code-link R packages")
    assert producer["id"] == "r-packages"
    assert "add-code-link-packages.sh" in producer["run"]
    held = producer["run"].index('R_PACKAGES="$(bash "$GITHUB_ACTION_PATH/../scripts/hold-back-packages.sh")"')
    assert held < producer["run"].index("add-code-link-packages.sh")
    assert producer["env"]["R_PACKAGES"] == "${{ inputs.r-packages }}"
    output = "steps.r-packages.outputs.packages"
    install = step_named(steps, INSTALL_STEP)
    preinstalled = step_named(steps, "Install R dependencies (preinstalled R)")
    plan = step_named(steps, "Plan the cluster render")
    assert install["with"]["packages"] == "${{ " + output + " }}"
    assert preinstalled["env"]["R_PACKAGES"] == "${{ " + output + " }}"
    assert output in plan["env"]["R_PACKAGES"]
    for clause in ("github.event.action != 'closed'", "inputs.use-renv != 'true'"):
        assert clause in producer["if"]
        assert clause in install["if"] and clause in preinstalled["if"]
    assert "github.event.action != 'closed'" in plan["if"]
    assert "inputs.use-renv != 'true'" in plan["env"]["R_PACKAGES"]
    position = {s.get("name"): i for i, s in enumerate(steps)}
    for consumer in (INSTALL_STEP, "Install R dependencies (preinstalled R)", "Plan the cluster render"):
        assert position["Add code-link R packages"] < position[consumer]


def test_quarto_freeze_is_saved_even_when_the_render_fails_or_is_cancelled(steps):
    # A render cancelled at its time limit skipped this save and discarded
    # every page it had finished (gha#1184).
    condition = step_named(steps, "Save Quarto freeze")["if"]
    assert condition.startswith("always()")
    assert "closed" in condition


@pytest.mark.parametrize(
    ("capability", "name"),
    [("preview", "incremental-page-dependencies"), ("quarto-publish", "page-dependencies")],
)
def test_page_dependencies_reach_the_freeze_pruner(capability, name):
    """gha#2541: both actions hand the pruner the pairs their caller declared."""
    action = yaml.safe_load((REPO_ROOT / capability / "action.yml").read_text(encoding="utf-8"))
    steps = [step for step in action["runs"]["steps"]
             if "prune-stale-freeze.py" in step.get("env", {}).get("SCRIPT", "")]
    assert name in action["inputs"]
    assert [step["env"].get("PAGE_DEPENDENCIES") for step in steps] == [f"${{{{ inputs.{name} }}}}"]
    if is_workflows_restored(REPO_ROOT / ".github" / "workflows"):
        pytest.skip("workflows were restored from the default branch")
    text = (REPO_ROOT / ".github" / "workflows" / f"{capability}.yml").read_text(encoding="utf-8")
    assert f"{name}: ${{{{ inputs.{name} }}}}" in text


PART_PREFIX = "${{ inputs.part != '' && format('part-{0}-', inputs.part) || '' }}"


def test_a_part_has_its_own_artifact_and_freeze_cache(steps, action):
    # gha#2907: the jobs of one preview run side by side, so a shared artifact
    # name or cache key would keep only one job's files.
    assert action["inputs"]["part"]["default"] == ""
    upload = step_named(steps, "Upload preview artifact")["with"]
    assert upload["name"] == (
        "${{ inputs.part != '' && format('pr-preview-part-{0}', inputs.part) || 'pr-preview-site' }}"
    )
    restore = step_named(steps, "Restore Quarto freeze")["with"]
    save = step_named(steps, "Save Quarto freeze")["with"]
    assert restore["key"] == save["key"]
    assert save["key"].startswith("quarto-freezer-" + PART_PREFIX)
    # Its own caches first, then the ones that an unsplit preview saved.
    keys = restore["restore-keys"].split("\n")[:-1]
    own, shared = keys[:3], keys[3:]
    assert [key.replace(PART_PREFIX, "") for key in own] == shared
    assert all(PART_PREFIX in key for key in own)


@pytest.mark.parametrize("step_name", [RENDER_STEP, "Plan the cluster render"])
def test_only_the_per_file_part_skips_the_project_render(steps, step_name):
    assert step_named(steps, step_name)["env"]["SKIP_PROJECT_RENDER"] == "${{ inputs.part == 'per-file' }}"
