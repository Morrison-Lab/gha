# check-one-function-per-file: allow-multiple
"""Fetch and read the anchor-index.json that a lab notes site publishes."""

import json
import time
import urllib.error
import urllib.request

SITE_URL = "https://morrison-lab.github.io/{site}/"
DEFAULT_INDEX_URL = SITE_URL + "anchor-index.json"
# The sites that qwx's filter searches for an id that the named site lacks: FALLBACK_SITES in
# https://github.com/Morrison-Lab/qwx/blob/main/_extensions/qwx/cross-site-xrefs.lua
LAB_SITES = ("mcs", "dsc", "ifp", "acc", "mds", "lads", "vcods", "pds", "sds", "lds",
             "rme", "itds", "csci201")
# The prefixes of the labels Quarto numbers, as in ``def-function``.
LABEL_KINDS = frozenset(
    "def thm lem cor prp cnj exm exr sol rem alg fig tbl lst eq sec".split())


class IndexUnavailable(Exception):
    """The index could not be fetched or parsed."""


class NoIndex(IndexUnavailable):
    """The site publishes no index: its address gave a 404."""


def fetch(site: str, url_template: str = DEFAULT_INDEX_URL) -> dict:
    """One site's index; raises IndexUnavailable, or its subclass NoIndex on a 404.

    It tries three times, except for a 404, which a site with no index gives.
    """
    url = url_template.replace("{site}", site)
    last = ""
    for attempt in range(3):
        if attempt:
            time.sleep(2 * attempt)
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:  # network, HTTP, or JSON error
            last = str(err)
            if isinstance(err, urllib.error.HTTPError) and err.code == 404:
                raise NoIndex(f"Could not fetch {url} ({last})") from err
    raise IndexUnavailable(f"Could not fetch {url} ({last})")


def page_of(index: dict, ident: str):
    """The page that qwx's filter would link ``ident`` to, or None."""
    xrefs = index.get("xrefs")
    entry = xrefs.get(ident) if isinstance(xrefs, dict) else None
    if isinstance(entry, dict) and entry.get("page"):
        return entry["page"]
    return index.get("ids", {}).get(ident)


def site_url(site: str) -> str:
    """The address of a site's home page."""
    return SITE_URL.replace("{site}", site)
