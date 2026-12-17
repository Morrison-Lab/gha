#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Fail a PR that adds a new notes page with no row in the sources record.

Morrison-Lab/ai-config's ``shared/workflow/survey-open-materials.md`` says to
survey openly licensed course materials before writing a new module or
chapter, and to record each work found, or one ``none found`` row, in the
repository's ``data/sources.csv`` (Morrison-Lab/gha#2509). A deny hook cannot
see whether a survey happened, but a pull request can show its record: each
new page must be named in the ``covers`` column of some row.

A new page is a file the diff adds (renames are not new) that matches
``pages`` (default ``chapters/*.qmd``) and whose base name does not start with
``_`` (a subfile is not a page). It is covered when a row's ``covers`` field,
split on ``;``, holds the page's path.

The sources file is also validated whenever it is read: its header must be
exactly the ten columns the rule names, and ``kind`` and ``outcome`` must take
the rule's values. A ``none found`` row may leave them empty.

``<!-- check-sources-record: allow: <reason> -->`` anywhere in a page exempts
it, for a page that teaches no subject matter (a syllabus stub, an index). A
pragma with no reason exempts nothing.

Design notes, in the model of ``check-submodule-includes``:

- **Diff-scoped by default.** Only pages the diff adds are checked; a page
  that already existed at the base is never reported.
- **Skip, not fall back.** With no base ref, or an uncomputable diff, the
  check skips with a warning. ``CSR_WHOLE_TREE=true`` checks every page, to
  measure a corpus.
- **Fails by default** (``CSR_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CSR_BASE_REF, CSR_PAGES, CSR_SOURCES_FILE, CSR_PATHS_IGNORE, CSR_FAIL,
  CSR_WHOLE_TREE.
"""

import csv
import io
import os
import posixpath
import re
import sys
from typing import List, NamedTuple, Optional, Set

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_PAGES = "chapters/*.qmd"
DEFAULT_SOURCES = "data/sources.csv"
_DEFAULT_FAIL = True

COLUMNS = ["title", "authors", "url", "kind", "license", "license_source",
           "checked", "outcome", "covers", "notes"]
KINDS = {"textbook", "course-site", "slides", "problem-bank", "tool", "video",
         "other"}
OUTCOMES = {"link-only", "adapt-private", "adapt-public", "skip"}
NONE_FOUND = "none found"
RULE = ("Morrison-Lab/ai-config shared/workflow/survey-open-materials.md, "
        "Morrison-Lab/gha#2509")

ALLOW_RE = re.compile(
    r"<!--\s*check-sources-record:\s*allow:\s*(\S[^>]*?)\s*-->")


class Finding(NamedTuple):
    path: str   # the file the annotation points at
    line: int   # 1-based; 0 for no line
    message: str


class Sources(NamedTuple):
    covered: Set[str]
    problems: List[Finding]


def read_sources(rel: str, text: Optional[str]) -> Sources:
    """The pages a sources file covers, and what is wrong with the file."""
    if text is None:
        return Sources(set(), [])
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    problems: List[Finding] = []
    if not rows or [c.strip() for c in rows[0]] != COLUMNS:
        found = ",".join(rows[0]) if rows else "(empty file)"
        problems.append(Finding(rel, 1, (
            f"The header must be exactly '{','.join(COLUMNS)}', "
            f"but it is '{found}' ({RULE}).")))
        return Sources(set(), problems)
    covered: Set[str] = set()
    for number, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(COLUMNS):
            problems.append(Finding(rel, number, (
                f"This row has {len(row)} field(s), not {len(COLUMNS)}; "
                f"quote a field that holds a comma.")))
            continue
        record = dict(zip(COLUMNS, (cell.strip() for cell in row)))
        none_found = record["title"].lower() == NONE_FOUND
        for column, allowed in (("kind", KINDS), ("outcome", OUTCOMES)):
            value = record[column]
            if value in allowed or (none_found and not value):
                continue
            problems.append(Finding(rel, number, (
                f"'{value}' is not a {column}: use one of "
                f"{', '.join(sorted(allowed))} ({RULE}).")))
        for page in record["covers"].split(";"):
            page = page.strip().removeprefix("./")
            if page:
                covered.add(page)
    return Sources(covered, problems)


def is_page(rel: str) -> bool:
    return not posixpath.basename(rel).startswith("_")


def allowed(text: Optional[str]) -> bool:
    return bool(text and ALLOW_RE.search(text))


def _read(rel: str) -> Optional[str]:
    lines = diffscope.read_lines(rel)
    return None if lines is None else "\n".join(lines) + "\n"


def missing_message(page: str, sources: str, exists: bool) -> str:
    if not exists:
        return (f"This page needs a row in {sources}, which does not "
                f"exist. Survey openly licensed materials on its topic and "
                f"record each work found, or one '{NONE_FOUND}' row, with the "
                f"columns {','.join(COLUMNS)} and this page in 'covers' "
                f"({RULE}).")
    return (f"No row of {sources} names this page in its 'covers' column. "
            f"Survey openly licensed materials on its topic and record each "
            f"work found, or one '{NONE_FOUND}' row, with '{page}' in "
            f"'covers' ({RULE}).")


class Report(NamedTuple):
    findings: List[Finding]
    pages: int
    skipped: bool


def new_pages(base_ref: str, pages: List[str]) -> Optional[List[str]]:
    """Pages the diff adds since the merge base, or None when it cannot."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    out = diffscope.git_paths(["diff", "--name-only", "--diff-filter=A",
                               "-M", base.strip(), "--", *pages])
    return out


def sources_changed(base_ref: str, sources: str) -> bool:
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return False
    out = diffscope.git_paths(["diff", "--name-only", base.strip(), "--",
                               sources])
    return bool(out)


def run_check(base_ref: str, pages: List[str], sources: str, ignores: list,
              whole_tree: bool) -> Report:
    if whole_tree:
        listed = diffscope.git_paths(["ls-files", "--", *pages])
        validate = True
    else:
        if not base_ref:
            return Report([], 0, True)
        listed = new_pages(base_ref, pages)
        validate = listed is not None and sources_changed(base_ref, sources)
    if listed is None:
        return Report([], 0, True)
    targets = sorted(rel for rel in listed
                     if rel and is_page(rel)
                     and not diffscope.ignored(rel, ignores))

    findings: List[Finding] = []
    text = _read(sources)
    record = read_sources(sources, text)
    if targets or validate:
        findings.extend(record.problems)
    for page in targets:
        if page in record.covered or allowed(_read(page)):
            continue
        findings.append(Finding(page, 1,
                                missing_message(page, sources,
                                                text is not None)))
    return Report(findings, len(targets), False)


def main() -> int:
    base_ref = os.environ.get("CSR_BASE_REF", "").strip()
    pages = (os.environ.get("CSR_PAGES", DEFAULT_PAGES).split()
             or DEFAULT_PAGES.split())
    sources = (os.environ.get("CSR_SOURCES_FILE", DEFAULT_SOURCES).strip()
               or DEFAULT_SOURCES)
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CSR_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CSR_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CSR_WHOLE_TREE", False)

    report = run_check(base_ref, pages, sources, ignores, whole_tree)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the sources-record check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"report every page written before the rule)."
        )
        return 0

    scope = "every page" if whole_tree else f"pages added since {base_ref}"
    print(f"Examined {report.pages} page(s) against {sources} "
          f"(scope: {scope}).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        location = f"file={f.path}" + (f",line={f.line}" if f.line else "")
        print(f"::{severity} {location}::{f.message}")
    if not report.findings:
        print("Every examined page has a row in the sources record.")
        return 0
    print(f"\n{len(report.findings)} sources-record finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
