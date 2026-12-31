#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Lint the Python files of a repository with the lab's Ruff configuration.

``check-python-qmd-chunks`` does the same for the Python chunks of a page
(gha#3279). Both pick their lines and run Ruff through ``check-common/rufflint.py``.

- **Diff-scoped by default.** Only findings on lines added since the merge base
  are reported, because the lab's older scripts hold thousands of findings.
  A line that only moved is not new.
- **Import order is judged as a block.** Ruff reports I001 at the first import,
  so it is reported when any line of that block was added.
- **Synced copies are passed over.** A file that a sync workflow copied in, and
  that still matches the sync's manifest, is changed in the repository that
  owns it.
- **Page scripts are linted as chunks are.** A script that a page runs shares
  names with that page and shows values, so it gets the chunk check's shorter
  list of rules (``rufflint.PAGE_IGNORES``).
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``PYTHON_FILES_WHOLE_TREE=true`` reports every finding.
- **Blocking by default** (``PYTHON_FILES_FAIL`` defaults to true). When Ruff
  cannot run, the check exits 2 whatever ``PYTHON_FILES_FAIL`` says.

The configuration is the repository's own ``ruff.toml``, or the lab's when the
repository has none. Ruff's ``# noqa: CODE`` comments and the configuration's
``exclude`` and ``per-file-ignores`` work as usual. Formatting is not checked.

Configuration (environment variables, set by the composite action):
  PYTHON_FILES_BASE_REF, PYTHON_FILES_WHOLE_TREE, PYTHON_FILES_GLOBS,
  PYTHON_FILES_PATHS_IGNORE, PYTHON_FILES_PAGE_SCRIPTS, PYTHON_FILES_CONFIG,
  PYTHON_FILES_FAIL.
"""

import os
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402
import rufflint  # noqa: E402
import synced  # noqa: E402

DEFAULT_GLOBS = "*.py"
DEFAULT_PAGE_SCRIPTS = "chapters/**"
_DEFAULT_FAIL = True


class Finding(NamedTuple):
    path: str
    line: int
    message: str


def is_added(found: dict, added: Optional[Set[int]]) -> bool:
    """Whether a Ruff finding is on an added line; None stands for every line."""
    if added is None:
        return True
    first = found["location"]["row"]
    last = found["end_location"]["row"] if found["code"] == "I001" else first
    return not added.isdisjoint(range(first, last + 1))


def lint(paths: List[str], wanted: Dict[str, Optional[Set[int]]], config: Path,
         *options: str) -> List[Finding]:
    """The findings on the wanted lines of the files."""
    if not paths:
        return []
    out = []
    # --force-exclude: Ruff ignores the configuration's `exclude` for named files.
    for found in rufflint.run_ruff(paths, config, "--force-exclude", *options):
        path = os.path.relpath(found["filename"]).replace(os.sep, "/")
        if is_added(found, wanted[path]):
            out.append(Finding(path, found["location"]["row"],
                               f"{found['code']}: {found['message']}"))
    return out


def patterns(name: str, default: str = "") -> list:
    """The compiled glob patterns of one setting; set but empty means none."""
    return diffscope.compile_ignores(diffscope.split_list(os.environ.get(name, default)))


def main() -> int:
    whole_tree = diffscope.env_flag("PYTHON_FILES_WHOLE_TREE", False)
    fail = diffscope.env_flag("PYTHON_FILES_FAIL", _DEFAULT_FAIL)
    globs = (os.environ.get("PYTHON_FILES_GLOBS", "").strip() or DEFAULT_GLOBS).split()
    ignores = patterns("PYTHON_FILES_PATHS_IGNORE")
    page_scripts = patterns("PYTHON_FILES_PAGE_SCRIPTS", DEFAULT_PAGE_SCRIPTS)
    base_ref = os.environ.get("PYTHON_FILES_BASE_REF", "").strip()
    try:
        config = rufflint.find_config(os.environ.get("PYTHON_FILES_CONFIG", ""))
    except rufflint.CannotRun as problem:
        print(f"::error::The Python file check could not run. {problem}")
        return 2
    wanted = rufflint.wanted_lines(base_ref, whole_tree, globs)
    if wanted is None:
        print("Skipping the Python file check for this run (no base to compare with; "
              "not falling back to a whole-tree scan).")
        return 0

    paths = [path for path in sorted(wanted)
             if wanted[path] != set() and Path(path).is_file()
             and not diffscope.ignored(path, ignores)]
    copies = synced.synced_copies(paths)
    paths = [path for path in paths if path not in copies]
    on_pages = [path for path in paths if diffscope.ignored(path, page_scripts)]
    others = [path for path in paths if path not in on_pages]
    try:
        findings = lint(others, wanted, config)
        findings += lint(on_pages, wanted, config, "--ignore", rufflint.PAGE_IGNORES)
    except rufflint.CannotRun as problem:
        print(f"::error::The Python file check could not run. {problem}")
        return 2

    severity = "error" if fail else "warning"
    for finding in sorted(findings):
        print(f"::{severity} file={diffscope.escape_property(finding.path)},"
              f"line={finding.line}::{finding.message}")
    scope = "whole tree" if whole_tree else "lines added since the merge base"
    print(f"Linted {len(paths)} Python file(s) (scope: {scope}): {len(findings)} finding(s).")
    return 1 if findings and fail else 0


if __name__ == "__main__":
    sys.exit(main())
