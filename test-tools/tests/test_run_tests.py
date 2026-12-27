"""Tests for test-tools/run-tests.sh (gha#3075)."""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "test-tools" / "run-tests.sh"
GLOB = "tools/tests/test_*.py"


def run(folder, tests=GLOB):
    """The finished run of the script in FOLDER."""
    return subprocess.run(["bash", str(SCRIPT)], cwd=folder, capture_output=True,
                          encoding="utf-8", check=False,
                          env={**os.environ, "TT_TESTS": tests})


@pytest.fixture(name="site")
def fixture_site(tmp_path):
    """A repository with one passing test."""
    (tmp_path / "tools" / "tests").mkdir(parents=True)
    add(tmp_path, "test_good.py", "print('good ran')\n")
    return tmp_path


def add(site, name, text):
    """Write a test file NAME into SITE."""
    (site / "tools" / "tests" / name).write_text(text, encoding="utf-8")


def errors(output):
    """The error commands GitHub would read in OUTPUT, not the muted ones."""
    live = re.sub(r"::stop-commands::(\S+)\n.*?\n::\1::\n", "", output, flags=re.S)
    return [line for line in live.splitlines() if line.startswith("::error")]


def test_passes_and_counts(site):
    add(site, "helper.py", "raise SystemExit(1)\n")
    done = run(site)
    assert done.returncode == 0
    assert "good ran" in done.stdout
    assert "Ran 1 test file(s); 0 failed." in done.stdout


def test_a_failure_does_not_stop_the_rest(site):
    add(site, "test_bad.py", "raise SystemExit(3)\n")
    done = run(site)
    assert done.returncode == 1
    assert "good ran" in done.stdout
    assert errors(done.stdout) == [
        "::error file=tools/tests/test_bad.py::tools/tests/test_bad.py failed (exit 3)."]
    assert "Ran 2 test file(s); 1 failed." in done.stdout


def test_a_passing_test_that_prints_an_error_makes_no_annotation(site):
    add(site, "test_prints.py", "import sys\nprint('::error::expected by the test')\n"
        "print('::warning::on the error stream', file=sys.stderr)\n")
    done = run(site)
    assert done.returncode == 0
    assert "::error::expected by the test" in done.stdout
    assert errors(done.stdout) == []
    assert done.stderr == ""  # GitHub reads that stream too, so it is muted with the other


def test_a_name_that_holds_a_command_is_refused(site):
    add(site, "test_::error::x.py", "")
    done = run(site)
    assert done.returncode == 1
    assert "Rename this file" in done.stdout


@pytest.mark.parametrize("tests", [GLOB, "", "none/*.py"])
def test_no_match_is_an_error(tmp_path, tests):
    done = run(tmp_path, tests)
    assert done.returncode == 1
    assert len(errors(done.stdout)) == 1


@pytest.mark.parametrize("separator", [" ", "\n"])
def test_a_glob_that_matches_nothing_beside_one_that_does(site, separator):
    done = run(site, GLOB + separator + "filters/test_*.py")
    assert done.returncode == 1
    assert "'filters/test_*.py'" in errors(done.stdout)[0]


def test_two_stars_match_any_depth(site):
    (site / "tools" / "a" / "b").mkdir(parents=True)
    for folder in ("tools", "tools/a/b"):
        (site / folder / "test_deep.py").write_text("", encoding="utf-8")
    assert "Ran 3 test file(s); 0 failed." in run(site, "tools/**/test_*.py").stdout


def test_several_globs(site):
    (site / "filters").mkdir()
    (site / "filters" / "test_x.py").write_text("print('filter ran')\n", encoding="utf-8")
    done = run(site, GLOB + " filters/test_*.py")
    assert done.returncode == 0
    assert "good ran" in done.stdout and "filter ran" in done.stdout


def test_a_test_runs_from_the_repository_root(site):
    add(site, "test_root.py", "import pathlib\nassert pathlib.Path('tools').is_dir()\n")
    assert run(site).returncode == 0


def default(path, name):
    """The default of input NAME in the YAML file at PATH, by a line scan."""
    text = (ROOT / path).read_text(encoding="utf-8")
    block = re.search(rf"^( +){name}:\n((?:\1 +.*\n)+)", text, re.M).group(2)
    return re.search(r"^ +default: (.*)$", block, re.M).group(1).strip("'")


def action_inputs():
    """The names of the action's inputs."""
    text = (ROOT / "test-tools/action.yml").read_text(encoding="utf-8")
    block = text.split("\ninputs:\n")[1].split("\nruns:\n")[0]
    return re.findall(r"^  ([\w-]+):$", block, re.M)


def test_the_action_has_inputs():
    assert {"tests", "packages"} <= set(action_inputs())


@pytest.mark.parametrize("name", action_inputs())
def test_the_workflow_passes_on_each_input_with_its_default(name):
    workflow = ".github/workflows/test-tools.yml"
    assert default("test-tools/action.yml", name) == default(workflow, name)
    passed = "          " + name + ": ${{ inputs." + name + " }}\n"
    assert passed in (ROOT / workflow).read_text(encoding="utf-8")
