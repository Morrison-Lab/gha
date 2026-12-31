#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a reference to content the reader has not reached yet (gha#2453).

The lab's notes are read in order, so a reader should meet a table, figure,
term, or result before anything uses it (psw's "Make each paragraph follow from
the one before"; ai-config ``shared/writing/forward-references.md``). Uses
are reported in two scopes, which cover the three kinds the reference page
lists (a same-page citation, a later-page citation, and a plain mention):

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
  usually an ordinary word where it appears. A term also defined on a site before this one in the
  course sequence (``prior-repos``, which the script clones, or ``prior-dirs``)
  counts as already introduced.

- **Later course.** With ``later-sites`` set, a link to one of those sites
  (``https://morrison-lab.github.io/sds/...``, ``@sds:def-noise``), which come
  after this one in the course sequence (gha#2561). A pointer to further
  reading may name a later site, so a link in a reading or video box, or under
  a heading such as "Further reading", passes.

- **Defined here already.** A link to another lab site's label
  (``@sds:def-training-set``, or its address) below a div of the same page
  that defines the same id (gha#3034). The two can differ, and the reader has
  just met this one. A div that itself links to the other site's restates it,
  so links to either pass. So does one in further reading, and one in a
  paragraph that speaks of the other site's "notes".

Pages are read with their includes expanded, by ``build-dependency-graph``'s
``expand_traced``, so a finding names the subfile line that holds it and
the include lines that brought that subfile in.

Design notes:

- **Diff-scoped by default.** The check reads the site twice, at HEAD and at
  the merge base with the base ref, and reports the HEAD findings the base
  does not have. A finding is matched by its kind, its use line's text, and
  its label or term, not by line number or path, so renaming a file or an unrelated
  shift reports nothing, while a change in this repository that creates a
  forward reference does: a moved line or include, a deleted include, a
  definition edited in place, or a reordered sidebar. A use line whose text
  the change edits is new by this match, as an added line is in the other
  diff-scoped checks. A submodule is read from the head checkout at both ends, so
  a submodule bump that moves a definition is not seen.
- **Skip, not fall back.** With no base ref, an unreadable merge base, or no
  sidebar at the merge base, the check skips. ``CFX_WHOLE_TREE=true`` scans
  everything and prints the total number of findings. The ``content-checks``
  bundle runs the check in repositories with no sidebar too, so there a skip
  for want of the default config's sidebar is a log line, not a warning.
- **Warn-only by default** (``CFX_FAIL`` defaults to false): a term name can be
  an ordinary word, and only a reader can tell.

``<!-- check-forward-crossrefs: allow: <reason> -->`` on the use's line exempts
it. A pragma with no reason exempts nothing.

Configuration (environment variables, set by the composite action):
  CFX_BASE_REF, CFX_WHOLE_TREE, CFX_CONFIG, CFX_PATHS_IGNORE, CFX_FAIL,
  CFX_DIV_PREFIXES, CFX_MENTIONS, CFX_MENTION_MIN_WORDS, CFX_PRIOR_DIRS,
  CFX_PRIOR_REPOS, CFX_LATER_SITES. ``content-checks`` sets
  CONTENT_CHECKS_BUNDLE for every check it runs.
"""

import importlib.util
import os
import posixpath
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import basetree  # noqa: E402
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import priorsites  # noqa: E402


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


LAB_SITES = "https://morrison-lab.github.io/"


def compile_label_res(extra: Optional[Set[str]] = None) -> None:
    """Build the label and citation patterns from PREFIXES plus `extra`.

    `main()` passes the ``div-prefixes`` it reads, so a custom div prefix
    is matched as a label and as a citation too.
    """
    global LABEL_ATTR_RE, CHUNK_LABEL_RE, AT_REF_RE, LINK_REF_RE, SITE_REF_RE, SITE_URL_RE
    names = sorted(set(PREFIXES) | set(extra or ()), key=len, reverse=True)
    p = "|".join(re.escape(n) for n in names)
    LABEL_ATTR_RE = re.compile(mdmask.ATTR_ID_OPEN + r"((?:%s)-[\w:.-]*\w)" % p)
    CHUNK_LABEL_RE = re.compile(r"^\s*#\|\s*label:\s*[\"']?((?:%s)-[\w:.-]*\w)" % p)
    AT_REF_RE = re.compile(r"(?<![\w@/.])@((?:%s)-[\w:.-]*\w)" % p)
    LINK_REF_RE = re.compile(r"\]\(\s*<?([^)\s#>]*)#((?:%s)-[\w:.-]*\w)>?[^)]*\)" % p)
    SITE_REF_RE = re.compile(r"(?<![\w@/.])@([\w-]+):((?:%s)-[\w.-]*\w)" % p)
    SITE_URL_RE = re.compile(r"(?i:https?://%s)([\w-]+)/[^\s)>\"#]*#((?:%s)-[\w.-]*\w)"
                             % (re.escape(LAB_SITES.split("://", 1)[1]), p))


compile_label_res()
FURTHER_CLASS_RE = re.compile(r"\.(?:reading|videos)\b|^(?:reading|videos)$")
FURTHER_HEADING_RE = re.compile(r"\b(?:further|additional|optional|extra|more)\s+(?:reading|resources?)\b|\bsee also\b", re.I)
SITE_URL_KEY_RE = re.compile(r"^\s*site-url:.*?%s([\w-]+)" % re.escape(LAB_SITES), re.M)
NOTES_RE = re.compile(r"\bnotes\b", re.I)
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
    via: Tuple[Tuple[str, int], ...] = ()  # the use line's include chain, outermost first
    # What the finding is, without line numbers or paths: its kind, the use
    # line's text, and the label or term it reaches for. A diff-scoped run
    # reports the head findings whose key the base does not have.
    key: Tuple[str, str, str] = ("", "", "")


def site_pages(config: Path) -> List[Path]:
    """The existing .qmd pages the sidebar lists, in reading order, each once."""
    if not config.exists():
        return []
    import yaml

    class Loader(yaml.SafeLoader):
        """A safe loader that reads a Quarto tag such as `!expr` as no value."""

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    try:
        data = yaml.load(config.read_text(encoding="utf-8"), Loader=Loader) or {}
    except yaml.YAMLError as err:
        print(f"::error::cannot parse {config}: {err}")
        raise SystemExit(2) from err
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


def names_other_page(target: str, page: str) -> bool:
    """Whether a link target names a page other than `page`.

    Quarto resolves a link in an included subfile from the top-level page's
    directory, so the target is resolved from `page`'s directory and the two
    paths are compared whole: ``foo/index.qmd`` and ``bar/index.qmd`` differ.
    """
    if not target:
        return False
    if target.startswith("/"):
        # A root-relative link resolves from the site root, not the page's directory.
        return posixpath.normpath(target.lstrip("/")) != posixpath.normpath(page)
    here = posixpath.dirname(page)
    return posixpath.normpath(posixpath.join(here, target)) != posixpath.normpath(page)


def refs(line: Line, page_name: str) -> List[Tuple[str, bool]]:
    """(label, names another page) for each citation on a line.

    `page_name` is the page's path relative to the site root.
    """
    text = ctl.SHORTCODE_RE.sub(" ", line.masked)
    out = [(lab, False) for lab in AT_REF_RE.findall(text)]
    for target, lab in LINK_REF_RE.findall(text):
        if EXTERNAL_RE.match(target):
            continue  # a link to another site names that site's label, not this one's
        other = names_other_page(target, page_name)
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
            # Pandoc closes the innermost open div on any run of three or
            # more colons, whatever the length of its opening fence.
            if stack:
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


def page_name(lines: List[Line], name: Optional[str]) -> str:
    """The page's path: `name` when given, else the first line's file.

    The first expanded line comes from a subfile when a page opens with an
    include, so callers that know the page pass its name.
    """
    if name is not None:
        return name
    return lines[0].source if lines else ""


def same_page(lines: List[Line], prefixes: Set[str],
              name: Optional[str] = None) -> List[Finding]:
    """A div of a listed kind that cites a label defined further down, outside it."""
    name = page_name(lines, name)
    defined = labels(lines)
    out: List[Finding] = []
    seen: Set[Tuple[int, str]] = set()
    for start, end, kind in div_spans(lines, prefixes):
        for i in range(start, end + 1):
            ln = lines[i]
            if allowed(ln):
                continue
            for lab, other in refs(ln, name):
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
                    d.source, d.number, via=ln.via,
                    key=("same-page", ln.text.strip(), lab)))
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
            if stack:  # any colon fence closes the innermost div, as in Pandoc
                _, start, did = stack.pop()
                if did:
                    out.setdefault(did, (start, i))
            continue
        m = DIV_OPEN_RE.match(s)
        if m:
            d = ctl.DEF_ID_RE.search(m.group(2) or "")
            stack.append((len(m.group(1)), i, d.group("id") if d else None))
    for _, start, did in stack:  # a div still open at the end runs to the last line
        if did:
            out.setdefault(did, (start, len(lines) - 1))
    return out


def content_word_ends(key: str) -> bool:
    """Whether a term starts and ends with a content word, so a harvested
    fragment such as "of the" is not matched as a term."""
    small = ctl.FUNCTION_WORDS | ctl.PREPOSITIONS | {"the", "an", "and"}
    words = key.split()
    return words[0] not in small and words[-1] not in small


def reading_order(pages: List[List[Line]], mentions: bool,
                  prior_terms: Set[str], min_words: int = 2,
                  names: Optional[List[str]] = None) -> List[Finding]:
    """Citations of later pages' labels, and plain mentions of terms defined later.

    `names` gives each page's file name, in the order of `pages`.
    """
    first_label: Dict[str, Tuple[int, int]] = {}
    page_labels = [labels(lines) for lines in pages]
    for p, labs in enumerate(page_labels):
        for lab, i in labs.items():
            first_label.setdefault(lab, (p, i))

    out: List[Finding] = []
    for p, lines in enumerate(pages):
        name = page_name(lines, names[p] if names else None)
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
                    d.source, d.number, via=ln.via,
                    key=("citation", ln.text.strip(), lab)))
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
        # Over the whole page, because an image's alt text can run over several lines.
        texts = ctl.mask_attr_blocks("\n".join(ln.masked for ln in lines)).split("\n")
        for i, (ln, text) in enumerate(zip(lines, texts)):
            if allowed(ln) or ctl.HEADING_RE.match(ln.masked.strip()):
                continue
            prose = ctl.mask_inline(ctl.LINK_RE.sub(lambda m: " " * len(m.group(0)), text))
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
                    d.source, d.number, f"mention:{p}:{key}", ln.via,
                    ("mention", ln.text.strip(), key)))
    return out


def later_site_res(sites: List[str]) -> Dict[str, "re.Pattern[str]"]:
    """Each later site, with the pattern of a link or a citation that leads there.

    A site is a name (``sds``), which stands for the lab's site of that name
    and for the ``@sds:`` citation prefix, or a base URL.
    """
    out: Dict[str, "re.Pattern[str]"] = {}
    for site in sites:
        url = site.rstrip("/") if "://" in site else LAB_SITES + site
        ref = "" if "://" in site else r"|(?<![\w@/.])@%s:[\w:.-]*\w" % re.escape(site)
        # No name character may follow, so "sds" is not found in "sdsx".
        page = r"(?i:https?://%s)(?![\w-])[^\s)>\"]*" % re.escape(url.split("://", 1)[1])
        out[site] = re.compile(page + ref)
    return out


def outside_further_reading(lines: List[Line]) -> Iterator[Tuple[int, Line]]:
    """Each (index, line) outside reading and video boxes and further-reading sections."""
    boxes: List[bool] = []  # for each open div, whether it holds further reading
    further = 0             # the level of the open heading that announces further reading
    for i, ln in enumerate(lines):
        s = ln.masked.strip()
        div = DIV_OPEN_RE.match(s)
        if DIV_CLOSE_RE.match(s):
            if boxes:
                boxes.pop()
        elif div:
            boxes.append(FURTHER_CLASS_RE.search((div.group(2) or "").strip()) is not None)
        # A heading inside a div says nothing about what follows the div.
        heading = None if boxes else ctl.HEADING_RE.match(s)
        if heading:
            level = len(s) - len(s.lstrip("#"))
            if not further or level <= further:
                further = level if FURTHER_HEADING_RE.search(heading.group("title")) else 0
        if not further and not any(boxes) and not allowed(ln):
            yield i, ln


def site_labels(line: Line) -> List[Tuple[str, str]]:
    """(site, label) for each link on a line to a label of another lab site."""
    return list(dict.fromkeys(SITE_REF_RE.findall(line.masked) + SITE_URL_RE.findall(line.masked)))


def paragraph(lines: List[Line], i: int) -> str:
    """The run of nonblank lines around line `i`."""
    start = end = i
    while start and lines[start - 1].masked.strip():
        start -= 1
    while end + 1 < len(lines) and lines[end + 1].masked.strip():
        end += 1
    return "\n".join(ln.masked for ln in lines[start:end + 1])


def own_site(site_root: Path) -> str:
    """This site's name on the lab's Pages, from its ``site-url``, or ''."""
    for name in ("_quarto-website.yml", "_quarto.yml"):
        path = site_root / name
        found = SITE_URL_KEY_RE.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if found:
            return found.group(1)
    return ""


def defined_here(lines: List[Line], own: str = "") -> List[Finding]:
    """Links to another site's label that this page has already defined, under the same id.

    `own` is this site's name: math links to its own labels by full address.
    """
    first: Dict[str, Tuple[int, int]] = {}  # each label, with the first div that defines it
    for start, end, _ in sorted(div_spans(lines, set(PREFIXES))):
        m = LABEL_ATTR_RE.search(lines[start].masked)
        if m:
            first.setdefault(m.group(1), (start, end))
    out: List[Finding] = []
    for i, ln in outside_further_reading(lines):
        for site, lab in site_labels(ln):
            start, end = first.get(lab, (i, i))
            if site == own or end >= i:
                continue
            # A definition that links to the other site's is a restatement of
            # it, so the two agree and either link serves the reader.
            restated = any((site, lab) in site_labels(x) for x in lines[start:end + 1])
            # "The statistics notes define it too" is about the other site's.
            about_theirs = NOTES_RE.search(paragraph(lines, i))
            if restated or about_theirs:
                continue
            d = lines[start]
            out.append(Finding(
                ln.source, ln.number,
                f"Links to {site}'s #{lab}, but this page has already defined #{lab} "
                f"({d.source}:{d.number}), and the two may differ. Link the one the reader "
                f"has just met, @{lab}.",
                d.source, d.number, via=ln.via,
                key=("defined-here", ln.text.strip(), f"{site}:{lab}")))
    return out


def later_courses(lines: List[Line], sites: Dict[str, "re.Pattern[str]"]) -> List[Finding]:
    """Links and citations that lead to a site later in the course sequence."""
    out: List[Finding] = []
    for _, ln in outside_further_reading(lines):
        for site, pattern in sites.items():
            for target in dict.fromkeys(m.group(0).rstrip(".,;:") for m in pattern.finditer(ln.masked)):
                out.append(Finding(
                    ln.source, ln.number,
                    f"Links to {target}, on a site that comes later in the course sequence "
                    f"({site}), so the reader has not met it. Define what this passage needs "
                    "here or on an earlier site, or move the link to further reading.",
                    ln.source, ln.number, via=ln.via,
                    key=("later-site", ln.text.strip(), target)))
    return out


class Report(NamedTuple):
    findings: List[Finding]
    pages: int
    skipped: str
    no_sidebar: bool = False


def analyze(root: Path, config: str, prefixes: Set[str], mentions: bool,
            prior: Set[str], min_words: int,
            later: Dict[str, "re.Pattern[str]"]) -> Optional[Tuple[List[Finding], int]]:
    """Every finding in the site at `root`, and its page count; None with no sidebar."""
    pages_paths = site_pages(root / config)
    if not pages_paths:
        return None
    site = (root / config).parent
    # Names are relative to the site root, so a root-relative link such as
    # /page.qmd#id compares equal to the page it names.
    read = [(Path(os.path.relpath(p, site)).as_posix(), read_page(p, root))
            for p in pages_paths]
    read = [(name, lines) for name, lines in read if lines]
    names = [name for name, _ in read]
    pages = [lines for _, lines in read]
    findings: List[Finding] = []
    own = own_site(site)
    for name, lines in read:
        findings.extend(same_page(lines, prefixes, name))
        findings.extend(later_courses(lines, later))
        findings.extend(defined_here(lines, own))
    findings.extend(reading_order(pages, mentions, prior, min_words, names))
    return list(dict.fromkeys(findings)), len(pages)


def new_findings(head: List[Finding], base: List[Finding]) -> List[Finding]:
    """The head findings the base does not have, matched by key.

    A head finding in the same file as a base finding with its key matches
    first, so when a change copies a use line into another file, the copy is
    reported rather than the untouched original.
    """
    by_key = Counter(f.key for f in base)
    by_file = Counter((f.key, f.source) for f in base)
    matched = set()
    for n, f in enumerate(head):
        if by_file[(f.key, f.source)] and by_key[f.key]:
            by_file[(f.key, f.source)] -= 1
            by_key[f.key] -= 1
            matched.add(n)
    out: List[Finding] = []
    for n, f in enumerate(head):
        if n in matched:
            continue
        if by_key[f.key]:
            by_key[f.key] -= 1
        else:
            out.append(f)
    return out


def run_check(base_ref: str, whole_tree: bool, config: str, ignores: list,
              prefixes: Set[str], mentions: bool, prior_dirs: List[str],
              min_words: int = 2, later_sites: Optional[List[str]] = None,
              prior_repos: Optional[List[str]] = None) -> Report:
    root = Path.cwd().resolve()
    if not whole_tree and not base_ref:
        return Report([], 0, "no base-ref given")
    # Ask before cloning the earlier sites, which a repository with no sidebar never needs.
    if not site_pages(root / config):
        return Report([], 0, f"no pages listed in {config}'s sidebar", True)
    prior: Set[str] = set()
    if mentions:
        with tempfile.TemporaryDirectory() as clones:
            dirs = [*prior_dirs, *priorsites.clone_sites(prior_repos or [], Path(clones))]
            prior = set(ctl.harvest_dirs(dirs, set())) if dirs else prior
    later = later_site_res(later_sites or [])
    head = analyze(root, config, prefixes, mentions, prior, min_words, later)
    assert head is not None  # the sidebar lists pages, as read above
    findings, npages = head
    if not whole_tree:
        # Read the site at the merge base too, and keep the findings it does
        # not have. That one comparison covers every way a change creates a
        # forward reference: a moved line or include, an edited definition, a
        # deleted include, a renamed term, or a reordered sidebar.
        with tempfile.TemporaryDirectory() as tmp:
            base_root = basetree.base_snapshot(base_ref, Path(tmp))
            if base_root is None:
                return Report([], 0, f"could not read the tree at the merge base of '{base_ref}'")
            base = analyze(base_root, config, prefixes, mentions, prior, min_words, later)
        if base is None:
            return Report([], 0, f"no pages listed in {config}'s sidebar "
                                 f"at the merge base of '{base_ref}'", True)
        findings = new_findings(findings, base[0])

    # Compare with the base before reporting a term once per page, so a
    # mention a pull request adds is reported even when an older one comes first.
    unique: List[Finding] = []
    once: Set[str] = set()
    for f in findings:
        if diffscope.ignored(f.source, ignores):
            continue
        if f.once:
            if f.once in once:
                continue
            once.add(f.once)
        unique.append(f)
    return Report(unique, npages, "")


def included(via: Tuple[Tuple[str, int], ...]) -> str:
    """The sentence naming the include lines that brought a line in, or ''."""
    if not via:
        return ""
    chain = ", then ".join(f"{src}:{n}" for src, n in via)
    return f" (This line is included through {chain}.)"


def main() -> int:
    base_ref = os.environ.get("CFX_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CFX_WHOLE_TREE", False)
    config = os.environ.get("CFX_CONFIG", "").strip() or DEFAULT_CONFIG
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CFX_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CFX_FAIL", False)
    prefixes = set((os.environ.get("CFX_DIV_PREFIXES", "").strip()
                    or DEFAULT_DIV_PREFIXES).split())
    compile_label_res(prefixes)
    mentions = diffscope.env_flag("CFX_MENTIONS", True)
    prior_dirs = os.environ.get("CFX_PRIOR_DIRS", "").split()
    raw_min = os.environ.get("CFX_MENTION_MIN_WORDS", "").strip() or "2"
    if not re.fullmatch(r"[0-9]+", raw_min) or int(raw_min) < 1:
        print(f"::error::mention-min-words must be a whole number of at least 1, got '{raw_min}'.")
        return 2
    min_words = int(raw_min)

    try:
        report = run_check(base_ref, whole_tree, config, ignores, prefixes, mentions,
                           prior_dirs, min_words, os.environ.get("CFX_LATER_SITES", "").split(),
                           os.environ.get("CFX_PRIOR_REPOS", "").split())
    except ValueError as err:
        print(f"::error::{err}")
        return 2
    if report.skipped:
        # The bundle runs in repositories that have no sidebar to read.
        expected = (report.no_sidebar and config == DEFAULT_CONFIG
                    and diffscope.env_flag("CONTENT_CHECKS_BUNDLE", False))
        level = "::warning::" if (base_ref or whole_tree) and not expected else ""
        why = ("" if whole_tree else
               "; not falling back to a whole-tree scan, which would report "
               "every forward reference the site already has")
        print(f"{level}Skipping the forward-reference check for this run "
              f"({report.skipped}{why}).")
        return 0
    scope = ("whole tree" if whole_tree
             else f"forward references the site did not have at the merge base of {base_ref}")
    print(f"Read {report.pages} page(s) in sidebar order (scope: {scope}).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(f.source)},line={f.number}::{f.message}{included(f.via)}")
    if not report.findings:
        print("No forward references found.")
        return 0
    print(f"\n{len(report.findings)} forward reference(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
