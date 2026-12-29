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
    "o/ext": {"_extensions/e/_extension.yml": "100644", "_extensions/e/a.lua": "100644", "_extensions/e/sub/b.js": "100644", "README.md": "100644"},
}
EXT = Path("_extensions/o/e")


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
    (bundles / "quarto-extensions.csv").write_text(
        "source_repo,source_path,destination\n"
        "o/ext,_extensions/e/,_extensions/o/e/\no/ext,_extensions/e/,_extensions/e/\no/gone,x/,_extensions/gone/\n")
    (bundles / "site-includes.csv").write_text("source_repo,source_path,destination\no/r,b/two.txt,two.txt\n")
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


def have(*names, folder=EXT):
    """Give the repository an older copy of an extension."""
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("old")


def test_a_site_without_an_extension_does_not_get_it(sync):
    out = sync(BUNDLES="site")
    assert out["paths"] == "offwhite.scss graph.js"
    assert out["problems"] == "" and not Path("_extensions").exists()


def test_any_bundle_updates_an_optional_file_the_site_has(sync):
    Path("two.txt").write_text("old")
    assert sync(BUNDLES="site")["paths"] == "offwhite.scss graph.js two.txt"
    assert Path("two.txt").read_text().startswith("content of repos/o/r/")


def test_a_site_without_an_optional_file_does_not_get_it(sync):
    out = sync(BUNDLES="site-includes\nsite", SKIP_FILES="o/r:b/two.txt")
    assert out["paths"] == "offwhite.scss graph.js" and out["problems"] == ""
    assert sync(BUNDLES="site-includes\nsite")["paths"] == "offwhite.scss graph.js"
    assert not Path("two.txt").exists()


def test_a_caller_can_place_an_optional_file_itself(sync):
    out = sync(BUNDLES="site", SOURCE_REPO="o/r", DEST_FILES="b/two.txt=sub/two.txt")
    assert out["paths"] == "offwhite.scss graph.js sub/two.txt"


@pytest.mark.parametrize("folder", [EXT, Path("_extensions/e")])
def test_any_bundle_updates_a_whole_extension_with_its_new_files(sync, folder):
    have("_extension.yml", folder=folder)
    out = sync(BUNDLES="site", MANIFEST_PATH="m.json")
    assert out["paths"] == f"offwhite.scss graph.js {folder}/_extension.yml {folder}/a.lua {folder}/sub/b.js m.json"
    assert "o/ext" in out["sources"]
    assert (folder / "a.lua").read_text().startswith("content of repos/o/ext/")


def test_a_copy_picked_file_by_file_gets_only_its_own_files(sync):
    have("a.lua", "ours.lua")
    out = sync(BUNDLES="quarto-extensions")
    assert out["paths"] == f"{EXT}/a.lua"
    assert (EXT / "ours.lua").read_text() == "old"


def test_dest_files_alone_leaves_extensions_as_they_are(sync):
    have("_extension.yml")
    assert sync(SOURCE_REPO="o/r", DEST_FILES="b/x.html=x.html")["paths"] == "x.html"


def test_a_site_can_skip_an_extension(sync):
    have("_extension.yml")
    out = sync(BUNDLES="site", SKIP_FILES="o/ext:_extensions/e/")
    assert out["paths"] == "offwhite.scss graph.js" and out["problems"] == ""


def test_a_file_the_caller_places_in_an_extension_keeps_its_source(sync):
    have("_extension.yml")
    out = sync(BUNDLES="site", SOURCE_REPO="o/r", DEST_FILES=f"b/x.html={EXT}/a.lua")
    assert out["paths"].split().count(f"{EXT}/a.lua") == 1
    assert "o/r" in (EXT / "a.lua").read_text()


def test_a_synced_file_the_extension_dropped_is_deleted(sync):
    have("_extension.yml", "old.lua", "ours.lua")
    records = [
        {"path": f"{EXT}/old.lua", "source_path": "_extensions/e/old.lua"},
        {"path": f"{EXT}/ours.lua", "source_path": "elsewhere/ours.lua"},
    ]
    Path("m.json").write_text(json.dumps({"files": records}))
    out = sync(BUNDLES="quarto-extensions", MANIFEST_PATH="m.json")
    assert out["paths"].split()[0] == f"{EXT}/old.lua"
    assert not (EXT / "old.lua").exists() and (EXT / "ours.lua").exists()
    assert "old.lua" not in Path("m.json").read_text()


def test_an_extension_folder_that_moved_away_is_named_and_kept(sync, monkeypatch):
    gone = Path("_extensions/gone")
    have("_extension.yml", folder=gone)
    record = {"path": f"{gone}/_extension.yml", "source_path": "x/_extension.yml", "commit": "old"}
    Path("m.json").write_text(json.dumps({"files": [record]}))
    monkeypatch.setitem(TREES, "o/gone", {"y/_extension.yml": "100644"})
    out = sync(BUNDLES="quarto-extensions", MANIFEST_PATH="m.json")
    assert "o/gone has no folder x/ on main" in out["problems"]
    assert (gone / "_extension.yml").read_text() == "old"
    assert json.loads(Path("m.json").read_text())["files"] == [record]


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
    ({"BUNDLES": "sites"}, "The bundles are: bad, quarto-extensions, site, site-includes"),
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
        # Half a folder row would copy nothing, or write a file named like a folder.
        assert row["source_path"].endswith("/") == row["destination"].endswith("/"), row
    assert len({row["destination"] for row in rows}) == len(rows)


def test_bundles_can_be_used_together():
    names = "\n".join(p.stem for p in vsf.BUNDLE_DIR.glob("*.csv"))
    plan = vsf.plan_files({"BUNDLES": names}, vsf.BUNDLE_DIR)
    assert plan.files and plan.folders and not plan.problems
