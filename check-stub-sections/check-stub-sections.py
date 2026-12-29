#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a heading whose section only says that its content is on another page.

The lab's rule (Ezra, 2026-12-11; psw ``chapters/teaching.qmd``, "Split a
page before it grows too long", as revised in psw#810): when content moves to another page, the old
page keeps no stub section for it. A stub heading shows in the table of
contents and gets a slide of its own as if it were content, and its only
reader is one who knew the old page. Links to the old ids keep working once
the site redirects them (a moved-anchors include, a site's ``anchor-index.json``, or
``site-xrefs.lua``), and the sidebar and the previous/next arrows lead to the
new page.

A section is the text from a heading to the next heading of any level,
outside code fences, HTML comments and divs (a heading inside a div is a div
title, not a section). A section is a stub when all of these hold:

- its body is short: at most ``MAX_BODY_LINES`` lines of text, ignoring blank
  lines, ``{{< slidebreak >}}``-style shortcodes and comments;
- its body holds no code fence, div, list, table, image or ``include``
  shortcode (an include brings in content this check cannot see);
- its body links to another page (a link whose target is not a bare ``#id``);
- every sentence of its body says where content went, with "moved" wording
  ("moved to", "has moved", "now lives") or location wording ("is on the
  [X](x.qmd) page", "are on five pages of their own", "is on its own page").
  A section that also says something else, such as an introduction ending in
  "X moved to [Y](y.qmd)", is not a stub.

``<!-- check-stub-sections: allow: <reason> -->`` in the section exempts it.
A pragma with no reason exempts nothing.

Design notes, in the model of ``check-lone-subfloats``:

- **Diff-scoped by default.** A stub is reported when its heading or body
  holds a line the diff adds. A moved line (deleted with the same text) is
  not new, so re-ordering a page does not flag stubs it already had.
- **Skip, not fall back.** With no base ref, or an uncomputable diff, the
  check skips with a warning. ``CSS_WHOLE_TREE=true`` measures a corpus.
- **Fails by default** (``CSS_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CSS_BASE_REF, CSS_GLOBS, CSS_PATHS_IGNORE, CSS_FAIL, CSS_WHOLE_TREE.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ods = _load_sibling("check-one-div-per-subfile")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
MAX_BODY_LINES = 8

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
# A shortcode alone on its line, such as {{< slidebreak >}} or {{< pagebreak >}}.
SHORTCODE_LINE_RE = re.compile(r"^\s*\{\{<\s*[\w-]+[^>]*>\}\}\s*$")
INCLUDE_RE = re.compile(r"\{\{<\s*include\b")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
TABLE_RE = re.compile(r"^\s*\|")
IMAGE_RE = re.compile(r"!\[")
# A Markdown link whose target is another page, not a bare #id on this one.
OTHER_PAGE_LINK_RE = re.compile(r"\]\((?!#)[^)\s]+\)")
MOVED_RE = re.compile(
    r"\b(?:moved|has\s+moved|have\s+moved|now\s+lives?|now\s+(?:is|are)\s+on)\b",
    re.IGNORECASE)
# "is on the [X](x.qmd) page", "are on the page [X](x.qmd)",
# "is on its own page", "are on five pages of their own".
LOCATION_RE = re.compile(
    r"\b(?:is|are)\s+on\s+"
    r"(?:the\s+\[[^\]]*\]\([^)]*\)\s+pages?\b"
    r"|the\s+pages?\s+\["
    r"|(?:its|their)\s+own\s+pages?\b"
    r"|\w+\s+pages?\s+of\s+(?:its|their)\s+own\b)",
    re.IGNORECASE)
# A sentence ends at ., ! or ? followed by space and a capital, link or citation.
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[@])")
ALLOW_RE = re.compile(r"<!--\s*check-stub-sections:\s*allow:\s*(?!-->)\S")


class Finding(NamedTuple):
    line: int   # the heading's 1-based line
    start: int  # span the diff must touch
    end: int
    title: str


class _Section:
    def __init__(self, line: int, title: str):
        self.line = line
        self.title = title
        self.end = line
        self.body: List[str] = []  # text lines, comments removed
        self.structural = False    # holds a fence, div, list, table, image or include
        self.allow = False

    def judge(self) -> Optional[Finding]:
        if self.allow or self.structural or not self.body:
            return None
        if len(self.body) > MAX_BODY_LINES:
            return None
        text = " ".join(line.strip() for line in self.body)
        if not OTHER_PAGE_LINK_RE.search(text):
            return None
        sentences = [x for x in SENTENCE_SPLIT_RE.split(text) if x.strip()]
        if not all(MOVED_RE.search(x) or LOCATION_RE.search(x) for x in sentences):
            return None  # the section says something besides where content is
        return Finding(self.line, self.line, self.end, self.title)


def scan_file(lines: List[str]) -> List[Finding]:
    """Every stub-section finding in a document, unscoped."""
    findings: List[Finding] = []
    section: Optional[_Section] = None
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    depth = 0
    in_front_matter = bool(lines) and lines[0].strip() == "---"

    def close() -> None:
        if section is not None:
            f = section.judge()
            if f:
                findings.append(f)

    for idx, raw in enumerate(lines):
        n = idx + 1
        if in_front_matter:
            if idx > 0 and raw.strip() in ("---", "..."):
                in_front_matter = False
            continue
        if section is not None and fence is None and ALLOW_RE.search(raw):
            section.allow = True
        if fence is not None:
            m = ods.FENCE_RE.match(raw)
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            if section is not None:
                section.end = n
            continue
        text, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(text)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            if section is not None:
                section.structural = True
                section.end = n
            continue
        dm = ods.DIV_RE.match(text)
        if dm:
            depth = depth + 1 if dm.group(2) else max(depth - 1, 0)
            if section is not None:
                section.structural = True
                section.end = n
            continue
        hm = HEADING_RE.match(text)
        if hm and depth == 0:
            close()
            title = re.sub(r"\s*\{[^}]*\}\s*$", "", hm.group(2))
            section = _Section(n, title)
            continue
        if section is None:
            continue
        section.end = n
        if depth > 0 or not text.strip():
            continue
        if SHORTCODE_LINE_RE.match(text) and not INCLUDE_RE.search(text):
            continue
        if (INCLUDE_RE.search(text) or LIST_RE.match(text) or TABLE_RE.match(text)
                or IMAGE_RE.search(text)):
            section.structural = True
            continue
        section.body.append(text)
    close()
    return findings


def format_message(f: Finding) -> str:
    return (f'The section "{f.title}" only says that its content is on another '
            "page: a stub left by a move. Fix: make sure its old ids redirect "
            "to the new page (add them to the page's moved-anchors include if "
            "the site's anchor-index.json does not already cover them), then "
            "delete the section. If the page must point to it, say so in a sentence or list "
            "item of a section that has content of its own, not under a heading")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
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
            # Losing its indent can make a line a stub section (gha#3175).
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and not deleted.at_same_indent(text)}

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for f in scan_file(content):
            if keep is None or any(f.start <= n <= f.end for n in keep):
                findings.append((rel, f))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CSS_BASE_REF", "").strip()
    globs = os.environ.get("CSS_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CSS_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CSS_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CSS_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the stub-section check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every stub the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"(scope: {scope}).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.line}::{format_message(f)}")
    if not report.findings:
        print("No examined section is a stub that points to another page.")
        return 0
    print(f"\n{len(report.findings)} stub section(s) found.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
