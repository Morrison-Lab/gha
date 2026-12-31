# check-one-function-per-file: allow-multiple
"""Which files of a repository are copies that a sync workflow writes.

Such a file is changed in the repository that owns it, so a check that judges
what a pull request writes should pass over it.
"""

import hashlib
import json
import subprocess

import diffscope

# The keys that vendor-shared-files writes on every manifest entry. A manifest of
# one source repository names that repository only at its top, so `source_repo`
# is not among them.
MANIFEST_KEYS = ("path", "source_path", "commit", "sha256", "source_url")


def manifest_entries(path):
    """The entries of a sync-shared-fragments manifest, or [] for another JSON file."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    entries = data.get("files") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    return [e for e in entries
            if isinstance(e, dict) and all(isinstance(e.get(k), str) for k in MANIFEST_KEYS)]


def synced_copies(changed):
    """The changed files that sync-shared-fragments.yml copied in, and its manifests.

    Such a file is written and reviewed in the repository that owns it. The
    manifest that names it may be any tracked JSON file. A copy whose hash
    differs from the manifest was edited here, so it counts (gha#3032).
    """
    manifests = diffscope.git_paths(["ls-files", "--", "*.json"]) or []
    found = set()
    for manifest in manifests:
        entries = manifest_entries(manifest)
        if entries:
            found.add(manifest)
        for entry in entries:
            if entry["path"] not in changed:
                continue
            blob = subprocess.run(["git", "show", f"HEAD:{entry['path']}"],
                                  capture_output=True, check=False)
            digest = hashlib.sha256(blob.stdout).hexdigest()
            if blob.returncode == 0 and digest == entry["sha256"]:
                found.add(entry["path"])
    return frozenset(found)
