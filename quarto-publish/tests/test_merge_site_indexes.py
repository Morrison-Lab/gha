"""A per-format publish keeps every pass's sitemap.xml and llms.txt entries.

Each `quarto render --to <format>` rewrites both files with its own pages
only, so a site published with `formats: 'html revealjs docx'` had a site map
of slide decks and an empty llms.txt (gha#2875, measured on pds and itds).
"""

import os
import pathlib
import stat
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "quarto-publish"))

from per_file.merge_llms_txt import merge_llms_txt  # noqa: E402
from per_file.merge_sitemaps import merge_sitemaps  # noqa: E402

SCRIPT = ROOT / "quarto-publish" / "render-site.sh"

# A stub quarto that, like Quarto, rewrites both files on every render:
# the site map lists only this format's outputs, and llms.txt lists the
# pages only on the html pass.
STUB_QUARTO = """#!/usr/bin/env bash
fmt=html
while [ $# -gt 0 ]; do
  if [ "$1" = "--to" ]; then fmt="$2"; fi
  shift
done
mkdir -p site/site_libs
ext=$fmt; [ "$fmt" = "revealjs" ] && ext=slides.html
cat > site/sitemap.xml <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://example.org/site/a.$ext</loc>
    <lastmod>2026-12-27T00:00:00.000Z</lastmod>
  </url>
</urlset>
EOF
{
  printf '# Site\\n\\n> Notes\\n\\n## Pages\\n\\n'
  if [ "$fmt" = "html" ]; then
    printf -- '- [A](https://example.org/site/a.llms.md)\\n'
  fi
} > site/llms.txt
"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{urls}
</urlset>
"""


def url(loc, lastmod):
    return f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>"


def render(tmp_path, formats):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    quarto = bin_dir / "quarto"
    quarto.write_text(STUB_QUARTO, encoding="utf-8")
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "PROJECT_PATH": ".",
        "OUTPUT_DIR": "site",
        "RENDER_PROFILE": "",
        "FORMATS": formats,
        "PER_FILE_FORMATS": "",
        "PER_FILE_SCRIPT": str(ROOT / "quarto-publish" / "render-per-file.py"),
        "REDIRECT_STUBS_SCRIPT": str(ROOT / "quarto-publish" / "redirect-stubs.py"),
        "FAIL_ON_WARN": "false",
        "FORBID_PATTERNS": "",
        "SETUP_JULIA": "false",
    }
    return subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, env=env,
                          capture_output=True, text=True)


def test_a_slides_last_publish_keeps_the_html_pages(tmp_path):
    result = render(tmp_path, "html docx revealjs")
    assert result.returncode == 0, result.stdout + result.stderr
    sitemap = (tmp_path / "site" / "sitemap.xml").read_text(encoding="utf-8")
    for ext in ("html", "docx", "slides.html"):
        assert f"<loc>https://example.org/site/a.{ext}</loc>" in sitemap
    llms = (tmp_path / "site" / "llms.txt").read_text(encoding="utf-8")
    assert "- [A](https://example.org/site/a.llms.md)" in llms
    assert llms.startswith("# Site\n")


def test_one_format_leaves_the_files_as_quarto_wrote_them(tmp_path):
    result = render(tmp_path, "html")
    assert result.returncode == 0, result.stdout + result.stderr
    sitemap = (tmp_path / "site" / "sitemap.xml").read_text(encoding="utf-8")
    assert sitemap.count("<loc>") == 1


def test_a_url_keeps_its_first_place_and_its_latest_lastmod(tmp_path):
    first = tmp_path / "0-sitemap.xml"
    first.write_text(SITEMAP.format(urls="\n".join([
        url("https://x/a.html", "2026-01-01"), url("https://x/b.html", "2026-01-01")])))
    second = tmp_path / "1-sitemap.xml"
    second.write_text(SITEMAP.format(urls="\n".join([
        url("https://x/c.html", "2026-01-01"), url("https://x/a.html", "2026-02-01")])))
    merged = merge_sitemaps([first, second]).decode("utf-8")
    assert merged.index("a.html") < merged.index("b.html") < merged.index("c.html")
    assert merged.count("a.html") == 1
    assert "2026-02-01" in merged
    assert 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"' in merged
    assert "ns0:" not in merged


def test_no_parsable_sitemap_gives_none(tmp_path):
    broken = tmp_path / "0-sitemap.xml"
    broken.write_text("not xml")
    assert merge_sitemaps([broken, tmp_path / "missing.xml"]) is None


def test_llms_txt_keeps_the_fullest_text_and_adds_the_rest():
    empty = "# Site\n\n> Notes\n\n## Pages\n"
    full = "# Site\n\n> Notes\n\n## Pages\n\n- [A](https://x/a.llms.md)\n- [B](https://x/b.llms.md)\n"
    other = "# Site\n\n## Pages\n\n- [C](https://x/c.llms.md)\n- [A](https://x/a.llms.md)\n"
    merged = merge_llms_txt([empty, full, other])
    assert merged == ("# Site\n\n> Notes\n\n## Pages\n\n- [A](https://x/a.llms.md)\n"
                      "- [B](https://x/b.llms.md)\n- [C](https://x/c.llms.md)\n")
    assert merge_llms_txt([]) is None
