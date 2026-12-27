"""Join the sitemap.xml files of several format passes into one."""
import xml.etree.ElementTree as ET

SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


def merge_sitemaps(paths):
    """Return one sitemap holding every URL of the sitemaps at ``paths``.

    Each per-format ``quarto render`` rewrites ``sitemap.xml`` with only its
    own pages, so the last pass's file lists one format alone (gha#2875).
    A URL keeps the place of its first appearance, and the copy with the
    latest ``lastmod`` wins. Returns the document as bytes, or None when no
    path holds a sitemap that parses.
    """
    ET.register_namespace("", SITEMAP_NS)
    loc_tag, lastmod_tag = f"{{{SITEMAP_NS}}}loc", f"{{{SITEMAP_NS}}}lastmod"
    urls = {}
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (OSError, ET.ParseError):
            continue
        for url in root.findall(f"{{{SITEMAP_NS}}}url"):
            loc = (url.findtext(loc_tag) or "").strip()
            if not loc:
                continue
            kept = urls.get(loc)
            if kept is None:
                urls[loc] = url
            elif (url.findtext(lastmod_tag) or "") > (kept.findtext(lastmod_tag) or ""):
                urls[loc] = url
    if not urls:
        return None
    merged = ET.Element(f"{{{SITEMAP_NS}}}urlset")
    merged.extend(urls.values())
    ET.indent(merged)
    return ET.tostring(merged, encoding="UTF-8", xml_declaration=True) + b"\n"
