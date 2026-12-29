#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a website whose navbar menus and sidebar sections list different pages.

The lab's notes sites keep one list of modules and pages twice, by hand: as the
navbar's menus and as the sidebar's sections. The two must agree in pages,
order, and module names, and a page added to one list only passed CI
(Morrison-Lab/gha#2398).

The check reads the first file in ``NAVS_CONFIG`` that defines a website, and
compares the pages in the navbar's ``menu:`` items with those in the sidebar's
sections. It reports:

- a page that only one list has;
- a page whose menu and section have different names;
- the first page that the two lists put in a different place, leaving out a
  page that one list holds twice;
- a menu, section, or sidebar with ``auto`` or glob contents, which it cannot compare;
- a key written twice in one mapping, of which Quarto reads only one.

A page that stands alone in the navbar or the sidebar, outside every menu and
section, is compared as a top-level page (gha#2861), when the site has both
lists. Home is not compared, and neither is a link to another site. A nested
section's pages count under the top section's name. A sidebar with no sections
at all has no names to compare, so only its pages and their order are compared
with the navbar's (gha#2800). A section number in front
of a name is not compared, so "2. Optimization" matches "Optimization".

It reads the whole file with no diff scope, because adding a page to one list
leaves the other list's lines untouched. It uses the YAML node tree rather than
the loaded values, for line numbers and repeated keys.

Configuration (environment variables, set by the composite action):
  NAVS_CONFIG  Space-separated config files; the first that defines a website is
              read (default: '_quarto-website.yml _quarto.yml').
  NAVS_IGNORE  Comma/newline-separated pages, menu names, or section names that
              one list has by design.
  NAVS_FAIL    "false" => warn only; default "true".
"""

import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402

DEFAULT_CONFIG = "_quarto-website.yml _quarto.yml"
_DEFAULT_FAIL = True
EXTENSION_RE = re.compile(r"\.(?:qmd|md|Rmd|rmd|ipynb|html)$")
OTHER_SITE_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|//|#|$)")
# "2. " or "2.1. " in front of a name. A number with no period, as in "2027 offering", is part of the name.
NUMBER_RE = re.compile(r"^\d+(?:\.\d+)*\.\s+")
# The group of a page that stands alone, outside every menu and section.
TOP_LEVEL = ""


class Finding(NamedTuple):
    line: int
    message: str


class Entry(NamedTuple):
    page: str   # the page's path with no extension or fragment
    shown: str  # the page as the file writes it
    group: str  # the name of its menu or top section
    line: int
    also: Optional[str] = None  # the menu header it sits under, which may name it too


def key_nodes(node: Optional[yaml.Node]) -> Dict[str, yaml.Node]:
    """A mapping node's values by key; empty for any other node."""
    if not isinstance(node, yaml.MappingNode):
        return {}
    return {str(key.value): value for key, value in node.value}


def items(node: Optional[yaml.Node]) -> List[yaml.Node]:
    return node.value if isinstance(node, yaml.SequenceNode) else []


def scalar(node: Optional[yaml.Node]) -> str:
    return str(node.value).strip() if isinstance(node, yaml.ScalarNode) else ""


def page_of(target: str) -> str:
    """The path that names a page of this site, or "" for any other target."""
    target = target.strip()
    if OTHER_SITE_RE.match(target):
        return ""
    path = re.split(r"[?#]", target)[0]
    if path.endswith("/"):
        path += "index"
    return os.path.normpath(EXTENSION_RE.sub("", path).lstrip("/"))


def repeated_keys(root: yaml.Node) -> Iterator[Finding]:
    """Each key that one mapping of the file writes twice."""
    todo, seen = [root], set()
    while todo:
        node = todo.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, yaml.SequenceNode):
            todo.extend(node.value)
        if not isinstance(node, yaml.MappingNode):
            continue
        lines: Dict[str, int] = {}
        for key, value in node.value:
            todo.append(value)
            name = scalar(key)
            if name in lines and name != "<<":
                yield Finding(key.start_mark.line + 1,
                              f"the key '{name}' is also on line {lines[name]}, and Quarto reads "
                              "only one of them; put both lists under one key")
            lines.setdefault(name, key.start_mark.line + 1)


def header_of(node: yaml.Node) -> Optional[str]:
    """The text of a menu header: an item with text and no link or list.

    ``---`` is a divider, which this returns as "".
    """
    parts = key_nodes(node)
    if set(parts) != {"text"}:
        return None
    text = scalar(parts["text"])
    return "" if text.strip("-") == "" else text


def entries(children: Optional[yaml.Node], group: str, found: List[Entry],
            unread: List[Finding], headers: bool = False, also: Optional[str] = None) -> None:
    """Add the pages listed under one menu or section to ``found``.

    With ``headers``, a menu that holds a header (gha#2902) also files each
    page after a header under that header's text, up to the next divider or
    header, and a page outside every header as standing alone, as a module
    with one page stands alone in the sidebar.
    Either name then matches the sidebar.
    """
    if isinstance(children, yaml.ScalarNode):  # contents: auto, or a glob
        unread.append(Finding(children.start_mark.line + 1,
                              f"'{group}' lists its pages with '{scalar(children)}', which this "
                              "check cannot compare; write the pages out"))
        return
    grouping = headers and any(header_of(node) for node in items(children))
    if grouping:
        also = TOP_LEVEL
    for node in items(children):
        line = node.start_mark.line + 1
        parts = key_nodes(node)
        header = header_of(node) if grouping else None
        if header is not None:
            also = header or TOP_LEVEL
            continue
        if "auto" in parts:
            entries(parts["auto"], group, found, unread, also=also)
            continue
        target = scalar(node) or scalar(parts.get("href")) or scalar(parts.get("file"))
        section = scalar(parts.get("section"))
        if not target and EXTENSION_RE.search(section):
            target = section  # a section may be named by its page
        if "*" in target:
            entries(node if not parts else parts.get("href") or parts.get("file"),
                    group, found, unread, also=also)
            continue
        page = page_of(target) if target.strip("-") else ""
        if page:
            found.append(Entry(page, target, group, line, also))
        for key in ("contents", "menu"):
            if key in parts:
                entries(parts[key], group, found, unread, also=also)


def grouped(tops: List[yaml.Node], list_key: str, ignore: Set[str]) -> Tuple[List[Entry], List[Finding]]:
    """The pages in the menus or sections among ``tops``, and those it cannot read.

    Quarto takes an entry with ``contents`` for a section, also when its name
    is its ``text``, and an entry with a ``section`` alone too.
    """
    found: List[Entry] = []
    unread: List[Finding] = []
    for node in tops:
        parts = key_nodes(node)
        name = scalar(parts.get("section")) or scalar(parts.get("text"))
        if name in ignore:
            continue
        if list_key == "contents" and ("*" in scalar(node) or scalar(node) == "auto" or "auto" in parts):
            entries(parts.get("auto", node), "the sidebar", found, unread)
            continue
        if list_key not in parts and "section" not in parts:
            # A page that stands alone in the list, outside every menu and
            # section (gha#2861). Home is left out, as the docstring says.
            target = scalar(node) or scalar(parts.get("href")) or scalar(parts.get("file"))
            page = page_of(target) if target and "*" not in target else ""
            if page and page != "index" and page not in {page_of(n) for n in ignore} and target not in ignore:
                found.append(Entry(page, target, TOP_LEVEL, node.start_mark.line + 1))
            continue
        if EXTENSION_RE.search(name) or (list_key == "contents" and "href" in parts):
            target = name if EXTENSION_RE.search(name) else scalar(parts["href"])
            if page_of(target):
                found.append(Entry(page_of(target), target, name, node.start_mark.line + 1))
        entries(parts.get(list_key), name, found, unread, headers=list_key == "menu")
    pages = {page_of(name) for name in ignore}
    return [e for e in found if e.page not in pages], unread


def navbar_tops(website: Dict[str, yaml.Node]) -> List[yaml.Node]:
    navbar = key_nodes(website.get("navbar"))
    return [node for side in ("left", "right") for node in items(navbar.get(side))]


def sidebar_tops(website: Dict[str, yaml.Node]) -> List[yaml.Node]:
    sidebar = website.get("sidebar")
    bars = items(sidebar) or ([sidebar] if sidebar is not None else [])
    contents = [key_nodes(bar)["contents"] for bar in bars if "contents" in key_nodes(bar)]
    # contents: auto, or a glob, stands where a list of entries would.
    return [node for c in contents for node in ([c] if isinstance(c, yaml.ScalarNode) else items(c))]


def place(kind: str, group: str) -> str:
    """Where a page stands: in a named menu or section, or alone at the top level."""
    bar = kind.split()[0]
    return f"at the top level of the {bar}" if group == TOP_LEVEL else f"in the {kind} '{group}'"


def unnumbered(name: str) -> str:
    """A menu's or section's name with no section number in front."""
    return NUMBER_RE.sub("", name)


def compare(menus: List[Entry], sections: List[Entry]) -> Iterator[Finding]:
    """Where the navbar's menus and the sidebar's sections disagree."""
    lists = ((menus, sections, "navbar menu", "sidebar"),
             (sections, menus, "sidebar section", "navbar"))
    for here, there, kind, other in lists:
        known = {e.page for e in there}
        for entry in here:
            if entry.page not in known:
                yield Finding(entry.line, f"{entry.shown} is {place(kind, entry.group)} but not in the "
                                          f"{other}; add it there too")
    both = {e.page for e in menus} & {e.page for e in sections}
    names: Dict[str, Set[str]] = {}
    for entry in menus:
        names.setdefault(entry.page, set()).add(entry.group)
        if entry.also is not None:
            names[entry.page].add(entry.also)
    told: Set[Tuple[str, str]] = set()
    has_sections = any(entry.group != TOP_LEVEL for entry in sections)
    named = sections if has_sections else []
    for entry in named:
        groups = names.get(entry.page, set())
        # A section named by its page shows that page's title, which is not in this file.
        matched = unnumbered(entry.group) in {unnumbered(group) for group in groups}
        if not groups or matched or EXTENSION_RE.search(entry.group):
            continue
        pair = (entry.group, " or ".join(sorted(groups)))
        if pair not in told:
            told.add(pair)
            theirs = (place("navbar menu", TOP_LEVEL) if groups == {TOP_LEVEL}
                      else f"in the navbar menu '{pair[1]}'")
            yield Finding(entry.line, f"{entry.shown} is {place('sidebar section', pair[0])} but "
                                      f"{theirs}; use one name and one place")
    # A page that one list holds twice has no one place to compare.
    twice = {p for side in (menus, sections) for p, n in Counter(e.page for e in side).items() if n > 1}
    orders = [[e.page for e in side if e.page in both - twice] for side in (menus, sections)]
    for in_menu, in_section in zip(*orders):
        if in_menu != in_section:
            entry = next(e for e in sections if e.page == in_section)
            yield Finding(entry.line, f"the sidebar lists {in_section} where the navbar's menus list "
                                      f"{in_menu}; put the pages in one order")
            return


def check(root: yaml.Node, website: Dict[str, yaml.Node], ignore: Set[str]) -> Tuple[List[Finding], int]:
    """(findings, pages compared) for one config file."""
    menus, unread_menus = grouped(navbar_tops(website), "menu", ignore)
    sections, unread_sections = grouped(sidebar_tops(website), "contents", ignore)
    # A site with only one of the two lists, such as a navbar and no sidebar,
    # has nothing to keep its top-level pages in step with.
    if "sidebar" not in website or "navbar" not in website:
        menus = [e for e in menus if e.group != TOP_LEVEL]
        sections = [e for e in sections if e.group != TOP_LEVEL]
    unread = unread_menus + unread_sections
    findings = [*repeated_keys(root), *unread]
    if not unread:  # a list read in part would report every page it hides
        findings.extend(compare(menus, sections))
    return findings, len({e.page for e in menus + sections})


def main() -> int:
    configs = os.environ.get("NAVS_CONFIG", "").split() or DEFAULT_CONFIG.split()
    ignore = set(diffscope.split_list(os.environ.get("NAVS_IGNORE", "")))
    severity = "error" if diffscope.env_flag("NAVS_FAIL", _DEFAULT_FAIL) else "warning"
    failed = 1 if severity == "error" else 0
    for config in configs:
        if not os.path.isfile(config):
            continue
        where = f"file={diffscope.escape_property(config)},line="
        try:
            root = yaml.compose(Path(config).read_text(encoding="utf-8-sig"))
        except yaml.YAMLError as err:
            mark = getattr(err, "problem_mark", None)
            print(f"::{severity} {where}{mark.line + 1 if mark else 1}::could not read the YAML: "
                  f"{getattr(err, 'problem', None) or 'invalid syntax'}")
            return failed
        if "website" not in key_nodes(root):
            continue
        findings, pages = check(root, key_nodes(key_nodes(root)["website"]), ignore)
        print(f"Compared {pages} page(s) in the navbar's menus and the sidebar's sections of {config}.")
        for finding in sorted(findings):
            print(f"::{severity} {where}{finding.line}::{finding.message}. List a page or a name that one "
                  "side has by design in the 'ignore' input.")
        if not findings:
            print("The navbar's menus and the sidebar's sections agree.")
            return 0
        return failed
    print(f"::{severity}::No website is defined in {' or '.join(configs)}; set the 'config' input.")
    return failed


if __name__ == "__main__":
    sys.exit(main())
