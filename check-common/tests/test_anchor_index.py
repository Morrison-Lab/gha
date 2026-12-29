"""Unit tests for check-common/anchor_index.py, with no network."""

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import anchor_index  # noqa: E402


def test_fetch_retries_then_reads_the_index(monkeypatch):
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        if len(urls) < 3:
            raise OSError("down")
        return io.BytesIO(b'{"xrefs": {}}')

    monkeypatch.setattr(anchor_index.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(anchor_index.time, "sleep", lambda _seconds: None)
    assert anchor_index.fetch("mcs") == {"xrefs": {}}
    assert urls == ["https://morrison-lab.github.io/mcs/anchor-index.json"] * 3


def test_fetch_does_not_retry_a_missing_index(monkeypatch):
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        raise anchor_index.urllib.error.HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr(anchor_index.urllib.request, "urlopen", urlopen)
    with pytest.raises(anchor_index.NoIndex, match="404"):
        anchor_index.fetch("rme")
    assert len(urls) == 1


def test_fetch_raises_after_three_failures(monkeypatch):
    def urlopen(url, timeout):
        raise OSError("down")

    monkeypatch.setattr(anchor_index.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(anchor_index.time, "sleep", lambda _seconds: None)
    with pytest.raises(anchor_index.IndexUnavailable, match="down") as caught:
        anchor_index.fetch("mcs")
    assert not isinstance(caught.value, anchor_index.NoIndex)


def test_page_of_prefers_the_page_the_filter_reads():
    index = {"ids": {"def-a": "a.html", "def-b": "b.html"},
             "xrefs": {"def-a": {"page": "c.html"}, "def-b": {"number": 1}}}
    assert anchor_index.page_of(index, "def-a") == "c.html"
    assert anchor_index.page_of(index, "def-b") == "b.html"
    assert anchor_index.page_of(index, "def-c") is None
    assert anchor_index.page_of({}, "def-a") is None


def test_site_url_is_where_the_index_is():
    assert anchor_index.site_url("mcs") + "anchor-index.json" == (
        anchor_index.DEFAULT_INDEX_URL.replace("{site}", "mcs"))
