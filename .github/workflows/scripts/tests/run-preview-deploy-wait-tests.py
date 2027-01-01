#!/usr/bin/env python3
"""Run preview-deploy.yml's Pages-build wait against a stub `gh`.

A push to gh-pages cancels the Pages build that is running, so the step must
keep waiting until no build is running (gha#2192). Each case runs the step's
own `run:` block, read from the workflow file, with fake `gh`, `sleep` and
`date` commands on PATH.

Usage:
    python3 run-preview-deploy-wait-tests.py
"""

from __future__ import annotations

import json
import os
import pathlib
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
STEP_NAME = "Wait for a running Pages build to finish"
PAGES = "dynamic/pages/pages-build-deployment"

# The clock is a file that only the stub `sleep` advances. The list query
# answers with the run list for the current poll. A query filtered by status
# matches nothing, as GitHub answered on lds while a build changed state
# (gha#3413), so a wait that relies on that filter ends early and fails here.
STUBS = {
    "date": """#!/usr/bin/env bash
cat "$STUB_DIR/clock"
""",
    "sleep": """#!/usr/bin/env bash
echo $(( $(cat "$STUB_DIR/clock") + $1 )) > "$STUB_DIR/clock"
echo $(( $(cat "$STUB_DIR/poll") + 1 )) > "$STUB_DIR/poll"
""",
    "gh": """#!/usr/bin/env bash
# Called as: gh api <url> --jq <filter>
case "$2" in
  *status=*) runs='[]' ;;
  *event=dynamic*) runs=$(jq -c --argjson n "$(cat "$STUB_DIR/poll")" '.[$n] // .[-1]' "$STUB_DIR/polls.json") ;;
  *) echo "gh: Not Found (HTTP 404)" >&2; exit 1 ;;
esac
jq -n --argjson runs "$runs" '{workflow_runs: $runs}' | jq -r "$4"
""",
}


def build(status: str, path: str = PAGES) -> dict:
    return {"path": path, "status": status}


# name, minutes allowed, the run list at each poll (the last one repeats),
# 20-second sleeps expected, and text the output must hold
CASES = [
    ("no build", 15, [[]], 0, "No Pages build is running"),
    ("only finished builds", 15, [[build("completed")]], 0, "No Pages build is running"),
    ("another dynamic workflow is running", 15,
     [[build("in_progress", "dynamic/dependabot/dependabot-updates")]],
     0, "No Pages build is running"),
    ("a build changes state", 15,
     [[build("in_progress")], [build("queued")], [build("waiting")],
      [build("pending")], [build("in_progress")], [build("completed")]],
     5, "No Pages build is running"),
    ("an older build still runs beside a finished one", 15,
     [[build("completed"), build("in_progress")], [build("completed")]],
     1, "No Pages build is running"),
    ("the build outlasts the limit", 1, [[build("in_progress")]], 3, "::notice::"),
]


def step_script() -> str:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for step in doc["jobs"]["deploy"]["steps"]:
        if step.get("name") == STEP_NAME:
            return step["run"]
    sys.exit(f"::error::No step named {STEP_NAME!r} in {WORKFLOW}")


def run_case(script: str, minutes: int, polls: list) -> tuple:
    with tempfile.TemporaryDirectory() as tmp:
        stub_dir = pathlib.Path(tmp)
        for name, body in STUBS.items():
            stub = stub_dir / name
            stub.write_text(body, encoding="utf-8")
            stub.chmod(0o755)
        (stub_dir / "clock").write_text("1000\n", encoding="utf-8")
        (stub_dir / "poll").write_text("0\n", encoding="utf-8")
        (stub_dir / "polls.json").write_text(json.dumps(polls), encoding="utf-8")
        env = dict(
            os.environ,
            PATH=f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
            STUB_DIR=str(stub_dir),
            GITHUB_REPOSITORY="octo/site",
            WAIT_MINUTES=str(minutes),
        )
        proc = subprocess.run(["bash", "-c", script], env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        return proc.returncode, int((stub_dir / "poll").read_text(encoding="utf-8")), proc.stdout


def main() -> int:
    script = step_script()
    failures = 0
    for name, minutes, polls, want_sleeps, want_text in CASES:
        code, sleeps, out = run_case(script, minutes, polls)
        ok = code == 0 and sleeps == want_sleeps and want_text in out
        print(f"{'PASS' if ok else 'FAIL'}: {name}")
        if not ok:
            failures += 1
            print(f"  exit {code}, slept {sleeps} times, wanted {want_sleeps}\n{out}")
    print(f"{len(CASES) - failures} of {len(CASES)} cases passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
