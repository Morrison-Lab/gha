"""Tests of renv_line.py: the line it writes, run under bash with a stub Rscript."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from renv_line import renv_line  # noqa: E402


def run(cwd: Path, rc: int = 0) -> subprocess.CompletedProcess[str]:
    rscript = cwd / "bin" / "Rscript"
    rscript.parent.mkdir(exist_ok=True)
    rscript.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" "$RENV_CONFIG_REPOS_OVERRIDE" > called\nexit {rc}\n')
    rscript.chmod(0o755)
    return subprocess.run(["bash", "-eo", "pipefail", "-c", renv_line()], cwd=cwd, capture_output=True, text=True,
                          env={"PATH": f"{rscript.parent}:{os.environ['PATH']}"}, check=False)


def test_without_a_lockfile_r_does_not_start(tmp_path: Path) -> None:
    result = run(tmp_path)
    assert result.returncode == 0 and "No renv.lock" in result.stdout
    assert not (tmp_path / "called").exists()


def test_the_r_code_reaches_rscript_as_one_argument(tmp_path: Path) -> None:
    (tmp_path / "renv.lock").write_text("{}")
    assert run(tmp_path).returncode == 0
    option, code, repository = (tmp_path / "called").read_text().splitlines()
    assert option == "-e" and "$Packages" in code and code.count("renv::restore(") == 1
    assert "packagemanager.posit.co" in repository


@pytest.mark.parametrize("rc", [0, 1])
def test_a_failed_install_is_reported_and_the_renders_still_run(tmp_path: Path, rc: int) -> None:
    (tmp_path / "renv.lock").write_text("{}")
    result = run(tmp_path, rc)
    assert result.returncode == 0
    assert ("Could not install" in result.stdout) == bool(rc)


def test_it_is_one_line() -> None:
    assert "\n" not in renv_line()
