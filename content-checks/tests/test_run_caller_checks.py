"""Tests for run-caller-checks.py (gha#2120, gha#2566).

They run the real checks in throwaway repositories, since what matters is that
a caller's inputs and the merged base reach them.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rcl", HERE.parent / "run-caller-checks.py")
rcl = importlib.util.module_from_spec(spec)
sys.modules["rcl"] = rcl
spec.loader.exec_module(rcl)

DOUBLE = "Here $0 < x < 1$ holds.\n"


def git(repo, *args):
    env = {**os.environ, **rcl.IDENTITY}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout


def caller(name, inputs="", trigger="pull_request:"):
    text = f"name: {name}\non:\n  {trigger}\njobs:\n  check:\n    uses: Morrison-Lab/gha/.github/workflows/{name}.yml@v3\n"
    return text + ("    with:\n" + "".join(f"      {line}\n" for line in inputs.split("\n")) if inputs else "")


@pytest.fixture
def repo(tmp_path):
    """A clone with a callers folder, a page, and an ``origin/main`` to diff with."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    flows = origin / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "check-double-inequalities.yml").write_text(caller("check-double-inequalities"))
    (flows / "links.yml").write_text(caller("check-links"))
    (origin / "page.qmd").write_text("Text.\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "start")
    git(tmp_path, "clone", "-q", str(origin), "clone")
    return tmp_path / "clone"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_an_uncommitted_change_fails_the_check_ci_would_fail(repo, capsys):
    write(repo / "page.qmd", "Text.\n\n" + DOUBLE)
    before = git(repo, "status", "--porcelain")
    assert rcl.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "FAILED: check-double-inequalities (check-double-inequalities.yml)" in out
    assert "file=page.qmd,line=3" in out
    assert "check-links (links.yml)" in out
    assert git(repo, "status", "--porcelain") == before
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_a_clean_branch_passes(repo, capsys):
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "1 check(s) ran, 0 failed." in capsys.readouterr().out


def test_the_callers_inputs_reach_the_check(repo, capsys):
    write(repo / ".github/workflows/check-double-inequalities.yml",
          caller("check-double-inequalities", "fail: false\nruns-on: ${{ vars.X }}"))
    write(repo / "page.qmd", DOUBLE)
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "warned: check-double-inequalities" in capsys.readouterr().out


def test_an_input_with_an_expression_is_reported(repo, capsys):
    write(repo / ".github/workflows/check-double-inequalities.yml",
          caller("check-double-inequalities", "fail: ${{ vars.X }}"))
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "'fail' holds an expression, and its default is used" in capsys.readouterr().out


def test_a_whole_tree_caller_scans_the_whole_tree(repo):
    write(repo / "page.qmd", DOUBLE)
    git(repo, "commit", "-qam", "old violation")
    git(repo, "push", "-q", "origin", "HEAD:other")
    base = ["--base-ref", "origin/other"]
    git(repo, "fetch", "-q", "origin")
    assert rcl.main(["--repo", str(repo), *base]) == 0
    write(repo / ".github/workflows/check-double-inequalities.yml",
          caller("check-double-inequalities", "whole-tree: true"))
    assert rcl.main(["--repo", str(repo), *base]) == 1


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A folder that stands in for github.com, where ``lab/terms`` defines "widget"."""
    folder = tmp_path / "github"
    site = folder / "lab" / "terms.git"
    site.mkdir(parents=True)
    git(site, "init", "-q")
    write(site / "page.qmd", "::: {#def-widget}\n\n#### Widget {.unnumbered}\n\nA **widget** is a part.\n\n:::\n")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "site")
    config = tmp_path / "gitconfig"
    config.write_text(f'[url "{folder}/"]\n\tinsteadOf = https://x-access-token:token@github.com/\n')  # phi-allow
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GH_TOKEN", "token")
    return folder


def call_term_links(repo, sites):
    """Add a caller of check-term-links that names ``sites``, and a page that uses "widget"."""
    write(repo / ".github/workflows/check-term-links.yml", caller("check-term-links", f"terms-from: {sites}"))
    write(repo / "page.qmd", "Text.\n\nTurn the widget once.\n")
    git(repo, "add", "-A")


def test_the_sites_a_caller_names_are_cloned_as_in_ci(repo, github, capsys):
    call_term_links(repo, "lab/terms")
    assert rcl.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "FAILED: check-term-links (check-term-links.yml)" in out
    assert "widget" in out
    assert "so its result can differ" not in out


@pytest.mark.parametrize("sites,options,reason", [
    ("lab/missing", [], "could not clone the other sites it reads (fatal: "),
    ("lab/terms", ["--no-fetch"], "reads other sites, which --no-fetch leaves out"),
])
def test_a_check_without_its_sites_is_named_and_not_run(repo, github, capsys, sites, options, reason):
    call_term_links(repo, sites)
    assert rcl.main(["--repo", str(repo), *options]) == 0
    out = capsys.readouterr().out
    assert f"check-term-links (check-term-links.yml): {reason}" in out
    assert "1 check(s) ran, 0 failed." in out


def test_the_list_names_the_check_and_clones_nothing(repo, github, capsys):
    call_term_links(repo, "lab/missing")
    assert rcl.main(["--repo", str(repo), "--list", "--no-merge"]) == 0
    assert "check-term-links (check-term-links.yml)\n" in capsys.readouterr().out.split("cannot run here")[0]


def test_a_repository_with_no_default_sites_gets_a_note(repo, github, capsys):
    # A fork's name has no default, and CI runs under the original's name.
    write(repo / ".github/workflows/check-term-links.yml", caller("check-term-links"))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "' has no default sites" in out
    assert "turned them off" not in out
    call_term_links(repo, "none")
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "' has no default sites or its caller turned them off" in capsys.readouterr().out


def test_a_repository_with_no_origin_is_not_checked_against_no_sites(repo, github, capsys):
    git(repo, "branch", "base")
    git(repo, "remote", "remove", "origin")
    # Naming one kind of site leaves the other kind to the default.
    for given in ([], ["terms-from: lab/terms"], ["phrases-from: lab/terms"]):
        write(repo / ".github/workflows/check-term-links.yml", caller("check-term-links", *given))
        git(repo, "add", "-A")
        assert rcl.main(["--repo", str(repo), "--base-ref", "base"]) == 0
        assert "check-term-links (check-term-links.yml): can pick other sites by" in capsys.readouterr().out
    call_term_links(repo, "lab/terms")
    write(repo / ".github/workflows/check-term-links.yml",
          caller("check-term-links", "terms-from: lab/terms\nphrases-from: none"))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo), "--base-ref", "base"]) == 1


def test_a_check_with_no_default_sites_runs_without_origin(repo, github, capsys):
    write(repo / ".github/workflows/check-undefined-notation.yml", caller("check-undefined-notation"))
    git(repo, "add", "-A")
    git(repo, "branch", "base")
    git(repo, "remote", "remove", "origin")
    assert rcl.main(["--repo", str(repo), "--base-ref", "base"]) == 0
    out = capsys.readouterr().out
    assert "2 check(s) ran, 0 failed." in out
    assert "check-undefined-notation (" not in out


def test_an_error_message_holds_no_token():
    output = "Cloning\nfatal: unable to access 'https://x-access-token:secret@github.com/a/b.git/'\n"  # phi-allow
    assert rcl.last_error(output, "secret") == " (fatal: unable to access 'https://x-access-token:***@github.com/a/b.git/')"
    assert rcl.last_error("fatal: no\n", "") == " (fatal: no)"
    assert rcl.last_error("Cloning\n", "secret") == ""


def test_given_folders_replace_the_sites(repo, tmp_path, capsys):
    write(tmp_path / "own/page.qmd", "::: {#def-widget}\n\n#### Widget {.unnumbered}\n\nA **widget** is a part.\n\n:::\n")
    call_term_links(repo, "lab/terms")
    assert rcl.main(["--repo", str(repo), "--input", f"terms-dirs={tmp_path / 'own'}"]) == 1
    assert "CI builds 'phrases-dirs' in a step that does not run here" in capsys.readouterr().out


def test_the_default_sites_follow_the_repository(github, tmp_path):
    # check-term-links' workflow picks them from the repository's name.
    (github / "Morrison-Lab").mkdir()
    for name in ("mds", "lads", "vcods"):
        (github / "Morrison-Lab" / f"{name}.git").symlink_to(github / "lab" / "terms.git")
    step, filled = rcl.clone_step("check-term-links")
    call = rcl.Call("a.yml", "check-term-links", {})
    values, reason = rcl.clone_sites(call, step, filled, rcl.Sites("Morrison-Lab/pds", tmp_path))
    assert reason == ""
    assert [Path(folder).name for folder in values["terms-dirs"].split()] == ["Morrison-Lab__mds"]
    assert [Path(folder).name for folder in values["phrases-dirs"].split()] == ["Morrison-Lab__lads", "Morrison-Lab__vcods"]
    (github / "Morrison-Lab" / "vcods.git").unlink()
    other = tmp_path / "again"
    other.mkdir()
    # CI warns about a default site that it cannot clone, and goes on without it.
    assert rcl.clone_sites(call, step, filled, rcl.Sites("Morrison-Lab/pds", other))[1]


def test_a_run_without_a_token_clones_public_sites(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    step, _ = rcl.clone_step("check-term-links")
    env = rcl.step_environment(step, rcl.Call("a.yml", "check-term-links", {}), rcl.Sites("", tmp_path))
    assert (env["GIT_TERMINAL_PROMPT"], env["GIT_ASKPASS"]) == ("0", "")
    assert env["GIT_CONFIG_KEY_0"] == "url.https://github.com/.insteadOf"
    assert env["GIT_CONFIG_VALUE_0"] == "https://x-access-token:@github.com/"


@pytest.mark.parametrize("name,inputs", [
    ("check-term-links", {"terms-dirs", "phrases-dirs"}),
    ("check-undefined-notation", {"intro-dirs"}),
    ("check-pr-size", set()),
    ("check-double-inequalities", set()),
])
def test_the_cloning_step_of_each_workflow_is_found(name, inputs):
    assert rcl.clone_step(name)[1].keys() == inputs


def test_a_step_that_clones_nothing_is_not_run(tmp_path, monkeypatch):
    write(tmp_path / ".github/workflows/check-x.yml", rcl.yaml.safe_dump({"jobs": {"x": {"steps": [
        {"id": "body", "run": "echo text=a"}, {"with": {"pr-body": "${{ steps.body.outputs.text }}"}}]}}}))
    monkeypatch.setattr(rcl.rcc, "GHA_ROOT", tmp_path)
    assert rcl.clone_step("check-x") == ({}, {})


@pytest.mark.parametrize("url", [
    "https://github.com/lab/site.git", "https://github.com/lab/site", "git@github.com:lab/site.git",  # phi-allow
    "http://127.0.0.1:80/git/lab/site/",
])
def test_the_repository_is_named_by_its_origin(repo, url):
    git(repo, "remote", "set-url", "origin", url)
    assert rcl.repository_slug(repo) == "lab/site"
    git(repo, "remote", "remove", "origin")
    assert rcl.repository_slug(repo) == ""


TELL = "It is not just a tool, it is a seamless way to delve into data.\n"


@pytest.mark.skipif(not shutil.which("Rscript"), reason="needs R")
def test_the_r_check_runs_with_its_callers_inputs(repo, capsys):
    base = "base-ref: ${{ github.event.pull_request.base.sha }}"
    write(repo / ".github/workflows/tells.yml", caller("check-ai-tells", f"{base}\nignore-tells: delve"))
    git(repo, "add", "-A")
    write(repo / "page.qmd", "Text.\n\n" + TELL)
    assert rcl.main(["--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "warned: check-ai-tells (tells.yml)" in out
    assert "page.qmd,line=3::AI tell 'seamless' found" in out
    assert "'delve'" not in out
    assert "holds an expression" not in out
    write(repo / ".github/workflows/tells.yml", caller("check-ai-tells", f"{base}\nfail: true"))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 1
    assert "FAILED: check-ai-tells (tells.yml)" in capsys.readouterr().out


def test_the_r_check_gets_its_callers_inputs_from_any_rscript(repo, tmp_path, capsys, monkeypatch):
    # CI's job has no R, so a stand-in prints what the script would read.
    stub = tmp_path / "bin" / "Rscript"
    write(stub, '#!/bin/sh\necho "::warning::$1 $AIT_IGNORE_TELLS $AIT_BASE_REF $AIT_THRESHOLD $AIT_FAIL"\n')
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")
    write(repo / ".github/workflows/tells.yml", caller("check-ai-tells", "ignore-tells: delve\nfail: true"))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "check-ai-tells.R delve origin/main 10 true" in capsys.readouterr().out


def test_the_r_check_is_named_when_r_is_missing(repo, capsys, monkeypatch):
    write(repo / ".github/workflows/tells.yml", caller("check-ai-tells"))
    git(repo, "add", "-A")
    monkeypatch.setattr(rcl.shutil, "which", lambda name: None)
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "check-ai-tells (tells.yml): needs Rscript on the PATH" in capsys.readouterr().out


def test_each_r_checks_inputs_are_declared():
    for name, check in rcl.discover_r().items():
        assert check.script.is_file(), name
        assert set(check.env_inputs.values()) <= set(check.defaults), name


def test_a_label_lifts_a_check_under_the_callers_name_for_it(repo):
    write(repo / ".github/workflows/check-pr-size.yml", caller("check-pr-size", "max-files: 1\nexempt-label: big"))
    write(repo / "page.qmd", "A.\n")
    write(repo / "two.qmd", "B.\n")
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 1
    assert rcl.main(["--repo", str(repo), "--input", 'pr-labels=["big"]']) == 0


def test_the_bundle_runs_with_its_config(repo, capsys):
    write(repo / ".github/workflows/content-checks.yml", caller("content-checks", "only: check-bare-mid check-number-sets"))
    write(repo / ".github/content-checks.yml", "checks:\n  check-number-sets: false\n")
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo), "--list"]) == 0
    out = capsys.readouterr().out
    assert "check-bare-mid\n" in out
    assert "check-number-sets" not in out


def test_a_workflow_with_no_pull_request_trigger_is_left_out(repo):
    write(repo / ".github/workflows/push.yml", caller("check-bare-mid", trigger="push:"))
    assert [call.name for call in rcl.find_calls(repo)] == ["check-double-inequalities", "check-links"]


@pytest.mark.parametrize("trigger", ["on: pull_request", "on: [push, pull_request]", "'on':\n  pull_request:"])
def test_each_way_to_write_the_trigger_is_read(repo, trigger):
    text = caller("check-bare-mid").replace("on:\n  pull_request:", trigger)
    write(repo / ".github/workflows/a.yaml", text.replace("Morrison-Lab/", "d-morrison/"))
    assert rcl.find_calls(repo)[0].name == "check-bare-mid"


def test_a_caller_that_the_base_gained_runs(repo):
    origin = repo.parent / "origin"
    write(origin / ".github/workflows/mid.yml", caller("check-bare-mid"))
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "caller")
    write(repo / "page.qmd", "Here $a \\mid b$ holds.\n")
    assert rcl.main(["--repo", str(repo)]) == 1


def test_a_hooks_git_dir_does_not_redirect_the_merge(repo, monkeypatch):
    """git sets GIT_DIR for a hook, and the merge must not move the branch."""
    origin = repo.parent / "origin"
    write(origin / "new.qmd", "New.\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "base moved")
    write(repo / "page.qmd", "Text.\n\nMore.\n")
    git(repo, "commit", "-qam", "branch")
    before = git(repo, "rev-parse", "HEAD")
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(repo / ".git" / "index"))
    status = rcl.main(["--repo", str(repo)])
    monkeypatch.undo()
    assert status == 0
    assert git(repo, "rev-parse", "HEAD") == before
    assert git(repo, "status", "--porcelain") == ""


def test_the_users_git_config_and_hooks_do_not_stop_the_merge(repo):
    origin = repo.parent / "origin"
    write(origin / "new.qmd", "New.\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "base moved")
    git(repo, "config", "merge.ff", "only")
    write(repo / ".git/hooks/post-checkout", "#!/bin/sh\nexit 1\n")
    (repo / ".git/hooks/post-checkout").chmod(0o755)
    write(repo / "page.qmd", "Text.\n\nMore.\n")
    assert rcl.main(["--repo", str(repo)]) == 0


def test_an_unknown_base_is_an_error(repo, capsys):
    assert rcl.main(["--repo", str(repo), "--no-merge", "--base-ref", "nope"]) == 2


def test_an_untracked_file_is_named(repo, capsys):
    write(repo / "new.qmd", DOUBLE)
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "1 untracked file(s) left out, such as new.qmd" in capsys.readouterr().out


def test_the_base_that_moved_on_is_fetched_and_merged(repo, capsys):
    """A definition main gained makes the branch's plain mention a finding."""
    origin = repo.parent / "origin"
    write(repo / ".github/workflows/check-term-links.yml", caller("check-term-links", "fail: true"))
    write(repo / "page.qmd", "Two sets have set equality here.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "branch")
    write(origin / "def.qmd", "::: {#def-set-equality}\n#### Set equality\n\n**Set equality** holds.\n:::\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "definition")
    assert rcl.main(["--repo", str(repo), "--no-merge", "--no-fetch"]) == 0
    assert rcl.main(["--repo", str(repo)]) == 1
    assert "FAILED: check-term-links" in capsys.readouterr().out


def test_a_conflict_with_the_base_is_an_error(repo, capsys):
    origin = repo.parent / "origin"
    write(origin / "page.qmd", "Theirs.\n")
    git(origin, "commit", "-qam", "theirs")
    write(repo / "page.qmd", "Ours.\n")
    assert rcl.main(["--repo", str(repo)]) == 2
    assert "conflicts with origin/main in: page.qmd" in capsys.readouterr().out
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_a_submodules_files_are_seen(repo, tmp_path, capsys):
    library = tmp_path / "library"
    library.mkdir()
    git(library, "init", "-q")
    write(library / "macros.qmd", "x\n")
    git(library, "add", "-A")
    git(library, "commit", "-qm", "library")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "latex-macros")
    git(repo, "commit", "-qm", "submodule")
    with rcl.merged_tree(repo, "origin/main") as tree:
        assert (tree / "latex-macros" / "macros.qmd").read_text() == "x\n"
        assert git(tree, "status", "--porcelain") == ""
    assert "Submodule" not in capsys.readouterr().out
    git(repo / "latex-macros", "commit", "-q", "--allow-empty", "-m", "ahead")
    with rcl.merged_tree(repo, "origin/main"):
        assert "latex-macros is not at the commit the merge pins" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["été", 'say "hi"', "two words", os.fsdecode(b"\xe9t\xe9")])
def test_a_submodule_whose_name_git_quotes_is_linked(repo, tmp_path, capsys, name):
    library = tmp_path / "library"
    library.mkdir()
    git(library, "init", "-q")
    write(library / "macros.qmd", "x\n")
    git(library, "add", "-A")
    git(library, "commit", "-qm", "library")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", "--name", "library", str(library), name)
    git(repo, "commit", "-qm", "submodule")
    with rcl.merged_tree(repo, "origin/main") as tree:
        assert (tree / name / "macros.qmd").read_text() == "x\n"
    assert "Submodule" not in capsys.readouterr().out


def test_a_submodule_whose_name_is_not_utf8_is_printed(repo, capsys):
    commit = git(repo, "rev-parse", "HEAD").strip()
    listing = b"160000 " + commit.encode() + b"\t\xe9t\xe9\0"
    subprocess.run(["git", "-C", str(repo), "update-index", "-z", "--index-info"], input=listing, check=True)
    git(repo, "commit", "-qm", "Latin-1 name")
    os.mkdir(os.fsencode(repo) + b"/\xe9t\xe9")
    with rcl.merged_tree(repo, "origin/main"):
        assert "Submodule \\xe9t\\xe9 is not checked out" in capsys.readouterr().out


def test_a_skipped_check_is_not_counted_as_run(repo, capsys):
    write(repo / ".github/workflows/check-fform-paren.yml", caller("check-fform-paren"))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "1 check(s) ran, 0 failed." in out
    assert "1 check(s) skipped" in out


def test_a_repository_that_calls_nothing_is_an_error(repo, capsys):
    for path in (repo / ".github/workflows").iterdir():
        path.unlink()
    assert rcl.main(["--repo", str(repo)]) == 2
    assert "no pull_request workflow" in capsys.readouterr().out


OWN_DIFF = "${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}"


def selftest(*steps):
    """A workflow of one job whose steps run local checks, each a (name, inputs) pair."""
    job = {"steps": [{"run": "true"}, *({"uses": f"./{name}", "with": inputs} for name, inputs in steps)]}
    return rcl.yaml.safe_dump({"on": {"pull_request": None}, "jobs": {"a": job}})


def test_a_selftest_step_on_the_own_diff_runs(repo, capsys):
    write(repo / ".github/workflows/_selftest.yml", selftest(
        ("check-serial-comma", {"base-ref": OWN_DIFF, "paths-ignore": "skip/**"})))
    write(repo / "page.qmd", "Samples, splits and results.\n")
    write(repo / "skip/page.qmd", "Samples, splits and results.\n")
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "FAILED: check-serial-comma (_selftest.yml)" in out
    assert "file=page.qmd" in out
    assert "file=skip/page.qmd" not in out


@pytest.mark.parametrize("base", [None, "", "HEAD", "HEAD^1", "all"])
def test_a_selftest_step_on_a_fixture_is_left_out(repo, base):
    inputs = {} if base is None else {"base-ref": base}
    write(repo / ".github/workflows/_selftest.yml", selftest(("check-serial-comma", inputs)))
    assert "check-serial-comma" not in [call.name for call in rcl.find_calls(repo)]


def test_a_local_step_gets_no_note_about_the_reusable_workflow(repo, capsys):
    # check-term-links' workflow builds terms-dirs, and a local step does not run it.
    write(repo / ".github/workflows/_selftest.yml", selftest(("check-term-links", {"base-ref": OWN_DIFF})))
    git(repo, "add", "-A")
    # It clones nothing either, so it runs without the network.
    rcl.main(["--repo", str(repo), "--no-fetch"])
    out = capsys.readouterr().out
    assert "terms-dirs" not in out
    assert "check-term-links (_selftest.yml)" not in out
    assert "2 check(s) ran" in out


def test_a_local_action_that_is_no_check_is_named(repo, capsys):
    write(repo / ".github/workflows/_selftest.yml", selftest(("lint-markdown", {"base-ref": OWN_DIFF})))
    git(repo, "add", "-A")
    assert rcl.main(["--repo", str(repo)]) == 0
    assert "  lint-markdown (_selftest.yml)" in capsys.readouterr().out
