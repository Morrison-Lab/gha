#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a crossref, such as ``@exr-squares``, or a link, such as
``[squares](#exr-squares)``, whose id nothing defines, and a crossref inside a
formula that no filter resolves.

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

Quarto resolves no crossref inside a formula, so a reason such as
``\\text{(@eq-a)}`` reaches the reader as "@eq-a", whether or not the id is
defined (gha#3238). qwx's ``math-xrefs.lua`` filter turns such an id into a
numbered link, so a document that loads it passes. A document loads it when a
``_quarto*.yml`` or ``_metadata.yml`` in its folder or a folder above it, or its
own front matter, lists the filter or an extension that contributes it.

- **Diff-scoped by default.** The check reads the tree at HEAD and at the
  merge base, and reports the findings the base lacks, matched by document,
  id, and the text of the line. So it reports a crossref left dangling by a
  deleted include or a renamed id, on a line no diff touches.
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``CXT_WHOLE_TREE=true`` reports every finding.
- **Warn-only by default** (``CXT_FAIL`` defaults to false), since in site
  scope an id can come from a submodule that the run did not check out.

``<!-- check-crossref-targets: allow: <reason> -->`` on the crossref's line,
or on the line before it, exempts it. On the line before a ``$$`` display, it
exempts the whole display, since a comment inside would be part of the formula.
A pragma with no reason exempts nothing.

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
# The qwx filter that resolves a crossref inside a formula.
MATH_FILTER = "math-xrefs.lua"
# A YAML list entry that is one word, such as a filter: "- a.lua" or
# "- path: a.lua", or a "path:" key on a line of its own.
LIST_ENTRY_RE = re.compile(
    r"""^\s*(?:-\s+(?:path:\s*)?|path:\s*)["']?([^\s"'#]+)["']?\s*(?:#.*)?$""")
# "filters: [a.lua, b]" on one line.
FLOW_FILTERS_RE = re.compile(r"^\s*filters:\s*\[([^\]]*)\]")
# What a finding is: an id nothing defines, in a crossref or in a link, or a
# crossref inside a formula that no filter resolves.
CROSSREF, LINK, FORMULA = "crossref", "link", "formula"
# Folders a site scan never reads: build output, caches, and hidden folders.
SKIP_DIRS = {"_site", "_freeze", "node_modules", "site_libs"}


class Finding(NamedTuple):
    """A crossref or a link that does not resolve; ``kind`` says how."""

    document: str
    source: str
    line: int
    id: str
    text: str
    kind: str


class Citation(NamedTuple):
    """A crossref or a link, where it is, and whether it is inside a formula."""

    id: str
    source: Path
    line: int
    text: str
    is_link: bool
    in_math: bool


class MathTracker:
    """Finds the formulas on each line, carrying an open ``$$`` display along."""

    def __init__(self) -> None:
        self.in_display = False
        self.display_allowed = False

    def read(self, raw: str, masked: str, allowed: bool) -> Tuple[List[Tuple[int, int]], bool]:
        """The spans of ``masked`` that are math, and whether a pragma covers the line.

        A pragma that covers the line where a display opens covers all of it.
        """
        if not raw.strip(" \t>"):
            self.in_display = False  # a blank line ends a paragraph, and so a display
        opened_before = self.in_display
        spans, self.in_display = mdmask.math_spans(masked, self.in_display)
        if opened_before:
            allowed = allowed or self.display_allowed
        elif self.in_display:
            self.display_allowed = allowed
        return [span for span in spans if is_formula(masked, *span)], allowed


def is_formula(line: str, start: int, end: int) -> bool:
    """Whether Pandoc reads ``line[start:end]``, a span of ``math_spans``, as math.

    In "It costs $5, as @fig-cost shows, not $6", the dollar signs are prices:
    inline math has no space just inside either ``$`` and no digit after it.
    A display, or a part of one, needs no such test.
    """
    opened_inline = line[:start].endswith("$") and not line[:start].endswith("$$")
    if not opened_inline:
        return True
    body, after = line[start:end], line[end:end + 2]
    return (after.startswith("$") and not after[1:].isdigit()
            and bool(body) and not body[0].isspace() and not body[-1].isspace())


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
             ) -> Tuple[Set[str], List[Citation]]:
        """The ids the lines define, and each crossref or link they hold.

        The front matter is the ``---`` block on a file's first line; each file
        an include brings in may open with one, and Quarto drops it.
        """
        defined: Set[str] = set()
        cited: List[Citation] = []
        math = MathTracker()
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
            formulas, allowed = math.read(raw, masked, allowed)
            if allowed:
                continue
            cited.extend(Citation(m["id"], source, number, raw.strip(), bool(m["link"]),
                                  any(start <= m.start() < end for start, end in formulas))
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


def listed(lines: List[str]) -> Set[str]:
    """The one-word list entries of YAML ``lines``, filters among them."""
    entries: Set[str] = set()
    for line in lines:
        entry, flow = LIST_ENTRY_RE.match(line), FLOW_FILTERS_RE.match(line)
        if entry:
            entries.add(entry.group(1))
        elif flow:
            entries.update(item.strip(" \"'") for item in flow.group(1).split(","))
    return entries


def front_matter(page: Path) -> List[str]:
    """The lines of the page's front matter, or none."""
    lines = bdg.source_lines(page)
    if not lines or not FRONT_MATTER_RE.match(lines[0]):
        return []
    end = next((n for n, line in enumerate(lines[1:], 1) if line.strip() in ("---", "...")), 0)
    return lines[1:end]


def contributes_math_filter(folder: Path, name: str) -> bool:
    """Whether ``name`` is an extension under ``folder`` that contributes the filter.

    Quarto finds ``qwx`` in ``_extensions/qwx`` or in any owner's folder, such
    as ``_extensions/Morrison-Lab/qwx``.
    """
    top = folder / "_extensions"
    homes = [top, *(p for p in top.iterdir() if p.is_dir())] if top.is_dir() else []
    configs = [home / name / f"_extension.{end}" for home in homes for end in ("yml", "yaml")]
    # os.path.isfile, since a list entry can be too long to be a file name.
    return any(is_math_filter(entry) for config in configs if os.path.isfile(config)
               for entry in listed(bdg.source_lines(config)))


def is_math_filter(entry: str) -> bool:
    """Whether the filter entry names the file ``math-xrefs.lua``, in any folder."""
    return entry.rsplit("/", 1)[-1] == MATH_FILTER


def loads_math_filter(root: Path, page: Path) -> bool:
    """Whether ``page``, or a config file that covers it, loads the filter."""
    folders = [f for f in page.parents if f == root or root in f.parents]
    configs = [config for folder in folders for pattern in ("_quarto*.y*ml", "_metadata.y*ml")
               for config in sorted(folder.glob(pattern))]
    entries = listed(front_matter(page))
    for config in configs:
        entries |= listed(bdg.source_lines(config))
    return any(is_math_filter(entry) for entry in entries) or any(
        contributes_math_filter(folder, entry) for folder in folders for entry in entries)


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
        raw_math = (any(c.in_math for c in cited)
                    and not loads_math_filter(root, root / name))
        for c in cited:
            if raw_math and c.in_math:
                kind = FORMULA
            elif not resolves(c.id, known):
                kind = LINK if c.is_link else CROSSREF
            else:
                continue
            found.append(Finding(name, rel(c.source), c.line, c.id, c.text, kind))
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


def explain(id_: str, kind: str, scope: str, documents_: str) -> str:
    """What is wrong with one crossref or link, and how to fix it."""
    if kind == FORMULA:
        return (f"@{id_} is inside a formula, where Quarto resolves no crossref (in {documents_}), "
                f"so the page prints @{id_} as written. Cite it in the sentence before the "
                "formula, and describe the step in words beside it.")
    where = ("in the same document, a page or a file it includes" if scope == "document"
             else "in any .qmd or .md file of the repository")
    cited = f"](#{id_})" if kind == LINK else f"@{id_}"
    effect = "the link goes nowhere" if kind == LINK else f"Quarto prints ?@{id_}"
    return (f"{cited} names an id that nothing defines {where} (in {documents_}), so {effect}. "
            f"Define it, include the file that does, or drop the {kind}.")


def report(findings: List[Finding], scope: str, fail: bool) -> None:
    """Print one annotation for each crossref or link, naming the documents it is in."""
    by_line: Dict[Tuple[str, int, str, str], List[str]] = {}
    for f in findings:
        by_line.setdefault((f.source, f.line, f.id, f.kind), []).append(f.document)
    severity = "error" if fail else "warning"
    for (source, line, id_, kind), docs in sorted(by_line.items()):
        print(f"::{severity} file={diffscope.escape_property(source)},line={line}::"
              f"{explain(id_, kind, scope, ', '.join(sorted(set(docs))))} "
              "Mark a deliberate use with "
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
            known = {(f.document, f.id, f.text, f.kind)
                     for f in tree_findings(base_root, docs_then, scope, reader)}
        findings = [f for f in findings if (f.document, f.id, f.text, f.kind) not in known]
    findings = [f for f in findings if not diffscope.ignored(f.source, ignores)]

    span = "whole tree" if whole_tree else f"findings the merge base of {base_ref} does not have"
    print(f"Read {len(docs_now)} document(s) in {scope} scope ({span}).")
    if not findings:
        print("Every crossref and link names an id that is defined, and none in a formula prints raw.")
        return 0
    report(findings, scope, fail)
    print(f"\n{len(findings)} finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
