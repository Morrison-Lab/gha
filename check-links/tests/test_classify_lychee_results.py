"""Tests for check-links/classify-lychee-results.py (gha#1052).

The lychee report is a canned JSON file in the shape lychee 0.24.2 writes
with ``--format json``, measured against a local server returning 404, 500,
503 and a timeout: ``errors`` and ``timeouts`` count disjoint failures, and
each input keeps the path it was given (absolute stays absolute). Nothing
here touches the network: ``run`` replaces the script's name lookup and its
request for a host's home page.
Diff-scoped cases build a throwaway git repository in tmp_path; nothing is
committed to this repo.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "classify-lychee-results.py"


def entry(url, code, line, text=None):
    status = {"text": text or f"Rejected status code: {code}"}
    if code is not None:
        status["code"] = code
    return {"url": url, "status": status, "span": {"line": line, "column": 1}}


def report(errors=None, timeouts=None, total=3):
    return {
        "total": total,
        "errors": sum(len(v) for v in (errors or {}).values()),
        "timeouts": sum(len(v) for v in (timeouts or {}).values()),
        "error_map": errors or {},
        "timeout_map": timeouts or {},
    }


# Python imports sitecustomize at startup, so this replaces the lookup in the
# script's own process. A host not named in FAKE_DNS resolves, and a home page
# not named in FAKE_HOME answers 200.
FAKE_LOOKUP = """
import json, os, socket

def getaddrinfo(host, *args, **kwargs):
    host.encode("idna")  # raises UnicodeError as the real one does
    error = json.loads(os.environ["FAKE_DNS"]).get(host)
    if error == "OSError":
        raise OSError("no sockets here")
    if error:
        raise socket.gaierror(getattr(socket, error), error)
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 0))]

socket.getaddrinfo = getaddrinfo

import io, urllib.error, urllib.request

def urlopen(request, *args, **kwargs):
    url = request.full_url
    print("asked for", url)
    answer = json.loads(os.environ["FAKE_HOME"]).get(url, 200)
    if answer == "OSError":
        raise OSError("no answer")
    if answer != 200:
        raise urllib.error.HTTPError(url, answer, "error", {}, io.BytesIO())
    return io.BytesIO()

urllib.request.urlopen = urlopen
"""


def run(tmp_path, rep, exit_code=2, base_ref="", fail="true",
        fail_if_empty="false", cwd=None, unset_base_ref=False, output=None, dns=None, proxy=None,
        home=None):
    site = tmp_path / "fake-site"
    site.mkdir(exist_ok=True)
    (site / "sitecustomize.py").write_text(FAKE_LOOKUP)
    report_path = tmp_path / "lychee.json"
    report_path.write_text(json.dumps(rep) if isinstance(rep, dict) else rep)
    summary = tmp_path / "summary.md"
    if summary.exists():
        summary.unlink()
    env = dict(os.environ)
    env.update(
        LYCHEE_JSON=str(report_path),
        LYCHEE_EXIT=str(exit_code),
        LINKS_BASE_REF=base_ref,
        LINKS_FAIL=fail,
        LINKS_FAIL_IF_EMPTY=fail_if_empty,
        GITHUB_STEP_SUMMARY=str(summary),
        PYTHONPATH=str(site),
        FAKE_DNS=json.dumps(dns or {}),
        FAKE_HOME=json.dumps(home or {}),
    )
    for name in list(env):
        if name.lower().endswith("_proxy"):
            del env[name]
    env.update(proxy or {})
    # Never write to a real runner's step outputs from a test.
    env.pop("GITHUB_OUTPUT", None)
    if output is not None:
        env["GITHUB_OUTPUT"] = str(output)
    if unset_base_ref:
        del env["LINKS_BASE_REF"]
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)], env=env, cwd=cwd or tmp_path,
        capture_output=True, text=True,
    )
    return proc, summary.read_text() if summary.exists() else ""


GH_503 = entry("https://github.com/Morrison-Lab/ai-config/blob/main/AGENTS.md", 503, 4)
DEAD_404 = entry("https://example.org/gone", 404, 7)


def test_untouched_503_with_an_empty_base_ref_is_a_warning(tmp_path):
    proc, summary = run(tmp_path, report({"./AGENTS.md": [GH_503]}))
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=AGENTS.md,line=4::[503]" in proc.stdout
    assert "::error" not in proc.stdout
    assert "1 demoted warning" in summary


STANFORD_TLS = entry(
    "https://web.stanford.edu/class/cs109/", None, 9,
    text="Network error: SSL certificate not trusted. Use --insecure if site is trusted",
)


@pytest.mark.parametrize("base_ref", ["", "all"])
def test_an_untrusted_certificate_warns_whatever_the_base_ref(tmp_path, base_ref):
    proc, summary = run(tmp_path, report({"README.md": [STANFORD_TLS]}), base_ref=base_ref)
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=README.md,line=9::https://web.stanford.edu/class/cs109/" in proc.stdout
    assert "not known dead" in proc.stdout
    assert "::error" not in proc.stdout
    assert "1 demoted warning" in summary


def test_a_cached_repeat_of_an_untrusted_certificate_warns(tmp_path):
    cached = entry("https://web.stanford.edu/class/cs109/", None, 3, text="Error (cached)")
    rep = report({"a.md": [STANFORD_TLS], "b.md": [cached]})
    proc, _ = run(tmp_path, rep)
    assert proc.returncode == 0, proc.stdout
    assert "::error" not in proc.stdout
    assert "2 demoted warning" in proc.stdout


def test_a_cached_5xx_is_not_described_as_an_untrusted_certificate(tmp_path):
    cached = entry("https://example.org/busy", 503, 3, text="Error (cached)")
    proc, _ = run(tmp_path, report({"b.md": [cached]}))
    assert proc.returncode == 0, proc.stdout
    assert "certificate" not in proc.stdout


def test_a_cached_error_with_no_untrusted_certificate_still_fails(tmp_path):
    cached = entry("https://example.org/gone", None, 3, text="Error (cached)")
    proc, _ = run(tmp_path, report({"b.md": [cached]}))
    assert proc.returncode == 1


def test_a_dead_link_still_fails_beside_an_untrusted_certificate(tmp_path):
    proc, _ = run(tmp_path, report({"README.md": [STANFORD_TLS, DEAD_404]}))
    assert proc.returncode == 1
    assert "::error file=README.md,line=7::[404] https://example.org/gone" in proc.stdout
    assert "::warning file=README.md,line=9::" in proc.stdout


def test_other_network_errors_are_not_mistaken_for_untrusted_certificates(tmp_path):
    e = entry("https://nowhere.invalid/", None, 2, text="Network error: dns error")
    proc, _ = run(tmp_path, report({"a.md": [e]}))
    assert proc.returncode == 1


def test_an_untrusted_certificate_in_the_timeout_map_still_fails(tmp_path):
    # Under 'all' every timeout blocks; the certificate rule is error_map only.
    proc, _ = run(tmp_path, report(timeouts={"a.md": [STANFORD_TLS]}), base_ref="all")
    assert proc.returncode == 1


def test_counts_are_written_as_step_outputs(tmp_path):
    out = tmp_path / "github_output"
    run(tmp_path, report({"README.md": [DEAD_404], "AGENTS.md": [GH_503]}), output=out)
    assert out.read_text() == "blocking=1\ndemoted=1\n"


def test_an_unset_base_ref_blocks_every_5xx(tmp_path):
    proc, _ = run(tmp_path, report({"AGENTS.md": [GH_503]}), unset_base_ref=True)
    assert proc.returncode == 1
    assert "::error file=AGENTS.md,line=4::[503]" in proc.stdout


def test_404_still_fails_alongside_a_demoted_503(tmp_path):
    proc, _ = run(tmp_path, report({"README.md": [DEAD_404], "AGENTS.md": [GH_503]}))
    assert proc.returncode == 1
    assert "::error file=README.md,line=7::[404] https://example.org/gone" in proc.stdout
    assert "::warning file=AGENTS.md,line=4::[503]" in proc.stdout


def test_network_error_without_a_code_still_fails(tmp_path):
    e = entry("https://nowhere.invalid/", None, 2, text="Network error: dns")
    proc, _ = run(tmp_path, report({"a.md": [e]}))
    assert proc.returncode == 1
    assert "::error file=a.md,line=2::https://nowhere.invalid/" in proc.stdout


def test_timeout_with_an_empty_base_ref_is_a_warning(tmp_path):
    proc, summary = run(tmp_path, report(timeouts={"a.md": [entry("https://slow.example/", None, 1)]}))
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=a.md,line=1::https://slow.example/" in proc.stdout
    assert "host did not answer" in proc.stdout
    assert "unreachable host" in summary


def test_timeout_blocks_under_all(tmp_path):
    rep = report(timeouts={"a.md": [entry("https://slow.example/", None, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="all")
    assert proc.returncode == 1


# lychee 0.24's wording, read from mds#862's link-checker log on 2026-11-20.
STANFORD_DOWN = entry(
    "https://web.stanford.edu/~boyd/cvxbook/", None, 5,
    text="Network error: Connection failed. Check network connectivity and firewall "
         "settings (error sending request for url (https://web.stanford.edu/~boyd/cvxbook/))",
)


def test_connection_failed_with_an_empty_base_ref_is_a_warning(tmp_path):
    proc, _ = run(tmp_path, report({"a.md": [STANFORD_DOWN]}))
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=a.md,line=5::https://web.stanford.edu/~boyd/cvxbook/" in proc.stdout


def test_connection_failed_blocks_under_all(tmp_path):
    proc, _ = run(tmp_path, report({"a.md": [STANFORD_DOWN]}), base_ref="all")
    assert proc.returncode == 1


def anchor(url):
    """The shape lychee 0.25.0 reports for an anchor it does not find."""
    return entry(url, None, 1, text="Cannot find fragment")


def test_an_anchor_in_a_quarto_file_is_left_to_check_quarto_links(tmp_path):
    rows = [anchor("file:///r/page.qmd#fig-1"), anchor("file:///r/a.Rmd#def-x")]
    proc, _ = run(tmp_path, report({"in.md": rows}))
    assert proc.returncode == 0, proc.stdout
    assert "0 blocking failure(s), 0 demoted" in proc.stdout
    assert "Not judged: 2 link(s) to an anchor in a Quarto file." in proc.stdout


@pytest.mark.parametrize("bad", [
    anchor("file:///r/other.md#nope"),
    anchor("https://live.example/page.qmd#nope"),
    entry("file:///r/page.qmd", None, 1, text="File not found. Check if file exists"),
])
def test_other_local_failures_still_fail(tmp_path, bad):
    proc, _ = run(tmp_path, report({"in.md": [bad]}))
    assert proc.returncode == 1, proc.stdout
    assert "Not judged" not in proc.stdout


# lychee 0.24.2's report of a host name that does not exist, 2026-12-28.
NO_SUCH_HOST = entry(
    "https://no-such-host.example/b", None, 2,
    text="Network error: Connection failed. Check network connectivity and firewall "
         "settings (error sending request for url (https://no-such-host.example/b))",
)


@pytest.mark.parametrize("error", ["EAI_NONAME", "EAI_NODATA"])
def test_a_host_name_that_does_not_exist_fails(tmp_path, error):
    dns = {"no-such-host.example": error}
    proc, _ = run(tmp_path, report({"a.md": [NO_SUCH_HOST]}), dns=dns)
    assert proc.returncode == 1, proc.stdout
    assert "::error file=a.md,line=2::https://no-such-host.example/b" in proc.stdout
    assert "(its host name, or the one it redirects to, does not exist)" in proc.stdout


def redirected(url, target):
    """The shape lychee 0.24.2 reports when a redirect's target fails."""
    e = network_error("Connection failed.", url)
    hops = [{"url": hop, "code": 301} for hop in ("https://live.example/r", target)]
    return {**e, "redirects": {"origin": url, "redirects": hops}}


def test_a_redirect_to_a_missing_host_fails(tmp_path):
    e = redirected("https://old.example/r", NO_SUCH_HOST["url"])
    dns = {"no-such-host.example": "EAI_NONAME"}
    proc, _ = run(tmp_path, report({"a.md": [e]}), dns=dns)
    assert proc.returncode == 1, proc.stdout
    assert "https://old.example/r" in proc.stdout
    assert "(its host name, or the one it redirects to, does not exist)" in proc.stdout


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "http_proxy", "ALL_PROXY"])
def test_a_runner_behind_a_proxy_does_not_judge_host_names(tmp_path, name):
    """The proxy resolves the name, so a failed lookup here proves nothing."""
    proc, _ = run(tmp_path, report({"a.md": [NO_SUCH_HOST]}),
                  dns={"no-such-host.example": "EAI_NONAME"},
                  proxy={name: "http://proxy.example:3128"})
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("error", ["EAI_AGAIN", "OSError"])
def test_a_lookup_that_fails_for_now_is_an_unreachable_host(tmp_path, error):
    dns = {"no-such-host.example": error}
    proc, _ = run(tmp_path, report({"a.md": [NO_SUCH_HOST]}), dns=dns)
    assert proc.returncode == 0, proc.stdout
    assert "host did not answer" in proc.stdout


def test_a_cached_repeat_of_a_missing_host_fails(tmp_path):
    cached = entry(NO_SUCH_HOST["url"], None, 3, text="Error (cached)")
    rep = report({"a.md": [NO_SUCH_HOST], "b.md": [cached]})
    proc, _ = run(tmp_path, rep, dns={"no-such-host.example": "EAI_NONAME"})
    assert proc.returncode == 1
    assert "::error file=b.md,line=3::" in proc.stdout
    assert proc.stdout.count("(its host name, or the one it redirects to, does not exist)") == 2


def test_a_name_is_looked_up_only_for_a_failed_connection(tmp_path):
    """A refused connection shows that the name resolved a moment ago."""
    rep = report({"a.md": [network_error("Connection refused - server may be down")]})
    proc, _ = run(tmp_path, rep, dns={"down.example": "EAI_NONAME"})
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("url", ["https://[bad/x", "mailto:x", "https://a..b/x"])
def test_an_address_with_no_usable_host_does_not_crash(tmp_path, url):
    proc, _ = run(tmp_path, report({"a.md": [network_error("Connection failed.", url)]}))
    assert proc.returncode == 0, proc.stdout + proc.stderr


# The first two are the wordings of psw runs 52218153142 and 52370931775 on
# 2026-12-28 (gha#3120); the rest are read from lychee 0.25.0's utils/reqwest.rs.
UNREACHABLE_WORDINGS = [
    "Connection refused - server may be down or port blocked",
    "Network unreachable. Check internet connection or VPN settings",
    "Connection refused. Server is not accepting connections (check if service is running)",
    "Connection reset by server. Server forcibly closed connection",
    "Connection broken. Server closed connection unexpectedly",
    "Connection closed unexpectedly. Server terminated early",
    "Connection closed before response completed",
    "Connection was closed unexpectedly",
    "HTTP connection channel closed unexpectedly",
    "Address not available. Check network interface configuration",
    "Request was canceled",
    "HTTP operation was canceled before completion",
    "No route to host. Check network routing or firewall configuration",
    "Request timed out. Try increasing timeout or check server status",
    "I/O error (HostUnreachable). Check network connectivity and server status",
    "I/O error (NetworkDown). Check network connectivity and server status",
    "I/O error (ConnectionReset). Check network connectivity and server status",
    "I/O error (ConnectionAborted). Check network connectivity and server status",
]


def network_error(wording, url="https://down.example/x", line=2):
    text = f"Network error: {wording} (error sending request for url ({url}))"
    return entry(url, None, line, text=text)


@pytest.mark.parametrize("wording", UNREACHABLE_WORDINGS)
def test_every_unreachable_wording_warns_off_the_diff_and_blocks_under_all(tmp_path, wording):
    rep = report({"a.md": [network_error(wording)]})
    proc, _ = run(tmp_path, rep)
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=a.md,line=2::https://down.example/x" in proc.stdout
    assert "host did not answer" in proc.stdout
    proc, _ = run(tmp_path, rep, base_ref="all")
    assert proc.returncode == 1, proc.stdout


@pytest.mark.parametrize("wording", [
    "DNS resolution failed. Check hostname and DNS settings",
    "DNS resolution failed - check hostname spelling",
    "TLS handshake failed. Check SSL/TLS configuration",
    "Too many redirects - check for redirect loops",
    "Invalid response data. Server sent malformed response",
    "I/O error (InvalidInput). Check network connectivity and server status",
    "Permission denied - check firewall or proxy settings",
])
def test_an_error_that_is_not_about_reaching_the_host_still_fails(tmp_path, wording):
    proc, _ = run(tmp_path, report({"a.md": [network_error(wording)]}))
    assert proc.returncode == 1, proc.stdout
    assert "::error file=a.md,line=2::" in proc.stdout


# The first is the wording of acc run 53283174699 on 2027-01-02 (gha#3460);
# the rest are read from lychee 0.25.0's utils/reqwest.rs.
BAD_CERTIFICATE_WORDINGS = [
    "SSL certificate error. Check certificate validity",
    "SSL certificate expired. Site needs to renew certificate",
    "SSL certificate hostname mismatch. Check URL spelling",
    "SSL certificate verification failed. Check certificate validity",
]


@pytest.mark.parametrize("wording", BAD_CERTIFICATE_WORDINGS)
@pytest.mark.parametrize("base_ref", ["", "all"])
def test_a_bad_certificate_fails_a_run_on_no_pull_request(tmp_path, wording, base_ref):
    proc, _ = run(tmp_path, report({"a.md": [network_error(wording)]}), base_ref=base_ref)
    assert proc.returncode == 1, proc.stdout
    assert "::error file=a.md,line=2::" in proc.stdout


@pytest.mark.parametrize("wording", BAD_CERTIFICATE_WORDINGS)
def test_a_bad_certificate_fails_only_the_change_that_adds_the_link(tmp_path, repo, wording):
    old = network_error(wording, "https://down.example/old", 2)
    new = network_error(wording, "https://down.example/new", 2)
    proc, _ = run(tmp_path, report({"old.md": [old]}), base_ref="main", cwd=repo)
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=old.md,line=2::" in proc.stdout
    assert "(the host sent a wrong or expired certificate, on a link this change" in proc.stdout
    proc, _ = run(tmp_path, report({"old.md": [old], "new.md": [new]}), base_ref="main", cwd=repo)
    assert proc.returncode == 1, proc.stdout
    assert "::error file=new.md,line=2::" in proc.stdout
    assert "::warning file=old.md,line=2::" in proc.stdout


def test_a_cached_repeat_of_a_bad_certificate_is_judged_the_same_way(tmp_path, repo):
    wording = BAD_CERTIFICATE_WORDINGS[0]
    found = {}
    for path, url in (("old.md", "https://down.example/old"), ("new.md", "https://down.example/new")):
        found[path] = [network_error(wording, url, 2), entry(url, None, 2, text="Error (cached)")]
    proc, _ = run(tmp_path, report({"old.md": found["old.md"]}), base_ref="main", cwd=repo)
    assert proc.returncode == 0, proc.stdout
    assert proc.stdout.count("wrong or expired certificate") == 2, proc.stdout
    proc, _ = run(tmp_path, report(found), base_ref="main", cwd=repo)
    assert proc.returncode == 1, proc.stdout
    assert proc.stdout.count("::error file=new.md") == 2, proc.stdout


def test_a_cached_repeat_on_an_old_line_names_the_certificate_that_an_added_line_reports(tmp_path, repo):
    url = "https://down.example/new"
    found = {
        "new.md": [network_error(BAD_CERTIFICATE_WORDINGS[0], url, 2)],
        "old.md": [entry(url, None, 2, text="Error (cached)")],
    }
    proc, _ = run(tmp_path, report(found), base_ref="main", cwd=repo)
    assert proc.returncode == 1, proc.stdout
    assert "::error file=new.md,line=2::" in proc.stdout
    assert "::warning file=old.md,line=2::" in proc.stdout
    assert proc.stdout.count("the host sent a wrong or expired certificate") == 1, proc.stdout


def test_an_unreachable_wording_inside_the_address_does_not_count(tmp_path):
    e = network_error("DNS resolution failed. Check hostname and DNS settings",
                      url="https://nowhere.invalid/?q=Network error: Connection refused")
    proc, _ = run(tmp_path, report({"a.md": [e]}))
    assert proc.returncode == 1, proc.stdout


def test_a_cached_repeat_of_an_unreachable_host_warns(tmp_path):
    cached = entry(STANFORD_DOWN["url"], None, 3, text="Error (cached)")
    proc, _ = run(tmp_path, report({"a.md": [STANFORD_DOWN], "b.md": [cached]}))
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=b.md,line=3::" in proc.stdout


def test_a_cached_repeat_of_a_timeout_warns(tmp_path):
    slow = entry("https://slow.example/", None, 1)
    cached = entry("https://slow.example/", None, 4, text="Error (cached)")
    proc, _ = run(tmp_path, report({"b.md": [cached]}, timeouts={"a.md": [slow]}))
    assert proc.returncode == 0, proc.stdout


def test_connection_failed_with_a_status_code_is_not_an_unreachable_host(tmp_path):
    e = entry("https://example.org/x", 404, 2, text="Network error: Connection failed, then 404")
    proc, _ = run(tmp_path, report({"a.md": [e]}))
    assert proc.returncode == 1


def test_all_makes_every_5xx_block(tmp_path):
    proc, _ = run(tmp_path, report({"AGENTS.md": [GH_503]}), base_ref="all")
    assert proc.returncode == 1
    assert "::error file=AGENTS.md,line=4::[503]" in proc.stdout


def test_fail_false_never_fails_but_still_reports(tmp_path):
    proc, _ = run(tmp_path, report({"README.md": [DEAD_404]}), fail="false")
    assert proc.returncode == 0
    assert "::error file=README.md" in proc.stdout


def test_clean_run_passes(tmp_path):
    proc, summary = run(tmp_path, report(), exit_code=0)
    assert proc.returncode == 0
    assert "0 blocking failure(s), 0 demoted" in summary


def test_lychee_tool_error_fails(tmp_path):
    proc, _ = run(tmp_path, report(), exit_code=1)
    assert proc.returncode == 1
    assert "tool or configuration error" in proc.stdout


def test_failures_with_an_empty_report_are_not_called_clean(tmp_path):
    proc, _ = run(tmp_path, report(), exit_code=2)
    assert proc.returncode == 2
    assert "refusing to call the run clean" in proc.stdout


def test_listed_failures_with_a_clean_exit_are_unusable(tmp_path):
    proc, _ = run(tmp_path, report({"README.md": [DEAD_404]}), exit_code=0)
    assert proc.returncode == 2


def test_a_demoted_5xx_does_not_hide_an_unlisted_failure(tmp_path):
    rep = report({"AGENTS.md": [GH_503]})
    rep["errors"] = 2  # lychee counted a failure the map does not list
    proc, _ = run(tmp_path, rep)
    assert proc.returncode == 2
    assert "counts 2 error(s) and timeout(s) but lists 1" in proc.stdout


@pytest.mark.parametrize("key", ["errors", "timeouts", "total"])
def test_missing_counts_are_unusable(tmp_path, key):
    rep = report({"AGENTS.md": [GH_503]})
    del rep[key]
    proc, _ = run(tmp_path, rep)
    assert proc.returncode == 2
    assert f"'{key}' count is missing" in proc.stdout


def test_missing_total_is_not_a_pass_under_fail_if_empty(tmp_path):
    rep = report()
    rep["total"] = None
    proc, _ = run(tmp_path, rep, exit_code=0, fail_if_empty="true")
    assert proc.returncode == 2


def test_unreadable_report_is_an_error(tmp_path):
    proc, _ = run(tmp_path, "| Status | Count |\n", exit_code=2)
    assert proc.returncode == 2
    assert "Remove any --format, --output, or --preprocess" in proc.stdout


def test_fail_if_empty(tmp_path):
    proc, _ = run(tmp_path, report(total=0), exit_code=0, fail_if_empty="true")
    assert proc.returncode == 1
    proc, _ = run(tmp_path, report(total=0), exit_code=0)
    assert proc.returncode == 0


def test_annotation_data_is_escaped(tmp_path):
    e = entry("https://x.example/a%0Ab", 404, 1, text="bad\nline")
    proc, _ = run(tmp_path, report({"a.md": [e]}))
    assert "a%250Ab" in proc.stdout and "bad%0Aline" in proc.stdout


# ---------------------------------------------------------------- diff scope


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")  # phi-allow
    git(root, "config", "user.name", "t")
    (root / "old.md").write_text("one\ntwo https://down.example/old\n")
    (root / "new.md").write_text("first\n")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    git(root, "switch", "-q", "-c", "pr")
    (root / "new.md").write_text("first\nsecond https://down.example/new\n")
    git(root, "commit", "-qam", "pr")
    return root


def scoped_report(old_key="./old.md", new_key="./new.md"):
    return report({
        old_key: [entry("https://down.example/old", 503, 2)],
        new_key: [entry("https://down.example/new", 502, 2)],
    })


def test_5xx_on_an_added_line_blocks_and_an_untouched_one_warns(tmp_path, repo):
    proc, _ = run(tmp_path, scoped_report(), base_ref="main", cwd=repo)
    assert proc.returncode == 1
    assert "::error file=new.md,line=2::[502]" in proc.stdout
    assert "::warning file=old.md,line=2::[503]" in proc.stdout


def test_an_absolute_report_key_is_matched_against_the_diff(tmp_path, repo):
    rep = scoped_report(str(repo / "old.md"), str(repo / "new.md"))
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1
    warnings = [l for l in proc.stdout.splitlines() if l.startswith("::warning")]
    errors = [l for l in proc.stdout.splitlines() if l.startswith("::error")]
    assert len(warnings) == 1 and "file=old.md,line=2::[503]" in warnings[0]
    assert len(errors) == 1 and "new.md,line=2::[502]" in errors[0]


def test_a_key_relative_to_a_subdirectory_is_matched(tmp_path, repo):
    sub = repo / "docs"
    sub.mkdir()
    (sub / "page.md").write_text("x https://down.example/page\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "page")
    added = report({"page.md": [entry("https://down.example/page", 503, 1)]})
    proc, summary = run(tmp_path, added, base_ref="main", cwd=sub)
    assert proc.returncode == 1, proc.stdout  # docs/page.md line 1 is added
    # The annotation and the summary name the file from the repository root.
    assert "::error file=docs/page.md,line=1::[503]" in proc.stdout
    assert "- `docs/page.md`: [503]" in summary
    untouched = report({"../old.md": [entry("https://down.example/old", 503, 2)]})
    proc, summary = run(tmp_path, untouched, base_ref="main", cwd=sub)
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=old.md,line=2::[503]" in proc.stdout
    assert "- `old.md`: [503]" in summary


@pytest.mark.parametrize("key, shown", [
    ("https://example.org/page.md", "https%3A//example.org/page.md"),
    ("stdin", "stdin"),
    ("/elsewhere/a.md", "/elsewhere/a.md"),  # outside the repository
])
def test_a_report_key_that_is_not_a_repo_file_is_kept_as_given(tmp_path, repo, key, shown):
    sub = repo / "docs"
    sub.mkdir()
    rep = report({key: [entry("https://example.org/gone", 404, 3)]})
    proc, summary = run(tmp_path, rep, base_ref="all", cwd=sub)
    assert proc.returncode == 1, proc.stdout
    assert f"::error file={shown},line=3::[404]" in proc.stdout
    assert f"- `{key}`: [404]" in summary


def test_file_property_and_summary_survive_awkward_names(tmp_path):
    rep = report({"a,b:c`d.md": [entry("https://example.org/gone", 404, 1)]})
    proc, summary = run(tmp_path, rep, base_ref="all")  # tmp_path is no git repo
    assert proc.returncode == 1, proc.stdout
    assert "::error file=a%2Cb%3Ac`d.md,line=1::[404]" in proc.stdout
    assert "- ``a,b:c`d.md``: [404]" in summary


def test_percent_in_a_file_name_is_escaped(tmp_path):
    rep = report({"100%.md": [entry("https://example.org/gone", 404, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="all")
    assert "::error file=100%25.md,line=1::[404]" in proc.stdout


@pytest.mark.parametrize("name, span", [
    (" a.md ", "`  a.md  `"),
    ("`a.md", "`` `a.md ``"),
    ("a.md", "`a.md`"),
])
def test_summary_code_span_keeps_the_name_intact(tmp_path, name, span):
    rep = report({name: [entry("https://example.org/gone", 404, 1)]})
    _, summary = run(tmp_path, rep, base_ref="all")
    assert f"- {span}: [404]" in summary


@pytest.mark.parametrize("key", ["untracked.md", "/elsewhere/a.md"])
def test_a_5xx_in_a_file_git_does_not_know_blocks(tmp_path, repo, key):
    (repo / "untracked.md").write_text("x\n")
    rep = report({key: [entry("https://down.example/u", 503, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1, proc.stdout


def test_unreachable_host_on_an_added_line_blocks_and_an_untouched_one_warns(tmp_path, repo):
    down = "Network error: Connection failed. Check network connectivity"
    rep = report(
        {"./old.md": [entry("https://down.example/old", None, 2, text=down)]},
        timeouts={"./new.md": [entry("https://down.example/new", None, 2)]},
    )
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1
    assert "::error file=new.md,line=2::https://down.example/new" in proc.stdout
    assert "::warning file=old.md,line=2::https://down.example/old" in proc.stdout


def test_a_refused_connection_on_an_added_line_blocks_and_an_untouched_one_warns(tmp_path, repo):
    refused = UNREACHABLE_WORDINGS[0]
    rep = report({
        "./old.md": [network_error(refused, "https://down.example/old")],
        "./new.md": [network_error(refused, "https://down.example/new")],
    })
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1
    assert "::error file=new.md,line=2::https://down.example/new" in proc.stdout
    assert "::warning file=old.md,line=2::https://down.example/old" in proc.stdout


DOWN_HOME = {"https://down.example/": 404}


def test_a_404_from_a_site_that_is_down_warns_only_on_an_untouched_line(tmp_path, repo):
    """gha#3201: link.springer.com answered 404 for every address, its home page included."""
    rep = report({
        "./old.md": [entry("https://down.example/old", 404, 2)],
        "./new.md": [entry("https://down.example/new", 404, 2)],
    })
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo, home=DOWN_HOME)
    assert proc.returncode == 1
    assert "::error file=new.md,line=2::[404] https://down.example/new" in proc.stdout
    assert "::warning file=old.md,line=2::[404] https://down.example/old" in proc.stdout
    assert "(host is down, its home page is a 404 too, on a link" in proc.stdout
    assert proc.stdout.count("asked for") == 1


@pytest.mark.parametrize("answer", [200, 403, 500, "OSError"])
def test_a_404_fails_when_the_home_page_is_not_a_404(tmp_path, answer):
    rep = report({"a.md": [entry("https://down.example/old", 404, 2)]})
    proc, _ = run(tmp_path, rep, home={"https://down.example/": answer})
    assert proc.returncode == 1, proc.stdout


def test_a_cached_404_from_a_site_that_is_down_warns(tmp_path):
    rep = report({"a.md": [entry("https://down.example/old", 404, 2, text="Error (cached)")]})
    proc, _ = run(tmp_path, rep, home=DOWN_HOME)
    assert proc.returncode == 0, proc.stdout


def test_a_redirect_is_judged_by_the_site_it_leads_to(tmp_path):
    hops = [{"url": "https://down.example/chapter", "code": 302}]
    e = {**entry("https://doi.example/10.1", 404, 2),
         "redirects": {"origin": "https://doi.example/10.1", "redirects": hops}}
    proc, _ = run(tmp_path, report({"a.md": [e]}), home=DOWN_HOME)
    assert proc.returncode == 0, proc.stdout


@pytest.mark.parametrize("url", ["https://down.example/", "https://down.example"])
def test_a_link_to_a_missing_home_page_fails(tmp_path, url):
    proc, _ = run(tmp_path, report({"a.md": [entry(url, 404, 2)]}), home=DOWN_HOME)
    assert proc.returncode == 1, proc.stdout


@pytest.mark.parametrize("url", ["https://[bad/x", "mailto:x", "file:///a/b"])
def test_a_404_with_no_usable_host_does_not_crash(tmp_path, url):
    proc, _ = run(tmp_path, report({"a.md": [entry(url, 404, 2)]}))
    assert proc.returncode == 1
    assert "Traceback" not in proc.stderr


def test_all_makes_a_404_from_a_site_that_is_down_block(tmp_path):
    rep = report({"a.md": [entry("https://down.example/old", 404, 2)]})
    proc, _ = run(tmp_path, rep, base_ref="all", home=DOWN_HOME)
    assert proc.returncode == 1


def test_5xx_on_an_unchanged_line_of_a_changed_file_warns(tmp_path, repo):
    rep = report({"new.md": [entry("https://down.example/first", 503, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 0, proc.stdout


def moved(repo, line):
    """Commit a new file whose first line is ``line``."""
    (repo / "data.yml").write_text(line + "\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "move")


def test_5xx_on_a_moved_link_warns(tmp_path, repo):
    """gha#2993: psc#255 moved a list into a data file while its publisher was down."""
    moved(repo, "url: https://down.example/old")
    rep = report({"data.yml": [entry("https://down.example/old", 503, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 0, proc.stdout
    assert "::warning file=data.yml,line=1::[503]" in proc.stdout


@pytest.mark.parametrize("tail", [".pdf", "er", "/page", "?q=1", "#top"])
def test_a_longer_link_in_the_base_does_not_hide_a_new_one(tmp_path, repo, tail):
    git(repo, "switch", "-q", "main")
    (repo / "long.md").write_text(f"https://down.example/x{tail}\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "longer")
    git(repo, "switch", "-qc", "pr2")
    moved(repo, "url: https://down.example/x")
    rep = report({"data.yml": [entry("https://down.example/x", 503, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1, proc.stdout


def test_a_dead_moved_link_still_fails(tmp_path, repo):
    moved(repo, "url: https://down.example/old")
    rep = report({"data.yml": [entry("https://down.example/old", 404, 1)]})
    proc, _ = run(tmp_path, rep, base_ref="main", cwd=repo)
    assert proc.returncode == 1


def test_unresolvable_base_ref_falls_back_to_every_5xx_blocking(tmp_path, repo):
    proc, _ = run(tmp_path, scoped_report(), base_ref="no-such-ref", cwd=repo)
    assert proc.returncode == 1
    assert "cannot diff against base-ref 'no-such-ref'" in proc.stdout
    assert "::error file=old.md,line=2::[503]" in proc.stdout


def test_action_and_workflow_wire_the_base_ref_input():
    root = SCRIPT.parents[1]
    action = (root / "check-links" / "action.yml").read_text()
    workflow = (root / ".github" / "workflows" / "check-links.yml").read_text()
    # Direct callers keep lychee's blocking behaviour; only the workflow opts in.
    block = action.split("  base-ref:\n", 1)[1].split("\nruns:", 1)[0]
    assert "default: 'all'" in block
    assert "LINKS_BASE_REF: ${{ inputs.base-ref }}" in action
    # lychee-action only installs lychee: its output could run a command (gha#2939).
    installer = action.split("uses: lycheeverse/lychee-action@", 1)[1].split("\n    - ", 1)[0]
    assert "args: --version\n" in installer and "fail: false\n" in installer
    assert "base-ref: ${{" in workflow and "fetch-depth: 2" in workflow
