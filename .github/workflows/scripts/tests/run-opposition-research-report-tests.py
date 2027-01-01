#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests for the report step of opposition-research.yml (gha#3394). Needs PyYAML and jq."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[4] / ".github/workflows/opposition-research.yml"
STEPS = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["oppo"]["steps"]
REPORT = next(s for s in STEPS if s.get("name") == "Write the report to the run summary")
CLAUDE = next(s for s in STEPS if s.get("id") == "claude")


def run(*messages):
    with tempfile.TemporaryDirectory() as folder:
        execution, summary = Path(folder) / "execution.json", Path(folder) / "summary.md"
        execution.write_text(json.dumps(messages), encoding="utf-8")
        done = subprocess.run(["bash", "-e", "-c", REPORT["run"]], capture_output=True, text=True, env={
            **os.environ, "EXECUTION_FILE": str(execution), "GITHUB_STEP_SUMMARY": str(summary)})
        return done, summary.read_text(encoding="utf-8") if summary.exists() else ""


def case_a_report_reaches_the_summary():
    done, summary = run({"type": "assistant"}, {"type": "result", "result": "# Opposition research\n\nOne `idea`."})
    assert done.returncode == 0, done.stderr
    assert summary == "# Opposition research\n\nOne `idea`.\n"


def case_no_report_fails():
    for message in ({"type": "result", "result": ""}, {"type": "result"}, {"type": "assistant"}):
        done, _ = run(message)
        assert done.returncode == 1 and "::error::" in done.stdout, message


def case_another_last_message_fails_but_is_shown():
    done, summary = run({"type": "result", "result": "I could not search the web."})
    assert done.returncode == 1
    assert "could not search" in summary and "could not search" not in done.stdout


def case_refused_calls_are_counted_by_name_only():
    denials = [{"tool_name": "Bash", "tool_input": {"command": "echo private"}}, {"tool_name": "Bash"}, {"tool_name": "Write"}]
    done, _ = run({"type": "result", "result": "# Opposition research", "permission_denials": denials})
    assert "2 refused call(s) of Bash" in done.stdout and "1 refused call(s) of Write" in done.stdout
    assert "private" not in done.stdout


def case_claude_needs_no_file_tool():
    assert "tee" not in CLAUDE["with"]["claude_args"]
    assert "GITHUB_STEP_SUMMARY" not in CLAUDE["with"]["prompt"]
    assert "`# Opposition research`" in CLAUDE["with"]["prompt"]


for name, case in sorted(globals().items()):
    if name.startswith("case_"):
        case()
        print("ok", name)
