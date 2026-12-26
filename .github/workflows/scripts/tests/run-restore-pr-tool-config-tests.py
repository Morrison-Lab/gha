#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests for restore-pr-tool-config.sh and claude.yml's use of the action (gha#2068).

Each case builds a checkout as claude-code-action leaves it on a PR by a bot or
an outside author, runs the script, and reads what `git add -A` would commit.
Needs PyYAML.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parents[2]
SCRIPT = SCRIPTS / "restore-pr-tool-config.sh"
ENV = {
    **os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",  # phi-allow
    "LC_ALL": "C.UTF-8",
}
# Names that end in part of a UTF-8 character (gha#2928). In a UTF-8 locale, a plain
# `read -d ''` loses the name after each one, so two show the fault in any order.
PARTIAL = ["y\udce9", "z\udce9"]
MODE = "--permission-mode default"
CALLERS = [".github/actions/run-claude-review-attempt/action.yml"] + [
    f".github/workflows/{name}.yml" for name in (
        "claude", "summary", "check-dependency-updates", "opposition-research", "claude-manage-project")
]


def run(cwd, *cmd):
    return subprocess.run(
        cmd, cwd=cwd, check=True, capture_output=True, text=True, errors="surrogateescape", env=ENV).stdout


def write(top, files):
    for name, text in files.items():
        path = top / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def commit(top, files, gone=()):
    write(top, files)
    for name in gone:
        (top / name).unlink()
    run(top, "git", "add", "-A")
    run(top, "git", "commit", "-q", "--allow-empty", "-m", "c")


def checkout(tmp, base, pr, gone=()):
    """A PR branch checked out from a base branch, with origin/main as the base."""
    top = tmp / "top"
    top.mkdir()
    run(top, "git", "init", "-q")
    commit(top, {"a.txt": "a\n", **base})
    run(top, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
    commit(top, pr, gone)
    (top / ".git/info/exclude").write_text("/.claude-pr/\n")
    return top


def swept(top):
    """Run the script, then what the automatic commit would hold."""
    run(top, "bash", str(SCRIPT), "main", "gone")
    run(top, "git", "add", "-A")
    return run(top, "git", "diff", "--cached", "--name-only").split()


def case_replaced_files_come_back(tmp):
    pr = {".npmrc": "pr\n", "bunfig.toml": "pr\n", "package.json": "pr\n", "sub/a b/package.json": "pr\n"}
    top = checkout(tmp, {name: "base\n" for name in pr}, pr)
    write(top, {name: "reset\n" for name in pr})
    write(top, {f".claude-pr/{name}": "pr\n" for name in pr})
    write(top, {"work.txt": "agent\n"})
    assert swept(top) == ["work.txt"]
    assert (top / "sub/a b/package.json").read_text() == "pr\n"


def case_a_file_only_the_pr_has_comes_back(tmp):
    top = checkout(tmp, {}, {".npmrc": "pr\n", "node_modules/x.js": "pr\n"})
    write(top, {".claude-pr/.npmrc": "pr\n"})
    (top / ".npmrc").unlink()
    (top / "node_modules/x.js").unlink()
    assert swept(top) == []


def case_a_file_only_the_base_has_goes_away(tmp):
    base = {".npmrc": "base\n", "bunfig.toml": "base\n"}
    top = checkout(tmp, base, {}, gone=tuple(base))
    write(top, base)
    assert swept(top) == [] and not (top / ".npmrc").exists()


def case_a_node_modules_file_comes_back(tmp):
    top = checkout(tmp, {"node_modules/x.js": "base\n"}, {"node_modules/x.js": "pr\n"})
    write(top, {"node_modules/x.js": "base\n"})
    assert swept(top) == []


def case_partial_characters_in_tracked_names(tmp):
    names = [f"node_modules/{name}" for name in PARTIAL]
    top = checkout(tmp, dict.fromkeys(names, "base\n"), dict.fromkeys(names, "pr\n"))
    write(top, dict.fromkeys(names, "base\n"))
    assert swept(top) == []


def case_partial_characters_in_names_only_the_base_has(tmp):
    base = dict.fromkeys([f"node_modules/{name}" for name in PARTIAL], "base\n")
    top = checkout(tmp, base, {}, gone=tuple(base))
    write(top, base)
    assert swept(top) == []


def case_partial_characters_in_kept_names(tmp):
    names = [f".claude/{name}" for name in PARTIAL]
    top = checkout(tmp, {}, dict.fromkeys(names, "pr\n"))
    write(top, dict.fromkeys(names, "reset\n"))
    write(top, {f".claude-pr/{name}": "pr\n" for name in names})
    assert swept(top) == []


def case_a_replaced_link_comes_back(tmp):
    top = checkout(tmp, {"node_modules/.bin/keep": "k\n"}, {})
    links = {"node_modules/.bin/x": "../pr.js", ".npmrc": "pr.rc", "package.json": "pr.json"}
    for name, target in links.items():
        (top / name).symlink_to(target)
    commit(top, {})
    for name in links:
        (top / name).unlink()
        (top / name).symlink_to("base")
    assert swept(top) == []
    assert {name: os.readlink(top / name) for name in links} == links


def case_a_link_only_the_base_has_goes_away(tmp):
    top = checkout(tmp, {}, {})
    (top / "node_modules/.bin").mkdir(parents=True)
    (top / "node_modules/.bin/x").symlink_to("../base.js")
    commit(top, {})
    run(top, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
    run(top, "git", "rm", "-q", "node_modules/.bin/x")
    commit(top, {})
    (top / "node_modules/.bin").mkdir(parents=True)
    (top / "node_modules/.bin/x").symlink_to("../base.js")
    assert swept(top) == []


def case_a_file_in_place_of_a_directory(tmp):
    top = checkout(tmp, {"node_modules": "base\n"}, {}, gone=["node_modules"])
    commit(top, {"node_modules/x.js": "pr\n"})
    run(top, "rm", "-r", "node_modules")
    write(top, {"node_modules": "base\n"})
    assert swept(top) == [] and (top / "node_modules/x.js").read_text() == "pr\n"


def case_a_staged_change_is_kept(tmp):
    names = {".npmrc": "main\n", "node_modules/x.js": "main\n"}
    top = checkout(tmp, names, {".npmrc": "pr\n", "package.json": "pr\n"})
    write(top, {".npmrc": "agent\n", "package.json": "agent\n", ".claude-pr/package.json": "pr\n"})
    run(top, "git", "add", ".npmrc", "package.json")
    run(top, "git", "rm", "-q", "--cached", "node_modules/x.js")
    write(top, {".gitignore": "node_modules\n"})
    assert swept(top) == [".gitignore", ".npmrc", "node_modules/x.js", "package.json"]


def case_a_new_file_of_the_agents_is_kept(tmp):
    top = checkout(tmp, {}, {})
    write(top, {".npmrc": "agent\n"})
    assert swept(top) == [".npmrc"]


def case_a_repository_in_node_modules_is_passed_over(tmp):
    top = checkout(tmp, {".npmrc": "base\n"}, {}, gone=[".npmrc"])
    write(top, {".npmrc": "base\n", "node_modules/dep/x.js": "x\n"})
    run(top / "node_modules/dep", "git", "init", "-q")
    run(top, "bash", str(SCRIPT), "main", "gone")
    assert (top / "node_modules/dep/x.js").exists() and not (top / ".npmrc").exists()


def case_a_glob_in_a_name_is_literal(tmp):
    pr = {"[ab]/package.json": "pr\n", "a/package.json": "pr\n"}
    top = checkout(tmp, {}, pr)
    write(top, {"a/package.json": "agent\n", ".claude-pr/[ab]/package.json": "pr\n"})
    (top / "[ab]/package.json").unlink()
    assert swept(top) == ["a/package.json"]


def case_only_an_untrusted_author_gets_the_step(tmp):
    """Run claude.yml's own trust test with a stand-in gh."""
    doc = yaml.safe_load((ROOT / ".github/workflows/claude.yml").read_text())
    steps = doc["jobs"]["claude"]["steps"]
    text = next(s for s in steps if s.get("id") == "pr_checkout")["run"]
    text = text[text.index("AUTHOR="):text.index("esac") + 4].replace("${{ github.repository }}", "o/r")
    (tmp / "gh").write_text('#!/bin/sh\necho "$2" >> "$TMP_CALLS"\n[ -n "$PERM" ] && echo "$PERM"\n')
    (tmp / "gh").chmod(0o755)
    for author, perm, want in [
        ("ann", "admin", ""), ("ann", "write", ""), ("ann", "read", "dev main"), ("ann", "none", "dev main"),
        ("ann", "", "dev main"), ("bot[bot]", "admin", "dev main"), (None, "admin", "dev main"),
    ]:
        out = tmp / "out"
        out.write_text("")
        info = json.dumps({"author": author, "base_ref": "dev", "default_branch": "main"})
        env = {**ENV, "PATH": f"{tmp}:{ENV['PATH']}", "PERM": perm, "PR_INFO": info,
               "GITHUB_OUTPUT": str(out), "TMP_CALLS": str(tmp / "calls")}
        subprocess.run(["bash", "-e", "-c", text], check=True, env=env)
        assert out.read_text() == (f"restored_from={want}\n" if want else ""), (author, perm)
    uses = [s for s in steps if "purge-session-scratch@" in s.get("uses", "")]
    assert [s.get("with") for s in uses] == [
        {"restored-from": "${{ steps.pr_checkout.outputs.restored_from }}"}, None]


def case_a_tracked_snapshot_directory_is_left_alone(tmp):
    top = checkout(tmp, {}, {"package.json": "pr\n", ".claude-pr/package.json": "own\n"})
    write(top, {"package.json": "agent\n"})
    assert swept(top) == ["package.json"]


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


def case_a_path_cannot_run_a_command(tmp):
    """The action's two steps print these names (gha#2943)."""
    names = ["a##[warning]INJECTED", "a\n::warning::INJECTED"]
    base = {f"node_modules/{name}": "base\n" for name in names}
    top = checkout(tmp, base, {}, gone=tuple(base))
    write(top, base)
    for name in names:
        run(top, "git", "init", "-q", name)
        run(top / name, "git", "commit", "-q", "--allow-empty", "-m", "c")
    action = ROOT / ".github/actions/purge-session-scratch"
    for step in yaml.safe_load((action / "action.yml").read_text())["runs"]["steps"]:
        done = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c",
             step["run"].replace("${{ github.action_path }}", str(action))],
            cwd=top, check=True, capture_output=True, text=True, env={**ENV, "RESTORED_FROM": "main"})
        # A failed assert shows only counts: GitHub would run the lines themselves.
        printed, ran = done.stdout.count("INJECTED"), len(obeyed(done.stdout))
        assert (printed, ran, len(done.stderr)) == (2, 0, 0), (printed, ran, len(done.stderr))
    assert sorted(p.name for p in top.iterdir()) == [".git", "a.txt", "node_modules"]
    assert not list((top / "node_modules").iterdir())


def case_no_commit_yet(tmp):
    run(tmp, "git", "init", "-q")
    write(tmp, {".npmrc": "agent\n"})
    assert run(tmp, "bash", str(SCRIPT)) == ""


def case_every_call_keeps_its_allow_list_strict(tmp):
    for name in CALLERS:
        doc = yaml.safe_load((ROOT / name).read_text())
        jobs = doc["jobs"].values() if "jobs" in doc else [doc["runs"]]
        calls = [s for job in jobs for s in job.get("steps", [])
                 if s.get("uses", "").startswith("anthropics/claude-code-action@")]
        assert len(calls) == 1, name
        assert calls[0]["with"]["claude_args"].strip().startswith(MODE), name
    found = run(ROOT, "git", "grep", "-l", "uses: anthropics/claude-code-action@", "--",
                ".github", "*/action.yml", ":!.github/workflows/scripts")
    assert sorted(found.split()) == sorted(CALLERS), found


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
    print(f"{failed} of {len(cases)} tool-config case(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
