#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a reference to content the reader has not reached yet (gha#2453).

The lab's notes are read in order, so a reader should meet a table, figure,
term, or result before anything uses it (psw's "Make each paragraph follow from
the one before"; ai-config ``shared/writing/forward-references.md``). Two
kinds of use are reported:

- **Same page.** An exercise, example, solution, definition, or result div (``exr-``,
  ``exm-``, ``sol-``, ``def-``, ``thm-``, ``lem-``, ``cor-``, ``prp-`` by
  default; ``div-prefixes``) that cites, with ``@id`` or ``[text](#id)``, a
  label defined further down the same page, outside the div. Moving an
  exercise above the table it asks about is the case this catches.
- **Reading order.** On a page listed in ``_quarto-website.yml``'s sidebar, a
  citation of a label first defined on a later page, or a plain mention of a
  term whose definition div is on a later page (or further down the same
  page). A term is a ``#def-`` div's title or bold term, as
  ``check-term-links`` learns them, and the check loads that script by path
  for its masking and term matching. Moving a definition to a later page,
  which turns every earlier mention into a forward reference, is the case
  this catches. Only terms of at least ``mention-min-words`` words (default
  2) are matched, since a one-word term such as "label" or "group" is
  usually an ordinary word where it appears. A term also defined on a site in ``prior-dirs`` (the sites
  before this one in the course sequence) counts as already introduced.

Pages are read with their includes expanded, by ``build-dependency-graph``'s
``expand_traced``, so a finding names the subfile line that holds it and
the include lines that brought that subfile in.

Design notes:

- **Diff-scoped by default.** A finding is reported when its use line, the
  line that defines its target, or an include line that brings either one in,
  is a line the diff adds. Moved lines count, because a move is what changes
  the reading order, and renames are read as a deletion and an addition, so a
  renamed subfile's lines are all in scope. A change to the sidebar config
  can reorder every page, so it puts the whole tree in scope.
- **Skip, not fall back.** With no base ref or an uncomputable diff the check
  skips. ``CFX_WHOLE_TREE=true`` scans everything and prints the total, which
  is the count to state before and after a move.
- **Warn-only by default** (``CFX_FAIL`` defaults to false): a term name can be
  an ordinary word, and only a reader can tell.

``<!-- check-forward-crossrefs: allow: <reason> -->`` on the use's line exempts
it. A pragma with no reason exempts nothing.

Configuration (environment variables, set by the composite action):
  CFX_BASE_REF, CFX_WHOLE_TREE, CFX_CONFIG, CFX_PATHS_IGNORE, CFX_FAIL,
  CFX_DIV_PREFIXES, CFX_MENTIONS, CFX_MENTION_MIN_WORDS, CFX_PRIOR_DIRS.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import diffscope  # noqa: E402


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ctl = _load("check_term_links_engine", HERE.parent / "check-term-links" / "check-term-links.py")
bdg = _load("build_dependency_graph_engine",
            HERE.parent / "build-dependency-graph" / "build_dependency_graph.py")

DEFAULT_CONFIG = "_quarto-website.yml"
DEFAULT_DIV_PREFIXES = "exr exm sol def thm lem cor prp"
PREFIXES = ("fig tbl eq sec def thm lem cor prp cnj exm exr rem sol dat alg "
            "lst nte tip wrn imp cau").split()
_P = "|".join(PREFIXES)
LABEL_ATTR_RE = re.compile(r"\{[^{}]*?#((?:%s)-[\w:.-]*\w)" % _P)
CHUNK_LABEL_RE = re.compile(r"^\s*#\|\s*label:\s*[\"']?((?:%s)-[\w:.-]*\w)" % _P)
AT_REF_RE = re.compile(r"(?<![\w@/.])@((?:%s)-[\w:.-]*\w)" % _P)
LINK_REF_RE = re.compile(r"\]\(\s*<?([^)\s#>]*)#((?:%s)-[\w:.-]*\w)>?[^)]*\)" % _P)
EXTERNAL_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|//)")
DIV_OPEN_RE = re.compile(r"^(:{3,})\s*(\{[^}]*\}|\S.*)?$")
DIV_CLOSE_RE = re.compile(r"^(:{3,})\s*$")
DIV_ID_RE = re.compile(r"#([a-z]+)-[\w:.-]+")
ALLOW_RE = re.compile(r"<!--\s*check-forward-crossrefs:\s*allow:\s*(\S[^>]*?)\s*-->")


class Line(NamedTuple):
    text: str     # raw text
    masked: str   # comments, code and front matter blanked
    source: str   # path relative to the repository root
    number: int   # 1-based line in source
    via: Tuple[Tuple[str, int], ...] = ()  # the include lines that brought it in, outermost first


class Finding(NamedTuple):
    source: str
    number: int
    message: str
    def_source: str
    def_number: int
    once: str = ""  # findings sharing a non-empty key are reported once, the first in scope
    via: Tuple[Tuple[str, int], ...] = ()      # the use line's include chain
    def_via: Tuple[Tuple[str, int], ...] = ()  # the definition line's include chain


def site_pages(config: Path) -> List[Path]:
    """The existing .qmd pages the sidebar lists, in reading order, each once."""
    if not config.exists():
        return []
    import yaml

    class Loader(yaml.SafeLoader):
        """A safe loader that reads a Quarto tag such as `!expr` as no value."""

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    data = yaml.load(config.read_text(encoding="utf-8"), Loader=Loader) or {}
    website = data.get("website") if isinstance(data, dict) else None
    sidebar = website.get("sidebar") if isinstance(website, dict) else None
    sidebars = sidebar if isinstance(sidebar, list) else [sidebar or {}]
    contents = [x for sb in sidebars if isinstance(sb, dict) for x in sb.get("contents") or []]
    root = config.parent
    out: List[Path] = []
    for ref in bdg.sidebar_pages(contents):
        page = (root / (ref[2:] if ref.startswith("./") else ref)).resolve()
        if page.exists() and page not in out:
            out.append(page)
    return out


def read_page(page: Path, root: Path) -> List[Line]:
    """The page's lines with includes expanded, masked by check-term-links' preprocess."""
    raw = list(bdg.expand_traced(page, (page,)))
    masked, _ = ctl.preprocess([text for text, _, _, _ in raw])
    return [Line(text, m, os.path.relpath(src, root), n,
                 tuple((os.path.relpath(s, root), k) for s, k in via))
            for (text, src, n, via), m in zip(raw, masked)]


def labels(lines: List[Line]) -> Dict[str, int]:
    """Each label the page defines, with the index of its first definition."""
    out: Dict[str, int] = {}
    for i, ln in enumerate(lines):
        found = LABEL_ATTR_RE.findall(ln.masked)
        m = CHUNK_LABEL_RE.match(ln.text)
        if m:
            found.append(m.group(1))
        for lab in found:
            out.setdefault(lab, i)
    return out


def refs(line: Line, page_name: str) -> List[Tuple[str, bool]]:
    """(label, names another page) for each citation on a line."""
    text = ctl.SHORTCODE_RE.sub(" ", line.masked)
    out = [(lab, False) for lab in AT_REF_RE.findall(text)]
    for target, lab in LINK_REF_RE.findall(text):
        if EXTERNAL_RE.match(target):
            continue  # a link to another site names that site's label, not this one's
        other = bool(target) and Path(target).name != page_name
        out.append((lab, other))
    return out


def div_spans(lines: List[Line], prefixes: Set[str]) -> List[Tuple[int, int, str]]:
    """(start, end, id kind) of each div whose id kind is in `prefixes`."""
    spans: List[Tuple[int, int, str]] = []
    stack: List[Tuple[int, int, Optional[str]]] = []
    for i, ln in enumerate(lines):
        s = ln.masked.strip()
        close = DIV_CLOSE_RE.match(s)
        if close:
            if stack and len(close.group(1)) >= stack[-1][0]:
                fence, start, kind = stack.pop()
                if kind:
                    spans.append((start, i, kind))
            continue
        m = DIV_OPEN_RE.match(s)
        if m:
            k = DIV_ID_RE.search(m.group(2) or "")
            kind = k.group(1) if k and k.group(1) in prefixes else None
            stack.append((len(m.group(1)), i, kind))
    for _, start, kind in stack:
        if kind:
            spans.append((start, len(lines) - 1, kind))
    return spans


def allowed(line: Line) -> bool:
    return ALLOW_RE.search(line.text) is not None


def same_page(lines: List[Line], prefixes: Set[str]) -> List[Finding]:
    """A div of a listed kind that cites a label defined further down, outside it."""
    defined = labels(lines)
    out: List[Finding] = []
    seen: Set[Tuple[int, str]] = set()
    for start, end, kind in div_spans(lines, prefixes):
        for i in range(start, end + 1):
            ln = lines[i]
            if allowed(ln):
                continue
            for lab, other in refs(ln, Path(lines[0].source).name):
                j = defined.get(lab)
                if other or j is None or j <= end or (i, lab) in seen:
                    continue
                seen.add((i, lab))
                d = lines[j]
                out.append(Finding(
                    ln.source, ln.number,
                    f"This {kind}- div cites @{lab}, which this page defines "
                    f"further down ({d.source}:{d.number}), so the reader meets "
                    f"the citation first. Move the div below @{lab}, or move "
                    f"@{lab} above it.",
                    d.source, d.number, via=ln.via, def_via=d.via))
    return out


def term_defs(lines: List[Line]) -> Dict[str, Set[str]]:
    """Term key -> def ids, from the page's def-div titles and bold terms only."""
    masked = []
    for ln in lines:
        # Link texts teach check-term-links terms too; a link is a use, not a definition.
        masked.append(ctl.LINK_RE.sub(lambda m: " " * len(m.group(0)), ln.masked))
    return ctl.harvest_terms(masked, set())


def def_spans(lines: List[Line]) -> Dict[str, Tuple[int, int]]:
    """def id -> (start, end) of its div."""
    out: Dict[str, Tuple[int, int]] = {}
    stack: List[Tuple[int, int, Optional[str]]] = []
    for i, ln in enumerate(lines):
        s = ln.masked.strip()
        close = DIV_CLOSE_RE.match(s)
        if close:
            if stack and len(close.group(1)) >= stack[-1][0]:
                _, start, did = stack.pop()
                if did:
                    out.setdefault(did, (start, i))
            continue
        m = DIV_OPEN_RE.match(s)
        if m:
            d = ctl.DEF_ID_RE.search(m.group(2) or "")
            stack.append((len(m.group(1)), i, d.group("id") if d else None))
    return out


def content_word_ends(key: str) -> bool:
    """Whether a term starts and ends with a content word, so a harvested
    fragment such as "of the" is not matched as a term."""
    small = ctl.FUNCTION_WORDS | ctl.PREPOSITIONS | {"the", "an", "and"}
    words = key.split()
    return words[0] not in small and words[-1] not in small


def reading_order(pages: List[List[Line]], mentions: bool,
                  prior_terms: Set[str], min_words: int = 2) -> List[Finding]:
    """Citations of later pages' labels, and plain mentions of terms defined later."""
    first_label: Dict[str, Tuple[int, int]] = {}
    page_labels = [labels(lines) for lines in pages]
    for p, labs in enumerate(page_labels):
        for lab, i in labs.items():
            first_label.setdefault(lab, (p, i))

    out: List[Finding] = []
    for p, lines in enumerate(pages):
        name = Path(lines[0].source).name if lines else ""
        for ln in lines:
            if allowed(ln):
                continue
            for lab in dict.fromkeys(lab for lab, _ in refs(ln, name)):
                where = first_label.get(lab)
                if where is None or where[0] <= p:
                    continue
                d = pages[where[0]][where[1]]
                out.append(Finding(
                    ln.source, ln.number,
                    f"Cites @{lab}, which is first defined on a later page in "
                    f"reading order ({d.source}:{d.number}). Define it on or "
                    f"before this page, or move this passage after it.",
                    d.source, d.number, via=ln.via, def_via=d.via))
    if not mentions:
        return out

    # term key -> (page, index of its def div's opener, end), the first in reading order.
    first_term: Dict[str, Tuple[int, int, int]] = {}
    for p, lines in enumerate(pages):
        spans = def_spans(lines)
        for key, ids in term_defs(lines).items():
            places = [spans[d] for d in ids if d in spans]
            if places and key not in first_term:
                start, end = min(places)
                first_term[key] = (p, start, end)
    keys = [k for k in first_term
            if k not in prior_terms and len(k.split()) >= min_words
            and content_word_ends(k)]
    if not keys:
        return out
    rx = ctl.term_regex(keys)
    key_map = {k: set() for k in keys}
    for p, lines in enumerate(pages):
        for i, ln in enumerate(lines):
            if allowed(ln) or ctl.HEADING_RE.match(ln.masked.strip()):
                continue
            prose = ctl.mask_inline(ctl.LINK_RE.sub(lambda m: " " * len(m.group(0)), ln.masked))
            seen_here: Set[str] = set()
            for m in rx.finditer(prose):
                key = ctl.lookup(m.group(0), key_map)
                if key is None or key in seen_here:
                    continue
                dp, start, end = first_term[key]
                if dp < p or (dp == p and i >= start):
                    continue
                seen_here.add(key)
                d = pages[dp][start]
                where = "further down this page" if dp == p else "on a later page in reading order"
                out.append(Finding(
                    ln.source, ln.number,
                    f'Mentions "{m.group(0)}", whose definition is {where} '
                    f"({d.source}:{d.number}). Introduce the term first, or "
                    f"reword so this passage does not rely on it.",
                    d.source, d.number, f"mention:{p}:{key}", ln.via, d.via))
    return out


class Report(NamedTuple):
    findings: List[Finding]
    pages: int
    skipped: str
    note: str = ""


def added_lines(base_ref: str, config: str = DEFAULT_CONFIG) -> Optional[Dict[str, Set[int]]]:
    """Every line the diff adds, moved and renamed lines included, by file.

    `--no-renames` makes a renamed subfile's lines added lines, since a
    `git mv` with no edits otherwise shows no hunk at all. The sidebar
    config is diffed too, so a reordering of pages can widen the scope.
    """
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames",
                              base.strip(), "--", "*.qmd", "*.md", config])
    if diff is None:
        return None
    added, _ = diffscope.parse_diff(diff)
    return {rel: set(numbered) for rel, numbered in added.items()}


def run_check(base_ref: str, whole_tree: bool, config: str, ignores: list,
              prefixes: Set[str], mentions: bool, prior_dirs: List[str],
              min_words: int = 2) -> Report:
    root = Path.cwd().resolve()
    keep: Optional[Dict[str, Set[int]]] = None
    note = ""
    if not whole_tree:
        if not base_ref:
            return Report([], 0, "no base-ref given")
        keep = added_lines(base_ref, config)
        if keep is None:
            return Report([], 0, f"could not diff against '{base_ref}'")
        if keep.get(os.path.normpath(config)):
            # A changed sidebar can move any page, so every line is in scope.
            keep = None
            note = f"{config} changed, so the reading order may have changed; reading the whole tree"
    pages_paths = site_pages(root / config)
    if not pages_paths:
        return Report([], 0, f"no pages listed in {config}'s sidebar")
    pages = [read_page(p, root) for p in pages_paths]
    pages = [lines for lines in pages if lines]
    prior: Set[str] = set()
    if mentions and prior_dirs:
        prior = set(ctl.harvest_dirs(prior_dirs, set()))
    findings: List[Finding] = []
    for lines in pages:
        findings.extend(same_page(lines, prefixes))
    findings.extend(reading_order(pages, mentions, prior, min_words))

    def wanted(f: Finding) -> bool:
        if diffscope.ignored(f.source, ignores):
            return False
        if keep is None:
            return True

        def touched(source: str, number: int, via) -> bool:
            # A line is in scope when it was added, or when an include line that
            # brought it into the page was added (a move made by moving an include).
            return number in keep.get(source, ()) or any(
                n in keep.get(s, ()) for s, n in via)

        return touched(f.source, f.number, f.via) or touched(f.def_source, f.def_number, f.def_via)

    # Filter by scope before reporting a term once per page, so a mention a
    # pull request adds is reported even when an untouched one comes first.
    unique: List[Finding] = []
    once: Set[str] = set()
    for f in dict.fromkeys(f for f in findings if wanted(f)):
        if f.once:
            if f.once in once:
                continue
            once.add(f.once)
        unique.append(f)
    return Report(unique, len(pages), "", note)


def main() -> int:
    base_ref = os.environ.get("CFX_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CFX_WHOLE_TREE", False)
    config = os.environ.get("CFX_CONFIG", "").strip() or DEFAULT_CONFIG
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CFX_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CFX_FAIL", False)
    prefixes = set((os.environ.get("CFX_DIV_PREFIXES", "").strip()
                    or DEFAULT_DIV_PREFIXES).split())
    mentions = diffscope.env_flag("CFX_MENTIONS", True)
    prior_dirs = os.environ.get("CFX_PRIOR_DIRS", "").split()
    raw_min = os.environ.get("CFX_MENTION_MIN_WORDS", "").strip() or "2"
    if not re.fullmatch(r"[0-9]+", raw_min) or int(raw_min) < 1:
        print(f"::error::mention-min-words must be a whole number of at least 1, got '{raw_min}'.")
        return 2
    min_words = int(raw_min)

    report = run_check(base_ref, whole_tree, config, ignores, prefixes, mentions,
                       prior_dirs, min_words)
    if report.skipped:
        level = "::warning::" if base_ref or whole_tree else ""
        print(f"{level}Skipping the forward-reference check for this run "
              f"({report.skipped}; not falling back to a whole-tree scan, which "
              f"would report every forward reference the site already has).")
        return 0
    if report.note:
        print(f"::notice::{report.note}.")
    scope = ("whole tree" if whole_tree or report.note
             else f"uses or definitions on lines added since {base_ref}, or brought in by an added include")
    print(f"Read {report.pages} page(s) in sidebar order (scope: {scope}).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={f.source},line={f.number}::{f.message}")
    if not report.findings:
        print("No forward references found.")
        return 0
    print(f"\n{len(report.findings)} forward reference(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
