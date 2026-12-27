#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Fail when a change deletes a kept file without a recorded reason.

Some files stay in a repository even when nothing uses them, such as the
fragments of a question bank, which a later assessment can draw on
(csci201g#452). A change may still delete one for a real reason, and the
reason then goes in a ledger, a Markdown file whose table has a row for each
deleted path::

    | Path | Why it was deleted |
    | --- | --- |
    | `exercises/sets/_exr-old.qmd` | Copied from a textbook's answer key. |

The check lists the files that left the repository between the merge base
and the working tree (HEAD, in a CI checkout): a file deleted outright, and a file renamed to a path that ``globs``
does not match (a rename that stays matched keeps the file). Each one whose
old path ``globs`` matches needs a row in the ledger, as it reads in the
working tree, whose first cell is the path (in backticks or not) and whose second cell is
not empty.

- **Opt-in.** With no ``globs``, the check examines nothing, so the
  content-checks bundle runs it only where a repository names its kept files.
- **Skip, not fall back.** With no base ref, or a diff git cannot read, the
  check skips.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).

Configuration (environment variables, set by the composite action):
  CDF_BASE_REF  Git ref whose merge base with HEAD is compared.
  CDF_GLOBS     Space-separated globs of the kept files; a * also matches
                a slash, as in a git pathspec (default: none).
  CDF_PATHS_IGNORE  Comma/newline-separated globs of kept files whose
                deletion is not checked.
  CDF_LEDGER    Path of the ledger (default: DELETED.md).
  CDF_FAIL      Fail on a deletion with no row (default: true).
"""

import fnmatch
import os
import re
import sys
from pathlib import Path
from typing import Iterable, List, Sequence, Set

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402

DEFAULT_LEDGER = "DELETED.md"
_DEFAULT_FAIL = True
ROW_RE = re.compile(r"^\s*\|\s*`?([^`|]+?)`?\s*\|\s*([^|]*?)\s*\|")


def kept(path: str, globs: List[str], ignores: Sequence["re.Pattern[str]"] = ()) -> bool:
    """Whether a glob matches the path and no ignore pattern skips it."""
    return any(fnmatch.fnmatchcase(path, g) for g in globs) \
        and not diffscope.ignored(path, list(ignores))


def gone(status: str, globs: List[str], ignores: Sequence["re.Pattern[str]"] = ()) -> List[str]:
    """Kept paths that ``git diff --name-status -M`` output shows leaving.

    A deletion counts, and so does a rename to a path that no glob matches.
    """
    out: List[str] = []
    for line in status.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code, old = parts[0], diffscope.unquote_git_path(parts[1])
        if not kept(old, globs, ignores):
            continue
        if code == "D":
            out.append(old)
        elif code.startswith("R") and len(parts) == 3 \
                and not kept(diffscope.unquote_git_path(parts[2]), globs):
            out.append(old)
    return sorted(out)


def recorded(lines: Iterable[str]) -> Set[str]:
    """The paths that the ledger's table rows name with a reason."""
    named: Set[str] = set()
    for line in lines:
        m = ROW_RE.match(line)
        if m and m.group(2) and not set(m.group(2)) <= set("-: "):
            named.add(m.group(1).strip())
    return named


def report(missing: List[str], ledger: str, fail: bool) -> None:
    """Print one annotation for each deletion with no row."""
    severity = "error" if fail else "warning"
    for path in missing:
        print(f"::{severity} file={diffscope.escape_property(path)}::{path} is deleted, "
              f"but {ledger} gives no reason. Keep the file; delete it only for a real "
              f"reason, and add a row for it to {ledger}: | `{path}` | <reason> |.")


def main() -> int:
    base_ref = os.environ.get("CDF_BASE_REF", "").strip()
    globs = os.environ.get("CDF_GLOBS", "").split()
    ledger = os.environ.get("CDF_LEDGER", "").strip() or DEFAULT_LEDGER
    fail = diffscope.env_flag("CDF_FAIL", _DEFAULT_FAIL)

    if not globs:
        print("Skipping the deleted-files check (no globs name the kept files).")
        return 0
    if not base_ref:
        print("Skipping the deleted-files check for this run (no base-ref given).")
        return 0
    # Against the working tree, which a CI checkout leaves at HEAD, so a local
    # run also sees a deletion not yet committed.
    status = diffscope.run_git(["diff", "--name-status", "-M", "--merge-base", base_ref])
    if status is None:
        print(f"::warning::Skipping the deleted-files check for this run (could not "
              f"diff against the merge base of '{base_ref}').")
        return 0
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CDF_PATHS_IGNORE", "")))
    left = gone(status, globs, ignores)
    named = recorded(diffscope.read_lines(ledger) or [])
    missing = [p for p in left if p not in named]
    print(f"{len(left)} kept file(s) deleted since the merge base of {base_ref}; "
          f"{len(missing)} without a row in {ledger}.")
    if not missing:
        return 0
    report(missing, ledger, fail)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
