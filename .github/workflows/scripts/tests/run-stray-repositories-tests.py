#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests for the leftover-repository rule of the automatic commits (gha#2618).

Covers list-stray-repositories.sh, purge-session-scratch.sh, and the commit
step of open-sync-pr, whose script is read from its action.yml and run in
throwaway repositories. Needs PyYAML.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parents[2]
LIST = SCRIPTS / "list-stray-repositories.sh"
ENV = {
    **os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",  # phi-allow
    "LC_ALL": "C.UTF-8",
}
# Names that end in part of a UTF-8 character (gha#2928). In a UTF-8 locale, a plain
# `read -d ''` loses the name after each one, so two show the fault in any order.
PARTIAL = ["y\udce9", "z\udce9"]


def run(cwd, *cmd, check=True, **env):
    return subprocess.run(cmd, cwd=cwd, check=check, capture_output=True, text=True,
                          errors="surrogateescape", env={**ENV, **env})


def repo(path, commit=True):
    path.mkdir(parents=True)
    run(path, "git", "init", "-q")
    if commit:
        (path / "a.txt").write_text("a\n")
        run(path, "git", "add", "a.txt")
        run(path, "git", "commit", "-q", "-m", "a")
    return path


def strays(path):
    return sorted(filter(None, run(path, "bash", str(LIST)).stdout.split("\0")))


def gitlinks(path):
    """The paths that a commit of the index would hold as gitlinks."""
    rows = run(path, "git", "ls-files", "-s").stdout.splitlines()
    return [r.split("\t")[1] for r in rows if r.startswith("160000")]


def open_sync_commit(path):
    """Run open-sync-pr's commit step; return its result and its outputs."""
    steps = yaml.safe_load((ROOT / "open-sync-pr/action.yml").read_text())["runs"]["steps"]
    script = next(s for s in steps if s.get("id") == "commit")["run"]
    with tempfile.NamedTemporaryFile("w+", suffix=".out") as out:
        done = run(path, "bash", "-c", script, check=False, BRANCH="sync", PATHS=".",
                   COMMIT_MESSAGE="sync", STRAY_SCRIPT=str(LIST),
                   COMMAND_NAMES=str(ROOT / "check-common/command_names.sh"), GITHUB_OUTPUT=out.name)
        return done, Path(out.name).read_text()


def case_lists_only_undeclared_repositories(tmp):
    top = repo(tmp / "top")
    for name in ("lib/one", "two words", "kept", "-dash"):
        repo(top / name)
    repo(top / "empty", commit=False)
    repo(top / "ignored")
    (top / ".gitignore").write_text("ignored/\n")
    (top / "plain").mkdir()
    (top / "plain/file.txt").write_text("x\n")
    (top / ".gitmodules").write_text('[submodule "k"]\n\tpath = kept\n\turl = https://example.com/k\n')
    want = ["-dash", "empty", "lib/one", "two words"]
    assert strays(top) == want, strays(top)
    assert strays(top / "plain") == want, "the answer depends on the working directory"


def case_partial_characters(tmp):
    top = repo(tmp / "top")
    (top / "a\udce9").write_text("a file\n")
    for name in ("lib", "macros", *PARTIAL):
        repo(top / name)
    assert strays(top) == ["lib", "macros", *PARTIAL], strays(top)
    for name in PARTIAL:
        run(top, "git", "config", "-f", ".gitmodules", f"submodule.{name[0]}.path", name)
    assert strays(top) == ["lib", "macros"], strays(top)


def case_purge_partial_characters(tmp):
    top = repo(tmp / "top")
    for name in PARTIAL:
        repo(top / name)
        (top / f".tmp_{name}").write_text("scratch\n")
    run(top, "bash", str(SCRIPTS / "purge-session-scratch.sh"))
    assert run(top, "git", "status", "--porcelain").stdout == ""


def case_open_sync_pr_partial_characters(tmp):
    top = repo(tmp / "top")
    for name in PARTIAL:
        repo(top / name)
    done, out = open_sync_commit(top)
    assert done.returncode == 0 and "changed=false" in out, (done.stderr, out)


def case_no_or_pathless_gitmodules(tmp):
    top = repo(tmp / "top")
    repo(top / "old")
    assert strays(top) == ["old"]
    (top / ".gitmodules").write_text("")
    assert strays(top) == ["old"]


def case_unreadable_gitmodules_lists_nothing(tmp):
    top = repo(tmp / "top")
    repo(top / "old")
    (top / ".gitmodules").write_text("<<<<<<< HEAD\n[submodule\n=======\n")
    done = run(top, "bash", str(LIST))
    assert done.stdout == "" and "could not read .gitmodules" in done.stderr


def case_a_tracked_submodule_is_not_listed(tmp):
    top = repo(tmp / "top")
    repo(top / "sub")
    run(top, "git", "add", "sub")
    assert strays(top) == []


def case_purge_then_sweep(tmp):
    """The two steps claude.yml and gemini.yml run, after a real branch switch."""
    lib = repo(tmp / "lib")
    top = repo(tmp / "top")
    run(top, "git", "branch", "plain")
    run(top, "git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lib), "lib")
    run(top, "git", "commit", "-q", "-m", "add lib")
    run(top, "git", "checkout", "-q", "plain")
    assert strays(top) == ["lib"], "the branch switch did not leave the submodule behind"
    repo(top / "empty", commit=False)
    (top / "work.txt").write_text("agent\n")
    (top / ".tmp_x").write_text("scratch\n")
    done = run(top, "bash", str(SCRIPTS / "purge-session-scratch.sh"))
    assert "'lib'" in done.stdout and not (top / "lib").exists() and not (top / "empty").exists()
    assert not (top / ".tmp_x").exists()
    run(top, "git", "add", "-A")
    assert run(top, "git", "diff", "--cached", "--name-only").stdout == "work.txt\n"


def case_a_pr_that_drops_a_submodule(tmp):
    """claude-code-action leaves the base branch's .gitmodules on disk, which still names it."""
    steps = yaml.safe_load((ROOT / ".github/workflows/claude.yml").read_text())["jobs"]["claude"]["steps"]
    names = [s.get("name") for s in steps]
    restore = names.index("Restore the PR's own config files")
    assert restore < names.index("Purge session scratch files") < names.index("Push PR branch if Claude committed")
    lib = repo(tmp / "lib")
    top = repo(tmp / "top")
    run(top, "git", "branch", "pr")
    run(top, "git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lib), "lib")
    base = (top / ".gitmodules").read_text()
    run(top, "git", "commit", "-q", "-m", "add lib")
    run(top, "git", "checkout", "-q", "pr")
    (top / ".gitmodules").write_text(base)
    assert strays(top) == [], "the base branch's .gitmodules no longer hides it"
    run(top, "bash", "-e", "-c", steps[restore]["run"])
    run(top, "bash", str(SCRIPTS / "purge-session-scratch.sh"))
    run(top, "git", "add", "-A")
    assert run(top, "git", "status", "--porcelain").stdout == ""


def case_purge_keeps_a_new_submodule(tmp):
    lib = repo(tmp / "lib")
    top = repo(tmp / "top")
    run(top, "git", "clone", "-q", str(lib), "lib")
    (top / ".gitmodules").write_text('[submodule "lib"]\n\tpath = lib\n\turl = ../lib\n')
    run(top, "bash", str(SCRIPTS / "purge-session-scratch.sh"))
    run(top, "git", "add", "-A")
    assert gitlinks(top) == ["lib"]


def case_purge_works_outside_a_repository(tmp):
    (tmp / ".tmp_x").write_text("scratch\n")
    run(tmp, "bash", str(SCRIPTS / "purge-session-scratch.sh"))
    assert not (tmp / ".tmp_x").exists()


def case_open_sync_pr_leaves_a_stray_out(tmp):
    top = repo(tmp / "top")
    repo(top / "old [1]")
    repo(top / "empty", commit=False)
    done, out = open_sync_commit(top)
    assert done.returncode == 0 and "changed=false" in out, (done.stderr, out)
    assert (top / "old [1]/a.txt").exists(), "open-sync-pr must not delete it"
    (top / "new.txt").write_text("synced\n")
    done, out = open_sync_commit(top)
    assert done.returncode == 0 and "changed=true" in out, (done.stderr, out)
    names = run(top, "git", "show", "--format=", "--name-only", "HEAD").stdout
    assert names == "new.txt\n", names


def case_conflicted_upstream_merge(tmp):
    """sync-upstream stages a conflict with `git add -u`, then open-sync-pr commits."""
    text = (ROOT / ".github/workflows/sync-upstream.yml").read_text()
    assert " git add -u " in text and "git add -A" not in text
    top = repo(tmp / "top")
    (top / "gone.txt").write_text("one\n")
    run(top, "git", "add", "-A")
    run(top, "git", "commit", "-q", "-m", "base")
    trunk = run(top, "git", "branch", "--show-current").stdout.strip()
    run(top, "git", "checkout", "-q", "-b", "up")
    (top / "a.txt").write_text("up\n")
    (top / "gone.txt").write_text("changed\n")
    (top / "new.txt").write_text("n\n")
    run(top, "git", "add", "-A")
    run(top, "git", "commit", "-q", "-m", "up")
    run(top, "git", "checkout", "-q", trunk)
    (top / "a.txt").write_text("ours\n")
    (top / "gone.txt").unlink()
    run(top, "git", "add", "-A")
    run(top, "git", "commit", "-q", "-m", "ours")
    repo(top / "old")
    assert run(top, "git", "merge", "--squash", "up", check=False).returncode != 0
    run(top, "git", "add", "-u")
    assert run(top, "git", "ls-files", "--unmerged").stdout == ""
    done, out = open_sync_commit(top)
    assert done.returncode == 0 and "changed=true" in out, (done.stderr, out)
    assert gitlinks(top) == []
    tracked = run(top, "git", "ls-files").stdout.split()
    assert tracked == ["a.txt", "gone.txt", "new.txt"], tracked
    assert "<<<<<<<" in (top / "a.txt").read_text()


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
                print(f"::error::{name}: {error!r} {getattr(error, 'stderr', '')}")
    print(f"{failed} of {len(cases)} leftover-repository case(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
