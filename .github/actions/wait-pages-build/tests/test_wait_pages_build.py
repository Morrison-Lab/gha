#!/usr/bin/env python3
"""Tests for wait_pages_build.py and for its place in the workflows that push to gh-pages.

Usage:
    python3 test_wait_pages_build.py
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import yaml

ACTION = Path(__file__).resolve().parents[1]
WORKFLOWS = ACTION.parents[1] / "workflows"
USES = "Morrison-Lab/gha/.github/actions/wait-pages-build@v3"
sys.path.insert(0, str(ACTION))

import wait_pages_build  # noqa: E402


def build(status, path=wait_pages_build.BUILD_PATH):
    """Return one workflow run as the API lists it."""
    return {"id": 7, "path": path, "status": status}


class WaitPagesBuild(unittest.TestCase):
    def run_main(self, answers, minutes="15"):
        """Run main() against a list of API answers and a clock that only sleep() moves."""
        self.now = 0
        self.urls = []
        left = list(answers)

        def gh(command, **_):
            self.urls.append(command[2])
            runs = left.pop(0) if len(left) > 1 else left[0]
            return subprocess.CompletedProcess(command, 0, json.dumps({"workflow_runs": runs}))

        def sleep(seconds):
            self.now += seconds

        env = {"WPB_WAIT_MINUTES": minutes, "GITHUB_REPOSITORY": "o/r"}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(
            wait_pages_build.subprocess, "run", gh
        ), mock.patch.object(wait_pages_build.time, "sleep", sleep), mock.patch.object(
            wait_pages_build.time, "monotonic", lambda: self.now
        ), contextlib.redirect_stdout(out):
            code = wait_pages_build.main()
        return code, out.getvalue()

    def test_no_build_returns_at_once(self):
        code, out = self.run_main([[build("completed")]])
        self.assertEqual((code, self.now), (0, 0))
        self.assertIn("No Pages build is running.", out)

    def test_every_unfinished_status_is_waited_for(self):
        # Between its two jobs a build can leave `in_progress` (gha#3413).
        for status in ["queued", "in_progress", "waiting", "pending", "requested"]:
            with self.subTest(status):
                code, out = self.run_main([[build(status)], [build("completed")]])
                self.assertEqual((code, self.now), (0, wait_pages_build.POLL_SECONDS))
                self.assertIn("Waiting for Pages build 7", out)

    def test_an_older_build_beside_a_finished_one_is_waited_for(self):
        code, _ = self.run_main([[build("completed"), build("in_progress")], [build("completed")]])
        self.assertEqual((code, self.now), (0, wait_pages_build.POLL_SECONDS))

    def test_one_request_reads_all_statuses(self):
        self.run_main([[build("completed")]])
        self.assertEqual(len(self.urls), 1)
        self.assertNotIn("status=", self.urls[0])
        self.assertTrue(self.urls[0].startswith("repos/o/r/actions/runs?"))

    def test_another_workflow_is_not_waited_for(self):
        code, _ = self.run_main([[build("in_progress", "dynamic/dependabot/dependabot-updates")]])
        self.assertEqual((code, self.now), (0, 0))

    def test_timeout_is_a_notice(self):
        code, out = self.run_main([[build("in_progress")]], minutes="2")
        self.assertEqual((code, self.now), (0, 120))
        self.assertIn("::notice::A Pages build was still running after 2 minutes.", out)

    def test_zero_turns_the_wait_off(self):
        code, _ = self.run_main([[build("in_progress")]], minutes="0")
        self.assertEqual((code, self.urls), (0, []))

    def test_bad_minutes_fail(self):
        for minutes in ["", "-1", "1.5", "soon"]:
            with self.subTest(minutes):
                code, out = self.run_main([[]], minutes=minutes)
                self.assertEqual((code, self.urls), (1, []))
                self.assertIn("::error::", out)


class Callers(unittest.TestCase):
    def jobs(self, workflow):
        return yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))["jobs"]

    def test_preview_deploy_waits_before_it_pushes(self):
        steps = self.jobs("preview-deploy.yml")["deploy"]["steps"]
        wait = [step.get("uses") for step in steps].index(USES)
        self.assertLess(wait, [step.get("id") for step in steps].index("push"))
        self.assertEqual(steps[wait]["with"]["wait-minutes"], "${{ inputs.pages-build-wait-minutes }}")

    def test_cleanup_waits_in_a_job_outside_the_group(self):
        # A wait inside the `gh-pages` group would hold up altdoc's deploy.
        jobs = self.jobs("cleanup-pr-previews.yml")
        self.assertEqual([step["uses"] for step in jobs["wait"]["steps"]], [USES])
        self.assertNotIn("concurrency", jobs["wait"])
        self.assertEqual(jobs["cleanup"]["needs"], "wait")
        self.assertEqual(jobs["cleanup"]["if"], "${{ !cancelled() }}")


if __name__ == "__main__":
    unittest.main()
