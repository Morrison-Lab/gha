"""A check that new-check.py creates passes this repository's audits as created.

The trial check is created and committed in a copy of this checkout, with the
working tree's changes, and each audit runs there.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "new-check" / "new-check.py"
NAME = "check-swapped-quotes"
# Long enough to wrap, with characters that YAML would read outside a block.
DESCRIPTION = ("Flags a sentence that a pull request adds with its quotation marks swapped: "
               "it opens with a closing mark, 'like this', or closes with an opening one.")
SCRIPTS = ".github/workflows/scripts"
TODO = "TODO(new-check)"


def run(root, *command, **env):
    """Run a command in a checkout and return the finished process."""
    return subprocess.run(command, cwd=root, env={**os.environ, **env}, text=True,
                          capture_output=True, check=False)


def git(root, *args):
    done = run(root, "git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args)  # phi-allow
    assert done.returncode == 0, done.stderr
    return done.stdout


def create(root, name=NAME, description=DESCRIPTION):
    return run(root, sys.executable, str(SCRIPT), "--root", str(root), name, description)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """A repository that holds this checkout's files in one commit."""
    root = tmp_path_factory.mktemp("gha")
    names = git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    for name in names:
        source = ROOT / name
        if name and source.is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(source.read_bytes())
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    return root


@pytest.fixture(scope="module")
def trial(base, tmp_path_factory):
    """That repository with a new check in a second commit."""
    root = tmp_path_factory.mktemp("trial") / "gha"
    git(base, "clone", "-q", str(base), str(root))
    done = create(root)
    assert done.returncode == 0, done.stderr
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"Add {NAME}")
    return root


def added(root):
    """The files of the last commit."""
    return git(root, "diff", "--name-only", "HEAD~1").split()


def test_the_new_files_are_filled_in(trial):
    assert added(trial) == sorted([
        ".github/workflows/_selftest-content-checks-2.yml",
        f".github/workflows/{NAME}.yml",
        f"changelog.d/add-{NAME}.added.md",
        f"{NAME}/action.yml",
        f"{NAME}/{NAME}.py",
        f"{NAME}/tests/test_check_swapped_quotes.py",
        f"examples/{NAME}.yml",
        f"website/reference/{NAME}.qmd",
    ])
    diff = git(trial, "diff", "HEAD~1")
    assert not re.search(r"@@[A-Z_]+@@", diff)
    stub = (trial / "examples" / f"{NAME}.yml").read_text(encoding="utf-8")
    assert stub in (trial / "website" / "reference" / f"{NAME}.qmd").read_text(encoding="utf-8")


@pytest.mark.parametrize("command", [
    f"-m pytest -q {NAME}",
    f"{SCRIPTS}/audit_workflow_token_usage.py",
    f"{SCRIPTS}/audit_workflow_action_pins.py",
    f"{SCRIPTS}/audit_credential_helper.py",
    f"{SCRIPTS}/audit_selftest_scope.py",
    f"{SCRIPTS}/audit_ci_runner_guard.py",
    f"{SCRIPTS}/audit_pr_diff_base.py",
    f"{SCRIPTS}/audit_pr_diff_base.py --workflows-dir examples",
    f"{SCRIPTS}/audit_agent_context.py",
    f"{SCRIPTS}/audit_example_concurrency.py",
    f"{SCRIPTS}/audit_example_stubs.py",
    f"{SCRIPTS}/audit_workflow_size.py",
    f"{SCRIPTS}/import_check_scripts.py",
    f"{SCRIPTS}/gen_capability_lists.py",
    f"{SCRIPTS}/tests/run-workflow-job-guard-tests.py",
    f"{SCRIPTS}/tests/run-permissions-docs-tests.py",
    "check-common/tests/test_annotations.py",
    "check-caller-permissions/check-caller-permissions.py",
])
def test_the_audits_pass(trial, command):
    done = run(trial, sys.executable, *command.split(),
               CCP_WORKFLOWS_DIR="examples", CCP_GHA_DIR=".", CCP_WATCH_LISTS="false")
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_bundled_content_checks_find_nothing_and_include_the_new_one(trial, tmp_path):
    # Every reference page here starts at level 2, and every new check mixes a page with workflows.
    config = tmp_path / "config.yml"
    config.write_text("checks:\n  check-heading-levels: false\n  check-pr-concerns: false\n", encoding="utf-8")
    done = run(trial, sys.executable, "content-checks/run-content-checks.py",
               "--base-ref", "HEAD~1", "--config", str(config))
    # A warning with no file says that a check had nothing to compare with.
    assert re.findall(r"^::(?:error|warning).*file=.*", done.stdout, re.MULTILINE) == []
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"::group::{NAME}\n" in done.stdout


def test_the_reference_page_fits_lint_qmd(trial):
    """No prose line has a space after column 80 (MD013); tables and code are exempt."""
    text = (trial / "website" / "reference" / f"{NAME}.qmd").read_text(encoding="utf-8")
    prose = re.sub(r"^```.*?^```$", "", text, flags=re.MULTILINE | re.DOTALL)
    assert [line for line in prose.split("\n") if " " in line[80:] and not line.startswith("|")] == []


def test_what_is_left_to_write_is_listed(base, tmp_path):
    root = tmp_path / "gha"
    git(base, "clone", "-q", str(base), str(root))
    done = create(root, "swapped-quotes")  # the name without its prefix
    assert done.returncode == 0, done.stderr
    marked = run(root, "git", "grep", "--untracked", "-lF", TODO, "--", "check-*", "website", ".github").stdout.split()
    assert len(marked) == 4
    assert all(f"  {path}:" in done.stdout for path in marked)


@pytest.mark.parametrize("name, description, why", [
    ("Swapped_Quotes", DESCRIPTION, "not a check name"),
    ("check-", DESCRIPTION, "not a check name"),
    ("swapped-quotes", "Flags a quote", "ends with a period"),
    ("swapped-quotes", "One.\nTwo.", "one line"),
    ("swapped-quotes", 'Flags """ in a line.', 'must not hold """'),
    ("write-idiom", DESCRIPTION, "already here: check-write-idiom"),
])
def test_a_refusal_writes_nothing(base, name, description, why):
    done = create(base, name, description)
    assert done.returncode == 2
    assert why in done.stderr
    assert git(base, "status", "--porcelain") == ""


def test_a_taken_job_name_is_refused(base, tmp_path):
    root = tmp_path / "gha"
    git(base, "clone", "-q", str(base), str(root))
    selftest = root / ".github" / "workflows" / "_selftest-content-checks-2.yml"
    selftest.write_text(selftest.read_text(encoding="utf-8") + "\n  swapped-quotes:\n", encoding="utf-8")
    done = create(root)
    assert done.returncode == 2
    assert "already has a job swapped-quotes" in done.stderr
    assert not (root / NAME).exists()


def test_no_check_is_left_with_its_placeholder():
    """This repository holds no check whose rule is still to be written."""
    done = run(ROOT, "git", "grep", "-nF", TODO, "--", ":(glob)check-*/**", "website", ".github", "examples")
    assert done.stdout == "", "finish these before the merge:\n" + done.stdout
