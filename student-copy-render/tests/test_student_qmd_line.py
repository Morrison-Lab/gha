"""Tests of the student .qmd line, and of the composite step that sends its scripts with the checkout."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "student-copy-render/student_copy_steps.py"
ACTION = yaml.safe_load((ROOT / ".github/actions/student-copy-render/action.yml").read_text())
SOURCE = "Question.\n\n::: {.sol}\nSECRET\n:::\n"


def write_steps(cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], "SC_CHECK": "true", **{f"SC_STUDENT_QMD_{k}": v for k, v in env.items()}}
    return subprocess.run([sys.executable, str(SCRIPT)], env=env, cwd=cwd, capture_output=True, text=True, check=False)


def copy_scripts(checkout: Path, output: str) -> str:
    step = next(s for s in ACTION["runs"]["steps"] if s.get("id") == "student-qmd")
    github_output = checkout.parent / "github_output"
    env = {"PATH": os.environ["PATH"], "GHA_ROOT": str(ROOT), "WORKDIR": str(checkout), "OUTPUT": output,
           "STUDENT_DIR": "_student", "GITHUB_OUTPUT": str(github_output)}
    github_output.unlink(missing_ok=True)
    subprocess.run(["bash", "-c", step["run"]], env=env, check=True)
    return github_output.read_text()


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    for name in ("hw/one.qmd", "hw/deep/two.qmd", "exam/it's.qmd"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(SOURCE)
    return root


def test_no_sources_adds_no_line(checkout: Path) -> None:
    lines = write_steps(checkout, SOURCES="", OPTIONS="--bad 'quote").stdout.splitlines()
    assert len(lines) == 5 and not any("student_qmd" in line for line in lines)


def test_the_line_comes_after_the_renders_and_before_the_check(checkout: Path) -> None:
    lines = write_steps(checkout, SOURCES="hw/*.qmd").stdout.splitlines()
    assert len(lines) == 6 and "run_student_qmd.py" in lines[4] and lines[5] == "true"


def test_the_line_runs_in_a_checkout_alone(checkout: Path) -> None:
    # As in the job: only the checkout is there, and the line runs with it as the working directory.
    assert copy_scripts(checkout, "_output") == "output=_output,_student\n"
    result = write_steps(checkout, SOURCES="hw/**/*.qmd\n  exam/it's.qmd\n", OUTPUT_DIR="_student",
                         OPTIONS="--check false --render false\n--index-title 'Two $(touch pwned) words'")
    assert result.returncode == 0, result.stderr
    done = subprocess.run(["bash", "-c", result.stdout.splitlines()[4]], cwd=checkout, capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    written = checkout / "_student"
    assert sorted(f.name for f in written.iterdir()) == ["index.html", "it's.qmd", "one.qmd", "two.qmd"]
    assert all("SECRET" not in f.read_text() for f in written.iterdir())
    assert "Two $(touch pwned) words" in (written / "index.html").read_text()
    assert not (checkout / "pwned").exists()


def test_copying_replaces_old_scripts_and_allows_no_output(checkout: Path) -> None:
    stale = checkout / ".gha-student-qmd/student-qmd/stale.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("x")
    assert copy_scripts(checkout, "") == "output=_student\n"
    assert not stale.exists()


def test_the_job_returns_the_student_files() -> None:
    cluster = next(s for s in ACTION["runs"]["steps"] if "condor-batch" in s.get("uses", ""))
    assert cluster["with"]["output"] == "${{ steps.student-qmd.outputs.output || inputs.output }}"
    assert ACTION["inputs"]["student-qmd-output-dir"]["default"] == "_student-qmd"
    assert '"SC_STUDENT_QMD_OUTPUT_DIR", "_student-qmd"' in SCRIPT.read_text()


@pytest.mark.parametrize("env, word", [
    ({"SOURCES": " \n"}, "only blanks"),
    ({"SOURCES": "a.qmd --prune-macros"}, "student-qmd-options"),
    ({"OUTPUT_DIR": "../out"}, "output-dir"), ({"OUTPUT_DIR": "/out"}, "output-dir"), ({"OUTPUT_DIR": ""}, "output-dir"),
    ({"OUTPUT_DIR": "a,b"}, "output-dir"), ({"OUTPUT_DIR": "a b"}, "output-dir"), ({"OUTPUT_DIR": "-o"}, "output-dir"),
    ({"OUTPUT_DIR": "."}, "output-dir"), ({"OUTPUT_DIR": "./"}, "output-dir"), ({"OUTPUT_DIR": "out\n"}, "output-dir"),
    ({"OPTIONS": "--index-title 'open"}, "No closing quotation"), ({"OPTIONS": "--index-title 'a\nb'"}, "line break"),
    ({"OPTIONS": "--help"}, "no --help"), ({"OPTIONS": "-h"}, "no --help"), ({"OPTIONS": "--he"}, "no --help"),
    ({"OPTIONS": "--output-dir x"}, "student-qmd-output-dir"), ({"OPTIONS": "--output-dir=x"}, "student-qmd-output-dir"),
])
def test_bad_inputs_are_refused(tmp_path: Path, env: dict[str, str], word: str) -> None:
    result = write_steps(tmp_path, **{"SOURCES": "a.qmd", **env})
    assert result.returncode == 64 and word in result.stderr
