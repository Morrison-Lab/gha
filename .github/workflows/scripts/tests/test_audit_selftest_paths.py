"""Tests for audit_selftest_paths.py: a selftest's paths filter covers what its jobs read (gha#1863)."""

import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import audit_selftest_paths as audit  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[4]
OWN = ".github/workflows/_selftest-demo.yml"
PUSH = "  push:\n    branches: [main]\n"
WORKFLOWS = sorted((REPO / ".github" / "workflows").glob("_selftest*.yml"))
FILTERED = [path.name for path in WORKFLOWS if audit.is_filtered(audit.load_workflow(path))]


@pytest.fixture(autouse=True)
def not_restored(monkeypatch):
    monkeypatch.delenv("GHA_WORKFLOWS_RESTORED", raising=False)


@pytest.fixture
def repo(tmp_path):
    """Return a function that writes a small repository and audits it."""

    def run(files, step, paths, push=PUSH):
        steps = f"    steps:\n      - {step}\n" if step.startswith(("uses: ./demo", "run:")) else f"    {step}\n"
        filters = "".join(f"      - '{path}'\n" for path in paths)
        files = dict(files)
        files[OWN] = f"name: demo\non:\n{push}  pull_request:\n    paths:\n{filters}jobs:\n  demo:\n{steps}"
        for name, text in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
        return audit.main(["--root", str(tmp_path)])

    return run


ACTION = {"demo/action.yml": 'run: bash "$GITHUB_ACTION_PATH/../lib/a.sh"\n', "lib/a.sh": "true\n"}


def test_a_complete_filter_passes(repo, capsys):
    assert repo(ACTION, "uses: ./demo", ["demo/**", "lib/**", OWN]) == 0
    assert "_selftest-demo.yml (3 files read); 0 finding(s)" in capsys.readouterr().out


@pytest.mark.parametrize("paths, missing", [
    (["lib/**", OWN], "demo/action.yml"),
    (["demo/**", OWN], "lib/a.sh"),
    (["demo/**", "lib/**"], OWN),
])
def test_each_missing_path_is_named(repo, capsys, paths, missing):
    assert repo(ACTION, "uses: ./demo", paths) == 1
    out = capsys.readouterr().out
    assert f"does not cover {missing}," in out
    assert out.count("::error") == 1


def test_a_file_named_by_a_script_that_a_script_names_is_found(repo, capsys):
    files = {"t/run.sh": 'bash "$here/next.sh"\n', "t/next.sh": "cat lib/data.csv\n", "lib/data.csv": "x\n"}
    assert repo(files, "run: bash t/run.sh", ["t/**", OWN]) == 1
    assert "does not cover lib/data.csv, which demo reads" in capsys.readouterr().out


def test_a_bare_name_after_a_variable_is_not_the_root_file(repo):
    files = {"t/run.sh": 'test -s "$pkg/README.md"\n', "README.md": "x\n"}
    assert repo(files, "run: bash t/run.sh", ["t/**", OWN]) == 0


def test_a_pathlib_join_is_read_as_a_path(repo, capsys):
    files = {"t/run.py": 'WORKFLOW = ROOT / ".github" / "workflows" / "demo.yml"\n', ".github/workflows/demo.yml": "jobs:\n  a:\n    steps: []\n"}
    assert repo(files, "run: python3 t/run.py", ["t/**", OWN]) == 1
    assert "does not cover .github/workflows/demo.yml," in capsys.readouterr().out


def test_a_directory_named_from_the_action_stands_for_its_files(repo, capsys):
    files = {"demo/action.yml": "SCRIPTS: ${{ github.action_path }}/../lib\n", "lib/a.sh": "true\n", "lib/deep/b.sh": "true\n"}
    assert repo(files, "uses: ./demo", ["demo/**", OWN]) == 1
    out = capsys.readouterr().out
    assert "does not cover lib/a.sh," in out
    assert "lib/deep/b.sh" not in out


def test_a_directory_named_with_a_final_slash_stands_for_its_files(repo, capsys):
    files = {"demo/tests/test_a.py": "X = 'lib/a.sh'\n", "lib/a.sh": "true\n"}
    assert repo(files, "run: python3 -m pytest demo/tests/ -q", ["demo/**", OWN]) == 1
    out = capsys.readouterr().out
    assert "does not cover lib/a.sh, which demo reads" in out
    assert out.count("::error") == 1


def test_a_job_that_names_no_file_fails(repo, capsys):
    assert repo({"demo/a.sh": "true\n"}, "run: cd demo && bash a.sh", ["demo/**", OWN]) == 1
    assert "finds no file that demo reads" in capsys.readouterr().out


def test_a_workflow_named_after_a_variable_is_read(repo, capsys):
    files = {"t/run.py": 'text = (workflows / "demo.yml").read_text()\n', ".github/workflows/demo.yml": "jobs:\n  a:\n    steps: []\n"}
    assert repo(files, "run: python3 t/run.py", ["t/**", OWN]) == 1
    assert "does not cover .github/workflows/demo.yml," in capsys.readouterr().out


@pytest.mark.parametrize("line", [
    "import shared", "import os, shared", "from shared import x", "from lib.shared import x", "from lib import shared",
    "from . import shared", "def f():\n    import shared"])
def test_a_module_that_a_script_imports_is_read(repo, capsys, line):
    files = {"t/run.py": f"{line}\n", "lib/shared.py": "x = 1\n"}
    assert repo(files, "run: python3 t/run.py", ["t/**", OWN]) == 1
    assert "does not cover lib/shared.py, which demo reads" in capsys.readouterr().out


def test_a_local_reusable_workflow_is_read(repo, capsys):
    files = {".github/workflows/demo.yml": "jobs:\n  a:\n    steps: []\n"}
    assert repo(files, "uses: ./.github/workflows/demo.yml", [OWN]) == 1
    assert "does not cover .github/workflows/demo.yml, which demo reads" in capsys.readouterr().out


def test_an_actions_own_tests_and_comment_lines_are_not_read(repo):
    files = {"demo/action.yml": "# lib/a.sh explains why\n", "lib/a.sh": "true\n", "demo/tests/t.sh": "bash lib/a.sh\n"}
    assert repo(files, "uses: ./demo", ["demo/action.yml", OWN]) == 0


@pytest.mark.parametrize("push", [
    "", "  push:\n", "  push:\n    branches: [main]\n    paths: ['demo/**']\n", "  push:\n    branches: [other]\n"])
def test_a_filter_that_can_skip_main_fails(repo, capsys, push):
    assert repo(ACTION, "uses: ./demo", ["demo/**", "lib/**", OWN], push) == 1
    assert "every push to main must run it" in capsys.readouterr().out


@pytest.mark.parametrize("key", ["env", "with"])
def test_a_path_outside_run_is_read(repo, capsys, key):
    step = f"run: true\n        {key}:\n          FILE: lib/data.csv"
    assert repo({"lib/data.csv": "x\n"}, step, [OWN]) == 1
    assert "does not cover lib/data.csv, which demo reads" in capsys.readouterr().out


def test_paths_ignore_fails(tmp_path, capsys):
    path = tmp_path / OWN
    path.parent.mkdir(parents=True)
    path.write_text("on:\n  pull_request:\n    paths-ignore: ['docs/**']\njobs:\n  a:\n    steps: []\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert audit.main(["--root", str(tmp_path)]) == 1
    assert "cannot check `paths-ignore:`" in capsys.readouterr().out


def test_an_excluded_path_fails(repo, capsys):
    assert repo(ACTION, "uses: ./demo", ["demo/**", "lib/**", "!lib/a.sh", OWN]) == 1
    assert "`!lib/a.sh` excludes files" in capsys.readouterr().out


def test_a_pattern_that_matches_nothing_fails(repo, capsys):
    assert repo(ACTION, "uses: ./demo", ["demo/**", "lib/**", "gone/**", OWN]) == 1
    assert "`gone/**` matches no file" in capsys.readouterr().out


def test_no_filtered_selftest_is_an_error(tmp_path, capsys):
    path = tmp_path / ".github" / "workflows" / "_selftest.yml"
    path.parent.mkdir(parents=True)
    path.write_text("on:\n  pull_request:\njobs:\n  a:\n    steps: []\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert audit.main(["--root", str(tmp_path)]) == 2
    assert "no selftest with a paths filter found" in capsys.readouterr().err


@pytest.mark.parametrize("name", FILTERED)
def test_every_pattern_in_a_real_filter_is_needed(name):
    """Removing any one pattern leaves a file uncovered, so no pattern is spare and the walk reaches each."""
    path = REPO / ".github" / "workflows" / name
    files = audit.tracked_files(REPO)
    doc = audit.load_workflow(path)
    paths = doc[True]["pull_request"]["paths"]
    assert audit.audit(REPO, path, doc, files)[0] == []
    for pattern in paths:
        doc[True]["pull_request"]["paths"] = [other for other in paths if other != pattern]
        assert audit.audit(REPO, path, doc, files)[0], f"{pattern} is not needed"


def test_the_slide_workflow_waits_for_every_selftest():
    """A selftest missing from the slide's list delays the tag to the next scheduled run."""
    workflows = REPO / ".github" / "workflows"
    listed = audit.load_workflow(workflows / "slide-major-tag.yml")[True]["workflow_run"]["workflows"]
    names = {audit.load_workflow(path)["name"] for path in workflows.glob("_selftest*.yml")}
    assert names == set(listed)
