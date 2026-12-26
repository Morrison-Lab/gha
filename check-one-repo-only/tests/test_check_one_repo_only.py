"""Unit tests for check-one-repo-only.

Covers the skip, the download and its retries, the arguments passed to the
rule script, the exit codes, and the defaults the action, the reusable
workflow and the script must agree on.  The rules are tested in ai-config.

The script's name has hyphens, so load it by path.
"""

import http.client
import importlib.util
import io
import urllib.error
from pathlib import Path

import pytest
import yaml

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("check_one_repo_only", _DIR / "check-one-repo-only.py")
assert _spec is not None and _spec.loader is not None
cor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cor)

# Stands in for ai-config's rule script: fails when it is asked to.
RULES = b"""import os, sys
def main():
    print(sys.argv[1:], os.environ.get("PR_BODY_TOKEN"))
    return "--fail" in sys.argv
sys.exit(main())
"""


@pytest.fixture
def run(monkeypatch):
    """Run main() with the given settings and a stand-in for the download."""
    asked = []
    for name in ("BASE_REF", "PATHS_IGNORE", "FAIL"):
        monkeypatch.delenv(f"COR_{name}", raising=False)
    monkeypatch.setattr(cor.time, "sleep", lambda seconds: None)

    def go(failures=0, error=urllib.error.URLError("no route"), rules=RULES, **settings):
        def urlopen(url, timeout):
            asked.append(url)
            if len(asked) <= failures:
                raise error
            return io.BytesIO(rules)
        monkeypatch.setattr(cor.urllib.request, "urlopen", urlopen)
        for name, value in settings.items():
            monkeypatch.setenv(f"COR_{name}", value)
        return cor.main(), asked
    return go


def test_no_base_skips_without_a_download(run, capsys):
    assert run() == (0, [])
    assert "Skipped" in capsys.readouterr().out


def test_blocks_by_default(run, capfd):
    code, asked = run(BASE_REF="HEAD^1")
    assert code == 1
    assert asked == [cor.RULES_URL]
    assert "['--base', 'HEAD^1', '--fail']" in capfd.readouterr().out


def test_fail_false_passes_the_choice_on(run, capfd):
    code, _ = run(BASE_REF="HEAD^1", FAIL="false")
    assert code == 0
    assert "--fail" not in capfd.readouterr().out


def test_paths_ignore_becomes_patterns(run, capfd):
    run(BASE_REF="HEAD^1", PATHS_IGNORE="old, tools/*.py")
    out = capfd.readouterr().out
    assert out.count("--ignore=") == 3  # "old" also covers what is in it
    # The rules print their arguments with repr, which doubles a backslash.
    patterns = [cor.diffscope.glob_to_regex(glob).pattern for glob in ("old", "old/**", "tools/*.py")]
    assert all(pattern.replace("\\", "\\\\") in out for pattern in patterns)


def test_the_rules_see_no_token(run, capfd, monkeypatch):
    monkeypatch.setenv("PR_BODY_TOKEN", "secret")
    run(BASE_REF="HEAD^1")
    assert "None" in capfd.readouterr().out


def test_a_missing_file_is_not_retried(run):
    gone = urllib.error.HTTPError(cor.RULES_URL, 404, "Not Found", None, None)
    code, asked = run(failures=1, error=gone, BASE_REF="HEAD^1")
    assert (code, len(asked)) == (1, 1)


def test_an_empty_file_is_not_a_pass(run, capsys):
    code, _ = run(rules=b"", BASE_REF="HEAD^1")
    assert code == 1
    assert "nothing was checked" in capsys.readouterr().out


@pytest.mark.parametrize("error", [urllib.error.URLError("no route"),
                                   ConnectionResetError(), http.client.IncompleteRead(b"")])
def test_a_dropped_download_is_retried(run, error):
    code, asked = run(failures=cor.ATTEMPTS - 1, error=error, BASE_REF="HEAD^1", FAIL="false")
    assert code == 0
    assert len(asked) == cor.ATTEMPTS


def test_a_failed_download_fails_even_when_warn_only(run, capsys):
    code, _ = run(failures=cor.ATTEMPTS, BASE_REF="HEAD^1", FAIL="false")
    assert code == 1
    assert "nothing was checked" in capsys.readouterr().out


def test_defaults_agree():
    action = yaml.safe_load((_DIR / "action.yml").read_text(encoding="utf-8"))["inputs"]
    workflow = yaml.safe_load(
        (_DIR.parent / ".github/workflows/check-one-repo-only.yml").read_text(encoding="utf-8"))
    inputs = workflow[True]["workflow_call"]["inputs"]
    assert action["paths-ignore"]["default"] == inputs["paths-ignore"]["default"] == ""
    assert action["fail"]["default"] == str(inputs["fail"]["default"]).lower() == str(cor._DEFAULT_FAIL).lower()
