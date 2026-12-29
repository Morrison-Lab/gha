"""Join the llms.txt files of several format passes into one."""
import re

LINK_ITEM = re.compile(r"^- \[[^\]]*\]\((?P<url>[^)\s]+)\)")


def merge_llms_txt(texts):
    """Return one llms.txt that lists every page the ``texts`` list.

    Each per-format ``quarto render`` rewrites ``llms.txt``, and a pass that
    writes no html leaves its page list empty (gha#2875). The text with the
    most link items is the base, so its title, summary and headings stay;
    a link item from another text whose URL the base lacks goes after the
    base's last link item. Where several texts list a URL, the last one's line
    is kept, so a renamed page gets its new title. Returns None when ``texts``
    is empty.
    """
    if not texts:
        return None

    items = [[line for line in text.splitlines() if LINK_ITEM.match(line)] for text in texts]
    base_index = max(range(len(texts)), key=lambda i: len(items[i]))
    latest = {LINK_ITEM.match(line)["url"]: line for text_items in items for line in text_items}
    lines = [latest[m["url"]] if (m := LINK_ITEM.match(line)) else line
             for line in texts[base_index].splitlines()]
    seen = {LINK_ITEM.match(line)["url"] for line in items[base_index]}
    extra = [line for url, line in latest.items() if url not in seen]
    if extra:
        last = max((i for i, line in enumerate(lines) if LINK_ITEM.match(line)), default=len(lines) - 1)
        lines[last + 1:last + 1] = extra
    return "\n".join(lines) + "\n"
