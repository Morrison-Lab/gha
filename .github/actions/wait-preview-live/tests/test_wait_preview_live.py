#!/usr/bin/env python3
"""Tests for wait_preview_live.py and for its place in preview-deploy.yml.

Usage:
    python3 test_wait_preview_live.py
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ACTION = Path(__file__).resolve().parents[1]
WORKFLOWS = ACTION.parents[1] / "workflows"
USES = "Morrison-Lab/gha/.github/actions/wait-preview-live@v3"
sys.path.insert(0, str(ACTION))

import wait_preview_live  # noqa: E402


class WaitPreviewLive(unittest.TestCase):
    def run_main(self, answers, minutes="5", url="https://o.github.io/r/pr-preview/pr-3/", stamp="11-1"):
        """Run main() against a list of (status, text) answers and a clock that only sleep() moves."""
        self.now = 0
        self.urls = []
        left = list(answers)

        def read(requested):
            self.urls.append(requested)
            return left.pop(0) if len(left) > 1 else left[0]

        def sleep(seconds):
            self.now += seconds

        with tempfile.NamedTemporaryFile("r", suffix=".txt", delete=False) as handle:
            output = handle.name
        env = {"WPL_WAIT_MINUTES": minutes, "WPL_PREVIEW_URL": url, "WPL_STAMP": stamp, "GITHUB_OUTPUT": output}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(
            wait_preview_live, "read_stamp", read
        ), mock.patch.object(wait_preview_live.time, "sleep", sleep), mock.patch.object(
            wait_preview_live.time, "monotonic", lambda: self.now
        ), contextlib.redirect_stdout(out):
            code = wait_preview_live.main()
        written = Path(output).read_text(encoding="utf-8")
        os.unlink(output)
        return code, out.getvalue(), written

    def test_live_at_once(self):
        code, out, written = self.run_main([(200, "11-1")])
        self.assertEqual((code, self.now, written), (0, 0, "live=true\n"))
        self.assertIn("The preview is live at https://o.github.io/r/pr-preview/pr-3/.", out)
        self.assertTrue(self.urls[0].startswith("https://o.github.io/r/pr-preview/pr-3/preview-stamp.txt?t="))

    def test_an_older_stamp_or_a_404_is_waited_out(self):
        answers = [(404, ""), (200, "10-1"), (200, "11-1")]
        code, _, written = self.run_main(answers)
        self.assertEqual((code, self.now, written), (0, 2 * wait_preview_live.POLL_SECONDS, "live=true\n"))

    def test_a_network_error_is_waited_out(self):
        code, _, written = self.run_main([(0, ""), (200, "11-1")])
        self.assertEqual((code, written), (0, "live=true\n"))

    def test_timeout_is_a_log_line(self):
        code, out, written = self.run_main([(200, "10-1")], minutes="2")
        self.assertEqual((code, self.now, written), (0, 120, "live=false\n"))
        self.assertIn("The preview was not live after 2 minutes (last answer: HTTP 200)", out)
        self.assertNotIn("::notice::", out)

    def test_a_redirect_is_not_waited_for(self):
        code, out, written = self.run_main([(302, "")])
        self.assertEqual((code, self.now, written), (0, 0, "live=skipped\n"))
        self.assertIn("behind a sign-in", out)

    def test_zero_turns_the_wait_off(self):
        code, _, written = self.run_main([(404, "")], minutes="0")
        self.assertEqual((code, self.urls, written), (0, [], "live=skipped\n"))

    def test_no_url_or_stamp_turns_the_wait_off(self):
        for url, stamp in [("", "11-1"), ("https://o.github.io/r/", "")]:
            with self.subTest(url=url, stamp=stamp):
                code, _, written = self.run_main([(404, "")], url=url, stamp=stamp)
                self.assertEqual((code, self.urls, written), (0, [], "live=skipped\n"))

    def test_bad_minutes_fail(self):
        for minutes in ["", "-1", "1.5", "soon"]:
            with self.subTest(minutes):
                code, out, written = self.run_main([(404, "")], minutes=minutes)
                self.assertEqual((code, self.urls, written), (1, [], ""))
                self.assertIn("::error::", out)


class Caller(unittest.TestCase):
    def setUp(self):
        workflow = yaml.safe_load((WORKFLOWS / "preview-deploy.yml").read_text(encoding="utf-8"))
        self.inputs = workflow[True]["workflow_call"]["inputs"]
        self.steps = workflow["jobs"]["deploy"]["steps"]
        self.ids = [step.get("id") for step in self.steps]
        self.names = [step.get("name") for step in self.steps]

    def test_the_stamp_is_written_before_the_push(self):
        stamp = self.names.index("Stamp the preview")
        self.assertLess(stamp, self.ids.index("push"))
        self.assertEqual(self.steps[stamp]["env"]["STAMP"], "${{ github.run_id }}-${{ github.run_attempt }}")
        self.assertIn("_preview_download/site/preview-stamp.txt", self.steps[stamp]["run"])

    def test_the_wait_comes_after_the_push_and_before_the_comment(self):
        wait = [step.get("uses") for step in self.steps].index(USES)
        self.assertLess(self.ids.index("push"), wait)
        self.assertLess(wait, self.ids.index("link-comment"))
        self.assertEqual(self.steps[wait]["id"], "live")
        self.assertTrue(self.steps[wait]["continue-on-error"])
        self.assertEqual(self.steps[wait]["with"]["stamp"], "${{ github.run_id }}-${{ github.run_attempt }}")
        self.assertEqual(self.steps[wait]["with"]["wait-minutes"], "${{ inputs.live-wait-minutes }}")
        self.assertEqual(self.inputs["live-wait-minutes"]["default"], 5)

    def test_the_comment_says_whether_the_page_is_live(self):
        message = self.steps[self.ids.index("link-comment")]["with"]["message"]
        self.assertIn("steps.live.outputs.live == 'true'", message)
        self.assertIn("GitHub Pages is serving this version now.", message)
        self.assertIn("once a GitHub Pages build that includes it succeeds", message)


if __name__ == "__main__":
    unittest.main()
