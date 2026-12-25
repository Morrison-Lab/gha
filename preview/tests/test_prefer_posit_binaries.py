# check-one-function-per-file: allow-multiple
"""Tests for scripts/prefer-posit-binaries.sh, run with R as a job would."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "prefer-posit-binaries.sh"
RSPM = "https://packagemanager.posit.co/cran/__linux__/noble/latest"
# A reduction of the ~/.Rprofile that setup-r writes: the two options that matter here.
SETUP_R_PROFILE = """options(repos = c(RSPM = Sys.getenv("RSPM"), CRAN = "https://cran.rstudio.com"))
options(HTTPUserAgent = "binaries please")
"""

# CI sets up R, so a missing one there is a failure and not a reason to skip.
pytestmark = pytest.mark.skipif(
    shutil.which("Rscript") is None and not os.environ.get("CI"), reason="needs R")


@pytest.fixture
def job(tmp_path):
    """A job's environment, and a project whose .Rprofile hides the one in $HOME."""
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    (home / ".Rprofile").write_text(SETUP_R_PROFILE)
    (project / ".Rprofile").write_text("project_profile_ran <- TRUE\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("R_")}
    env.update(HOME=str(home), RUNNER_TEMP=str(tmp_path), RSPM=RSPM,
               GITHUB_ENV=str(tmp_path / "github_env"))
    return project, env


def run_script(env):
    """Run the script; the environment later steps of the job would have."""
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    exported = Path(env["GITHUB_ENV"])
    lines = exported.read_text().splitlines() if exported.exists() else []
    return {**env, **dict(line.split("=", 1) for line in lines)}


def r_prints(expression, cwd, env):
    result = subprocess.run(["Rscript", "-e", f"cat({expression})"], cwd=cwd, env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_a_project_profile_does_not_hide_the_binary_repository(job):
    project, env = job
    env = run_script(env)
    assert r_prints('getOption("repos")', project, env) == RSPM
    assert r_prints('getOption("HTTPUserAgent")', project, env) == "binaries please"


def test_the_project_profile_still_runs(job):
    project, env = job
    assert r_prints("project_profile_ran", project, run_script(env)) == "TRUE"


def test_posit_is_the_only_repository_without_a_project_profile(job, tmp_path):
    _, env = job
    assert r_prints('getOption("repos")', tmp_path, run_script(env)) == RSPM


def test_an_earlier_site_profile_still_runs(job, tmp_path):
    project, env = job
    earlier = tmp_path / "earlier.R"
    earlier.write_text("earlier_ran <- TRUE")
    env = run_script({**env, "R_PROFILE": str(earlier)})
    assert r_prints("earlier_ran", project, env) == "TRUE"
    assert r_prints('getOption("repos")', project, env) == RSPM


def test_a_second_call_in_the_job_keeps_the_earlier_site_profile(job, tmp_path):
    project, env = job
    earlier = tmp_path / "earlier.R"
    earlier.write_text("earlier_ran <- TRUE")
    env = run_script(run_script({**env, "R_PROFILE": str(earlier)}))
    assert r_prints("earlier_ran", project, env) == "TRUE"
    assert r_prints('getOption("repos")', project, env) == RSPM


def test_an_earlier_site_profile_named_with_a_tilde_still_runs(job):
    project, env = job
    (Path(env["HOME"]) / "earlier.R").write_text("earlier_ran <- TRUE")
    env = run_script({**env, "R_PROFILE": "~/earlier.R"})
    assert r_prints("earlier_ran", project, env) == "TRUE"


def test_the_site_profile_of_the_r_installation_still_runs(job, tmp_path):
    project, env = job
    r_home, bin_dir = tmp_path / "r_home", tmp_path / "bin"
    (r_home / "etc").mkdir(parents=True)
    (r_home / "etc" / "Rprofile.site").write_text("installation_ran <- TRUE")
    bin_dir.mkdir()
    fake_r = bin_dir / "R"
    fake_r.write_text(f"#!/bin/sh\necho '{r_home}'\n")
    fake_r.chmod(0o755)
    exported = run_script({**env, "PATH": f"{bin_dir}:{env['PATH']}"})
    assert r_prints("installation_ran", project, {**env, "R_PROFILE": exported["R_PROFILE"]}) == "TRUE"


def test_nothing_changes_without_rspm(job):
    project, env = job
    del env["RSPM"]
    before = (Path(env["HOME"]) / ".Rprofile").read_text()
    assert "R_PROFILE" not in run_script(env)
    assert (Path(env["HOME"]) / ".Rprofile").read_text() == before
