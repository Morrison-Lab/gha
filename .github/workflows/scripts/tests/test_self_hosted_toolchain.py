"""A workflow that can land on a lab runner works out its toolchain itself (gha#1901, gha#2627).

A private repository that sets CI_RUNNER runs these jobs on a self-hosted
runner, which has R and no sudo, and its caller may not know that.
"""

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parents[2]
if (WORKFLOWS / ".restored-from-default-branch").exists():
    pytest.skip("workflows restored from the default branch", allow_module_level=True)

INPUT = "inputs.preinstalled-toolchain"
# update-snapshots looks for sudo and R on the runner in place of its environment.
DETECTS = {"update-snapshots.yml"}


def uses_of_input(path):
    """Each expression in a step of `path` that reads the input."""
    jobs = yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs", {})
    for job in jobs.values():
        if "vars.CI_RUNNER" not in str(job.get("runs-on")):
            continue
        for step in job.get("steps", []):
            values = [step.get("if"), *(step.get("with") or {}).values()]
            yield from (str(v) for v in values if INPUT in str(v))


CASES = [(path.name, use) for path in sorted(WORKFLOWS.glob("*.yml"))
         if path.name not in DETECTS for use in uses_of_input(path)]


def test_the_known_workflows_are_covered():
    assert {name for name, _ in CASES} >= {
        "check-bibliography-dois.yml", "lint-changed-files.yml", "preview.yml", "quarto-publish.yml",
        "spellcheck.yml", "version-check.yml"}


@pytest.mark.parametrize("name, use", CASES, ids=[name for name, _ in CASES])
def test_the_input_is_implied_on_a_self_hosted_runner(name, use):
    assert "runner.environment == 'self-hosted'" in use


def test_the_version_bump_uses_the_runners_own_r_on_a_self_hosted_runner():
    workflow = yaml.safe_load((WORKFLOWS / "bump-dev-version.yml").read_text(encoding="utf-8"))
    setup = [step for step in workflow["jobs"]["bump"]["steps"]
             if str(step.get("uses")).startswith("Morrison-Lab/gha/.github/actions/setup-r@")]
    assert [step.get("if") for step in setup] == ["runner.environment != 'self-hosted'"]
