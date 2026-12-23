"""Tests for rewrite_legacy_base_urls.py (gha#2344)."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "rewrite_legacy_base_urls.py"
spec = importlib.util.spec_from_file_location("rewrite_legacy_base_urls", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

OLD = "https://old-lab.github.io/rpt"
NEW = "https://new-lab.github.io/rpt/"


def run(docs, legacy, base=NEW):
    """Run the script over `docs` and return the finished process."""
    env = {**os.environ, "DOCS_DIR": str(docs), "LEGACY_BASE_URLS": legacy, "DOCS_BASE_URL": base}
    return subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)


@pytest.mark.parametrize(
    ("html", "want"),
    [
        (f'<a href="{OLD}/">', f'<a href="{NEW}">'),
        (f'<a href="{OLD}">', '<a href="https://new-lab.github.io/rpt">'),
        (f'<a href="{OLD}/dev/a.html#b">', f'<a href="{NEW}dev/a.html#b">'),
        (f"<p>See {OLD}.</p>", "<p>See https://new-lab.github.io/rpt.</p>"),
        (f"<p>{OLD}?q=1</p>", "<p>https://new-lab.github.io/rpt?q=1</p>"),
    ],
)
def test_links_to_the_old_address_are_rewritten(html, want):
    assert mod.rewrite(html, [OLD], NEW) == (want, 1)


@pytest.mark.parametrize("tail", ["2/", "-extra/", "_x", ".html", "%20a", "~b", ":80/"])
def test_an_address_that_only_starts_the_same_is_kept(tail):
    html = f'<a href="{OLD}{tail}">'
    assert mod.rewrite(html, [OLD], NEW) == (html, 0)


def test_a_current_address_inside_the_old_one_is_kept():
    html = '<a href="https://x.org/docs/a"><a href="https://x.org/b">'
    want = '<a href="https://x.org/docs/a"><a href="https://x.org/docs/b">'
    once, count = mod.rewrite(html, ["https://x.org"], "https://x.org/docs/")
    assert (once, count) == (want, 1)
    assert mod.rewrite(once, ["https://x.org"], "https://x.org/docs/") == (want, 0)


def test_the_longest_old_address_wins():
    legacy = ["https://x.org", "https://x.org/rpt"]
    assert mod.rewrite("https://x.org/rpt/a", legacy, NEW)[0] == NEW + "a"


def test_only_html_changes_and_other_bytes_stay(tmp_path):
    page = tmp_path / "sub" / "a.html"
    page.parent.mkdir()
    page.write_bytes(b"\xff\r\n" + f'<a href="{OLD}/x">'.encode())
    script = tmp_path / "a.js"
    script.write_text(OLD)
    done = run(tmp_path, f"\n  {OLD}/  \n")
    assert done.returncode == 0, done.stderr
    assert "Pointed 1 link(s) in 1 page(s)" in done.stdout
    assert page.read_bytes() == b"\xff\r\n" + f'<a href="{NEW}x">'.encode()
    assert script.read_text() == OLD


@pytest.mark.parametrize("bad", ["old-lab.github.io/rpt", "https://", "https://a.b/c d", "https://a.b/?q"])
def test_a_line_that_is_no_address_stops_the_build(tmp_path, bad):
    done = run(tmp_path, f"{OLD}\n{bad}")
    assert done.returncode == 1
    assert "::error::legacy-base-urls" in done.stderr


def test_no_addresses_or_no_docs(tmp_path):
    assert run(tmp_path / "none", "\n").returncode == 0
    assert run(tmp_path / "none", OLD).returncode == 1
