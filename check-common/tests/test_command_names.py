"""No check prints a file name that GitHub Actions would run as a command (gha#2918)."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "check-common"))
import diffscope  # noqa: E402

BREAK = "a\n::warning::INJECTED"
OLD_FORM = "a##[warning]INJECTED"
R_BLOCK = "#' Add\n#' @param x The number that this function adds one to.\n{} <- function(x) x + 1\n"
PAGE = "# Costs and benefits\n\nA **mean** is the average of some values.\n\n```{python}\nimport os, sys\nx=1;\n```\n"
FILES = {
    ".qmd": PAGE,
    ".md": "# One\n# One\n\n```text\n" + "x\n" * 200 + "```\n",
    ".R": R_BLOCK.format("f") + R_BLOCK.format("g"),
    ".yml": "on: push\njobs:\n  a:\n    steps:\n      - run: |\n" + "          echo\n" * 200,
    ".swp": "x\n",
}

# Each check that lists its files itself or prints a name outside `file=`, its
# interpreter and script, the kind of file that it reads, and its settings.
CHECKS = [
    ("python3", "check-heading-titles/check-heading-titles.py", ".qmd", {"HTT_WHOLE_TREE": "true"}),
    ("python3", "check-informal-definitions/check-informal-definitions.py", ".qmd", {}),
    ("python3", "check-one-function-per-file/check-one-function-per-file.py", ".R", {}),
    ("python3", "check-duplicate-roxygen/check_duplicate_roxygen.py", ".R", {}),
    ("python3", "check-non-standard-chars/check-non-standard-chars.py", ".qmd", {}),
    ("python3", "check-python-qmd-chunks/lint_qmd_chunks.py", ".qmd", {}),
    ("python3", "lint-yaml/check-script-length.py", ".yml", {}),
    ("node", "lint-markdown/check_code_block_length.mjs", ".md", {}),
    ("bash", "check-junk-files/check-junk-files.sh", ".swp", {"JUNK_PATTERNS": "*.swp"}),
]


def git(repo, *args):
    """Run git in the repository with a test identity."""
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]  # phi-allow
    return subprocess.run(["git", "-C", str(repo), *identity, *args],
                          check=True, capture_output=True, text=True).stdout


def make_repo(repo, name, text):
    """Commit one file to a new repository."""
    git(repo, "init", "-q")
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")


def injected(output):
    """The log lines that GitHub would read as the command in the file name.

    GitHub looks for `##[` only in a line that does not start with `::`.
    """
    lines = [line.lstrip() for line in re.split(r"[\r\n]", output)]
    return [line for line in lines
            if line.startswith("::warning::INJECTED") or "##[warning]INJECTED" in line and not line.startswith("::")]


@pytest.mark.parametrize("name", ["a\n::error::x", "a\r::error::x", "a\r\n::error::x", "a\n \t\u3000::error::x",
                                  "a\nb\n::error::x", "a##[error]x"])
def test_a_command_in_a_name_is_refused(name):
    with pytest.raises(SystemExit, match="Rename this file") as caught:
        diffscope.refuse_command_names(["plain.qmd", f"{name}.qmd"])
    assert len(re.split(r"[\r\n]", str(caught.value))) == 1


def test_other_names_pass():
    names = ["a.qmd", "a::b.qmd", "::a.qmd", "a::b\nc.qmd", "#[a].qmd", "## a.qmd", "a\nb.qmd", "a\n:b.qmd", "Icon\r", Path("été.qmd")]
    assert diffscope.refuse_command_names(names) == names


def test_a_pull_request_can_delete_or_rename_such_a_file(tmp_path, monkeypatch):
    make_repo(tmp_path, BREAK + ".qmd", "x\n")
    git(tmp_path, "mv", BREAK + ".qmd", "a.qmd")
    git(tmp_path, "commit", "-qm", "two")
    monkeypatch.chdir(tmp_path)
    for option in ("-M", "--no-renames"):
        added, _ = diffscope.parse_diff(diffscope.run_git(["diff", "-U0", option, "HEAD~1"]))
        assert set(added) <= {"a.qmd"}
    assert diffscope.git_paths(["diff", "--name-only", "--no-renames", "HEAD~1"]) == [BREAK + ".qmd", "a.qmd"]
    assert diffscope.git_paths(["ls-files"]) == ["a.qmd"]


def test_an_added_file_with_such_a_name_is_refused(tmp_path, monkeypatch):
    make_repo(tmp_path, BREAK + ".qmd", "x\n")
    monkeypatch.chdir(tmp_path)
    empty = git(tmp_path, "hash-object", "-t", "tree", "/dev/null").strip()
    with pytest.raises(SystemExit, match="Rename this file"):
        diffscope.parse_diff(diffscope.run_git(["diff", "-U0", empty]))


@pytest.mark.parametrize("stem", [BREAK, OLD_FORM], ids=["new", "old"])
@pytest.mark.parametrize("program, script, suffix, settings", CHECKS, ids=[c[1] for c in CHECKS])
def test_no_check_prints_such_a_name(tmp_path, program, script, suffix, settings, stem):
    make_repo(tmp_path, stem + suffix, FILES[suffix])
    chunks = ROOT / "check-python-qmd-chunks"
    args = ["--config", str(chunks / "tests/ruff.toml"), stem + suffix] if ROOT / script in chunks.iterdir() else []
    done = subprocess.run([program, str(ROOT / script), *args], cwd=tmp_path, capture_output=True, text=True,
                          env={**os.environ, "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), **settings})
    output = done.stdout + done.stderr
    assert not injected(output), output
    assert done.returncode == 1 and "Rename this file" in output, output


def test_the_quarto_linter_refuses_such_a_name(tmp_path):
    """The linter needs npm packages, so this runs only its file listing."""
    make_repo(tmp_path, BREAK + ".qmd", PAGE)
    code = f"import {{ trackedFiles }} from {str(ROOT / 'lint-qmd/_pathspec.mjs')!r}; trackedFiles(['*.qmd'], []);"
    done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 1 and done.stderr.startswith("::error file=a%0A"), done.stderr
