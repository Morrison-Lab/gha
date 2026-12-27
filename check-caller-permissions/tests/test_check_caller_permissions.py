"""Unit tests for check-caller-permissions.

Covers the motivating case (a caller lacking ``actions: read``, lds#1468),
the passes that must stay passes (a sufficient grant, a wider grant, the
workflow-level block, a narrower-than-required ``none``), the calls reported
as unchecked rather than clean, the non-calls (local refs, other owners),
that an unreadable callee or caller fails closed, and that a failed download
is retried only when trying again can help (gha#2858), and that one archive
serves every call at one ref (gha#2935). Also covers the workflow list of a
report-main-failure caller (gha#3047).

The script's name has a hyphen, so load it by path.
"""

import http.client
import importlib.util
import io
import tarfile
import urllib.error
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_caller_permissions", _DIR / "check-caller-permissions.py"
)
assert _spec is not None and _spec.loader is not None
ccp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ccp)

CALLEE = """\
on:
  workflow_call:
jobs:
  cleanup:
    permissions:
      contents: write
      pull-requests: read
      actions: read
    runs-on: ubuntu-latest
    steps: []
"""


def caller(perms: str = "", top: str = "", uses: str = "Morrison-Lab/gha/.github/workflows/c.yml@v3") -> str:
    return f"""\
on: push
{top}jobs:
  cleanup:
{perms}    uses: {uses}
"""


@pytest.fixture
def tree(tmp_path):
    """A gha checkout holding c.yml, and a workflows dir for the caller."""
    gha = tmp_path / "gha" / ".github" / "workflows"
    gha.mkdir(parents=True)
    (gha / "c.yml").write_text(CALLEE)
    wf = tmp_path / "wf"
    wf.mkdir()
    return tmp_path / "gha", wf


def run(tree, text, name="caller.yml"):
    gha, wf = tree
    (wf / name).write_text(text)
    return [kind for p in sorted(wf.iterdir()) for kind, _ in ccp.check_workflow(p, str(gha))]


FULL = "    permissions:\n      contents: write\n      pull-requests: read\n      actions: read\n"


def test_missing_actions_read_is_flagged(tree):
    perms = "    permissions:\n      contents: write\n      pull-requests: read\n"
    assert run(tree, caller(perms)) == ["missing"]


def test_message_names_the_missing_grant(tree):
    gha, wf = tree
    (wf / "caller.yml").write_text(caller("    permissions:\n      contents: write\n      pull-requests: read\n"))
    (_, line), = ccp.check_workflow(wf / "caller.yml", str(gha))
    assert "actions: read" in line and "c.yml@v3" in line


def test_full_grant_passes(tree):
    assert run(tree, caller(FULL)) == ["ok"]


def test_wider_grant_passes(tree):
    perms = FULL.replace("pull-requests: read", "pull-requests: write")
    assert run(tree, caller(perms)) == ["ok"]


def test_read_where_write_is_needed_is_flagged(tree):
    perms = FULL.replace("contents: write", "contents: read")
    assert run(tree, caller(perms)) == ["missing"]


def test_workflow_level_block_is_the_grant(tree):
    top = "permissions:\n  contents: write\n  pull-requests: read\n  actions: read\n"
    assert run(tree, caller(top=top)) == ["ok"]


def test_job_block_overrides_workflow_block(tree):
    top = "permissions:\n  contents: write\n  pull-requests: read\n  actions: read\n"
    assert run(tree, caller("    permissions:\n      contents: read\n", top=top)) == ["missing"]


def test_no_block_anywhere_is_unchecked_not_clean(tree):
    assert run(tree, caller()) == ["unchecked"]


def test_callee_job_without_block_is_unchecked(tree):
    gha, _ = tree
    (gha / ".github" / "workflows" / "c.yml").write_text(CALLEE.replace(
        "    permissions:\n      contents: write\n      pull-requests: read\n      actions: read\n", ""))
    assert run(tree, caller(FULL)) == ["unchecked"]


def test_callee_workflow_level_block_counts(tree):
    gha, _ = tree
    (gha / ".github" / "workflows" / "c.yml").write_text(
        "on:\n  workflow_call:\npermissions:\n  actions: read\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps: []\n")
    assert run(tree, caller("    permissions:\n      contents: read\n")) == ["missing"]


def test_union_across_callee_jobs(tree):
    gha, _ = tree
    (gha / ".github" / "workflows" / "c.yml").write_text(
        "on:\n  workflow_call:\njobs:\n"
        "  a:\n    permissions:\n      actions: read\n    runs-on: x\n    steps: []\n"
        "  b:\n    permissions:\n      contents: write\n    runs-on: x\n    steps: []\n")
    assert run(tree, caller("    permissions:\n      actions: read\n")) == ["missing"]


def test_local_and_foreign_calls_are_not_examined(tree):
    assert run(tree, caller(uses="./.github/workflows/c.yml")) == []
    assert run(tree, caller(uses="someone/else/.github/workflows/c.yml@v3"), "b.yml") == []


def test_job_without_uses_is_not_examined(tree):
    assert run(tree, "on: push\njobs:\n  j:\n    runs-on: x\n    steps: []\n") == []


def test_unparsable_caller_raises(tree):
    gha, wf = tree
    (wf / "caller.yml").write_text("jobs: [unclosed\n")
    with pytest.raises(ccp.Unparsable):
        list(ccp.check_workflow(wf / "caller.yml", str(gha)))


def test_non_reusable_callee_raises(tree):
    gha, wf = tree
    (gha / ".github" / "workflows" / "c.yml").write_text("on: push\njobs:\n  j:\n    runs-on: x\n    steps: []\n")
    with pytest.raises(ccp.Unparsable):
        run(tree, caller(FULL))


def _main(monkeypatch, tree, text, **env):
    gha, wf = tree
    (wf / "caller.yml").write_text(text)
    monkeypatch.setenv("CCP_WORKFLOWS_DIR", str(wf))
    monkeypatch.setenv("CCP_GHA_DIR", str(gha))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return ccp.main()


BAD = caller("    permissions:\n      contents: write\n")


def test_main_blocks_by_default(monkeypatch, tree):
    assert _main(monkeypatch, tree, BAD) == 1


def test_main_warn_only_when_fail_false(monkeypatch, tree):
    assert _main(monkeypatch, tree, BAD, CCP_FAIL="false") == 0


def test_main_passes_a_good_caller(monkeypatch, tree):
    assert _main(monkeypatch, tree, caller(FULL)) == 0


def test_override_warns_and_every_call_names_its_source(monkeypatch, tree, capsys):
    assert _main(monkeypatch, tree, caller(FULL)) == 0
    out = capsys.readouterr().out
    assert "::warning::CCP_GHA_DIR=" in out
    assert "ignoring the pinned ref v3" in out


def test_source_label_names_the_pinned_ref_when_fetching():
    assert ccp.source_label("v3", None) == "gha at v3"


@pytest.mark.parametrize("runs_on, want", [
    ("ubuntu-latest", []),
    ("ubuntu-24.04-arm", []),
    (["macos-15"], []),
    ("macos-latest-xlarge", []),
    ("windows-11-arm", []),
    ("private-runner", ["private-runner"]),
    ("macos-mini", ["macos-mini"]),
    (["self-hosted", "linux"], ["self-hosted", "linux"]),
    ({"group": "big", "labels": "self-hosted"}, ["self-hosted"]),
    ({"group": "big"}, []),
    ("${{ vars.CI_RUNNER || 'ubuntu-latest' }}", ["vars.CI_RUNNER"]),
    ("${{ vars.CI_RUNNER_HEAVY || 'ubuntu-latest' }}", ["vars.CI_RUNNER_HEAVY"]),
    ("${{ (github.event.repository.private && vars.CI_RUNNER) || 'ubuntu-latest' }}", []),
    ("${{ fromJSON('[\"self-hosted\"]') }}", ["self-hosted"]),
    ("${{ matrix.os }}", []),
    ("${{ inputs.runs-on }}", []),
    (None, []),
])
def test_self_hosted(runs_on, want):
    assert ccp.self_hosted(runs_on) == want


# The caller Morrison-Lab/ai-config#4744 reports: copied from a private repository.
COPIED = caller(FULL) + "    with:\n      runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}\n"


@pytest.mark.parametrize("public, fail, want", [
    ("true", "true", 1), ("true", "false", 0), ("false", "true", 0), ("", "true", 0),
])
def test_main_flags_a_copied_runner_only_in_a_public_repository(monkeypatch, tree, capsys, public, fail, want):
    monkeypatch.setenv("CCP_PUBLIC", public)
    assert _main(monkeypatch, tree, COPIED, CCP_FAIL=fail) == want
    assert ("vars.CI_RUNNER" in capsys.readouterr().err) == (public == "true")


def test_a_job_level_label_is_read_too(monkeypatch, tree, capsys):
    monkeypatch.setenv("CCP_PUBLIC", "true")
    text = "on: push\njobs:\n  build:\n    runs-on: private-runner\n    steps: []\n"
    assert _main(monkeypatch, tree, text) == 1
    assert "job 'build'" in capsys.readouterr().err


def reporter(listed, note=""):
    """A report-main-failure caller that watches ``listed`` on main."""
    return f"""\
name: Report main failure
{note}on:
  workflow_run:
    workflows: {listed}
    branches: [main]
jobs:
  report:
    permissions:
      issues: write
    uses: Morrison-Lab/gha/.github/workflows/report-main-failure.yml@v3
"""


REPORTER = """\
on:
  workflow_call:
jobs:
  report:
    permissions:
      issues: write
    runs-on: ubuntu-latest
    steps: []
"""


def workflow(on, name="Publish"):
    return f"name: {name}\non: {on}\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps: []\n"


@pytest.fixture
def watch(monkeypatch, tree, capsys):
    """Run main() on a reporter caller beside one other workflow; return its exit code and errors."""
    gha, wf = tree
    (gha / ".github" / "workflows" / "report-main-failure.yml").write_text(REPORTER)

    def go(listed, other, note=""):
        (wf / "publish.yml").write_text(other)
        return _main(monkeypatch, tree, reporter(listed, note)), capsys.readouterr().err

    return go


@pytest.mark.parametrize("on, runs", [
    ("push", True),
    ("[push, pull_request]", True),
    ("{push: }", True),
    ("{push: {branches: main}}", True),
    ("{push: {branches: ['**']}}", True),
    ("{push: {paths: ['*.qmd']}}", True),
    ("{push: {branches: ['release/**']}}", False),
    ("{push: {branches: ['**', '!main']}}", False),
    ("{push: {branches-ignore: [gh-pages]}}", True),
    ("{push: {branches-ignore: [main]}}", False),
    ("{push: {tags: ['v*']}}", False),
    ("{push: {tags: ['v*'], branches: [main]}}", True),
    ("{schedule: [{cron: '0 0 * * 0'}]}", True),
    ("pull_request", False),
    ("workflow_dispatch", False),
    ("{workflow_run: {workflows: [Build]}}", False),
])
def test_a_workflow_that_runs_on_main_must_be_listed(watch, on, runs):
    code, err = watch("[pages-build-deployment]", workflow(on))
    assert code == int(runs)
    assert ("does not list 'Publish'" in err) == runs


def test_a_complete_list_passes(watch):
    assert watch("[Publish]", workflow("push")) == (0, "")
    assert watch("Publish", workflow("push")) == (0, "")


def test_a_listed_name_that_no_workflow_has_fails(watch):
    code, err = watch("[Publish, Old name]", workflow("push"))
    assert code == 1
    assert "lists 'Old name'" in err and "'Publish'" not in err


def test_an_unnamed_workflow_goes_by_its_path(watch, tree):
    unnamed = workflow("push").split("\n", 1)[1]
    path = str(tree[1] / "publish.yml")
    assert f"does not list '{path}'" in watch("[pages-build-deployment]", unnamed)[1]


def test_a_reason_excuses_a_workflow_and_a_bare_comment_does_not(watch):
    listed = "[pages-build-deployment]"
    assert watch(listed, workflow("push"), "# not-watched: Publish -- read by hand\n")[0] == 0
    assert watch(listed, workflow("push"), "# not-watched: Publish\n")[0] == 1
    assert watch(listed, workflow("push"), "# not-watched: Other -- read by hand\n")[0] == 1


def test_a_folder_of_examples_can_skip_the_list(monkeypatch, watch):
    monkeypatch.setenv("CCP_WATCH_LISTS", "false")
    assert watch("[Old name]", workflow("push")) == (0, "")


def test_no_reporter_means_no_list_to_check(monkeypatch, tree):
    _, wf = tree
    (wf / "publish.yml").write_text(workflow("push"))
    assert _main(monkeypatch, tree, caller(FULL)) == 0


def test_main_missing_callee_fails_closed(monkeypatch, tree):
    gha, _ = tree
    (gha / ".github" / "workflows" / "c.yml").unlink()
    assert _main(monkeypatch, tree, caller(FULL)) == 2


def test_main_empty_workflows_dir_fails_closed(monkeypatch, tree):
    gha, wf = tree
    monkeypatch.setenv("CCP_WORKFLOWS_DIR", str(wf))
    monkeypatch.setenv("CCP_GHA_DIR", str(gha))
    assert ccp.main() == 2


def test_fail_default_agrees_across_action_and_workflow():
    import re
    action = (_DIR / "action.yml").read_text()
    wf = (_DIR.parent / ".github" / "workflows" / "check-caller-permissions.yml").read_text()
    assert re.search(r"fail:\n    description: >-(?:.|\n)*?default: 'true'", action)
    assert re.search(r"fail:\n(?:.|\n)*?default: true", wf)
    script = (_DIR / "check-caller-permissions.py").read_text()
    assert 'CCP_FAIL", "true"' in script


def http_error(code):
    return urllib.error.HTTPError("https://example.org", code, "reason", {}, None)


class CutOff(io.BytesIO):
    """A response whose connection closes before the whole body arrives."""

    def read(self, *args):
        raise http.client.IncompleteRead(b"on:")


@pytest.fixture
def web(monkeypatch, tree):
    """Run main() on a good caller whose downloads give these outcomes in turn.

    Returns the exit code and the delays that were slept. An unused outcome
    fails the test, and so does a download past the last one.
    """
    _, wf = tree
    (wf / "caller.yml").write_text(caller(FULL))
    monkeypatch.setenv("CCP_WORKFLOWS_DIR", str(wf))
    monkeypatch.delenv("CCP_GHA_DIR", raising=False)

    def go(*outcomes):
        left, slept = list(outcomes), []

        def urlopen(url, timeout):
            assert left, f"unexpected extra download of {url}"
            outcome = left.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(ccp.urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(ccp.time, "sleep", slept.append)
        ccp.download.cache_clear()
        code = ccp.main()
        assert not left, f"{len(left)} outcome(s) never downloaded"
        return code, slept

    return go


def body(names=("c.yml",), cut=None):
    """A gha archive holding a callee under each name, cut to ``cut`` bytes."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for path in ["README.md", ".github/workflows/scripts/x.yml",
                     *(f".github/workflows/{name}" for name in names)]:
            member = tarfile.TarInfo(f"gha-3/{path}")
            member.size = len(CALLEE)
            archive.addfile(member, io.BytesIO(CALLEE.encode()))
    return io.BytesIO(out.getvalue()[:cut])


@pytest.mark.parametrize(
    "failure",
    [http_error(503), http_error(500), http_error(429), urllib.error.URLError("refused"),
     TimeoutError("timed out"), ConnectionResetError("reset"), CutOff(),
     body(cut=60), body(cut=0), io.BytesIO(b"<html>busy</html>")],
    ids=["503", "500", "429", "refused", "timeout", "reset", "cut-off",
         "short archive", "empty", "not an archive"],
)
def test_transient_failure_then_success_passes(web, capsys, failure):
    assert web(failure, body()) == (0, [2])
    out = capsys.readouterr().out
    assert "trying again in 2 s" in out
    assert "::" not in out  # an annotation would fail a caller's annotation-gate


def test_repeated_503_fails_after_the_last_retry(web, capsys):
    assert web(*[http_error(503)] * 4) == (2, [2, 5, 15])
    assert "HTTP Error 503" in capsys.readouterr().err


def test_repeated_cut_off_download_fails_closed(web):
    assert web(*[CutOff() for _ in range(4)]) == (2, [2, 5, 15])


@pytest.mark.parametrize("code", [404, 403])
def test_client_error_is_not_retried(web, code):
    assert web(http_error(code)) == (2, [])


def test_unrequestable_address_is_not_retried(web):
    assert web(http.client.InvalidURL("URL can't contain control characters")) == (2, [])


def test_different_callees_at_one_ref_share_one_download(web, tree):
    _, wf = tree
    (wf / "second.yml").write_text(
        caller(FULL, uses="Morrison-Lab/gha/.github/workflows/d.yml@v3"))
    assert web(body(["c.yml", "d.yml"])) == (0, [])


def test_another_ref_is_its_own_download(web, tree):
    _, wf = tree
    (wf / "second.yml").write_text(
        caller(FULL, uses="Morrison-Lab/gha/.github/workflows/c.yml@v2"))
    assert web(body(), body()) == (0, [])


@pytest.mark.parametrize("names", [["d.yml"], []])
def test_a_callee_missing_from_the_archive_fails_closed(web, capsys, names):
    assert web(body(names)) == (2, [])
    assert "gha has no workflow c.yml at v3" in capsys.readouterr().err


def test_a_workflow_in_a_subdirectory_is_not_a_callee():
    assert not ccp.MEMBER_RE.match("gha-3/.github/workflows/scripts/x.yml")
    assert ccp.MEMBER_RE.match("gha-3/.github/workflows/x.yml")["name"] == "x.yml"
