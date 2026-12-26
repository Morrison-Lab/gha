#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Append each submodule bump's own changes to a saved PR diff.

A submodule bump is one line in a PR's diff: the old commit id becomes a new
one. The review job's checkout holds neither the old commit nor the range
between them, so a reviewer could only answer "Blocked on human review"
(ai-config#6543, Morrison-Lab/mcsg#140). This reads the range from GitHub's
compare API and appends it to the diff file the reviewer already reads.

Usage: append_submodule_diffs.py DIFF_FILE OWNER/REPO

Run it from the repository checkout, whose `.gitmodules` names each
submodule's URL. It only adds text: a range that cannot be read, such as one in
a private repository the token cannot see, gets a line saying so, and the exit
status is 0 whatever GitHub answers.
"""
import json
import re
import subprocess
import sys

BUMP = re.compile(
    r"^diff --git a/(?P<path>[^\n]+) b/(?P=path)\n"
    r"(?:(?!diff --git )[^\n]*\n)*?"
    r"@@ -1 \+1 @@[^\n]*\n"
    r"-Subproject commit (?P<old>[0-9a-f]{40})\n"
    r"\+Subproject commit (?P<new>[0-9a-f]{40})(?:-dirty)?$",
    re.MULTILINE)
GITHUB_URL = re.compile(
    r"(?:https://(?:[^@/\s]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])"
    r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?")
SIBLING_URL = re.compile(r"\.\./([\w-][\w.-]*?)(?:\.git)?/?")
PATCH_BUDGET = 200_000
FILE_CAP = 300


def run(argv):
    """The command's stdout, or None when it fails."""
    done = subprocess.run(argv, capture_output=True, encoding="utf-8",
                          errors="replace", check=False)
    return done.stdout if done.returncode == 0 else None


def submodule_urls():
    """Map each submodule path in `.gitmodules` to its URL."""
    listing = run(["git", "config", "-f", ".gitmodules", "--get-regexp",
                   r"^submodule\..*\.(path|url)$"]) or ""
    fields = {}
    for line in listing.splitlines():
        key, _, value = line.partition(" ")
        name, _, field = key.rpartition(".")
        fields.setdefault(name, {})[field] = value
    return {f["path"]: f["url"] for f in fields.values() if "path" in f and "url" in f}


def github_repo(url, repo):
    """`owner/name` of a GitHub submodule URL, or None. `../name` is a sibling of REPO."""
    match = GITHUB_URL.fullmatch(url)
    if match:
        return f"{match[1]}/{match[2]}"
    match = SIBLING_URL.fullmatch(url)
    return f"{repo.split('/')[0]}/{match[1]}" if match else None


def compare(sub, base, head):
    """GitHub's comparison of two commits of SUB, or None when it cannot be read."""
    raw = run(["gh", "api", f"repos/{sub}/compare/{base}...{head}"])
    try:
        found = json.loads(raw or "")
    except ValueError:
        return None
    return found if isinstance(found, dict) and "files" in found else None


def render_files(files):
    """Every changed file by name, with patches until the size budget is spent."""
    lines, spent, left_out = [], 0, 0
    for changed in files:
        name = changed["filename"]
        lines.append(f"diff --git a/{changed.get('previous_filename') or name} b/{name}"
                     f" ({changed['status']}, +{changed['additions']} -{changed['deletions']})")
        patch = changed.get("patch") or "[GitHub gives no patch for this file]"
        if spent + len(patch) > PATCH_BUDGET:
            left_out += 1
            continue
        spent += len(patch)
        lines.append(patch)
    if len(files) >= FILE_CAP:
        lines.append(f"[GitHub lists at most {FILE_CAP} files; there may be more]")
    if left_out:
        lines.append(f"[{left_out} patch(es) left out to keep this file readable]")
    return lines


def describe(path, old, new, repo, urls):
    """The lines that describe one bump."""
    lines = ["", f"### Submodule {path}: {old} -> {new}",
             "### Added by the review workflow from GitHub's compare API."
             " These changes are in the submodule, not in this pull request's own files."]
    sub = github_repo(urls.get(path, ""), repo)
    if not sub:
        return lines + ["The submodule has no GitHub URL in .gitmodules, so its changes were not read."]
    found = compare(sub, old, new)
    if found is None:
        return lines + [f"Could not read {sub}'s changes between the two commits"
                        " (a private repository, or a commit GitHub does not have)."]
    lines.append(f"{sub}: the new commit is {found['status']} relative to the old one"
                 f" ({found.get('ahead_by', 0)} ahead, {found.get('behind_by', 0)} behind).")
    lines += [f"  {c['sha'][:9]} {c['commit']['message'].splitlines()[0]}"
              for c in found.get("commits", []) if c["commit"]["message"]]
    if found.get("behind_by"):
        lost = compare(sub, new, old)
        lines.append("The old commit has changes that the new one lacks."
                     " The patches in this first list are what the bump REMOVES, shown as they were added:")
        lines += render_files(lost["files"]) if lost else ["[could not read them]"]
        lines.append("What the bump adds:")
    return lines + (render_files(found["files"]) or ["No files changed."])


def main(argv):
    """Append a section for each bump in the diff file; 0 always."""
    target, repo = argv
    with open(target, encoding="utf-8", errors="replace", newline="") as handle:
        bumps = [m.group("path", "old", "new") for m in BUMP.finditer(handle.read())]
    if not bumps:
        return 0
    urls = submodule_urls()
    lines = [line for bump in bumps for line in describe(*bump, repo, urls)]
    with open(target, "a", encoding="utf-8", errors="replace") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"Added the changes of {len(bumps)} submodule bump(s) to the saved diff.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
