#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Fail when a change edits a file that the shared-file sync keeps up to date.

A site receives its shared files (the theme picker, the lab's Quarto
extensions) from their home repositories, through ``vendor-shared-files``.
An edit made to a received copy reaches no other site, and the next sync
overwrites it (ai-config#6964).

The sync writes a manifest, ``.github/site-scaffolding.json``, that holds
each copy's sha256 and the address of its source. So the check needs no
network and no list of sync branches: it compares each file with its own
record. A sync's own pull request updates the file and its record together,
and passes.

- **Diff-scoped.** Only a record whose file the change edits or deletes is
  compared, or every record when the change edits the manifest itself.
- **Skip, not fall back.** With no manifest, no base ref, or a diff git cannot
  read, the check skips.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).

Configuration (environment variables, set by the composite action):
  SYNCED_FILES_BASE_REF  Git ref whose merge base with HEAD is compared.
  SYNCED_FILES_MANIFEST  Path of the manifest (default: .github/site-scaffolding.json).
  SYNCED_FILES_PATHS_IGNORE  Comma/newline-separated globs of copies that are not
                checked.
  SYNCED_FILES_FAIL      Fail on an edited copy (default: true).
"""

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402

DEFAULT_MANIFEST = ".github/site-scaffolding.json"
_DEFAULT_FAIL = True


def problem(record: Dict[str, str]) -> Optional[str]:
    """How a copy departs from its record, or None when it matches."""
    path = Path(record["path"])
    if not path.is_file():
        return "deleted"
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        return "edited"
    return None


def message(record: Dict[str, str], what: str, manifest: str) -> str:
    """What to do about one copy that a change edited or deleted."""
    if what == "deleted":
        return (f"{record['path']} is deleted, but {manifest} still lists it, so the next sync can bring it back. "
                f"Delete its entry too, and take it out of the sync workflow's dest-files if it is there.")
    return (f"{record['path']} is a copy that the shared-file sync overwrites, and this change edits it. "
            f"Edit {record['source_url']} instead: the sync brings the change here and to every other site.")


def main() -> int:
    base_ref = os.environ.get("SYNCED_FILES_BASE_REF", "").strip()
    manifest = os.environ.get("SYNCED_FILES_MANIFEST", "").strip() or DEFAULT_MANIFEST
    fail = diffscope.env_flag("SYNCED_FILES_FAIL", _DEFAULT_FAIL)

    if not Path(manifest).is_file():
        print(f"Skipping the synced-files check (no {manifest}).")
        return 0
    if not base_ref:
        print("Skipping the synced-files check for this run (no base-ref given).")
        return 0
    # Against the working tree, which a CI checkout leaves at HEAD, so a local
    # run also sees an edit not yet committed. --no-renames lists a moved
    # copy's old path.
    changed = diffscope.git_paths(["diff", "--name-only", "--no-renames", "--merge-base", base_ref])
    if changed is None:
        print(f"::warning::Skipping the synced-files check for this run (could not "
              f"diff against the merge base of '{base_ref}').")
        return 0
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("SYNCED_FILES_PATHS_IGNORE", "")))
    records: List[Dict[str, str]] = [
        r for r in json.loads(Path(manifest).read_text(encoding="utf-8"))["files"]
        if (manifest in changed or r["path"] in changed) and not diffscope.ignored(r["path"], ignores)
    ]
    found = [(r, what) for r in records if (what := problem(r))]
    print(f"{len(records)} synced file(s) compared with {manifest}; {len(found)} edited or deleted.")
    severity = "error" if fail else "warning"
    for record, what in found:
        print(f"::{severity} file={diffscope.escape_property(record['path'])}::{message(record, what, manifest)}")
    return 1 if found and fail else 0


if __name__ == "__main__":
    sys.exit(main())
