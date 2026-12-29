"""Tests for check-synced-files. Run: python3 -m pytest check-synced-files/tests/ -q"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-synced-files.py"
spec = importlib.util.spec_from_file_location("check_synced_files", SCRIPT)
csf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(csf)

COPY = "_extensions/Morrison-Lab/qwx/a11y.lua"
OTHER = "offwhite.scss"
SOURCE = "https://github.com/Morrison-Lab/qwx/blob/abc/_extensions/qwx/a11y.lua"


def record(path, text, source=SOURCE):
    return {"path": path, "source_path": path, "commit": "abc", "source_url": source,
            "sha256": hashlib.sha256(text.encode()).hexdigest()}


def write(repo, path, text):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def write_manifest(repo, *records):
    write(repo, csf.DEFAULT_MANIFEST, json.dumps({"files": list(records)}))


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def site(repo):
    """A repository whose first commit holds two synced copies and a page."""
    write(repo, COPY, "one\n")
    write(repo, OTHER, "scss\n")
    write(repo, "index.qmd", "page\n")
    write_manifest(repo, record(COPY, "one\n"), record(OTHER, "scss\n"))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")


def run(repo, **env):
    full = {**os.environ, "SYNCED_FILES_BASE_REF": "HEAD", **env}
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=full,
                          capture_output=True, text=True)


def test_an_edited_copy_fails_and_names_its_source(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    res = run(tmp_path)
    assert res.returncode == 1
    assert f"::error file={COPY}::" in res.stdout
    assert SOURCE in res.stdout


def test_a_committed_edit_fails_too(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    git(tmp_path, "commit", "-q", "-am", "edit")
    res = run(tmp_path, SYNCED_FILES_BASE_REF="HEAD~1")
    assert res.returncode == 1
    assert f"::error file={COPY}::" in res.stdout


def test_a_sync_that_updates_file_and_record_passes(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "two\n")
    write_manifest(tmp_path, record(COPY, "two\n"), record(OTHER, "scss\n"))
    res = run(tmp_path)
    assert res.returncode == 0, res.stdout
    assert "2 synced file(s) compared" in res.stdout


def test_a_deleted_copy_that_is_still_listed_fails(tmp_path):
    site(tmp_path)
    (tmp_path / OTHER).unlink()
    res = run(tmp_path)
    assert res.returncode == 1
    assert "still lists it" in res.stdout


def test_a_moved_copy_that_is_still_listed_fails(tmp_path):
    site(tmp_path)
    git(tmp_path, "mv", OTHER, "moved.scss")
    res = run(tmp_path)
    assert res.returncode == 1
    assert f"::error file={OTHER}::" in res.stdout


def test_a_copy_deleted_with_its_record_passes(tmp_path):
    site(tmp_path)
    (tmp_path / OTHER).unlink()
    write_manifest(tmp_path, record(COPY, "one\n"))
    res = run(tmp_path)
    assert res.returncode == 0, res.stdout


def test_a_change_to_other_files_compares_nothing(tmp_path):
    site(tmp_path)
    write(tmp_path, "index.qmd", "edited\n")
    res = run(tmp_path)
    assert res.returncode == 0
    assert "0 synced file(s) compared" in res.stdout


def test_an_old_mismatch_is_left_alone_until_the_change_reaches_it(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    git(tmp_path, "commit", "-q", "-am", "an edit from before the check")
    write(tmp_path, "index.qmd", "edited\n")
    assert run(tmp_path).returncode == 0
    write_manifest(tmp_path, record(COPY, "one\n"))
    assert run(tmp_path).returncode == 1


def test_paths_ignore_skips_a_copy(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    res = run(tmp_path, SYNCED_FILES_PATHS_IGNORE="_extensions/**")
    assert res.returncode == 0, res.stdout


def test_fail_false_warns_and_passes(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    res = run(tmp_path, SYNCED_FILES_FAIL="false")
    assert res.returncode == 0
    assert f"::warning file={COPY}::" in res.stdout


def test_a_manifest_elsewhere_is_read(tmp_path):
    site(tmp_path)
    git(tmp_path, "mv", csf.DEFAULT_MANIFEST, "synced.json")
    write(tmp_path, COPY, "edited\n")
    assert "no .github/site-scaffolding.json" in run(tmp_path).stdout
    assert run(tmp_path, SYNCED_FILES_MANIFEST="synced.json").returncode == 1


def test_no_manifest_or_base_ref_skips(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    res = run(tmp_path, SYNCED_FILES_BASE_REF="")
    assert res.returncode == 0
    assert "no base-ref" in res.stdout
    (tmp_path / csf.DEFAULT_MANIFEST).unlink()
    res = run(tmp_path)
    assert res.returncode == 0
    assert "Skipping" in res.stdout


def test_an_unreadable_base_skips_with_a_warning(tmp_path):
    site(tmp_path)
    write(tmp_path, COPY, "edited\n")
    res = run(tmp_path, SYNCED_FILES_BASE_REF="no-such-ref")
    assert res.returncode == 0
    assert "::warning::Skipping" in res.stdout


def test_the_action_and_workflow_defaults_match_the_script():
    action = (HERE.parent / "action.yml").read_text()
    workflow = (HERE.parents[1] / ".github/workflows/check-synced-files.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{csf.DEFAULT_MANIFEST}'" in text
    assert "default: 'true'" in action and "default: true" in workflow


def test_the_sync_writes_the_record_this_check_reads():
    """The check reads three keys, so the sync's record must keep them."""
    sync = (HERE.parents[1] / "vendor-shared-files/vendor_shared_files.py").read_text()
    for key in ("path", "sha256", "source_url"):
        assert f'"{key}": ' in sync
