#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests that no step that runs git lets a name or a subject run a workflow command (gha#2945, gha#2948).

Each case reads a step's script from the workflow or action, runs it in a
throwaway repository whose file names hold a command, and lists the log lines
that GitHub would run. Needs PyYAML.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
WORKFLOWS = ROOT / ".github/workflows"
PUSH_PREVIEW = ROOT / ".github/actions/push-pr-preview/push-pr-preview.sh"
ENV = {
    **os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",  # phi-allow
    "GIT_ALLOW_PROTOCOL": "file",
}
NAME = "a##[warning]INJECTED"
# A path that `echo` would print over two lines, the second one a command.
LINES = "a\n::warning::INJECTED ##[warning]INJECTED"
SWEEPS = [
    ("claude.yml", "Push PR branch if Claude committed"),
    ("claude.yml", "Push branch for issue trigger"),
    ("gemini.yml", "Push PR branch if Gemini committed"),
    ("gemini.yml", "Push branch for issue trigger"),
]


def git(cwd, *args):
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=ENV)
    return done.stdout


def write(top, files):
    for name, text in files.items():
        (top / name).parent.mkdir(parents=True, exist_ok=True)
        (top / name).write_text(text)


def repo(path, files):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    write(path, files)
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "base")
    return path


def step(path, name):
    """The script of the one step with this name in a workflow or an action."""
    doc = yaml.safe_load(path.read_text())
    jobs = doc["jobs"].values() if "jobs" in doc else [doc["runs"]]
    found = [s["run"] for job in jobs for s in job.get("steps", []) if s.get("name") == name]
    assert len(found) == 1, (path.name, name, len(found))
    return found[0]


def cut(script, start, end):
    """The part of a script from `start` up to `end`, which must both be there once."""
    assert script.count(start) == 1 and end in script.split(start)[1], (start, end)
    return start + script.split(start)[1].split(end)[0]


def obeyed(log):
    """The log lines that GitHub runs, with the stopping and resuming that it does."""
    found, token = [], None
    for line in log.splitlines():
        if token:
            token = None if line == f"::{token}::" else token
        elif line.startswith("::stop-commands::"):
            token = line.removeprefix("::stop-commands::")
        elif line.lstrip().startswith("::") or "##[" in line:
            found.append(line)
    assert token is None, "the commands were never turned on again"
    return found


def execute(top, script, status=0, strict=False, **env):
    """Run a script as GitHub does; return what it printed and what GitHub would run.

    GitHub reads the two streams separately, so each is judged on its own.
    """
    options = ["-eo", "pipefail"] if strict else ["-e"]
    done = subprocess.run(["bash", "--noprofile", "--norc", *options, "-c", script], cwd=top,
                          capture_output=True, text=True, env={**ENV, **env})
    # A failed assert shows no output, since GitHub would run the lines in it.
    assert done.returncode == status, f"exit status {done.returncode}, not {status}"
    return done.stdout + done.stderr, obeyed(done.stdout) + obeyed(done.stderr)


def none_injected(ran):
    count = sum("INJECTED" in line for line in ran)
    assert count == 0, f"GitHub would run {count} line(s)"


def sweeps():
    for workflow, name in SWEEPS:
        script = step(WORKFLOWS / workflow, name)
        start = 'if [ -n "$(git status --porcelain)" ]; then\n'
        yield f"{workflow}: {name}", cut(script, start, "CURRENT_SHA=")


def hook(top, text):
    path = top / ".git/hooks/pre-commit"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/sh\n{text}\n")
    path.chmod(0o755)


def case_a_sweep_commits_and_says_so(tmp):
    for number, (label, script) in enumerate(sweeps()):
        # A line-ending rule makes `git add` name the file as well.
        top = repo(tmp / str(number), {".gitattributes": "* text eol=crlf\n"})
        write(top, {NAME: "one\ntwo\n"})
        hook(top, "echo '::error::INJECTED by a hook'")
        log, ran = execute(top, script)
        none_injected(ran)
        assert log.count("INJECTED") == 3, (label, "expected the add, the hook, and the commit in the log")
        assert git(top, "status", "--porcelain") == "", label
        assert git(top, "log", "-1", "--format=%s").startswith("chore: auto-commit residual"), label


def case_a_sweep_that_fails_reports_it(tmp):
    for number, (label, script) in enumerate(sweeps()):
        top = repo(tmp / str(number), {"a.txt": "a\n"})
        write(top, {NAME: "one\n"})
        hook(top, "echo '::error::INJECTED by a hook'; exit 1")
        _, ran = execute(top, script, status=1)
        none_injected(ran)
        assert len(ran) == 1 and ran[0].startswith("::error::auto-commit of residual"), label


def case_a_sweep_with_nothing_to_stage(tmp):
    """`git commit` lists a submodule whose own files changed, though none is staged."""
    sub = repo(tmp / "sub", {"a.txt": "a\n"})
    for number, (label, script) in enumerate(sweeps()):
        top = repo(tmp / str(number), {"a.txt": "a\n"})
        git(top, "submodule", "add", "-q", str(sub), NAME)
        git(top, "commit", "-q", "-m", "add a submodule")
        write(top, {f"{NAME}/a.txt": "changed\n"})
        log, ran = execute(top, script, status=1)
        none_injected(ran)
        assert "INJECTED" in log and len(ran) == 1, label


def case_an_upstream_merge_that_git_refuses(tmp):
    """A file that git does not track is in the way, which git says on standard error."""
    script = merge_script()
    top = repo(tmp / "top", {"a.txt": "a\n"})
    upstream(top, False)
    write(top, {NAME: "in the way\n"})
    log, ran = execute(top, script, **merge_env(tmp))
    none_injected(ran)
    assert "INJECTED" in log and len(ran) == 1


def case_an_upstream_conflict_that_fails_the_run(tmp):
    top = repo(tmp / "top", {NAME: "base\n"})
    upstream(top, True)
    log, ran = execute(top, merge_script(), status=1, **{**merge_env(tmp), "FAIL_ON_CONFLICT": "true"})
    none_injected(ran)
    assert "INJECTED" in log and len(ran) == 1 and "fail-on-conflict is set" in ran[0]
    assert (tmp / "out").read_text() == "conflicts=true\n"


def merge_script():
    script = step(WORKFLOWS / "sync-upstream.yml", "Merge upstream into the working tree")
    return "set -euo pipefail\n" + cut(script, "conflicts=false\n", "echo \"commit-message=")


def merge_env(tmp):
    (tmp / "out").write_text("")
    return {"upstream_ref": "up", "upstream_sha": "abc", "FAIL_ON_CONFLICT": "false", "UPSTREAM_REPO": "o/r",
            "UPSTREAM_BRANCH": "up", "GITHUB_OUTPUT": str(tmp / "out")}


def upstream(top, conflict):
    git(top, "switch", "-q", "-c", "up")
    write(top, {NAME: "theirs\r\n", f"{NAME} 2": "theirs\r\n"})
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "up")
    git(top, "switch", "-q", "main")
    if conflict:
        write(top, {NAME: "ours\n"})
        git(top, "commit", "-q", "-a", "-m", "ours")


def case_an_upstream_merge(tmp):
    script = merge_script()
    for conflict in (False, True):
        top = repo(tmp / str(conflict), {NAME: "base\n"})
        upstream(top, conflict)
        # Only upstream's side has Windows line endings, so under this rule git
        # names the file when the step stages the conflict.
        (top / ".git/info/attributes").write_text("* text=auto\n")
        log, ran = execute(top, script, **merge_env(tmp))
        none_injected(ran)
        assert "INJECTED" in log and len(ran) == conflict, (conflict, len(ran))
        assert (tmp / "out").read_text() == f"conflicts={str(conflict).lower()}\n"
        assert git(top, "ls-files", "--unmerged") == ""


def case_snapshots(tmp):
    path = WORKFLOWS / "update-snapshots.yml"
    commit, verify = step(path, "Commit snapshot changes"), step(path, "Verify snapshot commit")
    snap = f"tests/testthat/_snaps/{NAME}"
    for number, extra in enumerate(({}, {NAME: "outside\n"})):
        temp = tmp / f"temp{number}"
        (temp / "update-snapshots").mkdir(parents=True)
        top = repo(tmp / str(number), {".gitattributes": "* text eol=crlf\n", snap: "old\n"})
        env = {"RUNNER_TEMP": str(temp), "GITHUB_OUTPUT": str(temp / "out"), "COMMIT_MSG": "snapshots",
               "COMMITTER_NAME": "t", "COMMITTER_EMAIL": "t@example.com"}  # phi-allow
        write(top, {snap: "new\n", f"{snap} 2": "new\n", **extra})
        if extra:
            git(top, "add", NAME)
        none_injected(execute(top, commit, strict=True, **env)[1])
        assert "committed=true" in (temp / "out").read_text()
        (temp / "snapshots.bundle").rename(temp / "update-snapshots/snapshots.bundle")
        git(top, "reset", "-q", "--hard", "HEAD~1")
        if not extra:
            write(top, {f"{snap} 2": "in the way\n"})
            log, ran = execute(top, verify, status=1, strict=True, **env)
            assert "INJECTED" in log and ran == [], f"GitHub would run {len(ran)} line(s)"
            (top / f"{snap} 2").unlink()
        log, ran = execute(top, verify, status=1 if extra else 0, strict=True, **env)
        none_injected(ran)
        assert len(ran) == len(extra) and "INJECTED" in log, number
        assert (git(top, "log", "-1", "--format=%s") == "snapshots\n") == (not extra), number


def case_a_snapshot_directory_that_is_a_repository(tmp):
    """Git warns about one with a commit, and refuses one without."""
    script = step(WORKFLOWS / "update-snapshots.yml", "Commit snapshot changes")
    for number, commit in enumerate((True, False)):
        top = repo(tmp / str(number), {"tests/testthat/_snaps/a.md": "a\n"})
        inner = top / f"tests/testthat/_snaps/{NAME}"
        inner.mkdir()
        git(inner, "init", "-q")
        if commit:
            git(inner, "commit", "-q", "--allow-empty", "-m", "c")
        log, ran = execute(top, script, status=0 if commit else 128, strict=True, RUNNER_TEMP=str(tmp),
                           GITHUB_OUTPUT=str(tmp / "out"), COMMIT_MSG="snapshots", COMMITTER_NAME="t",
                           COMMITTER_EMAIL="t@example.com")  # phi-allow
        assert "INJECTED" in log and ran == [], f"GitHub would run {len(ran)} line(s)"


def case_preview_deploy(tmp):
    script = PUSH_PREVIEW.read_text()
    script = cut(script, '            if [ -e "$target" ]'.lstrip(), "if git diff --cached --quiet")
    for number, attributes in enumerate(("* text eol=crlf\n", "a* working-tree-encoding=UTF-16\n")):
        top = repo(tmp / str(number), {"index.html": "a\n"})
        write(top, {"p/.gitattributes": attributes, f"p/{NAME}": "one\n"})
        log, ran = execute(top, script, status=128 if number else 0, strict=True, target="p")
        assert "INJECTED" in log and ran == [], f"GitHub would run {len(ran)} line(s)"


def case_preview_cleanup(tmp):
    text = (WORKFLOWS / "cleanup-pr-previews.yml").read_text()
    function = re.search(r"^ +stage_published_tree\(\) \{\n.*?^ {10}\}\n", text, re.M | re.S).group()
    commit = re.search(r"^ +git commit .*remove stale PR previews.*\n", text, re.M).group()
    top = repo(tmp / "top", {"index.html": "a\n", f"pr-preview/pr-1/{NAME}": "a\n"})
    for name in (NAME, LINES):
        repo(top / name, {"a.txt": "a\n"})
        git(top, "add", "--", name)
    git(top, "commit", "-q", "-m", "gitlinks")
    (top / f"pr-preview/pr-1/{NAME}").unlink()
    log, ran = execute(top, function + "stage_published_tree\n" + commit, strict=True)
    none_injected(ran)
    assert log.count("INJECTED") == 3, "the log no longer names the dropped gitlinks"
    assert git(top, "ls-files") == "index.html\n"


def case_open_sync_pr(tmp):
    script = step(ROOT / "open-sync-pr/action.yml", "Commit the change to the automation branch")
    top = repo(tmp / "top", {".gitattributes": "* text eol=crlf\n", NAME: "old\n"})
    git(top, "branch", "sync")
    write(top, {"b.txt": "b\n"})
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "b")
    repo(top / LINES, {"a.txt": "a\n"})
    write(top, {NAME: "new\n", f"{NAME} 2": "new\n"})
    out = tmp / "out"
    log, ran = execute(
        top, script, strict=True, BRANCH="sync", PATHS=".", COMMIT_MESSAGE="sync", GITHUB_OUTPUT=str(out),
        STRAY_SCRIPT=str(WORKFLOWS / "scripts/list-stray-repositories.sh"),
        COMMAND_NAMES=str(ROOT / "check-common/command_names.sh"))
    assert ran == [], f"GitHub would run {len(ran)} line(s)"
    assert "INJECTED" in log and out.read_text() == "changed=true\n"
    assert git(top, "log", "-1", "--format=%s", "sync") == "sync\n"


def with_submodule(tmp):
    """A repository with a submodule whose path and commit subject hold a command."""
    sub = repo(tmp / "sub", {"a.txt": "a\n"})
    top = repo(tmp / "source", {"a.txt": "a\n"})
    git(top, "submodule", "add", "-q", str(sub), NAME)
    git(top, "commit", "-q", "-m", NAME)
    git(top, "tag", "v1.0.0")
    write(sub, {"a.txt": "b\n"})
    git(sub, "commit", "-q", "-a", "-m", NAME)
    git(tmp, "clone", "-q", str(top), "clone")
    return tmp / "clone"


def case_submodule_checkout(tmp):
    script = f"bash {ROOT}/.github/actions/checkout-submodules/checkout-submodules.sh"
    for number, paths in enumerate(("", NAME)):
        (tmp / str(number)).mkdir()
        top = with_submodule(tmp / str(number))
        log, ran = execute(top, script, SUBMODULE_PATHS=paths, SUBMODULES_TOKEN="", GITHUB_ENV="")
        assert f"registered for path '{NAME}'" in log and (top / NAME / "a.txt").exists()
        # The path the caller gave is printed by the script, and is not a pull request's.
        ran = [line for line in ran if not line.startswith(("::notice::", "Initializing submodules: "))]
        none_injected(ran)


def case_submodule_bump(tmp):
    script = step(WORKFLOWS / "bump-submodule.yml", "Bump submodule to upstream HEAD")
    for number, branch in enumerate(("", "main", "gone")):
        (tmp / str(number)).mkdir()
        top = with_submodule(tmp / str(number))
        git(top, "submodule", "update", "-q", "--init")
        out = tmp / f"out{number}"
        out.write_text("")
        log, ran = execute(top, script, status=128 if branch == "gone" else 0, SUBMODULE_PATH=NAME,
                           REMOTE_BRANCH=branch, GITHUB_OUTPUT=str(out))
        none_injected(ran)
        if branch == "gone":
            assert len(ran) == 1 and ran[0].startswith("::error::Could not update"), len(ran)
            continue
        assert "INJECTED" in log and ran == [], branch
        old, new = [line.split("=")[1] for line in out.read_text().splitlines()]
        assert old != new, branch


def case_stable_source_checkout(tmp):
    script = step(WORKFLOWS / "altdoc-multiversion-docs.yml", "Prepare stable source checkout for workflow_dispatch")
    top = with_submodule(tmp)
    log, ran = execute(top, script, strict=True, RELEASE_TAG="v1.0.0", GITHUB_ENV=str(tmp / "env"))
    assert log.count("INJECTED") >= 2 and ran == [], f"GitHub would run {len(ran)} line(s)"
    assert (top / "stable-source" / NAME / "a.txt").exists()
    assert (tmp / "env").read_text() == "DOCS_SOURCE_DIR=stable-source\n"
    _, ran = execute(top, script, status=128, strict=True, RELEASE_TAG="v9", GITHUB_ENV=str(tmp / "env"))
    assert len(ran) == 1 and ran[0].startswith("::error::Could not check out")


def case_preview_push(tmp):
    script = PUSH_PREVIEW.read_text()
    script = cut(script, "pushed=true\n", "# Retry only when")
    for refused in (False, True):
        top = repo(tmp / str(refused), {"a.txt": "a\n"})
        git(tmp, "init", "-q", "--bare", f"{refused}.git")
        git(top, "remote", "add", "origin", str(tmp / f"{refused}.git"))
        path = tmp / f"{refused}.git/hooks/pre-receive"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\necho '{NAME}'\nexit {int(refused)}\n")
        path.chmod(0o755)
        log, ran = execute(top, script + "\necho REFUSED\n", strict=True, push_log=str(tmp / "log"), attempt="1",
                           BRANCH="gh-pages")
        assert "INJECTED" in log and ran == [], f"GitHub would run {len(ran)} line(s)"
        assert "INJECTED" in (tmp / "log").read_text(), "the retry test reads this file"
        assert ("REFUSED" in log) == refused and ("Pushed " in log) != refused


def case_push_failure_report(tmp):
    script = step(ROOT / ".github/actions/report-push-failure/action.yml", "Explain the rejected push and preserve its commits")
    script = 'source "$COMMAND_NAMES"\n' + cut(script, "patch=''\npatch_err=", 'body_file="$(mktemp)"')
    top = repo(tmp / "top", {"a.txt": "one\n::warning::INJECTED\n"})
    base = git(top, "rev-parse", "HEAD").strip()
    write(top, {"a.txt": "two\n::warning::INJECTED\n", NAME: "a\n"})
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "work")
    env = {"COMMAND_NAMES": str(ROOT / "check-common/command_names.sh"), "withhold_patch": "false", "WORK_REF": "HEAD"}
    log, ran = execute(top, script, strict=True, BASELINE_SHA=base, **env)
    assert log.count("INJECTED") > 1, "the log no longer holds the patch"
    assert ran == ["::group::Patch of the commits that could not be pushed", "::endgroup::"], len(ran)
    log, ran = execute(top, script, strict=True, BASELINE_SHA="gone", **env)
    assert "unknown revision" in log and len(ran) == 1


def case_paired_file_names(tmp):
    """A deleted file keeps its name, so the check still prints it."""
    top = repo(tmp / "top", {"a.txt": "a\n", NAME: "a\n"})
    git(top, "tag", "base")
    git(top, "rm", "-q", "--", NAME)
    git(top, "commit", "-q", "-m", "remove")
    script = f"bash {ROOT}/check-paired-file-change/check-paired-file-change.sh"
    for required, status in (("b.txt", 1), ("a*", 0)):
        log, ran = execute(top, script, status=status, PFC_BASE_REF="base", PFC_TRIGGER_PATHS="a*",
                           PFC_REQUIRED_PATHS=required, PFC_SKIP_LABEL="", GITHUB_STEP_SUMMARY="")
        none_injected(ran)
        assert "INJECTED" in log and len(ran) == status


def main():
    cases = [(n, f) for n, f in sorted(globals().items()) if n.startswith("case_")]
    failed = 0
    for name, case in cases:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                case(Path(tmp))
                print(f"ok   {name}")
            except (AssertionError, subprocess.CalledProcessError) as error:
                failed += 1
                print(f"::error::{name}: {error!r}")
    print(f"{failed} of {len(cases)} commit-output case(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
