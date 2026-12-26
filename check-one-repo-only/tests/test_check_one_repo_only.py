"""Unit tests for check-one-repo-only.

Covers the skip, the download and its retries, the arguments passed to the
rule script, the exit codes, and the defaults the action, the reusable
workflow and the script must agree on.  The rules are tested in ai-config.

The script's name has hyphens, so load it by path.
"""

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
RULES = b"import sys\nprint(sys.argv[1:])\nsys.exit('--fail' in sys.argv)\n"


@pytest.fixture
def run(monkeypatch):
    """Run main() with the given settings and a stand-in for the download."""
    asked = []
    for name in ("BASE_REF", "AI_CONFIG_REF", "FAIL"):
        monkeypatch.delenv(f"COR_{name}", raising=False)
    monkeypatch.setattr(cor.time, "sleep", lambda seconds: None)

    def go(failures=0, **settings):
        def urlopen(url, timeout):
            asked.append(url)
            if len(asked) <= failures:
                raise urllib.error.URLError("no route")
            return io.BytesIO(RULES)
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
    assert asked == [cor.RULES_URL.format(ref="main")]
    assert "['--base', 'HEAD^1', '--fail']" in capfd.readouterr().out


def test_fail_false_passes_the_choice_on(run, capfd):
    code, _ = run(BASE_REF="HEAD^1", FAIL="false")
    assert code == 0
    assert "--fail" not in capfd.readouterr().out


def test_the_ref_picks_the_rules(run):
    _, asked = run(BASE_REF="HEAD^1", AI_CONFIG_REF="v2")
    assert "/ai-config/v2/scripts/" in asked[0]


def test_a_dropped_download_is_retried(run):
    code, asked = run(failures=cor.ATTEMPTS - 1, BASE_REF="HEAD^1", FAIL="false")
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
    assert action["ai-config-ref"]["default"] == inputs["ai-config-ref"]["default"] == cor._DEFAULT_REF
    assert action["fail"]["default"] == str(inputs["fail"]["default"]).lower() == str(cor._DEFAULT_FAIL).lower()
