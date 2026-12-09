"""Tests for landing_page.py."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "landing_page.py"
spec = importlib.util.spec_from_file_location("landing_page", SCRIPT)
lp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lp)


def run(tmp_path, **env):
    full = {"LP_SITE_DIR": str(tmp_path / "site"), **env}
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        env=full, capture_output=True, text=True, check=False,
    )


def test_parse_links_styles():
    links = lp.parse_links("A|a/\n\nB | b/ | secondary\n")
    assert links == [("A", "a/", False), ("B", "b/", True)]


@pytest.mark.parametrize("bad", ["only-label", "a|b|c|d", "a|b|fancy", "|b", "a|"])
def test_parse_links_rejects(bad):
    with pytest.raises(ValueError):
        lp.parse_links(bad)


def test_writes_page_with_four_themes_and_noindex(tmp_path):
    result = run(tmp_path, LP_TITLE="T", LP_LINKS="One|one/\nTwo|two/|secondary")
    assert result.returncode == 0, result.stderr
    page = (tmp_path / "site" / "index.html").read_text()
    assert (tmp_path / "site" / ".nojekyll").exists()
    assert '<meta name="robots" content="noindex">' in page
    for theme in ("offwhite", "parchment", "dark", "light"):
        assert f'value="{theme}"' in page
    assert '<a class="btn" href="one/">One</a>' in page
    assert '<a class="btn secondary" href="two/">Two</a>' in page
    assert "lds-theme" in page and "mln-theme" in page


def test_noindex_false_drops_the_tag(tmp_path):
    result = run(tmp_path, LP_TITLE="T", LP_LINKS="A|a/", LP_NOINDEX="false")
    assert result.returncode == 0, result.stderr
    assert "noindex" not in (tmp_path / "site" / "index.html").read_text()


def test_text_is_escaped(tmp_path):
    result = run(
        tmp_path, LP_TITLE="<b>x</b>", LP_DESCRIPTION="a & b",
        LP_LINKS='<i>|"q"/',
    )
    assert result.returncode == 0, result.stderr
    page = (tmp_path / "site" / "index.html").read_text()
    assert "<b>x</b>" not in page and "&lt;b&gt;x&lt;/b&gt;" in page
    assert "a &amp; b" in page
    assert 'href="&quot;q&quot;/"' in page


def test_missing_title_or_links_fails(tmp_path):
    assert run(tmp_path, LP_LINKS="A|a/").returncode != 0
    assert run(tmp_path, LP_TITLE="T").returncode != 0
