"""Run choose-push-token.sh against a local server that answers as GitHub does (gha#3272)."""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "choose-push-token.sh"
PRIMARY = {"message": "API rate limit exceeded for user ID 1."}
SECONDARY = {"message": "You have exceeded a secondary rate limit."}


@pytest.fixture
def run(tmp_path):
    """A function that runs the script against the given answers and returns the result and the requests."""
    servers = []

    def _run(answers, token="tok", headers=None):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                code, body = answers[min(len(seen), len(answers) - 1)]
                seen.append((self.path, self.headers.get("Authorization")))
                payload = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(payload)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        output = tmp_path / "output"
        output.write_text("")
        env = {
            "PATH": os.environ["PATH"], "WORKFLOW_TOKEN": token, "REPO": "o/r", "RETRY_DELAY": "1", "no_proxy": "127.0.0.1",
            "GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}", "GITHUB_OUTPUT": str(output),
        }
        result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
        return result, output.read_text(), seen

    yield _run
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("code", [200, 301])
def test_a_token_that_works_is_used(run, code):
    result, output, seen = run([(code, {})])
    assert (result.returncode, output) == (0, "use-workflow-token=true\n")
    assert seen == [("/repos/o/r", "Bearer tok")]


def test_no_token_asks_nothing(run):
    result, output, seen = run([(200, {})], token="")
    assert (result.returncode, output, seen) == (0, "use-workflow-token=false\n", [])


def test_a_short_refusal_is_retried(run):
    result, output, seen = run([(403, SECONDARY), (200, {})])
    assert (result.returncode, output) == (0, "use-workflow-token=true\n")
    # The token comes from standard input, which can be read only once.
    assert seen == [("/repos/o/r", "Bearer tok")] * 2


@pytest.mark.parametrize("body", [PRIMARY, SECONDARY])
@pytest.mark.parametrize("code", [403, 429])
def test_a_token_over_its_limit_stops_the_sync(run, code, body):
    result, output, seen = run([(code, body)])
    assert (result.returncode, output, len(seen)) == (1, "", 5)
    assert "::error::" in result.stdout and body["message"] in result.stdout


@pytest.mark.parametrize("code, body, reason", [
    (401, {"message": "Bad credentials"}, "Bad credentials"),
    (404, {"message": "Not Found"}, "Not Found"),
    (502, "<html>bad gateway</html>", "no reason given"),
    (403, {"message": "one\n::error::two"}, "one ::error::two"),
])
def test_a_token_without_access_falls_back(run, code, body, reason):
    result, output, _ = run([(code, body)])
    assert (result.returncode, output) == (0, "use-workflow-token=false\n")
    assert result.stdout.startswith("::warning::") and result.stdout.endswith(f"GitHub's answer: {reason}\n")


# On curl versions that exit 0 here, this is also what shows that the status decides.
@pytest.mark.parametrize("code", [403, 429])
def test_a_long_wait_that_github_asks_for_is_not_taken(run, code):
    start = time.monotonic()
    result, output, _ = run([(code, PRIMARY)], headers={"Retry-After": "3600"})
    assert (result.returncode, output) == (1, "")
    assert time.monotonic() - start < 30
