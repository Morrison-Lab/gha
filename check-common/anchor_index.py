"""Fetch the anchor-index.json that a lab notes site publishes."""

import json
import time
import urllib.error
import urllib.request

DEFAULT_INDEX_URL = "https://morrison-lab.github.io/{site}/anchor-index.json"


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
