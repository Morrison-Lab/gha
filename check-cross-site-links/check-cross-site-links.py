#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Check a link to a label on another lab site: its form (gha#2758), and that the
site has the label (Morrison-Lab/rme#1989).

A link such as ``[function](https://morrison-lab.github.io/mcs/chapters/
functions.html#def-function)`` breaks when the label moves to another page.
The short form, ``[function](@mcs:def-function)``, does not: qwx's
``cross-site-xrefs.lua`` looks the label up, at render time, in the
``anchor-index.json`` that the target site publishes. Ezra asked for this
check on 2026-12-23; the writing rule is ai-config#6856.

What is flagged, on lines a PR adds to ``.qmd`` files: the target of a
Markdown link, or of a reference definition (``[key]: https://...``), that is
the full address of a label on another lab site, when all of these hold:

- the page's Quarto project loads the filter, by its own name or through the
  qwx extension, or the page's front matter does;
- the target site publishes an anchor index, and the index holds the label;
- the index names the page in the address, or it shows that the label moved:
  the label is a Quarto one (``def-``, ``fig-``, ...) and sits on one page
  only. Otherwise the label on another page may be a different target.

The short form is flagged too, as a link target or a reference of its own
(``@mcs:def-function``), when the site publishes an index that lacks the id.
The filter only warns then, and the link opens the site's first page or prints
as ``mcs:def-function?``. When other lab sites hold the id, the finding names
them. Without brackets around it, a reference counts only when its id starts
with a Quarto prefix, so ``@smith:some-key`` stays a citation.

What is not flagged: a link to the site itself; a link with no ``#label``, or
to a label with no hyphen, which the filter does not read; a pull request
preview or a slide deck; an address in a quoted attribute (a div's
``title=``), which may never reach the filter as a link; code, HTML comments
and front matter; and a line carrying, or following,
``<!-- check-cross-site-links: allow: <reason> -->``.

The diff model, masking and skip-not-fall-back come from
``check-write-idiom``'s engine. One part differs: a line whose only change is
to a link is read here as new, since the link is what this check judges.
Warn-only by default (``CCSL_FAIL``).

Configuration (environment variables, set by the composite action):
  CCSL_BASE_REF, CCSL_GLOBS, CCSL_PATHS_IGNORE, CCSL_FAIL, CCSL_WHOLE_TREE
                   as for ``check-write-idiom`` (see its docstring).
  CCSL_INDEX_URL   URL template with {site} (default: the lab's Pages URL).
"""

import functools
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple, Union
from urllib.parse import unquote

_HERE = Path(__file__).resolve().parent
_ENGINE_PATH = _HERE.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)
sys.path.insert(0, str(_HERE.parent / "check-common"))
import anchor_index  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
ALLOW_RE = re.compile(r"<!--\s*check-cross-site-links:\s*allow:\s*\S.*?-->")

# The full address of a label on a lab site.
ADDRESS = (r"(?P<url>https?://morrison-lab\.github\.io/(?P<site>[^/\s#?]+)/"
           r"(?P<page>[^\s#?<>()]*)#(?P<id>[^\s<>()]+))")
# ``[text](address``. A link's text can start on an earlier line, so the match
# needs only its closing bracket.
INLINE_RE = re.compile(r"\]\(\s*<?" + ADDRESS, re.IGNORECASE)
# ``[key]: address``, but not a footnote (``[^1]: address``), which is no link.
DEFINITION_RE = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:\s*<?" + ADDRESS, re.IGNORECASE)
# The text before a match, when the match sits inside a quoted attribute.
IN_ATTRIBUTE_RE = re.compile(r"""[\w.-]+=(?:"[^"]*|'[^']*)$""")

# What the filter reads: a lower-case site, then a kind, a hyphen and a name.
SITE_RE = re.compile(r"[a-z][a-z0-9]*")
ID_RE = re.compile(r"[A-Za-z]+-.+")
LABEL_KINDS = frozenset(
    "def thm lem cor prp cnj exm exr sol rem alg fig tbl lst eq sec".split())

# The short form, with what may follow it in a sentence left out.
SHORT_RE = re.compile(r"(?<![\w@/.])@(?P<site>[a-z][a-z0-9]*):"
                      r"(?P<id>[A-Za-z]+-(?:[\w.:-]*\w)?)(?P<rest>[^\s\])};,>]*)")
# The sites the filter searches for an id that the named site lacks: FALLBACK_SITES in
# https://github.com/Morrison-Lab/qwx/blob/main/_extensions/qwx/cross-site-xrefs.lua
OTHER_SITES = ("mcs", "dsc", "ifp", "acc", "mds", "lads", "vcods", "pds", "sds", "lds",
               "rme", "itds", "csci201")

# A ``filters:`` key, and an entry under it that loads the filter.
FILTERS_KEY_RE = re.compile(r"^(\s*)(?:-\s+)?filters:(.*)$")
FILTER_RE = re.compile(r"(?:.*/)?(?:cross-site-xrefs\.lua|qwx)")
ENTRY_RE = re.compile(r"""^\s*(?:-\s+)?(?:path:\s*)?["']?(.*?)["']?\s*$""")
YAML_COMMENT_RE = re.compile(r"(?:^|\s)#.*$")
SITE_URL_RE = re.compile(
    r"""^\s*site-url:\s*["']?https?://morrison-lab\.github\.io/([\w.-]+)""",
    re.IGNORECASE)


class Finding(NamedTuple):
    line: int
    url: str
    short: str
    moved_to: str


class Missing(NamedTuple):
    """A short link to an id that its site does not have."""

    line: int
    site: str
    ident: str
    holders: List[str]


class Project(NamedTuple):
    loads_filter: bool
    own_sites: Set[str]


def names_filter(lines: List[str]) -> bool:
    """Whether a ``filters:`` key in YAML ``lines`` lists the filter or qwx."""
    indent = None  # of the ``filters:`` key whose value is being read
    for raw in lines:
        line = YAML_COMMENT_RE.sub("", raw).rstrip()
        if not line:
            continue
        key = FILTERS_KEY_RE.match(line)
        if key:
            indent, line = len(key.group(1)), key.group(2)
        elif indent is not None:
            depth = len(line) - len(line.lstrip())
            if depth < indent or (depth == indent and line[depth] not in "-]"):
                indent = None
        if indent is None:
            continue
        # Brackets, braces, and commas separate the entries of a flow list.
        for item in re.split(r"[\[\]{},]", line):
            entry = ENTRY_RE.match(item)
            if entry and FILTER_RE.fullmatch(entry.group(1)):
                return True
    return False


def front_matter(lines: List[str]) -> List[str]:
    """The lines of a page's YAML front matter."""
    if not lines or lines[0].strip() != "---":
        return []
    for number, line in enumerate(lines[1:], 1):
        if line.strip() in ("---", "..."):
            return lines[1:number]
    return []


@functools.lru_cache(maxsize=None)
def project(directory: str) -> Project:
    """What the Quarto settings that cover ``directory`` say.

    They are the ``_metadata.yml`` files from the directory up to its project's
    root, and every ``_quarto*.yml`` there, since a profile can add a filter.
    """
    here = Path(directory)
    loads = False
    own = {os.environ.get("GITHUB_REPOSITORY", "").rpartition("/")[2].lower()} - {""}
    for folder in (here, *here.parents):
        at_root = any((folder / f"_quarto.{end}").is_file() for end in ("yml", "yaml"))
        settings = [folder / "_metadata.yml", folder / "_metadata.yaml"]
        if at_root:
            settings += [*folder.glob("_quarto*.yml"), *folder.glob("_quarto*.yaml")]
        for path in settings:
            lines = engine.diffscope.read_lines(str(path)) or []
            loads = loads or names_filter(lines)
            own |= {m.group(1).lower() for m in map(SITE_URL_RE.match, lines) if m}
        if at_root:
            break
    return Project(loads, own)


@functools.lru_cache(maxsize=None)
def site_index(site: str) -> dict:
    """A site's published index; empty when it has none or can't be read."""
    template = os.environ.get("CCSL_INDEX_URL", "").strip() or anchor_index.DEFAULT_INDEX_URL
    try:
        data = anchor_index.fetch(site, template)
    except anchor_index.NoIndex:
        print(f"Site '{site}' publishes no anchor index, so links to it were not checked.")
        return {}
    except anchor_index.IndexUnavailable as err:
        print(f"::warning::{err}; links to site '{site}' were not checked.")
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("ids"), dict):
        # The filter refuses such an index too.
        print(f"::warning::The anchor index of site '{site}' has no 'ids' table; "
              "links to it were not checked.")
        return {}
    return data


def indexed_page(site: str, ident: str) -> Optional[str]:
    """The page the filter would link ``ident`` to, or None."""
    index = site_index(site)
    xrefs = index.get("xrefs")
    entry = xrefs.get(ident) if isinstance(xrefs, dict) else None
    if isinstance(entry, dict) and entry.get("page"):
        return entry["page"]
    return index.get("ids", {}).get(ident)


def same_page(address: str, indexed: str) -> bool:
    """Whether an address's path names the page the index names."""
    if not address or address.endswith("/"):
        address += "index.html"
    return indexed in (address, address + ".html")


def short_form(site: str, page: str, ident: str) -> Optional[Tuple[str, str]]:
    """``(short form, page the label moved to or "")``, or None to stay quiet."""
    site, page, ident = site.lower(), unquote(page), unquote(ident)
    if not SITE_RE.fullmatch(site) or not ID_RE.fullmatch(ident):
        return None
    if page.startswith("pr-preview/") or "slides" in page.rpartition("/")[2]:
        return None
    indexed = indexed_page(site, ident)
    if indexed is None:
        return None
    if same_page(page, indexed):
        return f"@{site}:{ident}", ""
    # ``ids`` leaves out a label that several pages hold, while ``xrefs`` keeps
    # it with one of them, which may not be the one this link means.
    if ident.partition("-")[0] not in LABEL_KINDS or ident not in site_index(site)["ids"]:
        return None
    return f"@{site}:{ident}", indexed


def has_id(site: str, ident: str) -> bool:
    """Whether a site's index holds an id."""
    return indexed_page(site, ident) is not None


def missing(line: int, site: str, ident: str) -> Optional[Missing]:
    """The finding for ``@site:ident``, or None when the site has it or has no index."""
    if not site_index(site) or has_id(site, ident):
        return None
    return Missing(line, site, ident,
                   [s for s in OTHER_SITES if s != site and has_id(s, ident)])


def find_links(masked: str) -> List["re.Match[str]"]:
    """Each link on a masked line to a label on a lab site, in full or short form."""
    short = [m for m in SHORT_RE.finditer(masked)
             if masked[:m.start()].endswith("](")
             or m.group("id").partition("-")[0] in LABEL_KINDS]
    definition = DEFINITION_RE.match(masked)
    full = [definition] if definition else list(INLINE_RE.finditer(masked))
    return [m for m in full + short
            if m is definition or not IN_ATTRIBUTE_RE.search(masked[:m.start()])]


def scan_file(lines: List[str], keep: Optional[Set[int]], path: str
              ) -> Tuple[List[Union[Finding, Missing]], int]:
    """``([finding, ...], lines examined)`` for the page at ``path``."""
    settings = project(os.path.dirname(os.path.abspath(path)))
    if not settings.loads_filter and not names_filter(front_matter(lines)):
        return [], 0
    hits, examined = engine.scan_markdown(lines, find_links, ALLOW_RE)
    found: List[Union[Finding, Missing]] = []
    for number, m in hits:
        # An index is fetched only for a link the diff adds.
        if (keep is not None and number not in keep) or m.group("site").lower() in settings.own_sites:
            continue
        if m.re is SHORT_RE:
            gone = missing(number, m.group("site"), m.group("id"))
            if gone:
                found.append(gone)
            continue
        short = short_form(m.group("site"), m.group("page"), m.group("id"))
        if short:
            found.append(Finding(number, m.group("url"), *short))
    return found, examined


scan_file.wants_scope = True
scan_file.wants_path = True
scan_file.judges_links = True


def format_message(finding: Union[Finding, Missing]) -> str:
    if isinstance(finding, Missing):
        where = " and ".join(f"@{site}:{finding.ident}" for site in finding.holders)
        fix = (f"It is on another lab site: write {where}." if len(finding.holders) == 1
               else f"Several lab sites have it: write the one you mean, {where}." if where
               else "No lab site has it: name the id that defines the term, or drop the link.")
        return (f"{finding.site} has no #{finding.ident} in its published index, so "
                f"@{finding.site}:{finding.ident} leads nowhere. {fix} If a pull request on "
                f"{finding.site} adds the id, merge that one first, or add "
                f"<!-- check-cross-site-links: allow: <reason> -->.")
    moved = (f" The label is now on {finding.moved_to}, where the short form points."
             if finding.moved_to else "")
    return (f"This link to another lab site uses its full address, {finding.url}. "
            f"Replace the address with {finding.short}, which still works after the label "
            f"moves to another page.{moved} To keep the full address, add "
            f"<!-- check-cross-site-links: allow: <reason> -->.")


def main() -> int:
    os.environ["CCSL_GLOBS"] = os.environ.get("CCSL_GLOBS", "").strip() or DEFAULT_GLOBS
    return engine.main(
        scan=scan_file, prefix="CCSL_", name="cross-site-links",
        clean="Each link to another lab site has the short form and an id that the site has.",
        summary="have a link to another lab site to fix.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
