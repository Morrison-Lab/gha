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

A page split off from existing pages is not new either (gha#2531): it adds no
topic, so there is nothing new to survey. An added page counts as split off
when more than half of its content lines were deleted from pages that existed
at the merge base, in the same diff. Content lines leave out the front matter,
blank lines and div fences, which any two pages share. Copied text is not
moved text: when the old page keeps its lines, the new page still needs a row.

The sources file is also validated whenever it is read: its header must be
exactly the ten columns the rule names, and ``kind`` and ``outcome`` must take
the rule's values. A ``none found`` row may leave them empty.

An ``adapt-public`` row whose license is NonCommercial or ShareAlike (an
``NC`` or ``SA`` token, as in ``CC BY-NC-SA 4.0``, or the words spelled out,
as in ``Attribution-NonCommercial-ShareAlike 4.0``) also needs a license
notice: each page in its ``covers``, with the files it includes, must hold
the row's ``license`` text, because the notes' own prose is CC BY and the
adapted item keeps its source's terms (Ezra's choice of 2026-12-17). The
comparison ignores case and runs of whitespace. Notices are checked when the
PR edits the sources file or a covered page or one of its includes, and on a
whole-tree run. A covered page that does not exist, or an include that
cannot be read, is reported, since the notice may have been in it.

``<!-- check-sources-record: allow: <reason> -->`` anywhere in a page exempts
it from needing a row, for a page that teaches no subject matter (a syllabus
stub, an index). A pragma with no reason exempts nothing. Neither the pragma
nor ``paths-ignore`` lifts a license notice: a page that adapts an NC or SA
work keeps its terms wherever it sits.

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

NOTICE_TOKEN_RE = re.compile(r"(?<![A-Za-z])(NC|SA)(?![A-Za-z])")
NOTICE_WORD_RE = re.compile(r"non[-\s]?commercial|share[-\s]?alike",
                            re.IGNORECASE)
DIV_FENCE_RE = re.compile(r"^\s*:{3,}")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+([^\s>]+)\s*>\}\}")

ALLOW_RE = re.compile(
    r"<!--\s*check-sources-record:\s*allow:\s*(\S[^>]*?)\s*-->")


class Finding(NamedTuple):
    path: str   # the file the annotation points at
    line: int   # 1-based; 0 for no line
    message: str


class Notice(NamedTuple):
    line: int        # the row's line in the sources file
    license: str
    pages: List[str]


class Sources(NamedTuple):
    covered: Set[str]
    problems: List[Finding]
    notices: List[Notice]


def read_sources(rel: str, text: Optional[str]) -> Sources:
    """The pages a sources file covers, and what is wrong with the file."""
    if text is None:
        return Sources(set(), [], [])
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    problems: List[Finding] = []
    if not rows or [c.strip() for c in rows[0]] != COLUMNS:
        found = ",".join(rows[0]) if rows else "(empty file)"
        problems.append(Finding(rel, 1, (
            f"The header must be exactly '{','.join(COLUMNS)}', "
            f"but it is '{found}' ({RULE}).")))
        return Sources(set(), problems, [])
    covered: Set[str] = set()
    notices: List[Notice] = []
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
        row_pages = [page.strip().removeprefix("./")
                     for page in record["covers"].split(";")]
        row_pages = [page for page in row_pages if page]
        covered.update(row_pages)
        if needs_notice(record["outcome"], record["license"]):
            notices.append(Notice(number, record["license"], row_pages))
    return Sources(covered, problems, notices)


def needs_notice(outcome: str, license_text: str) -> bool:
    """An adapted NC or SA work must carry its own license line."""
    return (outcome == "adapt-public"
            and bool(NOTICE_TOKEN_RE.search(license_text)
                     or NOTICE_WORD_RE.search(license_text)))


def _squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def with_includes(page: str) -> List[str]:
    """The page and every file it includes, as Quarto resolves them.

    A nested include resolves against the top-level page's directory, so
    every path is joined to the page's directory (or the root, for a leading
    ``/``). A file that cannot be read is listed too, so a diff that deletes
    it still selects the row, and ``notice_findings`` reports it.
    """
    root = posixpath.dirname(page)
    seen: List[str] = []
    todo = [page]
    while todo:
        rel = todo.pop()
        if rel in seen:
            continue
        seen.append(rel)
        text = _read(rel)
        if text is None:
            continue
        for target in INCLUDE_RE.findall(text):
            target = target.strip("\"'")
            joined = (target.lstrip("/") if target.startswith("/")
                      else posixpath.join(root, target))
            todo.append(posixpath.normpath(joined))
    return seen


def notice_findings(sources: str, notices: List[Notice],
                    changed: Optional[Set[str]]) -> List[Finding]:
    """Covered pages of adapted NC or SA works that lack the license text.

    With ``changed`` given (a diff run), a row is checked only when the PR
    touched the sources file or one of the row's page files.
    """
    findings: List[Finding] = []
    for notice in notices:
        files_by_page = {page: with_includes(page) for page in notice.pages}
        if changed is not None and sources not in changed and not any(
                rel in changed
                for files in files_by_page.values() for rel in files):
            continue
        want = _squash(notice.license)
        for page, files in files_by_page.items():
            texts = {rel: _read(rel) for rel in files}
            missing = [rel for rel, text in texts.items() if text is None]
            if page in missing:
                findings.append(Finding(sources, notice.line, (
                    f"Row {notice.line} of {sources} names '{page}' in "
                    f"'covers', but that page does not exist. Correct the "
                    f"path, or drop it from 'covers' if the page is gone "
                    f"({RULE}).")))
                continue
            if missing:
                findings.append(Finding(page, 1, (
                    f"This page includes {', '.join(missing)}, which "
                    f"cannot be read, so the '{notice.license}' notice for "
                    f"row {notice.line} of {sources} cannot be checked. "
                    f"Fix the include path ({RULE}).")))
                continue
            text = _squash(" ".join(texts.values()))
            if want in text:
                continue
            findings.append(Finding(page, 1, (
                f"Row {notice.line} of {sources} adapts a "
                f"'{notice.license}' work into this page, so the adapted "
                f"item needs its own credit and license line holding "
                f"'{notice.license}', such as 'Adapted from <title> by "
                f"<author>, {notice.license}'. The notes' own prose is "
                f"CC BY, and an NC or SA item keeps its source's terms "
                f"({RULE}).")))
    return findings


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


def content_lines(lines: List[str]) -> List[str]:
    """The lines that carry a page's content.

    Front matter, blank lines and div fences are left out, because unrelated
    pages share them.
    """
    start = 0
    if lines and lines[0].strip() == "---":
        ends = [i for i, line in enumerate(lines[1:], start=1)
                if line.strip() in ("---", "...")]
        start = ends[0] + 1 if ends else 0
    return [line for line in lines[start:]
            if line.strip() and not DIV_FENCE_RE.match(line)]


def is_split_off(page: str, deleted: Set[str]) -> bool:
    """Whether most of an added page's content moved out of existing pages."""
    content = content_lines(diffscope.read_lines(page) or [])
    moved = sum(line in deleted for line in content)
    return 2 * moved > len(content)


def deleted_page_lines(base_ref: str, pages: List[str]) -> Optional[Set[str]]:
    """The lines the diff deletes from pages, subfiles left out."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    changed = diffscope.git_paths(["diff", "--name-only", "--diff-filter=MD",
                                   "--no-renames", base.strip(), "--", *pages])
    if changed is None:
        return None
    old_pages = [rel for rel in changed if rel and is_page(rel)]
    if not old_pages:
        return set()
    diff = diffscope.run_git(["diff", "-U0", "--no-renames", "--no-ext-diff",
                              "--no-color", base.strip(), "--", *old_pages])
    return None if diff is None else diffscope.parse_diff(diff)[1]


def changed_files(base_ref: str) -> Optional[Set[str]]:
    """Every path the diff touches since the merge base."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    out = diffscope.git_paths(["diff", "--name-only", base.strip()])
    return None if out is None else {rel for rel in out if rel}


def run_check(base_ref: str, pages: List[str], sources: str, ignores: list,
              whole_tree: bool) -> Report:
    changed: Optional[Set[str]] = None
    deleted: Set[str] = set()
    if whole_tree:
        listed = diffscope.git_paths(["ls-files", "--", *pages])
        validate = True
    else:
        if not base_ref:
            return Report([], 0, True)
        listed = new_pages(base_ref, pages)
        changed = changed_files(base_ref) if listed is not None else None
        validate = changed is not None and sources in changed
        if listed:
            deleted = deleted_page_lines(base_ref, pages) or set()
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
        if is_split_off(page, deleted):
            print(f"{page}: split off from existing pages, so it needs no row.")
            continue
        findings.append(Finding(page, 1,
                                missing_message(page, sources,
                                                text is not None)))
    if whole_tree or changed is not None:
        findings.extend(notice_findings(sources, record.notices, changed))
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
