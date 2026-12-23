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
``_`` (a subfile is not a page), and that no file matching ``pages`` includes
(a partial named without the ``_``, gha#2519). It is covered when a row's ``covers`` field,
split on ``;``, holds the page's path.

A page split off from existing pages is not new either (gha#2531): it adds no
topic, so there is nothing new to survey. An added page counts as split off
when more than half of its lines of text came out of pages that existed at the
merge base, in the same diff. Code, comments, div fences, and lines of fewer
than four words are not counted, since pages on unrelated topics share them.
An include counts as one line, the text of a subfile the diff adds counts as
the page's own too, and each removed line counts once. Copied
text is not moved text: when an old page, or its renamed copy, keeps the lines,
the new page still needs a row. A page with fewer than five counted lines is
never a split, because a line or two could match by chance (a chosen floor).
Measured on lds on 2026-12-19, the new pages of the open page splits took 0.70
to 0.96 of their text from existing pages, and none of the 86 pages with five
or more counted lines shares over 0.38 of its text with another.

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
cannot be read, is reported, since the notice may have been in it. An
include inside a git submodule that ``.gitmodules`` names is left out of the
search, since it is another repository's text and CI often leaves it empty.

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
from collections import Counter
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
import mdmask  # noqa: E402

DEFAULT_PAGES = "chapters/*.qmd"
DEFAULT_SOURCES = "data/sources.csv"
_DEFAULT_FAIL = True
MIN_WORDS = 4
MIN_LINES = 5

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
HEADING_ATTRIBUTES_RE = re.compile(r"\{[^{}]*\}\s*$")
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
        for target in INCLUDE_RE.findall(mdmask.replace_comments(text)):
            target = target.strip("\"'")
            joined = (target.lstrip("/") if target.startswith("/")
                      else posixpath.join(root, target))
            todo.append(posixpath.normpath(joined))
    return seen


def included_files(pages: List[str]) -> Set[str]:
    """Files that a tracked file matching ``pages`` includes.

    An includer outside ``pages``, such as a slides file that includes a whole
    chapter, does not count, since that chapter is still a page of its own.
    """
    found: Set[str] = set()
    for rel in diffscope.git_paths(["ls-files", "--", *pages]) or []:
        if rel:
            found.update(with_includes(rel)[1:])
    return found


def submodule_paths() -> List[str]:
    """Submodule paths that ``.gitmodules`` names, with no trailing slash."""
    config = diffscope.run_git(["config", "-f", ".gitmodules",
                                "--get-regexp", r"^submodule\..*\.path$"])
    paths = []
    for line in (config or "").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            paths.append(parts[1].strip().strip("/"))
    return paths


def in_submodule(rel: str, submodules: List[str]) -> bool:
    return any(rel == sub or rel.startswith(sub + "/") for sub in submodules)


def notice_findings(sources: str, notices: List[Notice],
                    changed: Optional[Set[str]]) -> List[Finding]:
    """Covered pages of adapted NC or SA works that lack the license text.

    With ``changed`` given (a diff run), a row is checked only when the PR
    touched the sources file or one of the row's page files. An include that
    lies in a git submodule is not this repository's text, and CI often does
    not check the submodule out, so it is left out of the notice search
    rather than reported as unreadable.
    """
    submodules = submodule_paths()
    findings: List[Finding] = []
    for notice in notices:
        files_by_page = {page: with_includes(page) for page in notice.pages}
        if changed is not None and sources not in changed and not any(
                rel in changed
                for files in files_by_page.values() for rel in files):
            continue
        want = _squash(notice.license)
        for page, files in files_by_page.items():
            texts = {rel: _read(rel) for rel in files
                     if rel == page or not in_submodule(rel, submodules)}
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


def added_files(base_ref: str, pages: List[str]) -> Optional[List[str]]:
    """Files the diff adds since the merge base, or None when it cannot.

    ``pages`` are pathspecs; an empty list means the whole tree.
    """
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    out = diffscope.git_paths(["diff", "--name-only", "--diff-filter=A",
                               "-M", base.strip(), "--", *pages])
    return out


def prose_lines(lines: List[str]) -> Optional[List[str]]:
    """A page's lines of text, each without its comments and link targets.

    Front matter, code chunks, div fences, comments, heading attributes and
    lines of fewer than ``MIN_WORDS`` words (a slide break, a math delimiter)
    are left out, because pages on unrelated topics share them. None when a
    code fence or a comment never closes, since the rest cannot be read.
    """
    start = 0
    if lines and lines[0].strip() == "---":
        ends = [i for i, line in enumerate(lines[1:], start=1)
                if line.strip() in ("---", "...")]
        start = ends[0] + 1 if ends else 0
    out: List[str] = []
    fence = ""
    in_comment = False
    for line in lines[start:]:
        mark = None if in_comment else mdmask.FENCE_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2):
                fence = ""
            continue
        # A backtick after the opening run makes the line a code span.
        if mark and not (mark.group(1)[0] == "`" and "`" in line[mark.end(1):]):
            fence = mark.group(1)
            continue
        if in_comment:
            _, closed, line = line.partition("-->")
            if not closed:
                continue
            in_comment = False
        line = mdmask.CODE_SPAN_RE.sub(
            lambda m: m.group(0).replace("<!--", "<!"), line)
        line = mdmask.replace_comments(line)
        line, opened, _ = line.partition("<!--")
        in_comment = bool(opened)
        if DIV_FENCE_RE.match(line):
            continue
        if line.startswith("#"):
            line = HEADING_ATTRIBUTES_RE.sub("", line)
        line = " ".join(diffscope.strip_links(line).split())
        if len(line.split()) >= MIN_WORDS:
            out.append(line)
    return None if fence or in_comment else out


def removed_prose(base_ref: str, pages: List[str],
                  added: List[str]) -> Optional[Counter]:
    """Text lines that existing pages lost since the merge base, with counts.

    A line that a changed page still holds, or that a page renamed to any
    path holds, was not lost. ``added`` are the new pages, whose copies are
    the ones being judged. A page that cannot be read counts as losing nothing.
    """
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    base = base.strip()
    touched = diffscope.git_paths(["diff", "--name-only", "--no-renames",
                                   base, "--", *pages])
    renamed = diffscope.git_paths(["diff", "--name-only", "--diff-filter=R",
                                   "-M", base])
    if touched is None or renamed is None:
        return None
    before: Counter = Counter()
    after: Counter = Counter()
    for rel in touched:
        if not rel or not is_page(rel) or rel in added:
            continue
        old = diffscope.run_git(["show", f"{base}:{rel}"])
        was = prose_lines((old or "").splitlines())
        now = prose_lines(diffscope.read_lines(rel) or [])
        if was is None or now is None:
            continue
        before.update(was)
        after.update(now)
    for rel in renamed:
        if rel.endswith(".qmd") and (rel not in touched or not is_page(rel)):
            after.update(prose_lines(diffscope.read_lines(rel) or []) or [])
    return before - after


def take_split(page: str, removed: Counter, new_files: Set[str]) -> bool:
    """Whether most of a new page's text came out of existing pages.

    The text of a subfile the diff adds (``new_files``) counts as the page's
    own. The text the page took leaves ``removed``, so two new pages cannot
    both claim one removed line.
    """
    text: Counter = Counter()
    readable = True
    for rel in with_includes(page):
        if rel != page and rel not in new_files:
            continue
        lines = prose_lines(diffscope.read_lines(rel) or [])
        readable = readable and lines is not None
        text.update(lines or [])
    moved = text & removed
    removed.subtract(moved)
    total = sum(text.values())
    return (readable and total >= MIN_LINES
            and 2 * sum(moved.values()) > total)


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
    removed: Optional[Counter] = Counter()
    new_files: Set[str] = set()
    if whole_tree:
        listed = diffscope.git_paths(["ls-files", "--", *pages])
        validate = True
    else:
        if not base_ref:
            return Report([], 0, True)
        listed = added_files(base_ref, pages)
        changed = changed_files(base_ref) if listed is not None else None
        validate = changed is not None and sources in changed
        if listed:
            new_files = set(added_files(base_ref, []) or [])
            removed = removed_prose(base_ref, pages, listed)
            if removed is None:
                print("::warning::Could not read what existing pages lost, so a "
                      "page split off from them is reported as new.")
    if listed is None:
        return Report([], 0, True)
    # A partial stays in `listed`, so that it still claims the text it took (exempt),
    # unless a new page includes it, since that page counts the text as its own.
    partials = included_files(pages) if any(map(is_page, filter(None, listed))) else set()
    targets = sorted(rel for rel in listed
                     if rel and is_page(rel) and rel not in partials
                     and not diffscope.ignored(rel, ignores))

    findings: List[Finding] = []
    text = _read(sources)
    record = read_sources(sources, text)
    if targets or validate:
        findings.extend(record.problems)
    exempt = [page for page in listed if page and is_page(page)
              and (page not in targets or page in record.covered
                   or allowed(_read(page)))]
    if removed:
        in_new_pages = {rel for page in targets for rel in with_includes(page)
                        if rel != page}
        for page in exempt:
            if page not in in_new_pages:
                take_split(page, removed, new_files)
    for page in targets:
        if page in exempt:
            continue
        if removed and take_split(page, removed, new_files):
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
        location = f"file={diffscope.escape_property(f.path)}" + (f",line={f.line}" if f.line else "")
        print(f"::{severity} {location}::{f.message}")
    if not report.findings:
        print("Every examined page has a row in the sources record or needs none.")
        return 0
    print(f"\n{len(report.findings)} sources-record finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
