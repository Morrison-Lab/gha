"""Unit tests for check-common/prbody.py (gha#2462)."""

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prbody  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def api(tmp_path, monkeypatch):
    """A local API answering with api.reply (status, text); api.seen logs requests."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            server.seen.append((self.path, self.headers["Authorization"]))
            status, text = server.reply
            self.send_response(status)
            for header in server.headers.items():
                self.send_header(*header)
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.seen, server.reply = [], (200, json.dumps({"body": "current"}))
    server.headers = {}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"number": 7, "body": "old"}}))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("PR_BODY_TOKEN", "job-token")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server.event = event
    yield server
    server.shutdown()
    server.server_close()


def test_reads_the_current_body(api):
    assert prbody.current_body("old") == "current"
    assert api.seen == [("/repos/o/r/pulls/7", "Bearer job-token")]


def test_a_dispatched_run_reads_the_pull_request_its_input_names(api):
    api.event.write_text(json.dumps({"inputs": {"pr_number": "7"}}))
    assert prbody.current_body("") == "current"
    assert api.seen == [("/repos/o/r/pulls/7", "Bearer job-token")]


@pytest.mark.parametrize("event", [{"inputs": None}, {"inputs": {"pr_number": ""}}])
def test_a_dispatched_run_that_names_no_pull_request_makes_no_request(api, event):
    api.event.write_text(json.dumps(event))
    assert prbody.current_body("old") == "old"
    assert api.seen == []


def test_an_emptied_body_is_empty_not_the_old_one(api):
    api.reply = (200, json.dumps({"body": None}))
    assert prbody.current_body("old") == ""


def test_reads_the_current_labels(api, capsys):
    api.reply = (200, json.dumps({"labels": [{"name": "errata"}, {"name": "bug"}]}))
    assert prbody.current_labels(["old"]) == ["errata", "bug"]
    api.reply = (200, json.dumps({"labels": []}))
    assert prbody.current_labels(["old"]) == []
    api.reply = (403, "{}")
    assert prbody.current_labels(["old"]) == ["old"]
    assert "current pull request labels" in capsys.readouterr().out


@pytest.mark.parametrize("reply", [(403, "{}"), (404, "{}"), (200, "not json"), (200, "{}")])
def test_a_failed_read_falls_back_and_says_so(api, capsys, reply):
    api.reply = reply
    assert prbody.current_body("old") == "old"
    out = capsys.readouterr().out
    assert "using the one from the event" in out
    assert "::" not in out  # an annotation would fail the callers' annotation gates


def test_a_truncated_reply_falls_back(api):
    api.headers = {"Content-Length": "1000"}
    assert prbody.current_body("old") == "old"


def test_a_redirect_does_not_carry_the_token(api):
    api.reply = (302, "")
    api.headers = {"Location": "/elsewhere"}
    prbody.current_body("old")
    assert api.seen[:2] == [("/repos/o/r/pulls/7", "Bearer job-token"),
                            ("/elsewhere", None)]


def test_no_request_without_a_token(api, monkeypatch):
    monkeypatch.delenv("PR_BODY_TOKEN")
    assert prbody.current_body("old") == "old"
    assert api.seen == []


@pytest.mark.parametrize("event", ["{}", '{"pull_request": null}', "not json"])
def test_no_request_outside_a_pull_request(api, event):
    api.event.write_text(event)
    assert prbody.current_body("old") == "old"
    assert api.seen == []


@pytest.mark.parametrize("name", ["check-removed-content", "check-source-credits",
                                  "content-checks"])
def test_the_reusable_workflows_pass_the_token(name):
    """Without the token every run silently reads the payload again."""
    text = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text()
    assert "PR_BODY_TOKEN: ${{ github.token }}" in text


@pytest.mark.parametrize("name", ["check-pr-size", "check-removed-content",
                                  "check-source-credits"])
def test_the_checks_read_the_body_through_the_helper(name):
    text = (ROOT / name / f"{name}.py").read_text()
    assert "prbody.current_body(os.environ.get(" in text
