#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a crossref, such as ``@exr-squares``, or a link, such as
``[squares](#exr-squares)``, whose id nothing defines.

Quarto prints a crossref it cannot resolve as ``?@exr-squares`` and goes on
rendering, so the reader sees the broken label and the build stays green
(Morrison-Lab/mcsg#288, csci201g#452). It says nothing at all about a dead
``](#exr-squares)``, which a click leaves where it is (gha#1273). Two scopes:

- ``document`` (for repositories of standalone documents, such as homework
  and exams): the id must be defined in the same document, that is in the
  page or a file it includes, since Quarto numbers a crossref only within the
  document it renders. Dropping the include that brought in an exercise, while
  a later exercise still cites it, is the case this catches.
- ``site`` (the default, for websites, whose cross-page-refs filter resolves
  an id defined on another page): the id must be defined in some ``.qmd`` or
  ``.md`` file under the repository, submodules included. A typo or an id that
  was renamed is the case this catches.

A document is a ``.qmd`` file the globs match whose name does not start with
``_``; it is read with its includes expanded, by ``build-dependency-graph``'s
``expand_traced``, so a finding names the line that holds the crossref.
An id is defined by a ``#id`` in an attribute block (``::: {#exr-x}``,
``## Title {#sec-x}``, ``$$ ... $$ {#eq-x}``, ``![](a.png){#fig-x}``) or by a
``label:`` or ``lst-label:`` chunk option. A numbered subfigure id
(``fig-x-2``) counts as defined when its chunk's label (``fig-x``) is.
An ``aliases="def-old"`` attribute defines the ids it lists, as qwx's
cross-page-refs filter reads it.
Only crossrefs and links with one of the ``prefixes`` count,
so ``@mcs:def-x`` (another site), an email address, and a link to a heading's
automatic id do not.

- **Diff-scoped by default.** The check reads the tree at HEAD and at the
  merge base, and reports the findings the base lacks, matched by document,
  id, and the text of the line. So it reports a crossref left dangling by a
  deleted include or a renamed id, on a line no diff touches.
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``CXT_WHOLE_TREE=true`` reports every finding.
- **Warn-only by default** (``CXT_FAIL`` defaults to false), since in site
  scope an id can come from a submodule that the run did not check out.

``<!-- check-crossref-targets: allow: <reason> -->`` on the crossref's line,
or on the line before it, exempts it. A pragma with no reason exempts nothing.

Configuration (environment variables, set by the composite action):
  CXT_BASE_REF, CXT_WHOLE_TREE, CXT_GLOBS, CXT_PATHS_IGNORE, CXT_FAIL,
  CXT_SCOPE, CXT_PREFIXES.
"""

import fnmatch
import importlib.util
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import basetree  # noqa: E402
import diffscope  # noqa: E402
import mdmask  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "build_dependency_graph_engine",
    HERE.parent / "build-dependency-graph" / "build_dependency_graph.py")
assert _spec is not None and _spec.loader is not None
bdg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bdg)

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
SCOPES = ("site", "document")
DEFAULT_SCOPE = "site"
# Quarto's crossref prefixes.
DEFAULT_PREFIXES = "fig tbl lst eq sec thm lem cor prp cnj def exm exr sol rem alg"
ID_CHARS = r"[\w:.-]*\w"
ALLOW_RE = re.compile(r"<!--\s*check-crossref-targets:\s*allow:\s*[^\s>-][^>]*-->")
FRONT_MATTER_RE = re.compile(r"^---\s*$")
SUBFIGURE_RE = re.compile(r"^(.+)-\d+$")
ALIASES_RE = re.compile(r"\{[^{}]*?\baliases=[\"']([^\"']*)[\"']")
# Folders a site scan never reads: build output, caches, and hidden folders.
SKIP_DIRS = {"_site", "_freeze", "node_modules", "site_libs"}


class Finding(NamedTuple):
    """A crossref or a link whose id nothing defines."""

    document: str
    source: str
    line: int
    id: str
    text: str
    is_link: bool


def patterns(prefixes: List[str]) -> Tuple["re.Pattern[str]", "re.Pattern[str]", "re.Pattern[str]"]:
    """The regexes for a crossref or a link, an attribute-block id, and a chunk label."""
    alt = "|".join(re.escape(p) for p in prefixes)
    ref = re.compile(r"(?:(?<![\w@.\\/])@|(?P<link>\]\(#))(?P<id>(?:%s)-%s)" % (alt, ID_CHARS))
    attr = re.compile(r"\{[^{}]*?#((?:%s)-%s)" % (alt, ID_CHARS))
    label = re.compile(r"^\s*(?:#\||%%\||//\|)\s*(?:lst-)?label:\s*[\"']?((?:%s)-%s)" % (alt, ID_CHARS))
    return ref, attr, label


class Reader:
    """Reads one line stream, masking front matter, comments, and code."""

    def __init__(self, ref: "re.Pattern[str]", attr: "re.Pattern[str]",
                 label: "re.Pattern[str]") -> None:
        self.ref, self.attr, self.label = ref, attr, label

    def scan(self, lines: Iterator[Tuple[str, Path, int]]
             ) -> Tuple[Set[str], List[Tuple[str, Path, int, str, bool]]]:
        """The ids the lines define, and each (id, source, line, text, is a link) they cite.

        The front matter is the ``---`` block on a file's first line; each file
        an include brings in may open with one, and Quarto drops it.
        """
        defined: Set[str] = set()
        cited: List[Tuple[str, Path, int, str, bool]] = []
        fence = ""
        in_comment = False
        front: Optional[Path] = None  # the file whose front matter is open
        allowed_next = False
        for raw, source, number in lines:
            if number == 1 and FRONT_MATTER_RE.match(raw) and not fence:
                front = source
                continue
            if front == source:
                if FRONT_MATTER_RE.match(raw) or raw.strip() == "...":
                    front = None
                continue
            mark = mdmask.FENCE_RE.match(raw)
            if fence:
                # A fence closes only with the same character, at least as long.
                closing = raw.strip()
                if closing and set(closing) == {fence[0]} and len(closing) >= len(fence):
                    fence = ""
                    continue
                found = self.label.match(raw)
                if found:
                    defined.add(found.group(1))
                continue
            if mark and not in_comment:
                fence = mark.group(1)
                continue
            allowed = allowed_next or bool(ALLOW_RE.search(raw))
            allowed_next = bool(ALLOW_RE.search(raw))
            masked, in_comment = mdmask.mask_markdown_line(raw, in_comment)
            defined.update(m.group(1) for m in self.attr.finditer(masked))
            defined.update(id_ for m in ALIASES_RE.finditer(masked) for id_ in m.group(1).split())
            if allowed:
                continue
            cited.extend((m["id"], source, number, raw.strip(), bool(m["link"]))
                         for m in self.ref.finditer(masked))
        return defined, cited


def expanded(page: Path) -> Iterator[Tuple[str, Path, int]]:
    """The lines of ``page`` with its includes expanded."""
    for line, source, number, _ in bdg.expand_traced(page):
        yield line, source, number


def plain(path: Path) -> Iterator[Tuple[str, Path, int]]:
    """The lines of one file, with no include expanded."""
    for number, line in enumerate(bdg.source_lines(path), start=1):
        yield line, path, number


def all_sources(root: Path) -> List[Path]:
    """Every ``.qmd`` and ``.md`` file under ``root``, submodules included, links not followed."""
    found = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
                   and not os.path.islink(os.path.join(directory, d))]
        found.extend(Path(directory) / f for f in files if f.endswith((".qmd", ".md")))
    return sorted(found)


def tree_findings(root: Path, names: List[str], scope: str, reader: Reader) -> List[Finding]:
    """The findings in the tree at ``root`` for the documents named, relative to it."""
    root = root.resolve()

    def rel(path: Path) -> str:
        try:
            return path.resolve().relative_to(root).as_posix()
        except ValueError:
            return path.as_posix()

    pages = {name: reader.scan(expanded((root / name).resolve())) for name in names}
    everywhere: Set[str] = set()
    if scope == "site":
        for path in all_sources(root):
            everywhere |= reader.scan(plain(path))[0]
        for defined, _ in pages.values():
            everywhere |= defined
    found: List[Finding] = []
    for name, (defined, cited) in pages.items():
        known = everywhere if scope == "site" else defined
        found.extend(Finding(name, rel(source), number, id_, text, is_link)
                     for id_, source, number, text, is_link in cited if not resolves(id_, known))
    return found


def resolves(id_: str, known: Set[str]) -> bool:
    """Whether ``id_`` is defined, or is a numbered subfigure of an id that is.

    A chunk labelled ``fig-x`` that draws several plots under ``fig-subcap``
    gives them the ids ``fig-x-1``, ``fig-x-2`` and so on.
    """
    if id_ in known:
        return True
    parent = SUBFIGURE_RE.match(id_)
    return bool(parent) and parent.group(1) in known


def documents(names: Optional[List[str]], globs: List[str], ignores: List["re.Pattern[str]"],
              root: Path) -> List[str]:
    """The documents among ``names``: matched by a glob, not a subfile, not ignored."""
    # As in a git pathspec, a * also matches a slash.
    return sorted(n for n in names or [] if any(fnmatch.fnmatchcase(n, g) for g in globs)
                  and not Path(n).name.startswith("_") and not diffscope.ignored(n, ignores)
                  and (root / n).is_file())


def report(findings: List[Finding], scope: str, fail: bool) -> None:
    """Print one annotation for each crossref or link, naming the documents it dangles in."""
    by_line: Dict[Tuple[str, int, str, bool], List[str]] = {}
    for f in findings:
        by_line.setdefault((f.source, f.line, f.id, f.is_link), []).append(f.document)
    severity = "error" if fail else "warning"
    where = ("in the same document, a page or a file it includes" if scope == "document"
             else "in any .qmd or .md file of the repository")
    for (source, line, id_, is_link), docs in sorted(by_line.items()):
        named = ", ".join(sorted(set(docs)))
        cited = f"](#{id_})" if is_link else f"@{id_}"
        effect = "the link goes nowhere" if is_link else f"Quarto prints ?@{id_}"
        print(f"::{severity} file={diffscope.escape_property(source)},line={line}::"
              f"{cited} names an id that nothing defines {where} (in {named}), so {effect}. "
              "Define it, include the file that does, or drop the "
              f"{'link' if is_link else 'crossref'}. Mark a deliberate use with "
              "<!-- check-crossref-targets: allow: <reason> -->.")


def main() -> int:
    base_ref = os.environ.get("CXT_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CXT_WHOLE_TREE", False)
    fail = diffscope.env_flag("CXT_FAIL", _DEFAULT_FAIL)
    globs = os.environ.get("CXT_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CXT_PATHS_IGNORE", "")))
    scope = os.environ.get("CXT_SCOPE", "").strip() or DEFAULT_SCOPE
    if scope not in SCOPES:
        print(f"::error::unknown scope '{scope}'. The scopes are {', '.join(SCOPES)}.")
        return 2
    prefixes = os.environ.get("CXT_PREFIXES", "").replace(",", " ").split() \
        or DEFAULT_PREFIXES.split()
    reader = Reader(*patterns(prefixes))

    if not whole_tree and not base_ref:
        print("Skipping the crossref-targets check for this run (no base-ref given; "
              "not falling back to a whole-tree scan).")
        return 0
    here = Path.cwd()
    docs_now = documents(diffscope.git_paths(
        ["ls-files", "--cached", "--others", "--exclude-standard"]), globs, ignores, here)
    findings = tree_findings(here, docs_now, scope, reader)
    if not whole_tree:
        with tempfile.TemporaryDirectory() as tmp:
            base_root = basetree.base_snapshot(base_ref, Path(tmp))
            if base_root is None:
                print(f"::warning::Skipping the crossref-targets check for this run (could "
                      f"not read the tree at the merge base of '{base_ref}'; not falling back "
                      "to a whole-tree scan).")
                return 0
            docs_then = documents(basetree.base_paths(base_ref), globs, ignores, base_root)
            known = {(f.document, f.id, f.text, f.is_link)
                     for f in tree_findings(base_root, docs_then, scope, reader)}
        findings = [f for f in findings if (f.document, f.id, f.text, f.is_link) not in known]
    findings = [f for f in findings if not diffscope.ignored(f.source, ignores)]

    span = "whole tree" if whole_tree else f"findings the merge base of {base_ref} does not have"
    print(f"Read {len(docs_now)} document(s) in {scope} scope ({span}).")
    if not findings:
        print("Every crossref and link names an id that is defined.")
        return 0
    report(findings, scope, fail)
    print(f"\n{len(findings)} finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
