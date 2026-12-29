# check-one-function-per-file: allow-multiple
"""Turn links to other lab sites into links a student's own Quarto can open.

A source writes `[truth table](@mcs:def-truth-table)`, which the
cross-site-xrefs.lua filter of Morrison-Lab/qwx resolves when the course
repository renders. A student has no such filter, so the student file needs
the real address (Morrison-Lab/csci201g#471).

In the body the link becomes a reference link of the same width,
`[truth table][#mcs:def-truth-table]`, with its address defined at the end of
the file. An address written in place would lengthen the line, and Pandoc
takes a table's column widths from the length of its source lines.

`[text](@site:id)` on one line is the only form accepted. Any other mention
of a label on a lab site, outside code, is refused rather than guessed at.

The writer works on the text and the check on Pandoc's AST. They share only
`resolve`, the lookup in each site's published anchor-index.json, which
follows the filter: an id the named site lacks is linked on the one other lab
site that has it. Where the filter would warn and leave a dead link, this
fails instead.
"""

from __future__ import annotations

import functools
import itertools
import os
import re
import sys

from student_qmd_common import StudentQmdError, front_matter_end

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import anchor_index  # noqa: E402

# What the filter reads: a lower-case site, then a kind, a hyphen and a name.
KEY = r"@(?P<site%d>[a-z][a-z0-9]*):(?P<ident%d>[A-Za-z]+-%s)"
KEY_RE = re.compile(KEY % (1, 1, ".+"))
# One pass over the text, so that each match hides what is inside it:
# a backslash escape, a code span (which may cross a line break but not a blank
# line), a link to a lab site, or a site reference in any other form.
SCAN_RE = re.compile(
    r"\\[^\n]"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t>]*\n)[\s\S])*?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<link>\]\(" + KEY % (1, 1, r"[^\s<>()\"']+") + r"\))"
    r"|(?P<other>(?<![\w@/.])" + KEY % (2, 2, r"(?:[\w.:-]*\w)?") + ")"
)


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


@functools.lru_cache(maxsize=None)
def locate(site: str, ident: str) -> tuple[str, str]:
    """The site and page that hold the label of `@site:ident`."""
    ref = f"@{site}:{ident}"
    if site_index(site) is None:
        raise StudentQmdError(f"{ref}: no lab site named {site!r} publishes an anchor index")
    if page := page_on(site, ident):
        return site, page
    holders = [s for s in anchor_index.LAB_SITES if s != site and page_on(s, ident)]
    if len(holders) != 1:
        where = f"; {', '.join(holders)} each have it" if holders else ", nor does another lab site"
        raise StudentQmdError(f"{ref}: {site} has no #{ident}{where}")
    return holders[0], page_on(holders[0], ident)


def resolve(site: str, ident: str) -> str:
    """The address of `@site:ident`."""
    holder, page = locate(site, ident)
    return f"{anchor_index.site_url(holder)}{page}#{ident}"


def is_reference(site: str, ident: str) -> bool:
    """Whether a citation key `site:ident` names a label on a lab site, not a
    bibliography entry such as `smith:some-key`."""
    return (
        ident.partition("-")[0] in anchor_index.LABEL_KINDS and site_index(site) is not None
    )


def resolve_text(text: str, addresses: dict[str, str], in_place: bool = False) -> str:
    """`text`, which holds no code fence, with its lab-site links resolved.

    The address of each link is added to `addresses` by label. The link
    becomes a reference link to that label, or with `in_place` (for front
    matter, whose values Quarto may read apart from the body) gets the address.
    """

    def replace(m: re.Match[str]) -> str:
        if m["link"]:
            label, address = f"#{m['site1']}:{m['ident1']}", resolve(m["site1"], m["ident1"])
            addresses[label] = address
            return f"]({address})" if in_place else f"][{label}]"
        if m["other"] and is_reference(m["site2"], m["ident2"]):
            raise StudentQmdError(
                f"{m['other']} is not in a form this tool can resolve for a student's "
                f"Quarto; write it as a link on one line, [text]({m['other']})"
            )
        return m[0]

    return SCAN_RE.sub(replace, text)


def warn_moved(labels: dict[str, str]) -> None:
    """Warn once about each label that another site than the one named holds."""
    for label in labels:
        site, _, ident = label[1:].partition(":")
        if (holder := locate(site, ident)[0]) != site:
            print(f"::warning::@{site}:{ident}: {site} has no #{ident}; write @{holder}:{ident}")


def resolve_links(lines: list[str], in_code: list[bool]) -> list[str]:
    """`lines` with the links to other lab sites resolved, outside code fences,
    and the address of each link in the body defined at the end."""
    end = front_matter_end(lines)
    front: dict[str, str] = {}
    addresses: dict[str, str] = {}
    out = resolve_text("\n".join(lines[:end]), front, in_place=True).split("\n") if end else []
    for code, run in itertools.groupby(range(end, len(lines)), key=lambda i: in_code[i]):
        part = [lines[i] for i in run]
        out += part if code else resolve_text("\n".join(part), addresses).split("\n")
    warn_moved(front | addresses)
    if addresses:
        out += ["", *(f"[{label}]: {address}" for label, address in addresses.items())]
    return out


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
    return m is not None and is_reference(m["site1"], m["ident1"])


def resolve_ast(node: object) -> object:
    """A copy of an AST node with its links to other lab sites resolved."""
    if isinstance(node, list):
        return [resolve_ast(item) for item in node]
    if not isinstance(node, dict):
        return node
    node = {k: resolve_ast(v) for k, v in node.items()}
    if m := site_link(node):
        attr, text, (_, title) = node["c"]
        node["c"] = [attr, text, [resolve(m["site1"], m["ident1"]), title]]
    return node
