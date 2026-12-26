#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Tests for append_submodule_diffs.py, run against a stub `gh`."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
OLD, NEW = "a" * 40, "b" * 40
BUMP = (f"diff --git a/latex-macros b/latex-macros\nindex aaaaaaa..bbbbbbb 160000\n"
        f"--- a/latex-macros\n+++ b/latex-macros\n@@ -1 +1 @@\n"
        f"-Subproject commit {OLD}\n+Subproject commit {NEW}\n")
OWN = "diff --git a/x.md b/x.md\n--- a/x.md\n+++ b/x.md\n@@ -1 +1 @@\n-old\n+new\n"
STUB = """#!/usr/bin/env python3
import json, os, sys
answers = json.load(open(os.environ["GH_ANSWERS"], encoding="utf-8"))
if sys.argv[1:3] == ["pr", "diff"]:
    sys.stdout.write(answers["diff"])
elif sys.argv[2] in answers:
    print(json.dumps(answers[sys.argv[2]]))
else:
    sys.exit(1)
"""


def answer(status="ahead", behind=0, files=None, message="Add \\\\len\n\nbody"):
    """A compare API answer."""
    files = files if files is not None else [
        {"filename": "macros.qmd", "status": "modified", "additions": 1,
         "deletions": 0, "patch": "@@ -1 +1,2 @@\n a\n+\\providecommand{\\len}{x}"}]
    return {"status": status, "ahead_by": 1, "behind_by": behind, "files": files,
            "commits": [{"sha": "c" * 40, "commit": {"message": message}}]}


def saved(diff=BUMP, answers=None, url="https://github.com/Morrison-Lab/macros.git"):
    """The diff file save-pr-diff.sh leaves for DIFF, with the stub's ANSWERS."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "bin").mkdir()
        stub = root / "bin" / "gh"
        stub.write_text(STUB, encoding="utf-8")
        stub.chmod(0o755)
        if url:
            (root / ".gitmodules").write_text(
                f'[submodule "latex-macros"]\n\tpath = latex-macros\n\turl = {url}\n',
                encoding="utf-8")
        target = root / "pr.diff"
        (root / "answers").write_text(
            json.dumps({"diff": diff, **(answers or {})}), encoding="utf-8")
        env = dict(os.environ, PATH=f"{root / 'bin'}:{os.environ['PATH']}",
                   GH_ANSWERS=str(root / "answers"),
                   PR_NUMBER="7", REPO="Morrison-Lab/mcsg", TARGET_PATH=str(target),
                   GITHUB_OUTPUT=str(root / "out"))
        done = subprocess.run(["bash", str(SCRIPTS / "save-pr-diff.sh")], cwd=root, env=env,
                              capture_output=True, encoding="utf-8", errors="replace", check=False)
        assert done.returncode == 0, done.stderr
        assert (root / "out").read_text(encoding="utf-8") == f"path={target}\n"
        return target.read_text(encoding="utf-8")


def main():
    """Run the cases; 1 when any fails."""
    forward = f"repos/Morrison-Lab/macros/compare/{OLD}...{NEW}"
    back = f"repos/Morrison-Lab/macros/compare/{NEW}...{OLD}"
    big = [{"filename": f"f{n}.txt", "status": "added", "additions": 1, "deletions": 0,
            "patch": str(n) * 150_000} for n in range(2)]
    lost = [{"filename": "gone.qmd", "status": "added", "additions": 1, "deletions": 0}]
    ahead = saved(answers={forward: answer()})
    behind = saved(answers={forward: answer("behind", 1, []), back: answer(files=lost)})
    capped = saved(answers={forward: answer(files=big)})
    text_only = OWN.replace("-old", f"-Subproject commit {OLD}").replace(
        "+new", f"+Subproject commit {NEW}").replace("@@ -1 +1 @@", "@@ -3 +3 @@")
    cases = {
        "a bump gets the submodule's patch, commits and status":
            ahead.startswith(BUMP) and "+\\providecommand{\\len}{x}" in ahead
            and "ccccccccc Add" in ahead and "body" not in ahead
            and "is ahead relative" in ahead and "1 ahead, 0 behind" in ahead,
        "a PR with no bump is saved unchanged": saved(OWN) == OWN,
        "a bump beside other files is found": "providecommand" in saved(
            OWN + BUMP + OWN, {forward: answer()}),
        "text that quotes a bump elsewhere in a file is not one": saved(text_only) == text_only,
        "a bump that goes back lists what it removes":
            "what the bump REMOVES" in behind and "gone.qmd" in behind
            and "No files changed." in behind,
        "a patch past the size budget is named, not shown":
            "f1.txt" in capped and "1 patch(es) left out" in capped and "1" * 100 not in capped,
        "a file GitHub gives no patch for says so": "GitHub gives no patch" in behind,
        "an unreadable range says so": "Could not read Morrison-Lab/macros's changes" in saved(),
        "a submodule off GitHub says so": "no GitHub URL" in saved(url="https://gitlab.com/a/b.git"),
        "a missing .gitmodules says so": "no GitHub URL" in saved(url=""),
    }
    for url in ("../macros.git", "../macros",
                "git@github.com:Morrison-Lab/macros.git",  # phi-allow (a git URL)
                "ssh://git@github.com/Morrison-Lab/macros",  # phi-allow (a git URL)
                "https://github.com/Morrison-Lab/macros/"):
        cases[f"the URL {url} is read"] = "providecommand" in saved(
            answers={forward: answer()}, url=url)
    failed = [name for name, passed in cases.items() if not passed]
    for name in failed:
        print(f"::error::FAIL: {name}")
    print(f"append_submodule_diffs: {len(cases)} cases, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
