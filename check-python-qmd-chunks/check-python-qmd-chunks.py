#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Lint the Python chunks of Quarto files with the lab's Ruff configuration.

The chunks of one ``.qmd`` file share a Python session, so they are joined into
one source file, in document order, and linted together. A finding is reported
at its line in the ``.qmd`` file.

- **Diff-scoped by default.** Only findings on lines added since the merge base
  are reported, so editing a page does not bring up its older findings
  (Morrison-Lab/lds#4283). A line that only moved is not new.
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``CPQ_WHOLE_TREE=true`` reports every finding.
- **Blocking by default** (``CPQ_FAIL`` defaults to true). When Ruff cannot run,
  the check exits 2 whatever ``CPQ_FAIL`` says.

The configuration is the repository's own ``ruff.toml``, or the lab's
(``ruff.toml`` beside this script, a copy of Morrison-Lab/psc's
``python/ruff.toml``) when the repository has none.

Formatting is not checked: ``ruff format`` deletes the trailing semicolons that
lds puts after plotting calls to hide their return values.

Chunks are lecture snippets, not modules, so these rules are not applied:

- D1: missing docstrings.
- E402 and I001: imports sit in the chunk that needs them, not at the top.
- B018: a bare expression displays its value.
- E703: a trailing semicolon hides a call's return value, as lds requires.
- F821 and F401: a subfile shares names with the page that includes it, and R
  chunks supply ``r``, so a name can be defined or used elsewhere.
- E501 on a ``#|`` line: a chunk option, such as a caption, is not Python.

Configuration (environment variables, set by the composite action):
  CPQ_BASE_REF, CPQ_WHOLE_TREE, CPQ_GLOBS, CPQ_PATHS_IGNORE, CPQ_CONFIG, CPQ_FAIL.
"""

import os
import re
import sys
import tempfile
from pathlib import Path
from typing import List, NamedTuple, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402
import rufflint  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
OPEN_FENCE = re.compile(r"^(\s*)(`{3,})\{python[ ,}]")


class Finding(NamedTuple):
    line: int
    message: str


def extract_chunks(lines: List[str]) -> Tuple[List[str], List[int]]:
    """The joined source lines of the Python chunks, and each one's 1-based qmd line."""
    source: List[str] = []
    line_map: List[int] = []
    fence = indent = ""
    for number, line in enumerate(lines, start=1):
        if not fence:
            opened = OPEN_FENCE.match(line)
            if opened:
                indent, fence = opened.groups()
                if source:  # two blank lines between chunks
                    source.extend(["", ""])
                    line_map.extend([number, number])
            continue
        stripped = line.strip()
        # CommonMark: a closing fence is at least as long as the opener.
        if stripped.startswith(fence) and not stripped.strip("`"):
            fence = ""
            continue
        # A chunk inside a callout or list item is indented as a whole.
        source.append(line[len(indent):] if line.startswith(indent) else line)
        line_map.append(number)
    return source, line_map


def lint(lines: List[str], config: Path) -> List[Finding]:
    """The findings in the Python chunks of one file."""
    source, line_map = extract_chunks(lines)
    if not any(line.strip() for line in source):
        return []
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch) / "chunks.py"
        target.write_text("\n".join(source) + "\n", encoding="utf-8")
        findings = rufflint.run_ruff([str(target)], config, "--ignore", rufflint.PAGE_IGNORES)
    out = []
    for found in findings:
        row = min(found["location"]["row"], len(source)) - 1
        if found["code"] == "E501" and source[row].lstrip().startswith("#|"):
            continue
        out.append(Finding(line_map[row], f"{found['code']}: {found['message']}"))
    return out


def main() -> int:
    whole_tree = diffscope.env_flag("CPQ_WHOLE_TREE", False)
    fail = diffscope.env_flag("CPQ_FAIL", True)
    globs = os.environ.get("CPQ_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CPQ_PATHS_IGNORE", "")))
    try:
        config = rufflint.find_config(os.environ.get("CPQ_CONFIG", ""))
    except rufflint.CannotRun as problem:
        print(f"::error::The Python chunk check could not run. {problem}")
        return 2
    wanted = rufflint.wanted_lines(os.environ.get("CPQ_BASE_REF", "").strip(), whole_tree, globs)
    if wanted is None:
        print("Skipping the Python chunk check for this run (no base to compare with; "
              "not falling back to a whole-tree scan).")
        return 0

    severity = "error" if fail else "warning"
    examined = count = 0
    try:
        for path in sorted(wanted):
            keep = wanted[path]
            lines = None if diffscope.ignored(path, ignores) else diffscope.read_lines(path)
            if not lines or keep == set() or not any(map(OPEN_FENCE.match, lines)):
                continue
            examined += 1
            for finding in lint(lines, config):
                if keep is None or finding.line in keep:
                    count += 1
                    print(f"::{severity} file={diffscope.escape_property(path)},"
                          f"line={finding.line}::{finding.message}")
    except rufflint.CannotRun as problem:
        print(f"::error::The Python chunk check could not run. {problem}")
        return 2
    scope = "whole tree" if whole_tree else "lines added since the merge base"
    print(f"Linted the Python chunks of {examined} file(s) (scope: {scope}): {count} finding(s).")
    return 1 if count and fail else 0


if __name__ == "__main__":
    sys.exit(main())
