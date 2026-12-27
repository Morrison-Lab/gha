#!/usr/bin/env python3
"""Put back the full sitemap.xml and llms.txt after a per-format render.

Usage: merge_site_indexes.py OUTPUT_DIR STAGE_DIR
render-site.sh copies each format pass's ``sitemap.xml`` and ``llms.txt``
into STAGE_DIR as ``<n>-sitemap.xml`` and ``<n>-llms.txt``, where ``<n>`` is
the pass's place in ``formats``. Each pass overwrote both files with its own
pages only, so without this the published site map listed one format alone
(gha#2875). The joined files replace OUTPUT_DIR's copies; a file no pass
wrote stays absent.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from per_file.merge_llms_txt import merge_llms_txt  # noqa: E402
from per_file.merge_sitemaps import merge_sitemaps  # noqa: E402


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    out_dir, stage = pathlib.Path(argv[1]), pathlib.Path(argv[2])

    staged = {}
    for suffix in ("sitemap.xml", "llms.txt"):
        found = stage.glob(f"*-{suffix}")
        staged[suffix] = sorted(found, key=lambda p: int(p.name.split("-", 1)[0]))
    sitemap = merge_sitemaps(staged["sitemap.xml"])
    if sitemap is not None:
        (out_dir / "sitemap.xml").write_bytes(sitemap)
    texts = [p.read_text(encoding="utf-8") for p in staged["llms.txt"]]
    llms = merge_llms_txt(texts)
    if llms is not None:
        (out_dir / "llms.txt").write_text(llms, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv)
