#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an ``include`` shortcode that pulls a file out of a git submodule.

The lab's notes sites share content by linking to it, with a cross-site
reference such as ``@mcs:def-function``, rather than by including another
site's ``_subfiles/`` through a submodule (Morrison-Lab/gha#2404). An include
from a submodule makes one site render another site's page fragments, so a
rename or deletion in the other repository breaks this one, and the fragment
now has two homes. ``latex-macros/`` is the one submodule meant to be
included, and is allowed by default.

The check reads the submodule paths from ``.gitmodules`` and needs no
submodule checked out. A shortcode's path is resolved the ways Quarto can
resolve it: from the project root when it starts with ``/``, and otherwise
from the including file's directory and from each directory above it, since a
nested include resolves against the top-level page that includes the file.
The shortcode is reported when any of those resolutions lands inside a
submodule that is not allowed.

What is not counted: an escaped shortcode (``{{</* include ... */>}}``), which
Quarto prints rather than expands. A shortcode inside a code fence or an HTML
comment still counts, because Quarto expands shortcodes there too.

``<!-- check-submodule-includes: allow: <reason> -->`` on the shortcode's line,
or on the line before it, exempts it. A pragma with no reason exempts nothing.

Design notes, in the model of ``check-equation-labels``:

- **Diff-scoped by default.** A shortcode is reported when the diff adds its
  line. A moved line (deleted with the same text) is not new.
- **Skip, not fall back.** With no base ref, or an uncomputable diff, the
  check skips with a warning. ``CSI_WHOLE_TREE=true`` measures a corpus.
- **Fails by default** (``CSI_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CSI_BASE_REF, CSI_GLOBS, CSI_PATHS_IGNORE, CSI_ALLOW_SUBMODULES, CSI_FAIL,
  CSI_WHOLE_TREE.
  CSI_ORPHANS       "true" (the default) => also warn about a subfile that no
                    page includes, when the diff edits it or removes its
                    include. Never fails. See ``orphan_subfiles.py``.
"""

import os
import posixpath
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import orphan_subfiles  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md *.Rmd"
DEFAULT_ALLOW = "latex-macros"
_DEFAULT_FAIL = True
_DEFAULT_ORPHANS = True

# An unescaped include shortcode; `{{</* include */>}}` does not match.
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\"[^\"]+\"|'[^']+'|[^\s>]+)\s*>\}\}")
ALLOW_RE = re.compile(
    r"<!--\s*check-submodule-includes:\s*allow:\s*(\S[^>]*?)\s*-->")


class Finding(NamedTuple):
    line: int       # 1-based
    target: str     # the path as the shortcode writes it
    submodule: str  # the submodule it resolves into


def submodule_paths(gitmodules: Optional[List[str]]) -> List[str]:
    """Submodule paths from ``git config --get-regexp path`` output lines."""
    paths = []
    for line in gitmodules or []:
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].endswith(".path"):
            paths.append(parts[1].strip().strip("/"))
    return paths


def resolutions(rel: str, target: str) -> List[str]:
    """The repository paths an include target can resolve to."""
    if target.startswith("/"):
        return [posixpath.normpath(target.lstrip("/"))]
    out = []
    directory = posixpath.dirname(rel)
    while True:
        joined = posixpath.normpath(posixpath.join(directory, target))
        if not joined.startswith("../") and joined != "..":
            out.append(joined)
        if not directory:
            break
        directory = posixpath.dirname(directory)
    return out


def _inside(path: str, sub: str) -> bool:
    return path == sub or path.startswith(sub + "/")


def scan_file(rel: str, lines: List[str], blocked: List[str]) -> List[Finding]:
    """Each include in a file that resolves into a blocked submodule."""
    findings = []
    for i, text in enumerate(lines):
        for m in INCLUDE_RE.finditer(text):
            target = m.group(1).strip("\"'")
            hit = next((sub for path in resolutions(rel, target)
                        for sub in blocked if _inside(path, sub)), None)
            if hit and not _allowed(lines, i):
                findings.append(Finding(i + 1, target, hit))
    return findings


def _allowed(lines: List[str], idx: int) -> bool:
    """Whether an allow pragma with a reason sits on or just above the line."""
    for j in (idx, idx - 1):
        if 0 <= j < len(lines) and ALLOW_RE.search(lines[j]):
            return True
    return False


def format_message(f: Finding) -> str:
    return (f"This include pulls '{f.target}' out of the '{f.submodule}' "
            f"submodule. A notes site does not include another site's files: "
            f"link to the content with a cross-site reference such as "
            f"@{posixpath.basename(f.submodule)}:<id>, or move a fragment that "
            f"only this site shows into this repository (Morrison-Lab/gha#2404).")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              allow: List[str], whole_tree: bool) -> Report:
    config = diffscope.run_git(["config", "-f", ".gitmodules",
                                "--get-regexp", r"^submodule\..*\.path$"])
    allowed = {a.strip("/") for a in allow}
    blocked = [s for s in submodule_paths((config or "").splitlines())
               if s not in allowed]
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        keep = wanted[rel]
        if any(_inside(rel, sub) for sub in blocked):
            continue
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        lines += len(content) if keep is None else len(keep)
        if not blocked:
            continue
        for f in scan_file(rel, content, blocked):
            if keep is None or f.line in keep:
                findings.append((rel, f))
    return Report(findings, files, lines, False)


def report_orphans(base_ref: str, ignores: list, whole_tree: bool) -> None:
    """Warn about each subfile in scope that no page shows."""
    orphans = [rel for rel in orphan_subfiles.orphan_subfiles()
               if not diffscope.ignored(rel, ignores)]
    if not whole_tree:
        base = (diffscope.run_git(["merge-base", base_ref, "HEAD"]) or "").strip()
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", base])
        changed = diffscope.git_paths(["diff", "--name-only", "--diff-filter=d", base])
        if diff is None or changed is None:
            print(f"::warning::Skipping the orphan-subfile rule: could not diff against '{base_ref}'.")
            return
        _, deleted = diffscope.parse_diff(diff)
        orphans = orphan_subfiles.touched(orphans, set(changed), deleted)
    for rel in orphans:
        print(f"::warning file={diffscope.escape_property(rel)},line=1::"
              f"{orphan_subfiles.orphan_message(rel)}")
    print(f"{len(orphans)} subfile(s) in scope that no page includes.")


def main() -> int:
    base_ref = os.environ.get("CSI_BASE_REF", "").strip()
    globs = os.environ.get("CSI_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CSI_PATHS_IGNORE", "")))
    allow = diffscope.split_list(
        os.environ.get("CSI_ALLOW_SUBMODULES", DEFAULT_ALLOW))
    fail = diffscope.env_flag("CSI_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CSI_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, allow, whole_tree)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the submodule-include check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every include the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"(scope: {scope}).")
    if diffscope.env_flag("CSI_ORPHANS", _DEFAULT_ORPHANS):
        report_orphans(base_ref, ignores, whole_tree)
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.line}::{format_message(f)}")
    if not report.findings:
        print("No examined include reaches into a submodule.")
        return 0
    print(f"\n{len(report.findings)} include(s) from a submodule.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
