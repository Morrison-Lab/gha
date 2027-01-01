#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a heading that a pull request adds to a group of too many sibling headings.

Sibling headings are headings of the same level under the same parent heading
(the top-level headings of a page are siblings under the page). A reader who
scans a list of headings holds the whole list in mind while choosing among
them, so the lab's guideline is to aim for at most about five and to split or
group when there are more than seven (Ezra, 2026-11-02; psw
``chapters/teaching.qmd``, "Keep sibling headings to about five"). The
threshold here is the seven at which the guideline says to act, not the five
it says to aim for, so the check does not fire on a page that merely sits
between the two.

The check measures the *expanded* page: the page's own text with every
``{{< include >}}`` shortcode replaced by the file it names, since a chapter's
headings are often split across subfiles. Headings inside fenced code blocks
and HTML comments do not count, nor do headings inside fenced divs, which
title the div (the ``####`` of a definition or exercise) or a tab rather than
a section. Unnumbered and unlisted headings are not counted as siblings, but
they still act as parents.

What is flagged: a group of more than ``CHS_MAX`` sibling headings, when the
diff adds one of its headings, in the page or in a file it includes. The
finding sits on the first added heading of the group.

Also flagged: a page whose top level holds a single heading (fewer than
``CHS_MIN``, default 2) when the diff adds that heading. The table of contents
then has one entry, which usually restates the page title above about a
hundred included files (lds#1893). The top level is the shallowest level with
no parent heading.

Also flagged: a changed page that runs past ``CHS_SECTION_WORDS`` words
(default 500) with fewer than two sections (Ezra, 2026-12-23: check for
top-level headings in each changed page), so its table of contents has at most
one entry, and a changed page that runs past the same number of words before
its first section (gha#2818), so a reader has no heading to jump to there. A
level-1 heading that repeats the page title names no section. A page is changed when the diff adds a line to its own file or to a
file it includes, or deletes a heading from one. Its sections are its
shallowest headings, or the headings under the only one when that one has
several. Unnumbered headings count, except "References"; unlisted ones do not,
since the table of contents omits them. The finding sits on line 1 of the
page. ``CHS_SECTION_WORDS=0`` turns this rule off.

Also flagged: a numbered heading that is the only numbered heading at its
level under its parent heading, such as a lone "1.1" under "1" (lone
subheading; Ezra, 2026-11-20). Numbering a single subsection says the parent
has parts when it has one. The usual fix is to add another sibling or
promote a child, not to remove the singleton. The finding is reported when
the diff adds or changes the lone heading or its parent heading.
Unnumbered (``.unnumbered``) and unlisted (``.unlisted``) headings are not
counted as siblings, but they still act as parents. ``CHS_LONE=false`` turns
this rule off.

Also flagged: a site navigation group with exactly one member, in a Quarto
config file (``_quarto*.yml``): a sidebar ``section:`` whose ``contents`` list
holds one entry, or a navbar item whose ``menu:`` list holds one entry (Ezra,
2026-12-10: a module with a single page is linked directly in the sidebar, not
as a subpage). It is the lone subheading one level up: a collapsible level
that divides nothing and costs the reader a click. The fix is a direct entry
(``text:`` plus ``href:``) at the group's level. A ``contents`` given as a
string (``auto``, a glob) or a single glob entry is not counted, since its size
is known only at render time. The finding is reported when the diff adds,
changes, or deletes a line of the group. ``CHS_SIDEBAR=false`` turns this
rule off.

What is not flagged: a crowded or lone group the diff did not add a heading to, and a page
carrying ``<!-- check-heading-siblings: allow -->`` anywhere in its own file.

Design notes, in the model of ``check-page-length``:

- **Diff-scoped by default.** Existing crowded pages are not reflagged until an
  edit adds a heading to them; nothing is swept.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CHS_WHOLE_TREE=true`` scans
  every page, to measure a corpus.
- **Fails by default** (``CHS_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CHS_BASE_REF      Git ref/SHA to diff against.
  CHS_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CHS_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CHS_FAIL          "true" => exit 1 on a finding; default "true" (set "false" to warn only).
  CHS_WHOLE_TREE    "true" => scan every tracked matching page in full.
  CHS_MAX           Largest number of sibling headings (default 7).
  CHS_MIN           Fewest top-level headings a page with any may have (default 2).
  CHS_SECTION_WORDS Words a changed page may run with fewer than two sections,
                    or before its first section (default 500; 0 turns both
                    rules off).
  CHS_LONE          "true" => flag a lone numbered subheading; default "true".
  CHS_SIDEBAR       "true" => flag a one-member sidebar section or navbar
                    menu; default "true".
  CHS_SIDEBAR_GLOBS Space-separated git pathspecs of Quarto config files
                    (default: '_quarto*.yml */_quarto*.yml').
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
from includes import include_paths  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
DEFAULT_SIDEBAR_GLOBS = "_quarto*.yml */_quarto*.yml"
DEFAULT_MAX = 7
DEFAULT_MIN = 2
DEFAULT_SECTION_WORDS = 500
ALLOW_MARKER = "check-heading-siblings: allow"

INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\S+?)\s*>\}\}")
COMMENT_RE = re.compile(r"<!--.*?--!?>", re.DOTALL)
SHORTCODE_RE = re.compile(r"\{\{<.*?>\}\}")
# An HTML tag, or a code span (group 1), whose text a reader does see. Only
# known elements match, and no blank line may fall inside a tag, so a bare "<"
# in prose ("if i<n then x -> y") hides nothing.
TAG_RE = re.compile(
    r"""(`[^`\n]+`)|</?(?:a|abbr|b|blockquote|br|button|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"""
    r"""|h[1-6]|hr|i|iframe|img|input|ins|kbd|label|li|mark|ol|p|pre|q|s|section|small|source|span|strong|sub"""
    r"""|summary|sup|table|tbody|td|th|thead|tr|u|ul|video)"""
    r"""(?:(?:[ \t]+|[ \t]*\n[ \t]*)[\w:.-]+(?:[ \t]*=[ \t]*(?:"[^"]*"|'[^']*'|[^\s"'<>=`]+))?)*[ \t]*\n?[ \t]*/?>""",
    re.IGNORECASE)
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(\S.*?)[ \t]*#*[ \t]*$")
TITLE_RE = re.compile(r"^title:", re.MULTILINE)
TITLE_TEXT_RE = re.compile(r"^title:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
CALLOUT_RE = re.compile(r"^[ \t]*:::+[ \t]*\{[^}]*\.callout")
UNNUMBERED_RE = re.compile(r"\{[^}]*\.unnumbered[^}]*\}")
UNLISTED_RE = re.compile(r"\{[^}]*\.unlisted[^}]*\}")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ATTR_RE = re.compile(r"[ \t]*\{[^}]*\}[ \t]*$")
MACRO_RE = re.compile(r"^\s*\\(?:re)?(?:newcommand|providecommand|def|let|DeclareMathOperator)(?![a-z])")
TABLE_RE = re.compile(r"^\s*\|")
DISPLAY_RE = re.compile(r"\$\$.+?\$\$(?:[ \t]*\{[^}]*\})?", re.DOTALL)
INLINE_RE = re.compile(r"(?<![\\$])\$(?!\$)[^$\n]+?(?<!\\)\$")
LINK_TARGET_RE = re.compile(r"\]\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\)")
LIST_ITEM_RE = re.compile(r"^(\s*)-(\s+)(.*)$")
KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:(?:\s+(.*))?$")


class Source(NamedTuple):
    """One line of the expanded page and where it came from."""
    path: str
    line: int
    text: str


class Heading(NamedTuple):
    level: int
    title: str
    parent: int
    path: str
    line: int
    numbered: bool = True
    listed: bool = True
    at: int = -1  # index of its line in the expanded page


class Finding(NamedTuple):
    path: str
    line: int
    level: int
    parent: str
    count: int
    limit: int
    lone: bool = False
    subheading: bool = False
    nav: str = ""
    words: int = 0


def read_text(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def is_page(text: str) -> bool:
    """A page has a ``title:`` in its front matter; anything else is an include."""
    if not text.startswith("---"):
        return False
    end = text.find("\n---", 3)
    return end > 0 and bool(TITLE_RE.search(text[:end]))


def resolve_include(target: str, current: str, root: str,
                    page: Optional[str] = None) -> Optional[str]:
    """An include's file: the first one there is among ``include_paths``.

    ``page`` is the page being expanded. The notes sites write their includes
    through a symlink to the site itself (``lads -> .``), so a file inside the
    root is named by its real path from the root, which is the path a diff
    gives it.
    """
    real_root = os.path.realpath(root)
    for cand in include_paths(target, current, root, page):
        if not os.path.isfile(cand):
            continue
        # An absolute page path (the unit tests) keeps absolute names.
        if os.path.isabs(current):
            return cand
        inside = os.path.relpath(os.path.realpath(cand), real_root)
        return cand if inside.startswith(os.pardir) else inside
    return None


def expand(path: str, root: str, seen: Tuple[str, ...] = (),
           files: Optional[Set[str]] = None,
           page: Optional[str] = None) -> List[Source]:
    """The page's lines with includes inlined, each with its origin.

    ``page`` is the page that ``path`` is part of, and is ``path`` itself when
    not given.
    ``files``, when given, collects the path of every file the page is made
    of, since an include line itself leaves no line in the result.
    """
    page = path if page is None else page
    real = os.path.realpath(path)
    text = read_text(path)
    if text is None or real in seen:
        return []
    if files is not None:
        files.add(os.path.normpath(path))
    out: List[Source] = []
    for number, line in enumerate(text.split("\n"), start=1):
        m = INCLUDE_RE.search(COMMENT_RE.sub("", line))
        target = resolve_include(m.group(1), path, root, page) if m else None
        if target:
            out.extend(expand(target, root, seen + (real,), files, page))
        else:
            out.append(Source(os.path.normpath(path), number, line))
    return out


def headings(lines: List[Source], outline: bool = False
             ) -> List[Heading]:
    """Headings outside fenced code and HTML comments, each with its parent.

    The parent is the nearest earlier heading of a lower level, as an index
    into the returned list, or -1 for the page itself. Unnumbered headings
    are dropped, and unlisted ones marked ``numbered=False``.

    With ``outline``, the page's section outline is returned instead:
    unnumbered headings are kept, marked ``numbered=False``, so they can be
    parents, and headings inside a fenced div are dropped, since they title
    the div (the ``####`` of a definition or exercise) or a tab, not a
    section, as in ``check-heading-levels``.
    """
    found: List[Heading] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    prev_line = ""
    depth = 0
    in_front_matter: Dict[str, bool] = {}
    for at, src in enumerate(lines):
        line = src.text
        if src.line == 1 and line.strip() == "---":
            in_front_matter[src.path] = True
            continue
        if in_front_matter.get(src.path):
            if line.strip() in ("---", "..."):
                in_front_matter[src.path] = False
            continue
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        m = FENCE_RE.match(line)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if line.lstrip().startswith("<!--") and "-->" not in line:
            in_comment = True
            continue
        previous, prev_line = prev_line, (line if line.strip() else prev_line)
        d = DIV_RE.match(line)
        if d:
            depth = depth + 1 if d.group(2) else max(0, depth - 1)
            continue
        h = HEADING_RE.match(line)
        if not h:
            continue
        # A callout's title is not an outline entry.
        if CALLOUT_RE.match(previous):
            continue
        unnumbered = bool(UNNUMBERED_RE.search(h.group(2)))
        numbered = not (unnumbered or UNLISTED_RE.search(h.group(2)))
        if outline and depth:
            continue
        if unnumbered and not outline:
            continue
        level = len(h.group(1))
        parent = -1
        for index in range(len(found) - 1, -1, -1):
            if found[index].level < level:
                parent = index
                break
        title = ATTR_RE.sub("", h.group(2)).strip()
        found.append(Heading(level, title, parent, src.path, src.line,
                             numbered,
                             not UNLISTED_RE.search(h.group(2)), at))
    return found


def crowded_groups(found: List[Heading], limit: int
                   ) -> List[Tuple[int, List[Heading]]]:
    """Groups of numbered siblings over ``limit``, as (parent index, members)."""
    groups: Dict[Tuple[int, int], List[Heading]] = {}
    for h in found:
        if h.numbered:
            groups.setdefault((h.level, h.parent), []).append(h)
    return [(parent, members) for (_, parent), members in groups.items()
            if len(members) > limit]


def lone_top_heading(found: List[Heading], minimum: int) -> Optional[Heading]:
    """The page's only top-level heading when there are fewer than ``minimum``.

    The top level is the shallowest level that has no parent heading. A page
    with no headings has none to flag.
    """
    top = [h for h in found if h.parent == -1 and h.numbered]
    if not top:
        return None
    shallowest = min(h.level for h in top)
    group = [h for h in top if h.level == shallowest]
    return group[0] if len(group) < minimum else None


def lone_subheadings(found: List[Heading]) -> List[Tuple[int, Heading]]:
    """Numbered headings that are the only numbered one at their level under
    their parent heading, as (parent index, heading).

    ``found`` should come from ``headings(..., outline=True)``. Only
    nested headings (those with a parent heading) are considered, since the
    top level is the ``CHS_MIN`` rule's.
    """
    groups: Dict[Tuple[int, int], List[Heading]] = {}
    for h in found:
        if h.parent >= 0 and h.numbered:
            groups.setdefault((h.level, h.parent), []).append(h)
    return [(parent, members[0]) for (_, parent), members in groups.items()
            if len(members) == 1]


def shown_sections(found: List[Heading], title: str = ""
                   ) -> List[Tuple[int, Heading]]:
    """The headings that name a section for a reader, each with its index.

    ``found`` should come from ``headings(..., outline=True)``. Left out are
    unlisted headings, "References", and a level-1 heading that repeats the
    page title: it tells a reader nothing new, and the notes sites'
    ``split-page-headings.lua`` drops it from the render.
    """
    own = plain_text(title)
    return [(i, h) for i, h in enumerate(found)
            if h.listed and h.title.lower() != "references"
            and not (h.level == 1 and plain_text(h.title) == own)]


def section_count(found: List[Heading], title: str = "") -> int:
    """How many sections a reader sees in the page's table of contents.

    The sections are the shallowest of ``shown_sections``. When there is only
    one and it has headings under it, those are the sections: a lone top-level
    heading is ``lone_top_heading``'s concern, not this rule's.
    """
    shown = shown_sections(found, title)
    if not shown:
        return 0
    shallowest = min(h.level for _, h in shown)
    top = [i for i, h in shown if h.level == shallowest]
    if len(top) > 1:
        return len(top)
    return max(1, sum(1 for _, h in shown if h.parent == top[0]))


def lead_in(lines: List[Source], found: List[Heading], title: str
            ) -> List[Source]:
    """The lines of the expanded page before its first section heading, or
    the whole page when it has none."""
    shown = shown_sections(found, title)
    return lines[:shown[0][1].at] if shown else lines


def plain_text(text: str) -> str:
    """``text`` as a reader sees it, in lower case: no code, emphasis or
    escape marks, and straight quotes."""
    straight = text.translate({0x2018: "'", 0x2019: "'", 0x201c: '"', 0x201d: '"'})
    return " ".join(re.sub(r"[`*_\\]", "", straight).lower().split())


def page_title(text: str) -> str:
    """The ``title:`` in the page's front matter, as plain YAML text."""
    m = TITLE_TEXT_RE.search(text)
    if not m:
        return ""
    value = m.group(1)
    if re.match(r"[>|][-+]?\d*\s*(?:#.*)?$", value):
        block = re.match(r"(?:\n[ \t]+\S.*)*", text[m.end():])
        return " ".join(block.group(0).split())
    quoted = re.match(r"'((?:[^']|'')*)'|\"((?:[^\"\\]|\\.)*)\"", value)
    if not quoted:
        return re.sub(r"\s+#.*$", "", value)
    if quoted.group(1) is not None:
        return quoted.group(1).replace("''", "'")
    return re.sub(r"\\(.)", r"\1", quoted.group(2))


def word_count(lines: List[Source]) -> int:
    """Words of the expanded page a reader sees.

    Front matter, code, comments, display math, tables, link targets, HTML
    tags, div fences, shortcodes, and the macro definitions a page includes do not
    count. An inline formula counts as one word.
    """
    text: List[str] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_front_matter: Dict[str, bool] = {}
    for src in lines:
        line = src.text
        if src.line == 1 and line.strip() == "---":
            in_front_matter[src.path] = True
            continue
        if in_front_matter.get(src.path):
            in_front_matter[src.path] = line.strip() not in ("---", "...")
            continue
        if in_comment:
            _, closed, line = line.partition("-->")
            if not closed:
                continue
            in_comment = False
        m = FENCE_RE.match(line)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        line, opened, _ = COMMENT_RE.sub(" ", line).partition("<!--")
        in_comment = bool(opened)
        if not (MACRO_RE.match(line) or DIV_RE.match(line) or TABLE_RE.match(line)):
            text.append(SHORTCODE_RE.sub(" ", line))
    prose = DISPLAY_RE.sub(" ", "\n".join(text))
    prose = LINK_TARGET_RE.sub("]", INLINE_RE.sub("x", prose))
    prose = TAG_RE.sub(lambda m: m.group(1) or " ", prose)
    return len(prose.split())


class NavGroup(NamedTuple):
    """A sidebar section or navbar menu with its entry count.

    ``start`` and ``end`` are the 1-based first and last lines of the list
    item that holds the group; ``count`` is None when the size is known only
    at render time.
    """
    kind: str
    title: str
    start: int
    end: int
    count: Optional[int]


def _strip_yaml_comment(text: str) -> str:
    """Drop a trailing YAML comment that sits outside quotes."""
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or text[i - 1].isspace()):
            return text[:i]
    return text


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _is_glob(value: str) -> bool:
    return any(ch in _unquote(value) for ch in "*?[")


def _count_entries(body: List[str], key_line: int, rest: str,
                   key_indent: int, stop: int) -> Optional[int]:
    """Entries of the list under the key on ``body[key_line]``.

    An inline flow list (``[a, b]``) is split on commas. A string value
    (``auto``, a glob) or a list whose only entry is a glob has no fixed size,
    so None is returned.
    """
    rest = rest.strip()
    if rest.startswith("["):
        inner = rest[1:rest.rfind("]")] if "]" in rest else rest[1:]
        items = [p for p in inner.split(",") if p.strip()]
        if len(items) == 1 and _is_glob(items[0]):
            return None
        return len(items)
    if rest:
        return None
    dash: Optional[int] = None
    items: List[str] = []
    for line in body[key_line + 1:stop]:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        m = LIST_ITEM_RE.match(line)
        if dash is None:
            if not m or indent < key_indent:
                return None
            dash = indent
        if indent < dash or (indent == dash and not m):
            break
        if m and indent == dash:
            items.append(m.group(3))
    if not items:
        return None
    if len(items) == 1 and _is_glob(items[0]):
        return None
    return len(items)


def nav_groups(lines: List[str]) -> List[NavGroup]:
    """Sidebar sections and navbar menus in a Quarto config file.

    The parser is line-based, so the action needs no YAML package. Each list
    item is read as a block: its own line and the deeper lines after it. A
    ``section`` key makes it a sidebar section whose entries are under
    ``contents``; a ``menu`` key makes it a navbar menu.
    """
    body = [_strip_yaml_comment(raw).rstrip() for raw in lines]
    found: List[NavGroup] = []
    for i, line in enumerate(body):
        m = LIST_ITEM_RE.match(line)
        if not m:
            continue
        dash = len(m.group(1))
        key_indent = dash + 1 + len(m.group(2))
        keys: Dict[str, Tuple[int, str]] = {}
        first = KEY_RE.match(m.group(3))
        if first:
            keys[first.group(1)] = (i, first.group(2) or "")
        j = i + 1
        last = i
        while j < len(body):
            nxt = body[j]
            if nxt.strip():
                indent = len(nxt) - len(nxt.lstrip())
                if indent <= dash:
                    break
                last = j
                if indent == key_indent:
                    km = KEY_RE.match(nxt.strip())
                    if km:
                        keys[km.group(1)] = (j, km.group(2) or "")
            j += 1
        if "section" in keys and "contents" in keys:
            kind, child = "sidebar section", "contents"
            title = _unquote(keys["section"][1])
        elif "menu" in keys:
            kind, child = "navbar menu", "menu"
            title = _unquote(keys.get("text", (0, ""))[1])
        else:
            continue
        key_line, rest = keys[child]
        count = _count_entries(body, key_line, rest, key_indent, last + 1)
        found.append(NavGroup(kind, title, i + 1, last + 1, count))
    return found


def config_touched(diff: str) -> Dict[str, List[int]]:
    """``{path: [lines]}`` that a ``-U0`` diff adds, changes, or deletes beside.

    Unlike headings, a navigation group turns lone when a pull request
    deletes its other entries, which adds no line. So a hunk that only
    deletes marks the new lines on either side of the gap.
    """
    touched: Dict[str, List[int]] = {}
    path: Optional[str] = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            target = diffscope.unquote_git_path(line[4:].rstrip("\t"))
            path = (None if target == "/dev/null"
                    else target[2:] if target.startswith("b/") else target)
            continue
        m = diffscope._HUNK_RE.match(line)
        if not m or path is None:
            continue
        start = int(m.group(2))
        count = int(m.group(3)) if m.group(3) is not None else 1
        lines = (list(range(start, start + count)) if count
                 else [start, start + 1])
        touched.setdefault(os.path.normpath(path), []).extend(lines)
    return touched


def scan_config(path: str, touched: Optional[Dict[str, List[int]]]
                ) -> List[Finding]:
    """Findings for the one-member navigation groups of ``path``."""
    text = read_text(path)
    if text is None or ALLOW_MARKER in text:
        return []
    findings: List[Finding] = []
    for g in nav_groups(text.split("\n")):
        if g.count != 1:
            continue
        if touched is not None and not any(
                g.start <= n <= g.end for n in touched.get(path, ())):
            continue
        findings.append(Finding(path, g.start, 0, g.title, 1, 0, nav=g.kind))
    return findings


def format_message(f: Finding) -> str:
    if f.nav:
        name = f" '{f.parent}'" if f.parent else ""
        return (f"This {f.nav}{name} holds one entry, so it adds a "
                f"collapsible level that divides nothing and costs the "
                f"reader a click. Fix: link the page directly at this level "
                f"(a 'text:' and 'href:' entry, keeping the label) instead "
                f"of a group with one member")
    if f.words and f.count > 1:
        return (f"This page runs about {f.words} words before its first "
                f"section heading, over the {f.limit} words a changed page may "
                f"run without one, so a reader has nothing to jump to there. "
                f"Fix: put a heading of the same level before each group of "
                f"related content in that stretch; move content, do not "
                f"delete it")
    if f.words:
        have = "no section headings" if not f.count else "one section heading"
        return (f"This page runs about {f.words} words with {have}, over the "
                f"{f.limit} words a changed page may run without at least two "
                f"sections, so its table of contents shows a reader nothing. "
                f"Fix: put a top-level heading before each group of related "
                f"content (about five on a page); move content, do not delete "
                f"it")
    if f.subheading:
        return (f"This level-{f.level} heading is the only numbered heading at "
                f"its level under '{f.parent}', so the section is numbered "
                f"as if it had parts when it has one (a lone 1.1 under 1). "
                f"Fix: usually add another sibling heading or promote a "
                f"child, not remove this one; move content, do not delete it")
    if f.lone:
        return (f"This is the only top-level heading of the page, so the "
                f"table of contents has a single entry that duplicates or "
                f"restates the page title. Fix: add the sections the page "
                f"already contains as sibling headings (about five), or drop "
                f"the heading if the page has just one section; move content, "
                f"do not delete it")
    where = (f"under '{f.parent}'" if f.parent else "at the top level of the page")
    return (f"This heading is one of {f.count} level-{f.level} sibling headings "
            f"{where}, over the limit of {f.limit}. A reader scanning the "
            f"headings holds them all in mind at once, so aim for about five. "
            f"Fix: group related headings under a new parent heading that "
            f"names what they share, or split the page into several pages; "
            f"move content, do not delete it")


def parse_diff(diff: str) -> Dict[str, List[int]]:
    """``{path: [added line numbers]}``: a moved heading joins a new group, so it counts."""
    return {path: sorted(lines) for path, lines in diffscope.placed_lines(diff).items()}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def files_losing_headings(diff: str) -> Set[str]:
    """Files a ``-U0`` diff deletes a heading line from.

    Deleting headings can leave a page without sections and adds no line.
    """
    losing: Set[str] = set()
    path: Optional[str] = None
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk and line.startswith("+++ "):
            target = diffscope.unquote_git_path(line[4:].rstrip("\t"))
            path = (None if target == "/dev/null"
                    else target[2:] if target.startswith("b/") else target)
        elif in_hunk and path and line.startswith("-") and HEADING_RE.match(line[1:]):
            losing.add(os.path.normpath(path))
    return losing


class Report(NamedTuple):
    findings: List[Finding]
    pages: int
    skipped: bool


def scan_page(path: str, root: str, touched: Optional[Dict[str, List[int]]],
              limit: int, minimum: int = 0, lone_subs: bool = False,
              section_words: int = 0,
              losing: Set[str] = frozenset()) -> List[Finding]:
    """Findings for ``path``: crowded and lone groups the diff added a heading
    to, and a long page it changed that has fewer than two sections or a
    long stretch before its first one.
    ``losing`` holds the files the diff deletes a heading from.

    ``touched`` maps a file to its added lines; None means scan regardless
    (whole-tree), reporting on the first heading of each crowded group.
    """
    text = read_text(path) or ""
    if ALLOW_MARKER in text:
        return []
    files: Set[str] = set()
    source = expand(path, root, files=files)
    found = headings(source, outline=True)
    findings: List[Finding] = []
    if section_words and (
            touched is None
            or any(touched.get(name) or name in losing for name in files)):
        title = page_title(text)
        sections = section_count(found, title)
        words = word_count(source if sections < 2
                           else lead_in(source, found, title))
        if words > section_words:
            findings.append(Finding(os.path.normpath(path), 1, 0, "",
                                    sections, section_words, words=words))
    for parent, members in crowded_groups(found, limit):
        if touched is None:
            anchor = members[0]
        else:
            added = [h for h in members if h.line in touched.get(h.path, ())]
            if not added:
                continue
            anchor = added[0]
        parent_title = found[parent].title if parent >= 0 else ""
        findings.append(Finding(anchor.path, anchor.line, anchor.level,
                                parent_title, len(members), limit))
    lone = lone_top_heading(found, minimum)
    if lone is not None and (touched is None
                             or lone.line in touched.get(lone.path, ())):
        findings.append(Finding(lone.path, lone.line, lone.level, "", 1,
                                limit, lone=True))
    if lone_subs:
        for parent_index, h in lone_subheadings(found):
            parent = found[parent_index]
            if touched is not None and not (
                    h.line in touched.get(h.path, ())
                    or parent.line in touched.get(parent.path, ())):
                continue
            findings.append(Finding(h.path, h.line, h.level, parent.title, 1,
                                    limit, subheading=True))
    return findings


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, limit: int, minimum: int = 0,
              lone_subs: bool = False,
              sidebar_globs: Optional[List[str]] = None,
              section_words: int = 0) -> Report:
    root = os.getcwd()
    touched: Optional[Dict[str, List[int]]] = None
    losing: Set[str] = set()
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, True)
        candidates = paths
    else:
        if not base_ref:
            return Report([], 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", "*.qmd"])
        if diff is None:
            return Report([], 0, True)
        touched = {os.path.normpath(k): v for k, v in parse_diff(diff).items()}
        losing = files_losing_headings(diff)
        if sidebar_globs:
            config_diff = diffscope.run_git(
                ["diff", "-U0", "--no-color", "--no-ext-diff", base.strip(),
                 "--", *sidebar_globs])
            if config_diff is None:
                return Report([], 0, True)
            touched.update(config_touched(config_diff))
        candidates = diffscope.git_paths(["ls-files", "--", *globs]) or []
    findings: List[Finding] = []
    seen: Set[Tuple[str, int]] = set()
    pages = 0
    for rel in sorted(candidates):
        if diffscope.ignored(rel, ignores):
            continue
        text = read_text(rel)
        if text is None or not is_page(text):
            continue
        pages += 1
        for f in scan_page(rel, root, touched, limit, minimum, lone_subs,
                           section_words, losing):
            if (f.path, f.line) not in seen:
                seen.add((f.path, f.line))
                findings.append(f)
    if sidebar_globs:
        configs = diffscope.git_paths(["ls-files", "--", *sidebar_globs]) or []
        for rel in sorted(configs):
            if diffscope.ignored(rel, ignores):
                continue
            findings.extend(scan_config(os.path.normpath(rel), touched))
    return Report(findings, pages, False)


def main() -> int:
    base_ref = os.environ.get("CHS_BASE_REF", "").strip()
    globs = os.environ.get("CHS_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CHS_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CHS_FAIL", True)
    whole_tree = diffscope.env_flag("CHS_WHOLE_TREE", False)
    limit = _env_int("CHS_MAX", DEFAULT_MAX)

    minimum = _env_int("CHS_MIN", DEFAULT_MIN)
    section_words = _env_int("CHS_SECTION_WORDS", DEFAULT_SECTION_WORDS)
    lone_subs = diffscope.env_flag("CHS_LONE", True)
    sidebar_globs: Optional[List[str]] = None
    if diffscope.env_flag("CHS_SIDEBAR", True):
        sidebar_globs = (os.environ.get("CHS_SIDEBAR_GLOBS", "").split()
                         or DEFAULT_SIDEBAR_GLOBS.split())

    report = run_check(base_ref, globs, ignores, whole_tree, limit, minimum,
                       lone_subs, sidebar_globs, section_words)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the sibling-heading check for this run ({reason}; "
              f"not falling back to a whole-tree scan, which would reflag "
              f"every crowded page the corpus already carries).")
        return 0
    scope = "whole tree" if whole_tree else f"pages touched since {base_ref}"
    print(f"Measured {report.pages} page(s) (scope: {scope}; limit: "
          f"{limit} sibling headings).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{format_message(f)}")
    if not report.findings:
        print("No touched heading group is over the limit or lone, no "
              "changed page runs long without a section, and no touched sidebar section or "
              "navbar menu has one member.")
        return 0
    print(f"\n{len(report.findings)} heading or navigation problem(s) found.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
