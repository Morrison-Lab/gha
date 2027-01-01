#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests that no artifact unpacks over a checkout, and that the altdoc deploy trusts only the site (gha#3379).

An artifact can hold a .git/config, and git runs commands that its config names.
Needs PyYAML.
"""
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[4] / ".github/workflows"
OVER_CHECKOUT = {"", ".", "./", "${{ github.workspace }}"}


def jobs(path):
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("jobs", {})


def downloads(job):
    return [s for s in job.get("steps", []) if "actions/download-artifact@" in str(s.get("uses", ""))]


def lands_on_checkout(download):
    return str((download.get("with") or {}).get("path", "")).strip() in OVER_CHECKOUT


def case_the_rule_can_fail():
    assert lands_on_checkout({"with": {"path": "."}})
    assert lands_on_checkout({"uses": "actions/download-artifact@v8"})
    assert not lands_on_checkout({"with": {"path": "_site"}})


def case_no_download_lands_on_the_checkout():
    seen = 0
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in jobs(path).items():
            for download in downloads(job):
                seen += 1
                assert not lands_on_checkout(download), f"{path.name}, job {name}: give the artifact a folder of its own"
    assert seen >= 10, f"read only {seen} downloads"


def case_altdoc_jobs_are_apart():
    altdoc = jobs(WORKFLOWS / "altdoc-multiversion-docs.yml")
    assert "write" not in altdoc["build"]["permissions"].values()
    deploy = altdoc["deploy"]
    assert "needs." not in deploy["env"]["DOCS_SOURCE_DIR"], "the build job must not choose the folder"
    site = downloads(deploy)[0]["with"]["path"]
    assert site.startswith("${{ runner.temp }}/")
    inputs = [s.get("with") or {} for s in deploy["steps"]]
    folders = [w[k] for w in inputs for k in ("folder", "source-dir") if k in w]
    assert len(folders) == 5 and all(f.startswith(site + "/") for f in folders), folders


def case_altdoc_uploads_the_nojekyll_file():
    steps = jobs(WORKFLOWS / "altdoc-multiversion-docs.yml")["build"]["steps"]
    upload = next(s for s in steps if "actions/upload-artifact@" in str(s.get("uses", "")))
    assert "site-root/" in upload["with"]["path"].split()
    assert upload["with"].get("include-hidden-files") is True, "the artifact would leave out .nojekyll"


def case_altdoc_publishes_no_gitignore_file():
    steps = jobs(WORKFLOWS / "altdoc-multiversion-docs.yml")["build"]["steps"]
    names = [s.get("name", "") for s in steps]
    remove = names.index("Remove .gitignore files from the built site")
    assert remove + 1 == names.index("Stage build artifacts"), "nothing may write a .gitignore after it"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kept = [root / "pkg/docs/.nojekyll", root / "pkg/docs/man/f.html", root / "pkg/altdoc/.gitignore"]
        gone = [root / "pkg/docs/.gitignore", root / "pkg/docs/man/.gitignore", root / "site-latest-tag-bootstrap/.gitignore"]
        for file in kept + gone:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        for _ in range(2):  # the second time, one folder is missing, as on most runs
            subprocess.run(["bash", "-e", "-c", steps[remove]["run"]], cwd=root, check=True,
                           env={**os.environ, "DOCS_SOURCE_DIR": "pkg"})
            assert all(f.exists() for f in kept) and not any(f.exists() for f in gone)
            if (root / "site-latest-tag-bootstrap").exists():
                (root / "site-latest-tag-bootstrap").rmdir()


def case_altdoc_refuses_other_subdirectories():
    steps = jobs(WORKFLOWS / "altdoc-multiversion-docs.yml")["deploy"]["steps"]
    uses = [str(s.get("uses", "")) for s in steps]
    check = next(i for i, s in enumerate(steps) if "unexpected docs subdirectory" in s.get("name", ""))
    first_deploy = next(i for i, u in enumerate(uses) if "github-pages-deploy-action@" in u)
    assert check < first_deploy and "if" not in steps[check]
    for subdir, status in [("", 0), ("dev", 0), ("latest-tag", 0), ("../.git", 1), ("dev/../../.git", 1),
                           ("dev\n../.git", 1), ("v1.0.0", 1), ("/tmp", 1), ("Dev", 1), (" dev", 1)]:
        done = subprocess.run(["bash", "-e", "-c", steps[check]["run"]], capture_output=True, text=True,
                              env={**os.environ, "subdir": subdir})
        assert done.returncode == status, subdir
        assert ".git" not in done.stdout, "the value can hold a workflow command, so don't print it"


for name, case in sorted(globals().items()):
    if name.startswith("case_"):
        case()
        print("ok", name)
