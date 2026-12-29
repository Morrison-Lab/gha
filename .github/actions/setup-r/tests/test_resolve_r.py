"""Tests of the choice between r-lib's setup-r and Posit's packages (gha#3169)."""

import io
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import resolve_r  # noqa: E402

# Out of order on purpose: 4.10 is newer than 4.9.
VERSIONS = ["next", "devel", "4.9.1", "4.10.0", "4.9.0", "4.8.2", "3.6.3", "3.6.2"]
NOBLE = 'PRETTY_NAME="Ubuntu 24.04.4 LTS"\nID=ubuntu\nVERSION_ID="24.04"\n'


@pytest.mark.parametrize("wanted, version", [
    ("release", "4.10.0"), ("latest", "4.10.0"), ("4", "4.10.0"), ("4.x.x", "4.10.0"),
    ("devel", "devel"), ("next", "next"),
    ("4.9.0", "4.9.0"), ("4.9", "4.9.1"), ("4.9.x", "4.9.1"), ("3", "3.6.3"),
    ("oldrel", "4.9.1"), ("oldrel/1", "4.9.1"), ("oldrel-2", "4.8.2"),
    ("oldrel/9", None), ("4.1", None), ("4.9.7", None), ("renv", None),
])
def test_pick_reads_the_version_as_setup_r_does(wanted, version):
    assert resolve_r.pick(wanted, VERSIONS) == version


def test_pick_finds_nothing_in_an_empty_list():
    assert resolve_r.pick("release", []) is None


def test_the_package_address_names_the_system():
    system = resolve_r.read_os_release(NOBLE)
    assert resolve_r.package_url("4.10.0", system, "arm64") == (
        "https://cdn.posit.co/r/ubuntu-2404/pkgs/r-4.10.0_1_arm64.deb")
    assert resolve_r.package_url("4.10.0", {"ID": "debian", "VERSION_ID": "13"}, "amd64") is None


def replies(*results):
    """An opener that gives each result in turn, and counts the calls."""
    queue = list(results)

    def opener(_url, timeout):
        assert timeout
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return io.BytesIO(b"{}")
    opener.left = queue
    return opener


def http(code):
    """An HTTP error reply."""
    return urllib.error.HTTPError("u", code, "", None, None)


@pytest.mark.parametrize("results, answers", [
    ([None], True),
    ([http(404)], True),
    ([http(502), None], True),
    ([http(502), http(429), TimeoutError()], False),
    ([urllib.error.URLError("refused")] * 3, False),
])
def test_only_a_silent_service_counts_as_down(results, answers):
    opener = replies(*results)
    waited = []
    assert resolve_r.service_answers("u", opener=opener, sleep=waited.append) is answers
    assert not opener.left
    assert waited == list(resolve_r.WAITS[:len(results) - 1])


def run_main(monkeypatch, capsys, wanted, up, posit):
    """What main prints when the service is up or down and Posit replies `posit`."""
    monkeypatch.setenv("R_VERSION", wanted)
    monkeypatch.setattr(resolve_r, "service_answers", lambda _url: up)
    monkeypatch.setattr(resolve_r.urllib.request, "urlopen", replies(posit))
    monkeypatch.setattr(resolve_r, "read_os_release", lambda _text: {"ID": "ubuntu", "VERSION_ID": "24.04"})
    monkeypatch.setattr(resolve_r.json, "load", lambda _reply: {"r_versions": VERSIONS})
    resolve_r.main()
    return capsys.readouterr().out.splitlines()


def test_main_keeps_the_usual_route_while_the_service_answers(monkeypatch, capsys):
    assert run_main(monkeypatch, capsys, "release", True, None) == ["route=r-lib"]


def test_main_takes_posits_package_when_it_does_not(monkeypatch, capsys):
    lines = run_main(monkeypatch, capsys, "4.9", False, None)
    assert lines[:2] == ["route=direct", "version=4.9.1"]
    assert lines[2].startswith("url=https://cdn.posit.co/r/ubuntu-2404/pkgs/r-4.9.1_1_")


@pytest.mark.parametrize("wanted, posit", [("renv", None), ("release", TimeoutError())])
def test_main_leaves_the_error_to_setup_r_when_no_source_is_left(monkeypatch, capsys, wanted, posit):
    assert run_main(monkeypatch, capsys, wanted, False, posit) == ["route=r-lib"]
