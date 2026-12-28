#!/usr/bin/env python3
"""Run the preview push script against a local bare repository: the
`push-pr-preview` action's script, and preview-deploy.yml's "Deploy or remove
PR preview" step, which holds a copy of it until it can call the action
(gha#2228).

A deploy once hung until the step limit with nothing in its log, so nobody
could tell which command hung (gha#2554). These cases check that each phase
is named in the log before it starts, that the push's own output reaches the
log, and that a rejected push is still retried or refused as before.

Usage:
    python3 run-preview-deploy-push-tests.py
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile

try:
    import yaml
except ImportError:
    print("::error::PyYAML is required to run these tests.", file=sys.stderr)
    sys.exit(1)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "preview-deploy.yml"
STEP_NAME = "Deploy or remove PR preview"
ACTION_SCRIPT = REPO_ROOT / ".github" / "actions" / "push-pr-preview" / "push-pr-preview.sh"
PHASE = re.compile(r"^\[\d\d:\d\d:\d\dZ\] (.*)$", re.M)

# The bare repository's `update` hook. It takes the first push, which creates
# gh-pages, and refuses the next REFUSALS pushes.
UPDATE_HOOK = """#!/usr/bin/env bash
count_file="{root}/pushes"
n=$(( $(cat "$count_file") + 1 ))
echo "$n" > "$count_file"
if [ "$n" -gt 1 ] && [ "$n" -le $(( {refusals} + 1 )) ]; then
  echo "{reason}" >&2
  exit 1
fi
"""


def action_script() -> str:
    return ACTION_SCRIPT.read_text(encoding="utf-8")


def step_script() -> str:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for step in doc["jobs"]["deploy"]["steps"]:
        if step.get("name") == STEP_NAME:
            return step["run"]
    raise SystemExit(f"::error::No step named {STEP_NAME!r} in {WORKFLOW}")


def git(*args: str, cwd: pathlib.Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout


class Site:
    """A bare repository standing in for GitHub, and a downloaded artifact."""

    def __init__(
        self,
        root: pathlib.Path,
        script: str,
        refusals: int = 0,
        reason: str = "",
        branch: str = "gh-pages",
    ) -> None:
        self.script = script
        self.branch = branch
        self.root = root
        self.bare = root / "octo" / "site.git"
        self.bare.mkdir(parents=True)
        git("init", "-q", "--bare", cwd=self.bare)
        git("config", "uploadpack.allowFilter", "true", cwd=self.bare)
        (root / "pushes").write_text("0", encoding="utf-8")
        hook = self.bare / "hooks" / "update"
        hook.write_text(
            UPDATE_HOOK.format(root=root, refusals=refusals, reason=reason), encoding="utf-8"
        )
        hook.chmod(0o755)
        self.source = root / "source"
        self.source.mkdir()
        (self.source / "index.html").write_text("<p>preview</p>\n", encoding="utf-8")
        # A retry waits a few seconds between pushes; the tests do not.
        self.bin = root / "bin"
        self.bin.mkdir()
        sleep = self.bin / "sleep"
        sleep.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        sleep.chmod(0o755)

    def change_page(self) -> None:
        (self.source / "index.html").write_text("<p>changed</p>\n", encoding="utf-8")

    def run(self, action: str, source_dir: str = "") -> subprocess.CompletedProcess[str]:
        temp = self.root / "runner-temp"
        temp.mkdir(exist_ok=True)
        return subprocess.run(
            ["bash", "-c", self.script],
            cwd=self.root,
            env={
                "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                "HOME": str(self.root),
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "ACTION": action,
                "PR_NUMBER": "7",
                "BRANCH": self.branch,
                "SOURCE_DIR": source_dir or str(self.source),
                "GH_TOKEN": "unused",
                "RUNNER_TEMP": str(temp),
                "GITHUB_ACTOR": "octocat",
                "GITHUB_SERVER_URL": f"file://{self.root}",
                "GITHUB_REPOSITORY": "octo/site",
            },
            stdout=subprocess.PIPE,
            # One stream, so the order of the log is the order things ran in.
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )

    def files(self) -> list[str]:
        return git("ls-tree", "-r", "--name-only", self.branch, cwd=self.bare).split()


FAILURES: list[str] = []


def expect(ok: bool, what: str, result: subprocess.CompletedProcess[str]) -> None:
    if not ok:
        FAILURES.append(what)
        print(f"::error::FAIL: {what}")
        print(f"  exit={result.returncode}\n{result.stdout}")


def check(script: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        site = Site(pathlib.Path(tmp), script)
        first = site.run("deploy")
        expect(first.returncode == 0, "a first deploy succeeds", first)
        expect(site.files() == ["pr-preview/pr-7/index.html"], "a deploy publishes the preview", first)

        site.change_page()
        second = site.run("deploy")
        words = [phase.split()[0] for phase in PHASE.findall(second.stdout)]
        expect(
            words == ["Looking", "Fetching", "Checking", "Copying", "Staging", "Committing", "Pushing"],
            "every phase of a deploy is named, in order",
            second,
        )

        removed = site.run("remove")
        expect(removed.returncode == 0 and site.files() == [], "a remove deletes the preview", removed)
        phases = PHASE.findall(removed.stdout)
        expect(
            any(p.startswith("Removing the old") for p in phases)
            and not any(p.startswith("Copying") for p in phases),
            "a remove names the phases it runs and no others",
            removed,
        )

    with tempfile.TemporaryDirectory() as tmp:
        site = Site(pathlib.Path(tmp), script, refusals=1, reason="cannot lock ref")
        site.run("deploy")
        site.change_page()
        retried = site.run("deploy")
        expect(retried.returncode == 0, "a push that lost a race is retried", retried)
        phases = PHASE.findall(retried.stdout)
        expect(
            [p for p in phases if p.startswith("Pushing")]
            == ["Pushing to gh-pages (attempt 1 of 5)", "Pushing to gh-pages (attempt 2 of 5)"],
            "each push attempt is numbered",
            retried,
        )
        expect(retried.stdout.count("cannot lock ref") == 1, "the push's output is logged once", retried)

    with tempfile.TemporaryDirectory() as tmp:
        site = Site(pathlib.Path(tmp), script, refusals=9, reason="protected branch")
        site.run("deploy")
        site.change_page()
        refused = site.run("deploy")
        expect(
            refused.returncode == 1
            and "protected branch" in refused.stdout
            and (site.root / "pushes").read_text(encoding="utf-8").strip() == "2",
            "any other rejection fails at once",
            refused,
        )


def check_relative_source(script: str) -> None:
    """altdoc passes `./docs`, a path relative to the workspace."""
    with tempfile.TemporaryDirectory() as tmp:
        site = Site(pathlib.Path(tmp), script)
        deployed = site.run("deploy", source_dir="./source")
        expect(
            deployed.returncode == 0 and site.files() == ["pr-preview/pr-7/index.html"],
            "a deploy reads a source directory given as a relative path",
            deployed,
        )


def check_other_branch(script: str) -> None:
    """An altdoc site may keep its previews on a branch other than gh-pages."""
    with tempfile.TemporaryDirectory() as tmp:
        site = Site(pathlib.Path(tmp), script, branch="previews")
        deployed = site.run("deploy")
        expect(
            deployed.returncode == 0 and site.files() == ["pr-preview/pr-7/index.html"],
            "a deploy publishes to the branch it is given",
            deployed,
        )
        removed = site.run("remove")
        expect(
            removed.returncode == 0 and site.files() == [],
            "a remove deletes the preview from the branch it is given",
            removed,
        )


def main() -> int:
    check(action_script())
    check_other_branch(action_script())
    check_relative_source(action_script())
    check(step_script())
    if FAILURES:
        print(f"::error::{len(FAILURES)} preview-deploy push check(s) failed.")
        return 1
    print("All preview-deploy push checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
