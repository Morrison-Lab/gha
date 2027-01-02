#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag relative links, in tracked Quarto/Markdown sources, to pages that do not
exist -- without rendering anything.

Why this exists: Quarto does not fail a render over a link to a missing page.
It prints ``WARN: Unable to resolve link target: chapters/old-name.qmd`` and
carries on, so a page renamed or deleted months ago leaves dead links behind
while every check stays green. ``check-links`` (lychee) does not see them
either: it has lychee read a ``.qmd`` as plain text, so lychee extracts only
absolute URLs and never checks a relative ``[text](other-page.qmd)``. lychee's
own Markdown reading of a ``.qmd`` does not know which page includes a file
(``check-links/NOTES.md``).

Design notes:

- **Source level, whole tree.** Every tracked file matching ``QL_GLOBS`` is
  read and every relative link in it whose target has one of
  ``QL_TARGET_EXTENSIONS`` is resolved against the filesystem. A dead link
  committed long ago is still a live defect, and one that costs one edit to
  clear, so there is no diff scoping (the same reasoning as
  ``check-junk-files``).
- **Include-aware.** Quarto splices ``{{< include path >}}`` files into the
  including page before it resolves links, so a link inside an included
  subfile is resolved from the directory of the rendered page that includes
  it, however deeply nested, and not from the subfile's own directory. A
  link must resolve from every page that renders it: the file itself unless
  it is ``_``-prefixed, plus each page that includes it.
- **Includes too.** A rendered page, or a file it includes, that includes a
  file git does not hold is reported. Quarto reads includes before the
  ``pre-render`` scripts run, so a page that includes a generated, git-ignored
  file renders where the generator has run once, and fails on a fresh checkout
  (Morrison-Lab/ai-config#4848). An include that reaches into a submodule is
  not checked, since the submodule may not be checked out.
- **Never-built pages.** A link from a built page to a file that exists but
  that Quarto never builds on its own (a ``_``-prefixed name, or a
  ``QL_PARTIAL_GLOBS`` match) is dead on the site, although the file is there
  (Morrison-Lab/gha#2950). The report names the pages that include the file,
  since one of them is what the link should name.
- **Root-relative links** (``/about.qmd``) resolve against the Quarto
  project directory: the nearest ancestor holding ``_quarto.yml`` (or
  ``_quarto.yaml``), else the repository root.
- **What is not a link.** Fenced and indented code blocks, inline code spans
  and HTML comments are blanked out before matching (line numbers are preserved), so
  an example link in a code block or an outtake commented out of a page is
  not reported. URLs with a scheme (``https:``, ``mailto:``), protocol-
  relative ``//`` URLs, pure ``#anchors``, and targets containing a
  shortcode or template expression (``{{``, ``{%``, ``${``) are skipped.
- **Search space is reported**, so a run that examined nothing reads
  differently from a clean pass.

Configuration (environment variables, set by the composite action):
  QL_GLOBS              Space-separated git pathspecs of tracked source files
                        to scan (default: '*.qmd *.md *.Rmd').
  QL_TARGET_EXTENSIONS  Comma/space-separated target extensions to verify
                        (default: '.qmd, .md, .Rmd, .ipynb').
  QL_PATHS_IGNORE       Comma/newline-separated globs (``*``, ``?``, ``**``)
                        of source files to skip.
  QL_PARTIAL_GLOBS      Comma/newline-separated globs of files that the project's
                        ``render:`` list leaves unrendered although their names
                        are not ``_``-prefixed; they are treated as include-only.
  QL_EXTERNAL_TARGETS   Comma/newline-separated globs of link targets that a
                        filter repoints at render time (a link to a page this
                        project does not have). A link whose target matches
                        and does not exist locally is not reported; the match
                        is on the target with leading ``./`` and ``../``
                        removed, so ``algebra.qmd`` matches ``../algebra.qmd``.
  QL_SITE_URLS          Comma/newline-separated URL prefixes of published
                        sites (such as ``https://morrison-lab.github.io/mds/``)
                        whose anchors to verify. Each absolute link that starts
                        with one and carries a ``#fragment`` has its page
                        fetched once, and the fragment must be an ``id`` (or
                        ``name``) on that page. A page that cannot be fetched
                        is reported as unchecked, never as a dead anchor.
                        Empty (the default) checks no absolute link.
  QL_FAIL               Only an explicit 'false' makes findings non-blocking.
"""

import html
import html.entities
import itertools
import os
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.error import URLError
from urllib.parse import unquote
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md *.Rmd"
DEFAULT_TARGET_EXTENSIONS = ".qmd, .md, .Rmd, .ipynb"
# Targets whose source can be read for ids (not an .ipynb).
PAGE_SOURCE_EXTENSIONS = {".qmd", ".md", ".rmd"}
DEFAULT_CHECK_FRAGMENTS = "false"
# How many including pages a never-built finding names.
MAX_PAGES_NAMED = 3
PROJECT_FILES = ("_quarto.yml", "_quarto.yaml")

# ``](target)`` or ``](target "title")`` or ``](<target with spaces>)``; the
# ``]`` and ``(`` may be separated from the link text by a line break, which
# is why matching runs over the whole file rather than line by line.
_INLINE_LINK_RE = re.compile(r"\]\(\s*(<[^>\n]+>|[^)\s]+)")
# ``[label]: target`` reference definitions.
_REF_DEF_RE = re.compile(r"^[ ]{0,3}\[(?!\^)[^\]\n]+\]:[ \t]*(<[^>\n]+>|\S+)", re.M)
# Raw HTML ``href="..."`` / ``src="..."``.
_HTML_ATTR_RE = re.compile(r"""\b(?:href|src)\s*=\s*(["'])([^"'\n]+)\1""", re.I)
# ``{{< include path >}}``; the escaped ``{{</* include */>}}`` form does not
# match, because ``/*`` follows ``<``.
_INCLUDE_RE = re.compile(r"""\{\{<\s*include\s+("[^"\n]*"|'[^'\n]*'|[^\s>]+)\s*>\}\}""")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_QUOTE_RE = re.compile(r"^(?:[ ]{0,3}>[ ]?)+")
_LIST_ITEM_RE = re.compile(r"^\s{0,3}(?:[-*+]|[0-9]+[.)])(?:\s|$)")
_FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")


class Finding(NamedTuple):
    path: str
    line: int
    target: str
    # The directory the target was resolved from and not found in: the
    # file's own, or that of the page including it.
    base: str = "."
    # Set when the page exists but does not define this #fragment.
    fragment: str = ""
    # True when the file exists but Quarto never builds a page from it.
    never_built: bool = False
    # The built pages that include that file, if any.
    included_by: Tuple[str, ...] = ()


def split_list(value: str) -> List[str]:
    return [tok.strip() for tok in re.split(r"[,\s]+", value or "") if tok.strip()]


def parse_extensions(value: str) -> Set[str]:
    """Lower-cased extensions, each with its leading dot."""
    return {
        (e if e.startswith(".") else "." + e).lower() for e in split_list(value)
    }


def _indent_width(line: str) -> int:
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())


def _opens_indented_code(last_text: Optional[str]) -> bool:
    """Whether an indented line after a blank line is an indented code block.

    It is, per CommonMark, unless it continues a list item: after a blank
    line, a list item's further paragraphs are indented just like code. So
    the line is code only when the last non-blank line before it was neither
    indented nor a list item. Getting this wrong in the other direction
    blanks a real paragraph and hides its links, which is why a list context
    is read as prose.
    """
    if last_text is None:
        return True
    return _indent_width(last_text) == 0 and not _LIST_ITEM_RE.match(last_text)


def blank_non_prose(text: str) -> str:
    """Replace code blocks, code spans and HTML comments with spaces.

    Newlines are kept, so an offset into the result maps to the same line
    number as in the original.
    """
    def _blank_text(s: str) -> str:
        return re.sub(r"[^\n]", " ", s)

    def _blank(m: "re.Match[str]") -> str:
        return _blank_text(m.group(0))

    text = mdmask.replace_comments(text, _blank_text)
    lines = text.split("\n")
    fence: Optional[str] = None
    in_indented = False
    prev_blank = True
    last_text: Optional[str] = None  # the last non-blank line outside code
    for i, raw_line in enumerate(lines):
        # Read a blockquoted line by its content, so a fence or an indented
        # code block inside a `>` quote is recognized as code too.
        line = _QUOTE_RE.sub("", raw_line)
        m = _FENCE_RE.match(line)
        blank = not line.strip()
        if fence is None:
            indented = not blank and _indent_width(line) >= 4
            if in_indented and (blank or indented):
                lines[i] = " " * len(raw_line)
                continue
            in_indented = False
            if indented and prev_blank and _opens_indented_code(last_text):
                in_indented = True
                lines[i] = " " * len(raw_line)
                prev_blank = False
                continue
            if m:
                fence = m.group(1)
                lines[i] = " " * len(raw_line)
            elif not blank:
                last_text = line
            prev_blank = blank
        else:
            stripped = line.strip()
            if m and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = None
            lines[i] = " " * len(raw_line)
    text = "\n".join(lines)
    return mdmask.CODE_SPAN_RE.sub(_blank, text)


def extract_links(text: str) -> List[tuple]:
    """Return ``(line_number, raw_target)`` for every link-like target."""
    prose = blank_non_prose(text)
    found = []
    for m in _INLINE_LINK_RE.finditer(prose):
        # `\[text\](x.qmd)` is literal text, not a link: skip a `]` that an
        # odd run of backslashes escapes.
        j = m.start()
        while j > 0 and prose[j - 1] == "\\":
            j -= 1
        if (m.start() - j) % 2:
            continue
        found.append((m.start(1), m.group(1)))
    for m in _REF_DEF_RE.finditer(prose):
        found.append((m.start(1), m.group(1)))
    for m in _HTML_ATTR_RE.finditer(prose):
        found.append((m.start(2), m.group(2)))
    found.sort()
    return [(prose.count("\n", 0, off) + 1, raw) for off, raw in found]


def normalize_target(raw: str, extensions: Set[str]) -> Optional[str]:
    """The path part of ``raw`` when it is a local page link to verify."""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if not target or target.startswith("#") or target.startswith("//"):
        return None
    if _SCHEME_RE.match(target):
        return None
    if any(tok in target for tok in ("{{", "{%", "${", "`r ")):
        return None
    target = re.split(r"[#?]", target, maxsplit=1)[0]
    target = unquote(target)
    if not target or target.endswith("/"):
        return None
    if PurePosixPath(target).suffix.lower() not in extensions:
        return None
    return target


def fragment_of(raw: str) -> Optional[str]:
    """The ``#fragment`` of a link target, or None when it has none."""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    target = target.split("?", 1)[0]
    if "#" not in target:
        return None
    return unquote(target.split("#", 1)[1]) or None


_ATTR_ID_RE = re.compile(r"""\b(?:id|name)\s*=\s*["']([^"'\s]+)["']""")
# ``{#id ...}`` or ``{.class #id ...}``; the attribute block may continue on
# later lines (a long ``fig-alt``), so the closing brace is not required.
# A class can touch the id, as in ``{.class#id}``.
_BRACE_ID_RE = re.compile(r"\{(?:[^{}\n]*?[ \t])?(?:\.[\w:.\-]+)?#([A-Za-z][\w:.\-]*)")
_CHUNK_LABEL_RE = re.compile(r"""^[ ]*#\|[ \t]*label:[ \t]*["']?([^"'\s]+)""", re.M)
# A chunk that writes raw output can emit headings and ids the source never shows.
_ASIS_CHUNK_RE = re.compile(r"""^[ ]*#\|[ \t]*results:[ \t]*["']?asis\b""", re.M)
_HEADING_RE = re.compile(r"^[ ]{0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$", re.M)
# The attribute block that ends a heading. One right after `]`, `)`, `>`, or a backtick
# can belong to a span, link, or code instead, and an escaped one is plain text. Those
# do not match, so the automatic id of such a heading stays accepted.
_HEADING_ATTR_RE = re.compile(r"(?<![\])>`\\])\{([^{}]*)\}$")
# Ids and classes can touch, as in ``{.wide#sec-x}``.
_ID_CLASS_RE = re.compile(r"[#.][\w:.\-]+(?:#[\w:.\-]+)*")
_ATTR_TOKEN_RE = re.compile(_ID_CLASS_RE.pattern + r"|-|[\w:.\-]+=\S*")
_QUOTED_VALUE_RE = re.compile(r""""[^"]*"|'[^']*'""")
# What Pandoc reads before it makes an id: code, math, and an escaped character stay
# as typed, a run of dots or hyphens becomes an ellipsis or dashes, and an entity
# becomes its character.
_TYPOGRAPHY_RE = re.compile(
    r"(?P<asis>(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|\$\$.*?\$\$|\$(?!\s)[^$]*(?<!\s)\$(?!\d)"
    r"|<[A-Za-z][A-Za-z0-9+.\-]*:[^\s<>]*>|<[^\s<>@]+@[^\s<>]+>"
    r"|\\.)"
    r"|(?P<dropped>---?|\.\.\.)"
    r"|&(?P<entity>#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);"
)


def heading_own_id(title: str) -> Optional[str]:
    """The id a heading sets itself, as in ``# Title {#sec-title}``, or None."""
    block = _HEADING_ATTR_RE.search(title)
    if block is None:
        return None
    tokens = _QUOTED_VALUE_RE.sub(" ", block.group(1)).split()
    if not all(_ATTR_TOKEN_RE.fullmatch(token) for token in tokens):
        return None  # Mostly text to Pandoc, as in {the #1 choice}.
    own_ids = [own for token in tokens if _ID_CLASS_RE.fullmatch(token)
               for own in re.findall(r"#([\w:.\-]+)", token)]
    return own_ids[-1] if own_ids else None


def _apply_typography(match: "re.Match[str]") -> str:
    """The text Pandoc puts in an id for one match of _TYPOGRAPHY_RE."""
    if match.group("asis"):
        return match.group(0)
    if match.group("dropped"):
        return ""  # An id holds no dash or ellipsis character.
    entity = match.group("entity")
    if entity.startswith("#"):
        return html.unescape(match.group(0))
    return html.entities.html5.get(entity + ";", match.group(0))


def heading_auto_id(title: str) -> str:
    """Pandoc's auto identifier for a heading (an approximation: the word class is Unicode-aware)."""
    # Pandoc leaves an HTML comment out of the id (gha#2852). A heading is one
    # line, but DOTALL keeps the pattern right for a comment with a newline.
    title = re.sub(r"<!--.*?-->", "", title, flags=re.DOTALL)
    title = re.sub(r"\{[^{}]*\}\s*$", "", title)
    title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
    title = _TYPOGRAPHY_RE.sub(_apply_typography, title)
    title = re.sub(r"[*`$]", "", title).lower()
    title = re.sub(r"[^\w\s.\-]", "", title)
    title = re.sub(r"\s+", "-", title.strip())
    # Not `\d`, which leaves a number such as "\u00bd" in place.
    return "".join(itertools.dropwhile(lambda c: not c.isalpha(), title))


def heading_ids(titles: Sequence[str]) -> Set[str]:
    """The ids Pandoc gives a page's headings.

    A heading that sets its own id gets no automatic one (gha#3451). Repeated
    automatic ids are numbered (examples, examples-1, ...), past any id that
    a heading sets itself. The own ids are taken first, wherever they are on
    the page, which can add a number the page lacks.
    """
    own_ids = [heading_own_id(title) for title in titles]
    ids = {own for own in own_ids if own}
    for title, own in zip(titles, own_ids):
        if own:
            continue
        base = name = heading_auto_id(title) or "section"
        n = 0
        while name in ids:
            n += 1
            name = f"{base}-{n}"
        ids.add(name)
    return ids


def page_ids(
    path: str, texts: Dict[str, str], root: Path, tracked: Set[str]
) -> Optional[Set[str]]:
    """Every id a page defines, with its ``{{< include >}}`` files expanded.

    ``None`` when a chunk on the page writes ``results: asis``: the ids it
    emits exist only at render time, so the page cannot be checked from source.
    """
    ids: Set[str] = set()
    titles: List[str] = []
    doc_dir = PurePosixPath(path).parent
    stack, seen = [path], {path}
    while stack:
        cur = stack.pop()
        text = texts.get(cur)
        if text is None:
            try:
                text = (root / cur).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
        if _ASIS_CHUNK_RE.search(text):
            return None
        prose = blank_non_prose(text)
        ids.update(m.group(1) for m in _ATTR_ID_RE.finditer(prose))
        ids.update(_BRACE_ID_RE.findall(prose))
        # Headings and chunk labels are read from the raw text: a code span
        # in a heading is part of its auto-id, and a label sits in a code block.
        # So a `#` comment in a code block counts as a heading too, which can only
        # hide a dead link. ``prose`` blanks some real headings, and skipping those
        # would report good links.
        titles += _HEADING_RE.findall(text)
        ids.update(m.group(1) for m in _CHUNK_LABEL_RE.finditer(text))
        for inc in include_targets(cur, text, doc_dir, root, tracked):
            if inc not in seen:
                seen.add(inc)
                stack.append(inc)
    return ids | heading_ids(titles)


def project_root(rel_dir: PurePosixPath, root: Path, tracked: Set[str]) -> PurePosixPath:
    """Nearest ancestor of ``rel_dir`` (inclusive) holding ``_quarto.yml``."""
    for cand in [rel_dir, *rel_dir.parents]:
        for name in PROJECT_FILES:
            rel = (cand / name).as_posix()
            if rel.startswith("./"):
                rel = rel[2:]
            if rel in tracked or (root / cand / name).is_file():
                return cand
    return PurePosixPath(".")


def include_targets(path: str, text: str, doc_dir: PurePosixPath,
                    root: Path, tracked: Set[str]) -> List[str]:
    """Repo-relative paths of the files ``text`` includes.

    Quarto resolves a nested include against the TOP-LEVEL document's
    directory rather than the including file's, so ``doc_dir`` is that
    document's directory. The including file's own directory is tried as a
    fallback, so a path written the other way still maps to its file rather
    than dropping that file out of the scan.
    """
    here = PurePosixPath(path).parent
    out = []
    for m in _INCLUDE_RE.finditer(text):
        inc = m.group(1).strip("\"'")
        if inc.startswith("/"):
            cands = [project_root(doc_dir, root, tracked) / inc.lstrip("/")]
        else:
            cands = [doc_dir / inc, here / inc]
        keys = [os.path.normpath(c.as_posix()) for c in cands]
        out.append(next((k for k in keys if k in tracked), keys[0]))
    return out


def is_partial(path: str, partials: Sequence["re.Pattern[str]"] = ()) -> bool:
    """True for a file Quarto never renders on its own.

    Quarto skips files and directories whose names start with ``_`` or ``.``
    when it renders a project; such a file only reaches a page through an
    include. A project's ``render:`` list can also leave a directory of
    unprefixed files unrendered, which ``partials`` (compiled
    ``partial-globs``) declares.
    """
    if any(r.search(path) for r in partials):
        return True
    return any(part.startswith(("_", ".")) for part in PurePosixPath(path).parts)


def is_external(target: str, externals: Sequence["re.Pattern[str]"] = ()) -> bool:
    """True when ``target`` matches ``external-targets``: a page that a render
    filter repoints elsewhere, so its absence here is not a dead link.
    """
    bare = re.sub(r"^(?:\.{1,2}/)+", "", target)
    return any(r.match(bare) for r in externals)


def rendering_pages(
    texts: Dict[str, str],
    root: Path,
    partials: Sequence["re.Pattern[str]"] = (),
) -> Dict[str, Set[str]]:
    """Map each file to the rendered pages that hold it: itself, unless it is
    partial, plus every rendered page that includes it, however deeply.
    """
    tracked = set(texts)
    pages: Dict[str, Set[str]] = {}
    for doc in texts:
        if is_partial(doc, partials):
            continue
        doc_dir = PurePosixPath(doc).parent
        stack, seen = [doc], {doc}
        while stack:
            cur = stack.pop()
            pages.setdefault(cur, set()).add(doc)
            if cur not in texts:
                continue
            for inc in include_targets(cur, texts[cur], doc_dir, root, tracked):
                if inc not in seen:
                    seen.add(inc)
                    stack.append(inc)
    return pages


def render_contexts(
    texts: Dict[str, str],
    root: Path,
    partials: Sequence["re.Pattern[str]"] = (),
) -> Dict[str, Set[PurePosixPath]]:
    """Map each file to the directories its links are resolved from.

    A page Quarto renders resolves its own links, and those of everything it
    includes (however deeply), from its own directory. So a file's contexts
    are the directories of its ``rendering_pages``. A partial file that no
    rendered page reaches gets no context at all.
    """
    return {rel: {PurePosixPath(doc).parent for doc in docs}
            for rel, docs in rendering_pages(texts, root, partials).items()}


# Quarto expands includes in these; a plain .md may only quote one.
INCLUDING_EXTENSIONS = (".qmd", ".rmd")
_SUBMODULE_PATH_RE = re.compile(r"^\s*path\s*=\s*(.+?)\s*$", re.M)


def find_missing_includes(
    root: Path,
    files: Sequence[str],
    all_tracked: Set[str],
    partials: Sequence["re.Pattern[str]"] = (),
) -> List[Finding]:
    """Includes, in what a page renders, of a file git does not hold."""
    texts: Dict[str, str] = {}
    for rel in files:
        try:
            texts[os.path.normpath(rel)] = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    try:
        gitmodules = (root / ".gitmodules").read_text(encoding="utf-8", errors="replace")
    except OSError:
        gitmodules = ""
    submodules = tuple(p + "/" for p in _SUBMODULE_PATH_RE.findall(gitmodules))
    base = os.path.realpath(root)

    def in_git(inc: str) -> bool:
        """Whether git holds ``inc``, through a symbolic link such as ``acc -> .`` too."""
        real = os.path.relpath(os.path.realpath(root / inc), base).replace(os.sep, "/")
        return any(p in all_tracked or p.startswith(submodules + ("..",)) for p in (inc, real))

    pages = {f: t for f, t in texts.items() if f.lower().endswith(INCLUDING_EXTENSIONS)}
    contexts = render_contexts(pages, root, partials)
    findings = []
    for rel, text in pages.items():
        for number, line in enumerate(text.split("\n"), start=1):
            # Quarto expands an include only where it is alone on its line, and there it
            # expands one inside a code fence or an HTML comment too: a missing file
            # named there stops the render (measured 2026-12-25). So neither is masked.
            if not _INCLUDE_RE.fullmatch(line.strip()):
                continue
            for doc_dir in sorted(contexts.get(rel, ())):
                missing = [inc for inc in include_targets(rel, line, doc_dir, root, all_tracked)
                           if not in_git(inc)]
                findings += [Finding(rel, number, inc, doc_dir.as_posix()) for inc in missing]
                if missing:
                    break
    return findings


def find_dead_links(
    root: Path,
    files: List[str],
    extensions: Set[str],
    all_tracked: Optional[Set[str]] = None,
    skipped: Optional[List[str]] = None,
    check_fragments: bool = False,
    partials: Sequence["re.Pattern[str]"] = (),
    externals: Sequence["re.Pattern[str]"] = (),
) -> List[Finding]:
    """Scan ``files`` (repo-relative) under ``root`` for dead page links.

    A link is dead when it fails to resolve from ANY directory the file is
    rendered from (see ``render_contexts``): a subfile included by two pages
    in different directories has to work from both. A link from a ``.qmd`` or
    ``.Rmd`` page to a file that exists but is never built (``is_partial``) is
    dead too. A plain ``.md`` page may link one, since a README is read on
    GitHub, where the file itself opens. Partial files that no
    rendered page includes are appended to ``skipped`` instead of checked.
    """
    if skipped is None:
        skipped = []
    texts: Dict[str, str] = {}
    for rel in files:
        try:
            texts[os.path.normpath(rel)] = (root / rel).read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            continue
    tracked = set(all_tracked or ()) | set(texts)
    pages = rendering_pages(texts, root, partials)
    findings = []
    ids_cache: Dict[str, Optional[Set[str]]] = {}
    for rel, text in texts.items():
        docs = pages.get(rel, set())
        dirs = sorted({PurePosixPath(doc).parent for doc in docs})
        built_dirs = {PurePosixPath(doc).parent for doc in docs
                      if doc.lower().endswith(INCLUDING_EXTENSIONS)}
        if not dirs:
            # Quarto never renders a ``_``-prefixed file on its own, and with
            # no page including it there is no directory its links would be
            # resolved from -- an outtake kept for reuse, typically.
            skipped.append(rel)
            continue
        for line, raw in extract_links(text):
            target = normalize_target(raw, extensions)
            if target is None:
                continue
            for d in dirs:
                if target.startswith("/"):
                    cand = project_root(d, root, tracked) / target.lstrip("/")
                else:
                    cand = d / target
                if not (root / cand).exists():
                    if is_external(target, externals):
                        break
                    findings.append(Finding(rel, line, raw.strip(), d.as_posix()))
                    break
                key = os.path.normpath(cand.as_posix())
                if d in built_dirs and is_partial(key, partials) and not is_external(target, externals):
                    findings.append(Finding(
                        rel, line, raw.strip(), d.as_posix(), never_built=True,
                        included_by=tuple(sorted(pages.get(key, ())))))
                    break
                frag = fragment_of(raw) if check_fragments else None
                if frag and PurePosixPath(key).suffix.lower() in PAGE_SOURCE_EXTENSIONS:
                    if key not in ids_cache:
                        ids_cache[key] = page_ids(key, texts, root, tracked)
                    if ids_cache[key] is not None and frag not in ids_cache[key]:
                        findings.append(Finding(rel, line, raw.strip(), d.as_posix(), frag))
                        break
    return findings


FETCH_TIMEOUT = 30


def fetch_page_ids(url: str) -> Optional[Set[str]]:
    """The ``id``/``name`` values on the page at ``url``, or None if unreadable."""
    req = Request(url, headers={"User-Agent": "Morrison-Lab-gha-check-quarto-links"})
    # One retry: a fetch of a Pages site failed once and then succeeded
    # seconds later (measured against lds's links, 2026-11-15).
    for attempt in range(2):
        try:
            with urlopen(req, timeout=FETCH_TIMEOUT) as resp:  # noqa: S310 (listed prefixes only)
                html = resp.read().decode("utf-8", errors="replace")
        except (URLError, OSError, ValueError):
            if attempt:
                return None
            continue
        return set(_ATTR_ID_RE.findall(html))
    return None


def site_link(raw: str, prefixes: Sequence[str]) -> Optional[Tuple[str, str]]:
    """``(page_url, fragment)`` when ``raw`` is a link into a listed site with a fragment."""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if "#" not in target or any(tok in target for tok in ("{{", "{%", "${", "`r ")):
        return None
    if not any(target.startswith(p) for p in prefixes):
        return None
    page, frag = target.split("#", 1)
    frag = unquote(frag)
    if not frag:
        return None
    return page, frag


def find_dead_site_anchors(
    root: Path,
    files: Sequence[str],
    prefixes: Sequence[str],
    fetch: Callable[[str], Optional[Set[str]]] = fetch_page_ids,
) -> Tuple[List[Finding], List[str], int]:
    """Absolute links into ``prefixes`` whose #fragment the live page lacks.

    Returns the findings, the page URLs that could not be fetched (unchecked,
    not dead), and the number of distinct pages examined. Each page is
    fetched once however many links point at it.
    """
    ids_cache: Dict[str, Optional[Set[str]]] = {}
    findings: List[Finding] = []
    for rel in files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line, raw in extract_links(text):
            hit = site_link(raw, prefixes)
            if hit is None:
                continue
            page, frag = hit
            if page not in ids_cache:
                ids_cache[page] = fetch(page)
            ids = ids_cache[page]
            if ids is not None and frag not in ids:
                findings.append(Finding(rel, line, raw.strip(), page, frag))
    unreadable = sorted(p for p, ids in ids_cache.items() if ids is None)
    return findings, unreadable, len(ids_cache)


def tracked_files(globs: List[str], ignores: List["re.Pattern[str]"]) -> Optional[List[str]]:
    files = diffscope.git_paths(["ls-files", "--", *globs])
    if files is None:
        return None
    return sorted(f for f in files if not diffscope.ignored(f, ignores))


def _escape_annotation(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main() -> int:
    globs = (os.environ.get("QL_GLOBS") or DEFAULT_GLOBS).split()
    exts = parse_extensions(os.environ.get("QL_TARGET_EXTENSIONS") or DEFAULT_TARGET_EXTENSIONS)
    if not exts:
        print("::error::check-quarto-links: `target-extensions` is empty, so nothing would be checked.")
        return 1
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("QL_PATHS_IGNORE", ""))
    )
    partials = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("QL_PARTIAL_GLOBS", ""))
    )
    externals = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("QL_EXTERNAL_TARGETS", ""))
    )
    fail = os.environ.get("QL_FAIL", "true").strip().lower() != "false"

    files = tracked_files(globs, ignores)
    if files is None:
        print("::error::check-quarto-links: `git ls-files` failed; is this a git checkout?")
        return 1
    all_tracked = set(diffscope.git_paths(["ls-files"]) or [])
    skipped: List[str] = []
    check_fragments = os.environ.get("QL_CHECK_FRAGMENTS", DEFAULT_CHECK_FRAGMENTS).strip().lower() == "true"
    findings = find_dead_links(Path("."), files, exts, all_tracked, skipped, check_fragments, partials, externals)

    print(
        f"Examined {len(files) - len(skipped)} file(s) matching {' '.join(globs)} "
        f"for links to {', '.join(sorted(exts))} targets."
    )
    site_prefixes = diffscope.split_list(os.environ.get("QL_SITE_URLS", ""))
    if site_prefixes:
        rendered = [f for f in files if os.path.normpath(f) not in set(skipped)]
        site_findings, unreadable, n_pages = find_dead_site_anchors(
            Path("."), rendered, site_prefixes, fetch_page_ids)
        findings.extend(site_findings)
        print(
            f"Fetched {n_pages} page(s) under {', '.join(site_prefixes)} "
            "to check the #fragments of links into them."
        )
        for page in unreadable:
            print(
                f"::warning title=Anchors not checked::{_escape_annotation(page)} could "
                "not be fetched, so the #fragments of links to it were not checked."
            )
    if skipped:
        print(
            f"Skipped {len(skipped)} `_`-prefixed file(s) that no scanned page "
            "includes, since Quarto never renders them: " + ", ".join(skipped)
        )
    level = "error" if fail else "warning"
    missing = find_missing_includes(Path("."), files, all_tracked, partials)
    for f in missing:
        print(
            f"::{level} file={diffscope.escape_property(f.path)},line={f.line},title=Include of a file not in git::"
            f"{_escape_annotation(f.target)} is missing or git-ignored, so the page fails to render on a fresh "
            "checkout. Commit the file. If a script writes it, keep the script as a pre-render refresh."
        )
    for f in findings:
        if f.fragment and f.base.startswith(("https://", "http://")):
            print(
                f"::{level} file={diffscope.escape_property(f.path)},line={f.line},title=Link to a missing anchor::"
                f"{_escape_annotation(f.target)} points at #{_escape_annotation(f.fragment)}, "
                f"which the published page {_escape_annotation(f.base)} does not define "
                "(did the anchor move or get renamed?)"
            )
            continue
        if f.fragment:
            title = "Link to a missing anchor"
            detail = (f"points at #{_escape_annotation(f.fragment)}, which that page "
                      "does not define (did the anchor move to another page?)")
        elif f.never_built:
            title = "Link to a page that is never built"
            shown = ", ".join(f.included_by[:MAX_PAGES_NAMED])
            more = len(f.included_by) - MAX_PAGES_NAMED
            remedy = (f"Link the page that includes it: {_escape_annotation(shown)}"
                      + (f" (and {more} more)" if more > 0 else "")
                      if shown else "No page includes it, so remove the link or build the file")
            detail = f"is a file that Quarto never builds as a page of its own. {remedy}."
        else:
            title = "Link to a missing page"
            detail = "does not exist"
        print(
            f"::{level} file={diffscope.escape_property(f.path)},line={f.line},title={title}::"
            f"{_escape_annotation(f.target)} {detail} (resolved from {f.base}/)"
        )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("## Links to missing pages\n\n")
            if findings:
                fh.write("| File | Line | Target |\n|---|---|---|\n")
                for f in findings:
                    fh.write(f"| `{f.path}` | {f.line} | `{f.target}` |\n")
            else:
                fh.write(f"None found in {len(files)} file(s).\n")
    if missing:
        print(f"{len(missing)} include(s) of a file that git does not hold.")
        if not findings:
            return 1 if fail else 0
    if findings:
        print(
            f"{len(findings)} link(s) to missing or never-built pages. Point each at a page "
            "the site builds, or remove the link. Quarto only warns about these "
            "('Unable to resolve link target'), so the render stays green."
        )
        return 1 if fail else 0
    print("No links to missing or never-built pages, and no include of a file that git does not hold.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
