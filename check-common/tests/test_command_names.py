"""Checks refuse a file name that GitHub Actions could run as a command (gha#2918)."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "check-common"))
import diffscope  # noqa: E402

STEMS = {"start": "::warning::INJECTED", "break": "a\n::warning::INJECTED", "old": "a##[warning]INJECTED"}
ERROR = "Rename this file"

R_BLOCK = "#' Add\n#' @param x The number that this function adds one to.\n{} <- function(x) x + 1\n"
WORDS = " ".join(f"word{chr(97 + i)}" for i in range(26))
PAGE = f"""# Costs and benefits

A **mean** is the average of some values.

{WORDS}

```{{python}}
import os, sys
x=1;
```
"""
TEXT = {
    ".qmd": PAGE,
    ".md": "# One\n# One\n\n```text\n" + "x\n" * 200 + "```\n",
    ".R": R_BLOCK.format("f") + R_BLOCK.format("g"),
    ".csv": "a,b\n" + "1,2,3\n" * 40,
    ".swp": "x\n",
    ".py": "import os, sys\nx=1;\n",
}

# Checks that use the shared listing, and those that list files another way:
# the command, the kind of file that it reads, and its settings.  `FILE` stands
# for the file's name.
CHECKS = [
    ("python3 check-heading-titles/check-heading-titles.py", ".qmd", {"HTT_WHOLE_TREE": "true"}),
    ("python3 check-csv-width/check-csv-width.py", ".csv", {"CSVW_BASE_REF": "HEAD~1"}),
    ("python3 check-pr-concerns/check-pr-concerns.py", ".qmd", {"PRC_BASE_REF": "HEAD~1", "PRC_INFRA_PATHS": "infra"}),
    ("python3 check-generated-files/check-generated-files.py", ".qmd",
     {"CGF_COMMAND": 'for f in *INJECTED*; do echo x >> "./$f"; done'}),
    ("python3 check-informal-definitions/check-informal-definitions.py", ".qmd", {}),
    ("python3 check-one-function-per-file/check-one-function-per-file.py", ".R", {}),
    ("python3 check-duplicate-roxygen/check_duplicate_roxygen.py", ".R", {}),
    ("python3 check-non-standard-chars/check-non-standard-chars.py", ".qmd", {}),
    ("python3 check-python-qmd-chunks/check-python-qmd-chunks.py", ".qmd", {"CPQ_WHOLE_TREE": "true"}),
    ("python3 check-python-files/check-python-files.py", ".py", {"PYTHON_FILES_WHOLE_TREE": "true"}),
    ("python3 check-source-overlap/check_source_overlap.py --corpus corpus FILE", ".qmd", {}),
    ("python3 check-math-definitions/check_math_definitions.py --path .", ".qmd", {}),
    ("node lint-markdown/check_code_block_length.mjs", ".md", {}),
    ("bash check-junk-files/check-junk-files.sh", ".swp", {"JUNK_PATTERNS": "*.swp"}),
    ("bash check-paired-file-change/check-paired-file-change.sh", ".qmd",
     {"PFC_BASE_REF": "HEAD~1", "PFC_TRIGGER_PATHS": "*.qmd", "PFC_REQUIRED_PATHS": "required"}),
]


def git(repo, *args):
    """Run git in the repository with a test identity."""
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]  # phi-allow
    return subprocess.run(["git", "-C", str(repo), *identity, *args],
                          check=True, capture_output=True, text=True).stdout


def commit(repo, files):
    """Write the files and commit them."""
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "files")


def make_repo(repo, name, text):
    """A repository whose second commit adds the file and an infrastructure file."""
    git(repo, "init", "-q", "-b", "main")
    commit(repo, {"corpus/book.txt": WORDS})
    commit(repo, {name: text, "infra": "x\n"})


def run_check(repo, command, name="", settings=None):
    """The exit status and output of a check's command, with ROOT and FILE filled in."""
    program, script, *args = command.split()
    args = [name if arg == "FILE" else arg.replace("ROOT", str(ROOT)) for arg in args]
    done = subprocess.run([program, str(ROOT / script), *args], cwd=repo, capture_output=True, text=True,
                          env={**os.environ, "GITHUB_WORKSPACE": str(repo),
                               "GITHUB_STEP_SUMMARY": str(repo.parent / "summary"), **(settings or {})})
    return done.returncode, done.stdout + done.stderr


def injected(output):
    """The log lines that GitHub would read as the command in the file name.

    GitHub looks for `##[` only in a line that does not start with `::`.
    """
    lines = [line.lstrip() for line in re.split(r"[\r\n]", output)]
    return [line for line in lines
            if line.startswith("::warning::INJECTED") or "##[warning]INJECTED" in line and not line.startswith("::")]


@pytest.fixture
def repo(tmp_path):
    """An empty directory for a repository, with room beside it for a job summary."""
    (tmp_path / "repo").mkdir()
    return tmp_path / "repo"


@pytest.mark.parametrize("name", ["::error::x", "docs/ ::error::x", "a\n::error::x", "a\r\n \u3000::error::x",
                                  "a##[error]x", "pkg::f"],
                         ids=range(6))  # pytest prints each id, and GitHub would run the name
def test_a_command_in_a_name_is_refused(name):
    with pytest.raises(SystemExit, match=ERROR) as caught:
        diffscope.refuse_command_names(["plain.qmd", f"{name}.qmd"])
    assert len(re.split(r"[\r\n]", str(caught.value))) == 1


def test_other_names_pass():
    names = ["a.qmd", "a:b.qmd", "a\nb.qmd", "a\n:b.qmd", "#[a].qmd", "## a.qmd", "Icon\r", Path("été.qmd")]
    assert diffscope.refuse_command_names(names) == names


@pytest.mark.parametrize("stem", STEMS.values(), ids=STEMS)
def test_a_pull_request_can_remove_such_a_file(repo, monkeypatch, stem):
    make_repo(repo, stem + ".qmd", PAGE)
    git(repo, "mv", "--", stem + ".qmd", "a.qmd")
    git(repo, "commit", "-qm", "rename")
    monkeypatch.chdir(repo)
    for options in (["-M"], ["--no-renames"], ["-R", "--no-renames"]):
        diffscope.parse_diff(diffscope.run_git(["diff", "-U0", *options, "HEAD~1"]))
    assert set(diffscope.git_paths(["diff", "--name-only", "--no-renames", "HEAD~1"])) == {stem + ".qmd", "a.qmd"}
    settings = {"PFC_BASE_REF": "HEAD~1", "PFC_TRIGGER_PATHS": "*.qmd", "PFC_REQUIRED_PATHS": "a.qmd"}
    assert run_check(repo, "bash check-paired-file-change/check-paired-file-change.sh", settings=settings)[0] == 0


@pytest.mark.parametrize("ending", ["", os.fsdecode(b"\xe9")], ids=["UTF-8", "not UTF-8"])
def test_an_added_file_with_such_a_name_is_refused(repo, monkeypatch, ending):
    make_repo(repo, STEMS["break"] + ending + ".qmd", PAGE)
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit, match=ERROR):
        diffscope.parse_diff(diffscope.run_git(["diff", "-U0", "HEAD~1"]))
    for listing in (["ls-files"], ["diff", "--name-only", "HEAD~1"]):
        with pytest.raises(SystemExit, match=ERROR):
            diffscope.git_paths(listing)


def test_a_broken_link_with_such_a_name_is_refused(repo):
    make_repo(repo, "a.qmd", PAGE)
    (repo / (STEMS["start"] + ".qmd")).symlink_to("nowhere")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "link")
    settings = {"PFC_BASE_REF": "HEAD~1", "PFC_TRIGGER_PATHS": "*.qmd", "PFC_REQUIRED_PATHS": "required"}
    status, output = run_check(repo, "bash check-paired-file-change/check-paired-file-change.sh", settings=settings)
    assert status == 1 and ERROR in output and not injected(output), output


@pytest.mark.parametrize("command, settings", [
    ("bash check-junk-files/check-junk-files.sh", {"JUNK_PATTERNS": "b*, c*"}),
    ("bash check-paired-file-change/check-paired-file-change.sh",
     {"PFC_BASE_REF": "HEAD~2", "PFC_TRIGGER_PATHS": "b*, c*", "PFC_REQUIRED_PATHS": "required"}),
], ids=["junk", "paired"])
def test_a_shell_check_reads_the_name_after_a_partial_character(repo, command, settings):
    make_repo(repo, os.fsdecode(b"b\xe2"), "x\n")
    commit(repo, {"c::x": "x\n"})
    status, output = run_check(repo, command, settings={"LC_ALL": "C.UTF-8", **settings})
    assert status == 1 and ERROR in output, output


@pytest.mark.parametrize("stem", STEMS.values(), ids=STEMS)
@pytest.mark.parametrize("command, suffix, settings", CHECKS, ids=[c[0].split()[1] for c in CHECKS])
def test_a_check_refuses_such_a_name(repo, command, suffix, settings, stem):
    make_repo(repo, stem + suffix, TEXT[suffix])
    status, output = run_check(repo, command, "./" + stem + suffix, settings)
    assert not injected(output), output
    assert status == 1 and ERROR in output, output


@pytest.mark.parametrize("stem", STEMS.values(), ids=STEMS)
def test_the_merge_check_refuses_such_a_name(repo, stem):
    make_repo(repo, stem + ".qmd", "one\n")
    git(repo, "switch", "-qc", "side")
    commit(repo, {stem + ".qmd": "one\nA side branch adds this sentence to the page.\n"})
    git(repo, "switch", "-q", "main")
    commit(repo, {"other.qmd": "x\n"})
    git(repo, "merge", "-q", "-s", "ours", "-m", "merge", "side")
    status, output = run_check(repo, "python3 check-merge-drops/check-merge-drops.py --base HEAD~1")
    assert not injected(output), output
    assert status == 1 and ERROR in output, output
    git(repo, "mv", "--", stem + ".qmd", "a.qmd")
    git(repo, "commit", "-qm", "rename")
    status, output = run_check(repo, "python3 check-merge-drops/check-merge-drops.py --base HEAD~2 --no-fail")
    assert status == 0 and ERROR not in output, output


def test_the_quarto_linter_refuses_such_a_name(repo):
    """The linter needs npm packages, so this runs only its file listing."""
    make_repo(repo, STEMS["break"] + ".qmd", PAGE)
    code = f"import {{ trackedFiles }} from {str(ROOT / 'lint-qmd/_pathspec.mjs')!r}; trackedFiles(['*.qmd'], []);"
    done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=repo, capture_output=True, text=True)
    assert done.returncode == 1 and done.stderr.startswith("::error file=a%0A"), done.stderr


# Steps that print an outside tool's output (gha#2930): the action, the step,
# the tool, and what must still run or be recorded after the tool ends.
TOOL_STEPS = [
    ("lint-workflows", "Run actionlint", "actionlint", 0, "found=true"),
    ("lint-workflows", "Run zizmor", "zizmor", 0, "found=true"),
    ("check-formatting", "Check formatting", "air", 3, ""),
    ("check-links", "Check links", "lychee", 0, "exit_code=3"),
]
# The tool writes the name to both streams and leaves its last line unended.
TOOL = r"""#!/usr/bin/env bash
printf 'a\n::warning::INJECTED\n' >&2
printf 'a##[warning]INJECTED\n::warning::INJECTED'
exit 3
"""


def step_script(action, step):
    """The bash script of a step in an action.yml."""
    text = (ROOT / action / "action.yml").read_text(encoding="utf-8")
    body = text.split(f"- name: {step}\n", 1)[1].split("      run: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line and not line.startswith(" " * 8):
            break
        lines.append(line[8:])
    return "\n".join(lines)


def obeyed(output):
    """The log lines that GitHub runs, with the stopping and resuming that the runner does."""
    commands, token = [], None
    for line in output.splitlines():
        if token:
            token = None if line == f"::{token}::" else token
        elif line.startswith("::stop-commands::"):
            token = line.removeprefix("::stop-commands::")
        elif line.lstrip().startswith("::") or "##[" in line:
            commands.append(line)
    assert token is None, "the commands were never turned on again"
    return commands


@pytest.mark.parametrize("action, step, tool, status, recorded", TOOL_STEPS, ids=[s[2] for s in TOOL_STEPS])
def test_a_tool_cannot_run_a_command(tmp_path, action, step, tool, status, recorded):
    program = tmp_path / "lychee" / "bin" / tool
    program.parent.mkdir(parents=True)
    program.write_text(TOOL)
    program.chmod(0o755)
    report = tmp_path / "out" / "l.json"
    report.parent.mkdir()
    report.write_text("from an earlier call of check-links")
    env = {**os.environ, "PATH": f"{program.parent}:{os.environ['PATH']}", "GITHUB_ACTION_PATH": str(ROOT / action),
           "GITHUB_OUTPUT": str(tmp_path / "output"), "RUNNER_TEMP": str(tmp_path), "AUDIT_PATH": ".", "PEDANTIC": "false",
           "AIR_PATH": ".", "LYCHEE_OUT": str(report), "LYCHEE_ARGS": "--verbose './**/*.md'"}
    done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step_script(action, step)],
                          cwd=tmp_path, env=env, capture_output=True, text=True)
    # pytest prints the values in a failed assert, and GitHub would run these lines.
    printed, on_two_streams = "INJECTED" in done.stdout, bool(done.stderr)
    ran = sum("INJECTED" in line for line in obeyed(done.stdout))
    assert printed and not on_two_streams
    assert ran == 0
    assert done.returncode == status
    if recorded:
        assert recorded in (tmp_path / "output").read_text()
    # The tool wrote no report, so an old one must not be left for the verdict.
    assert report.exists() == (tool != "lychee")
