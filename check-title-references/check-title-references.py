#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a reference to a section, chapter or page by its title that does not
name the content type.

The lab's rule (Ezra, 2026-11-16, psw#660): when text refers to a section,
subsection, chapter, page and so on by its title, it names the type of content,
and only the title is the link text. Write "the [Practical
considerations](#practical-considerations) section", not "see [Practical
considerations](#practical-considerations)".

Flagged, on a line the diff adds: a Markdown link to an internal target
(``#anchor``, ``page.qmd#anchor``, ``page.html#anchor`` or ``page.qmd``) whose
text equals the title of the heading that target names (or, for a bare page
link, the page's ``title:``), when no type word sits immediately before or
after the link. A ``@sec-`` crossref renders its own "Section n" label, so it
passes.

Also flagged: a link whose text is the title of the exercise, example, remark,
or result div it targets, here or on another lab site, when no word for that
kind of div sits beside it (gha#2437, from sds#717). A link targets another
site by its Pages URL or as ``@mcs:thm-x``, and the title comes from that
site's published ``anchor-index.json``; a site whose index cannot be read is
named in a warning, and one that publishes no index in a plain line. The case of the link text does not matter, and a title of
four words or fewer never counts, because "the [chain rule](#thm-chain-rule)"
names a result. A ``#def-`` target never counts: a term linked to its
definition is ordinary prose.

Not checkable: a book, article or video, whose title lives off-site. The psw
reviewer instruction covers those.

The heading index is read from every tracked ``.qmd`` file and keyed by the
anchor alone (a heading's explicit ``{#id}`` or its Pandoc slug) and, for
pages, by the file's base name, so the scan needs no path for the line it
reads. It skips code fences, code spans, HTML comments and front matter, and a
line carrying, or following, ``<!-- check-title-references: allow -->``.

The diff model, masking, skip-not-fall-back and failing default come from
``check-write-idiom``'s engine, as in ``check-avoided-words``; only the rule,
the index and the ``CTR_`` env prefix are its own.

Configuration (environment variables, set by the composite action):
  CTR_BASE_REF, CTR_GLOBS, CTR_PATHS_IGNORE, CTR_FAIL, CTR_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import functools
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

_HERE = Path(__file__).resolve().parent
_ENGINE_PATH = _HERE.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
diffscope = engine.diffscope
sys.path.insert(0, str(_HERE.parent / "check-common"))
import anchor_index  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = engine.DEFAULT_GLOBS
_DEFAULT_FAIL = True
ALLOW_RE = re.compile(r"<!--\s*check-title-references:\s*allow(?:\s*:.*?)?\s*-->")

TYPE_WORDS = (
    "section|subsection|subsubsection|chapter|page|part|appendix|lecture|"
    "handout|unit|module"
)
BEFORE_RE = re.compile(
    r"(?i)\b(?:" + TYPE_WORDS + r")s?\s*(?:titled|called|named|entitled)?"
    r"\s*[\"'“‘]?\s*$"
)
AFTER_RE = re.compile(
    r"(?i)^[\"'”’]?\s*(?:" + TYPE_WORDS + r")s?\b"
)
DIV_WORDS = (
    "theorem|lemma|corollary|corollaries|proposition|conjecture|example|"
    "exercise|problem|question|solution|remark|note|algorithm|result|lab"
)
DIV_BEFORE_RE = re.compile(BEFORE_RE.pattern.replace(TYPE_WORDS, DIV_WORDS))
DIV_AFTER_RE = re.compile(AFTER_RE.pattern.replace(TYPE_WORDS, DIV_WORDS))
DIV_ID = r"(?:thm|lem|cor|prp|cnj|exm|exr|sol|rem|alg)-[\w.-]+"
DIV_TARGET_RE = re.compile(r"(?:#|^@(?:[\w.-]+:)?)" + DIV_ID + "$")
DIV_OPEN_RE = re.compile(r"^ {0,3}:{3,}\s*\{(.*)\}\s*:*\s*$")
DIV_ATTR_ID_RE = re.compile(r"(?:^|\s)#(" + DIV_ID + r")(?=\s|$)")
DIV_TITLE_RE = re.compile(
    r"""(?:^|\s)(?:title|name)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
SITE_TARGET_RE = re.compile(
    r"^(?:https?://morrison-lab\.github\.io/([\w.-]+)/[^#]*#|@([\w.-]+):)("
    + DIV_ID + r")$", re.IGNORECASE)
MIN_DIV_TITLE_WORDS = 5
LINK_RE = re.compile(
    r"(?<!!)\[(?P<text>[^\[\]]+)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)"
)
HEADING_RE = re.compile(r"^#{1,6}[ \t]+(\S.*?)(?:[ \t]+#+)?[ \t]*$")
ATTR_RE = re.compile(r"\s*\{([^{}]*)\}\s*$")
ID_RE = re.compile(r"#([\w:.-]+)")
TITLE_RE = re.compile(r"""^title:\s*(?:"(.*)"|'(.*)'|(.*?))\s*$""")

ADVICE = (
    "name the content type and link only the title, as in 'the [Title](#id) "
    "section' (psw#660), or add <!-- check-title-references: allow -->"
)


DIV_ADVICE = (
    "name the kind of content and link only the title, as in 'the "
    "[Title](#exr-id) exercise' (psw#660), or add "
    "<!-- check-title-references: allow -->"
)


# A heading or table caption is the title itself, so a type word is out of place.
HEADING_OR_CAPTION_RE = re.compile(r"^\s*(#{1,6}\s|:\s)")


class Finding(NamedTuple):
    line: int
    rule: str
    phrase: str


def normalize(text: str) -> str:
    """Link or heading text without markup, in its own case.

    A link is a title reference only when its text is written as the title.
    A lowercase concept link such as ``[logistic regression](x.qmd)`` to a
    chapter titled "Logistic regression" is ordinary prose (gha#2054).
    """
    plain = re.sub(r"[*_`]", "", text)
    # A published index holds the curly quotes Pandoc makes.
    plain = re.sub("[\u2018\u2019]", "'", re.sub("[\u201c\u201d]", '"', plain))
    return re.sub(r"\s+", " ", plain).strip().strip("\"'").rstrip(".:")


def slugify(text: str) -> str:
    """Pandoc's automatic heading identifier."""
    plain = re.sub(r"[*_`]", "", text).lower()
    plain = re.sub(r"[^\w\s.-]", "", plain)
    plain = re.sub(r"\s+", "-", plain.strip())
    return re.sub(r"^[^a-z]+", "", plain)


def file_headings(lines: List[str]) -> Tuple[List[Tuple[str, str]], Optional[str]]:
    """(anchor, normalized title) for each heading, and the page title."""
    out: List[Tuple[str, str]] = []
    title: Optional[str] = None
    fence: Optional[str] = None
    in_front = bool(lines) and lines[0].strip() == "---"
    for number, raw in enumerate(lines):
        if in_front:
            if number > 0 and raw.strip() in ("---", "..."):
                in_front = False
            elif number > 0:
                m = TITLE_RE.match(raw)
                if m:
                    title = normalize(m.group(1) or m.group(2) or m.group(3) or "")
            continue
        fm = re.match(r"^\s*(`{3,}|~{3,})", raw)
        if fm:
            marker = fm.group(1)[0]
            fence = None if fence == marker else (fence or marker)
            continue
        if fence:
            continue
        hm = HEADING_RE.match(raw)
        if not hm:
            continue
        body = hm.group(1)
        explicit = None
        am = ATTR_RE.search(body)
        if am:
            im = ID_RE.search(am.group(1))
            explicit = im.group(1) if im else None
            body = ATTR_RE.sub("", body)
        text = normalize(body)
        out.append((explicit or slugify(body), text))
    return out, title


_INDEX: Optional[Tuple[Dict[str, Set[str]], Dict[str, str]]] = None


def div_titles(lines: List[str]) -> List[Tuple[str, str]]:
    """(id, normalized title) for each titled exercise, example, or result div.

    The title is the ``title=`` attribute, or the heading that opens the div.
    """
    out: List[Tuple[str, str]] = []
    pending: Optional[str] = None
    fence: Optional[str] = None
    in_comment = False
    for raw in lines:
        fm = re.match(r"^\s*(`{3,}|~{3,})", raw)
        if fm:
            marker = fm.group(1)[0]
            fence = None if fence == marker else (fence or marker)
            pending = None
            continue
        if fence:
            continue
        # The scan masks code spans in a link's text, so mask them here too.
        raw, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        opened = DIV_OPEN_RE.match(raw)
        if opened:
            named = DIV_TITLE_RE.search(opened.group(1))
            ident = DIV_ATTR_ID_RE.search(DIV_TITLE_RE.sub("", opened.group(1)))
            pending = ident.group(1) if ident and not named else None
            if ident and named:
                title = re.sub(r"\\([\"'])", r"\1", named.group(1) or named.group(2) or "")
                out.append((ident.group(1), normalize(title)))
            continue
        heading = HEADING_RE.match(raw)
        if pending and heading:
            out.append((pending, normalize(ATTR_RE.sub("", heading.group(1)))))
        if raw.strip():
            pending = None
    return out


@functools.lru_cache(maxsize=None)
def site_titles(site: str) -> Dict[str, str]:
    """Div id -> normalized title, from another lab site's published index."""
    try:
        data = anchor_index.fetch(site)
    except anchor_index.NoIndex:
        print(f"Site '{site}' publishes no anchor index, so titles of links to it were not checked.")
        return {}
    except anchor_index.IndexUnavailable as err:
        print(f"::warning::{err}; links to site '{site}' were not checked.")
        return {}
    return {
        ident: normalize(re.sub(r"\\\((.*?)\\\)", r"$\1$", info.get("title") or ""))
        for ident, info in (data.get("xrefs") or {}).items()
    }


def build_index() -> Tuple[Dict[str, Set[str]], Dict[str, str]]:
    """Anchor -> titles, and file base name -> page title, over tracked qmd."""
    anchors: Dict[str, Set[str]] = {}
    pages: Dict[str, str] = {}
    paths = diffscope.git_paths(["ls-files", "--", "*.qmd"]) or []
    for rel in paths:
        lines = diffscope.read_lines(rel)
        if lines is None:
            continue
        headings, title = file_headings(lines)
        for anchor, text in headings + div_titles(lines):
            anchors.setdefault(anchor, set()).add(text)
        if title:
            pages.setdefault(os.path.basename(rel), title)
    return anchors, pages


def index() -> Tuple[Dict[str, Set[str]], Dict[str, str]]:
    global _INDEX
    if _INDEX is None:
        _INDEX = build_index()
    return _INDEX


def reset_index() -> None:
    global _INDEX
    _INDEX = None
    site_titles.cache_clear()


def target_titles(target: str) -> Set[str]:
    """Titles ``target`` names; empty for one outside the lab's sites."""
    other = SITE_TARGET_RE.match(target)
    if other:
        title = site_titles(other.group(1) or other.group(2)).get(other.group(3))
        return {title} if title else set()
    if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE):
        return set()
    anchors, pages = index()
    path, _, anchor = target.partition("#")
    if not path and anchor:
        return anchors.get(anchor, set())
    if path.endswith((".qmd", ".html")):
        if anchor:
            return anchors.get(anchor, set())
        page = pages.get(os.path.splitext(os.path.basename(path))[0] + ".qmd")
        return {page} if page else set()
    return set()


def _find(masked: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    if HEADING_OR_CAPTION_RE.match(masked):
        return out
    for m in LINK_RE.finditer(masked):
        text = normalize(m.group("text"))
        target = m.group("target")
        to_div = DIV_TARGET_RE.search(target) is not None
        if not text or (to_div and len(text.split()) < MIN_DIV_TITLE_WORDS):
            continue
        titles = target_titles(target)
        if to_div:
            text, titles = text.casefold(), {title.casefold() for title in titles}
        if text not in titles:
            continue
        before, after = (DIV_BEFORE_RE, DIV_AFTER_RE) if to_div else (BEFORE_RE, AFTER_RE)
        if before.search(masked[:m.start()]) or after.match(masked[m.end():]):
            continue
        out.append(("div-title-ref" if to_div else "title-ref", m.group("text")))
        break
    return out


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    hits, examined = engine.scan_markdown(lines, _find, ALLOW_RE)
    return [Finding(n, rule, phrase) for n, (rule, phrase) in hits], examined


def format_message(finding: Finding) -> str:
    if finding.rule == "div-title-ref":
        return (f"Link text '{finding.phrase}' is the title of the div it links "
                f"to, with no word for the kind of div beside it. Fix: {DIV_ADVICE}")
    return (f"Link text '{finding.phrase}' is a heading title with no content "
            f"type beside it. Fix: {ADVICE}")


def main() -> int:
    return engine.main(
        scan=scan_file, prefix="CTR_", name="title-references",
        clean="No link names a title without its content type.",
        summary="refer to a title without naming its content type.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
