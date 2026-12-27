# check-one-function-per-file: allow-multiple
"""Tests for vendor_shared_files.py, run against a stub `gh`."""

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vendor_shared_files as vsf  # noqa: E402

TREES = {
    "o/r": {"a/offwhite.scss": "100644", "b/x.html": "100755", "a/one.txt": "100644", "b/two.txt": "100644"},
    "o/other": {"js/graph.js": "100644"},
}


def stub_gh(*args):
    request = args[-1]
    repo = "/".join(request.split("/")[1:3])
    if "/git/trees/" in request:
        entries = [{"path": p, "mode": m, "type": "blob"} for p, m in TREES[repo].items()]
        return json.dumps({"truncated": False, "tree": entries}).encode()
    if "/commits?" in request:
        return b'[{"sha": "abc123"}]'
    return f"content of {request}".encode()


@pytest.fixture
def sync(tmp_path, monkeypatch):
    """Run main() in an empty folder with the given inputs; return its outputs."""
    bundles = tmp_path / "bundles"
    bundles.mkdir()
    (bundles / "site.csv").write_text(
        "source_repo,source_path,destination\no/r,a/offwhite.scss,offwhite.scss\no/other,js/graph.js,graph.js\n")
    (bundles / "bad.csv").write_text("source_repo,source_path,destination\no/r,b/x.html,.github/workflows/x.yml\n")
    (tmp_path / "repo").mkdir()
    monkeypatch.chdir(tmp_path / "repo")
    monkeypatch.setattr(vsf, "gh", stub_gh)
    monkeypatch.setattr(vsf, "BUNDLE_DIR", bundles)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")

    def run(**inputs):
        (tmp_path / "output").write_text("")
        for name in ("BUNDLES", "SKIP_FILES", "SOURCE_REPO", "SOURCE_REF", "SOURCE_PATHS", "DEST_DIR", "DEST_FILES", "MANIFEST_PATH"):
            monkeypatch.setenv(name, inputs.get(name, ""))
        vsf.main()
        return dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())

    return run


def test_dest_files_go_to_their_paths_with_their_modes(sync):
    out = sync(SOURCE_REPO="o/r", DEST_FILES="a/offwhite.scss=offwhite.scss\nb/x.html=sub/dir/x.html", MANIFEST_PATH=".sync/m.json")
    assert out["paths"] == "offwhite.scss sub/dir/x.html .sync/m.json"
    assert out["problems"] == ""
    assert Path("sub/dir/x.html").stat().st_mode & 0o111
    assert not Path("offwhite.scss").stat().st_mode & 0o111


def test_one_source_repository_keeps_the_older_manifest_form(sync):
    sync(SOURCE_REPO="o/r", DEST_FILES="b/x.html=x.html", MANIFEST_PATH="m.json")
    text = Path("m.json").read_text()
    manifest = json.loads(text)
    assert list(manifest) == ["source_repo", "source_ref", "files"]
    assert list(manifest["files"][0]) == ["path", "source_path", "commit", "sha256", "source_url"]
    assert manifest["files"][0]["source_url"] == "https://github.com/o/r/blob/abc123/b/x.html"
    # The indentation jq wrote, so an unchanged file makes no new pull request.
    assert text.startswith('{\n  "source_repo": "o/r",\n') and text.endswith("}\n")


def test_source_paths_are_flattened_into_dest_dir(sync):
    out = sync(SOURCE_REPO="o/r", SOURCE_PATHS="a/one.txt\nb/two.txt", DEST_DIR="vend")
    assert out["paths"] == "vend/one.txt vend/two.txt"
    assert Path("vend/two.txt").is_file()


def test_a_bundle_copies_from_several_repositories(sync):
    out = sync(BUNDLES="site", MANIFEST_PATH="m.json")
    assert out["paths"] == "offwhite.scss graph.js m.json"
    assert out["sources"] == "o/r, o/other"
    assert "[`o/other`](https://github.com/o/other)" in out["source-links"]
    assert [f["source_repo"] for f in json.loads(Path("m.json").read_text())["files"]] == ["o/r", "o/other"]


def test_a_caller_moves_adds_and_skips_files_of_a_bundle(sync):
    out = sync(BUNDLES="site", SKIP_FILES="o/r:a/offwhite.scss", DEST_FILES="o/other:js/graph.js=chapters/graph.js\no/r:b/x.html=x.html")
    assert out["paths"] == "chapters/graph.js x.html"
    assert out["problems"] == ""


def test_a_missing_file_is_named_and_the_others_still_sync(sync):
    kept = {"path": "gone.lua", "source_path": "gone.lua", "commit": "old"}
    Path("m.json").write_text(json.dumps({"files": [kept]}))
    Path("gone.lua").write_text("local copy")
    out = sync(SOURCE_REPO="o/r", DEST_FILES="gone.lua=gone.lua\nb/x.html=x.html", MANIFEST_PATH="m.json")
    assert out["problems"] == "o/r has no file gone.lua on main, so gone.lua was not updated."
    assert out["paths"] == "x.html m.json"
    assert Path("gone.lua").read_text() == "local copy"
    assert kept in json.loads(Path("m.json").read_text())["files"]


def test_a_skip_that_matches_nothing_is_reported(sync):
    out = sync(BUNDLES="site", SKIP_FILES="o/r:old.html")
    assert "o/r:old.html" in out["problems"]
    assert out["paths"] == "offwhite.scss graph.js"


@pytest.mark.parametrize("inputs, message", [
    ({"SOURCE_PATHS": "a", "DEST_DIR": "v", "DEST_FILES": "a=b"}, "not both"),
    ({"SOURCE_PATHS": "a", "DEST_DIR": "v", "BUNDLES": "site"}, "not both"),
    ({"DEST_FILES": "a=z\nb=z"}, "Destination collision"),
    ({"SOURCE_PATHS": "a/x\nb/x", "DEST_DIR": "v"}, "Destination collision"),
    ({"DEST_FILES": "a=y\na=z"}, "twice"),
    ({"DEST_FILES": "noequals"}, "is not source=destination"),
    ({}, "Set bundles or dest-files, or set both source-paths and dest-dir"),
    ({"SOURCE_PATHS": "a"}, "Set bundles or dest-files, or set both"),
    ({"DEST_FILES": "a=b", "SOURCE_REPO": ""}, "names no repository"),
    ({"BUNDLES": "sites"}, "The bundles are: bad, site"),
    ({"BUNDLES": "bad"}, "may not write to '.github/workflows/x.yml'"),
])
def test_refusals(sync, inputs, message):
    with pytest.raises(SystemExit, match="::error::") as refused:
        sync(**({"SOURCE_REPO": "o/r"} | inputs))
    assert message in str(refused.value)


@pytest.mark.parametrize("dest", ["", "/etc/x", "../x", "a/../../x", ".git/config", "./.github/workflows/x.yml"])
def test_unsafe_bundle_destinations(dest):
    with pytest.raises(SystemExit):
        vsf.refuse_unsafe(dest)


@pytest.mark.parametrize("bundle", sorted(vsf.BUNDLE_DIR.glob("*.csv")), ids=lambda p: p.stem)
def test_shipped_bundles_are_complete_and_safe(bundle):
    with bundle.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        assert list(row) == ["source_repo", "source_path", "destination"] and all(row.values()), row
        vsf.refuse_unsafe(row["destination"])
        if row["source_repo"] == "Morrison-Lab/gha":
            assert (vsf.BUNDLE_DIR.parents[1] / row["source_path"]).is_file(), row
    assert len({row["destination"] for row in rows}) == len(rows)


def test_bundles_can_be_used_together():
    names = "\n".join(p.stem for p in vsf.BUNDLE_DIR.glob("*.csv"))
    files, problems = vsf.plan_files({"BUNDLES": names}, vsf.BUNDLE_DIR)
    assert files and not problems
