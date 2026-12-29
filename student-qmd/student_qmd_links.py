# check-one-function-per-file: allow-multiple
"""Turn links to other lab sites into addresses a student's own Quarto can open.

A source writes `[truth table](@mcs:def-truth-table)`, which the
cross-site-xrefs.lua filter of Morrison-Lab/qwx resolves when the course
repository renders. A student has no such filter, so the student file needs
the real address (Morrison-Lab/csci201g#471).

The generator replaces links line by line; the check replaces them in Pandoc's
AST. They share only `resolve`, the lookup in each site's published
anchor-index.json, which follows the filter: an id the named site lacks is
linked on the one other lab site that has it, with a warning. Where the filter
would warn and leave a dead link, this fails instead.
"""

from __future__ import annotations

import functools
import os
import re
import sys

from student_qmd_common import CODE_SPAN, StudentQmdError

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import anchor_index  # noqa: E402

# What the filter reads: a lower-case site, then a kind, a hyphen and a name.
KEY = r"@(?P<site>[a-z][a-z0-9]*):(?P<ident>[A-Za-z]+-%s)"
KEY_RE = re.compile(KEY % ".+")
# `[text](@mcs:def-x)`, or `[key]: @mcs:def-x`, but not a footnote.
TARGET_RE = re.compile(
    r"(?P<before>\]\(\s*<?|^ {0,3}\[(?!\^)[^\]]+\]:\s*<?)" + KEY % r"[^\s<>()]+"
)
# A reference with no link text of its own, such as `see @mcs:def-x`.
BARE_RE = re.compile(r"(?<![\w@/.])" + KEY % r"(?:[\w.:-]*\w)?")


@functools.lru_cache(maxsize=None)
def site_index(site: str) -> dict | None:
    """A site's published index, or None when it publishes none."""
    try:
        index = anchor_index.fetch(site)
    except anchor_index.NoIndex:
        return None
    except anchor_index.IndexUnavailable as err:
        raise StudentQmdError(f"{err}, so links to that site can't be written") from err
    if not isinstance(index, dict) or not isinstance(index.get("ids"), dict):
        raise StudentQmdError(f"the anchor index of site {site!r} has no 'ids' table")
    return index


def page_on(site: str, ident: str) -> str | None:
    """The page of `site` that holds `ident`, or None."""
    index = site_index(site)
    return anchor_index.page_of(index, ident) if index else None


def resolve(site: str, ident: str) -> str:
    """The address of `@site:ident`."""
    ref = f"@{site}:{ident}"
    if site_index(site) is None:
        raise StudentQmdError(f"{ref}: no lab site named {site!r} publishes an anchor index")
    page = page_on(site, ident)
    if page is None:
        holders = [s for s in anchor_index.LAB_SITES if s != site and page_on(s, ident)]
        if len(holders) != 1:
            where = f"; {', '.join(holders)} each have it" if holders else ", nor does another lab site"
            raise StudentQmdError(f"{ref}: {site} has no #{ident}{where}")
        print(f"::warning::{ref}: {site} has no #{ident}; write @{holders[0]}:{ident}")
        site = holders[0]
        page = page_on(site, ident)
    return f"{anchor_index.site_url(site)}{page}#{ident}"


def is_reference(site: str, ident: str) -> bool:
    """Whether a citation key `site:ident` names a label on a lab site, not a
    bibliography entry such as `smith:some-key`."""
    return (
        ident.partition("-")[0] in anchor_index.LABEL_KINDS and site_index(site) is not None
    )


def resolve_line(line: str) -> str:
    """`line` with each link to another lab site given its address.

    Code spans are left alone. A reference with no link text is refused: its
    printed text ("Definition 1 in ...") comes from the filter.
    """
    spans = [m.span() for m in CODE_SPAN.finditer(line)]

    def in_code(m: re.Match[str]) -> bool:
        return any(a <= m.start() < b for a, b in spans)

    links = [m for m in TARGET_RE.finditer(line) if not in_code(m)]
    for m in BARE_RE.finditer(line):
        if in_code(m) or any(a.start() <= m.start() < a.end() for a in links):
            continue
        if is_reference(m["site"], m["ident"]):
            raise StudentQmdError(
                f"{m[0]} has no link text, and a student's Quarto can't resolve it; "
                f"write it as a link, [text]({m[0]})"
            )
    for m in reversed(links):
        address = resolve(m["site"], m["ident"])
        line = line[: m.start()] + m["before"] + address + line[m.end() :]
    return line


def resolve_links(lines: list[str], in_code: list[bool]) -> list[str]:
    """`lines` with the links to other lab sites resolved, outside code."""
    return [line if code else resolve_line(line) for line, code in zip(lines, in_code)]


def site_link(node: object) -> re.Match[str] | None:
    """The `@site:id` target of an AST link, or None for anything else."""
    if not isinstance(node, dict) or node.get("t") != "Link":
        return None
    return KEY_RE.fullmatch(node["c"][2][0])


def site_citation(node: object) -> bool:
    """Whether an AST node is a citation of a label on another lab site."""
    if not isinstance(node, dict) or "citationId" not in node:
        return False
    m = KEY_RE.fullmatch("@" + node["citationId"])
    return m is not None and is_reference(m["site"], m["ident"])


def resolve_ast(node: object) -> object:
    """A copy of an AST node with its links to other lab sites resolved."""
    if isinstance(node, list):
        return [resolve_ast(item) for item in node]
    if not isinstance(node, dict):
        return node
    node = {k: resolve_ast(v) for k, v in node.items()}
    if m := site_link(node):
        attr, text, (_, title) = node["c"]
        node["c"] = [attr, text, [resolve(m["site"], m["ident"]), title]]
    return node
