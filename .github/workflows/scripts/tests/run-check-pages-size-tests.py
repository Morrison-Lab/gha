#!/usr/bin/env python3
"""Run check-pages-size.py against a stub `gh`, and check that both deploy
workflows call it at the right point (gha#2240).

    python3 run-check-pages-size-tests.py
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ACTION = ROOT / ".github" / "actions" / "check-pages-size"
MB = 1_000_000
FAILURES = []

# The stub answers from a JSON file: {"<ref>": tree, "<ref>?recursive=1": tree}.
STUB = """#!/usr/bin/env python3
import json, os, sys
key = sys.argv[2].split("/git/trees/")[1]
answers = json.load(open(os.environ["STUB_ANSWERS"]))
if key not in answers:
    sys.exit("gh: Not Found (HTTP 404)")
if isinstance(answers[key], str):
    sys.exit(answers[key])
print(json.dumps(answers[key]))
"""


def blob(path, mb):
    return {"path": path, "type": "blob", "sha": "b", "size": mb * MB}


def tree(*entries, truncated=False):
    return {"tree": list(entries), "truncated": truncated}


def check(name, answers, want_code, want=(), unwanted=(), local_mb=None, **env):
    """Run the script and compare its exit status and output."""
    with tempfile.TemporaryDirectory() as tmp:
        stub = Path(tmp, "gh")
        stub.write_text(STUB)
        stub.chmod(0o755)
        Path(tmp, "answers.json").write_text(json.dumps(answers))
        if local_mb is not None:
            site = Path(tmp, "site", "deep")
            site.mkdir(parents=True)
            with open(site / "page.html", "wb") as page:
                page.truncate(local_mb * MB)
            env["CPZ_WITH_DIR"] = str(site.parent)
        run = subprocess.run(
            [sys.executable, str(ACTION / "check-pages-size.py")],
            capture_output=True, text=True,
            env={"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                 "STUB_ANSWERS": str(Path(tmp, "answers.json")),
                 "GITHUB_REPOSITORY": "o/r", "CPZ_MAX_MB": "100", **env})
    out = run.stdout + run.stderr
    expect(name, run.returncode == want_code
           and all(w in out for w in want)
           and not any(u in out for u in unwanted), f"exit {run.returncode}: {out}")


def expect(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILURES.append(name)
        print(f"     {detail}")


def branch(*entries, **kw):
    return {"gh-pages?recursive=1": tree(*entries, **kw)}


SITE = [blob("index.html", 40), blob("pr-preview/pr-1/a.html", 30),
        blob("pr-preview/pr-2/a.html", 10),
        {"path": "pr-preview", "type": "tree", "sha": "t"}]

check("a branch within the budget passes", branch(*SITE), 0,
      ["holds 80 MB in 3 part(s)"])
check("a branch exactly at the budget passes", branch(*SITE), 0, CPZ_MAX_MB="80")
check("a branch over the budget fails and names the largest parts",
      branch(*SITE), 1,
      ["::error::gh-pages holds 80 MB, over the 79 MB budget",
       "the main site (40 MB), pr-preview/pr-1 (30 MB), pr-preview/pr-2 (10 MB)",
       "cleanup-pr-previews.yml"], CPZ_MAX_MB="79")
check("a new preview is counted before it is pushed", branch(*SITE), 1,
      ["would hold 101 MB", "pr-preview/pr-3 (21 MB)"],
      local_mb=21, CPZ_REPLACE_PATH="pr-preview/pr-3")
check("a preview that is replaced is not counted twice", branch(*SITE), 0,
      ["holds 100 MB"], local_mb=50, CPZ_REPLACE_PATH="pr-preview/pr-1")
check("replacing pr-1 leaves pr-10 counted",
      branch(blob("pr-preview/pr-10/a.html", 90)), 1, ["pr-preview/pr-10 (90 MB)"],
      local_mb=20, CPZ_REPLACE_PATH="pr-preview/pr-1")
check("a file beside the previews belongs to the main site",
      branch(blob("pr-preview/index.html", 200)), 1, ["the main site (200 MB)"])
check("a listing that GitHub cut short is read level by level", {
    "gh-pages?recursive=1": tree(blob("index.html", 1), truncated=True),
    "gh-pages": tree(blob("index.html", 1),
                     {"path": "pr-preview", "type": "tree", "sha": "p"}),
    "p?recursive=1": tree(blob("pr-7/a.html", 120))},
    1, ["holds 121 MB", "pr-preview/pr-7 (120 MB)"])
check("a level that GitHub cannot list in full is a warning, not a pass", {
    "gh-pages?recursive=1": tree(truncated=True), "gh-pages": tree(truncated=True)},
    0, ["::warning::The size of gh-pages was not checked"], ["within the"])
check("no gh-pages branch yet: only the new preview counts", {}, 0,
      ["holds 5 MB"], ["::warning::"],
      local_mb=5, CPZ_REPLACE_PATH="pr-preview/pr-1")
check("a failed read is a warning and holds nothing back",
      {"gh-pages?recursive=1": "gh: Server Error (HTTP 502)"}, 0,
      ["::warning::", "HTTP 502"], ["within the"])
check("an answer with no listing is a warning",
      {"gh-pages?recursive=1": {"message": "odd"}}, 0, ["::warning::"])
check("0 turns the check off without a read",
      {"gh-pages?recursive=1": "gh: Server Error (HTTP 502)"}, 0,
      ["budget is off"], ["::warning::"], CPZ_MAX_MB="0")
for bad in ("", "1.5", "-3", "lots"):
    check(f"a budget of '{bad}' is an error", branch(*SITE), 2,
          ["::error::"], CPZ_MAX_MB=bad)
check("a missing local directory is an error", branch(*SITE), 2,
      ["no directory"], CPZ_WITH_DIR="/nonexistent/site")

WORKFLOWS = ROOT / ".github" / "workflows"
if (WORKFLOWS / ".restored-from-default-branch").exists():
    print("skip the workflow checks: these are the default branch's workflows")
else:
    call = "uses: Morrison-Lab/gha/.github/actions/check-pages-size@v3"
    deploy = (WORKFLOWS / "preview-deploy.yml").read_text()
    publish = (WORKFLOWS / "quarto-publish.yml").read_text()
    expect("the preview is measured before it is pushed",
           deploy.count(call) == 1
           and deploy.index("id: meta") < deploy.index(call)
           < deploy.index("name: Deploy or remove PR preview"))
    step = deploy[deploy.rindex("- name:", 0, deploy.index(call)):deploy.index(call)]
    expect("the removal of a preview is never held back",
           "if: steps.meta.outputs.action == 'deploy'\n" in step, step)
    expect("the publish is measured after its push",
           publish.count(call) == 1 and publish.index("JamesIves/") < publish.index(call))
    defaults = [re.search(name + r":\n(?:.*\n)*?\s+default: \"?(\d+)", text).group(1)
                for name, text in (("max-site-mb", deploy), ("max-site-mb", publish),
                                   ("max-mb", (ACTION / "action.yml").read_text()))]
    expect("the three defaults agree", len(set(defaults)) == 1, str(defaults))

if FAILURES:
    print(f"::error::{len(FAILURES)} check-pages-size check(s) failed.")
    sys.exit(1)
print("All check-pages-size checks passed.")
