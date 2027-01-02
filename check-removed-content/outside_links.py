# check-one-function-per-file: allow-multiple
r"""Find links that leave the lab's sites.

A definition link that is replaced by a link to Wikipedia or Wiktionary hides
which definition the sentence depends on (gha#3437). The name that a definition
gives a term is bold, and psw asks for a dictionary link there, so a link that
is bold as a whole is not counted.
"""
import re
from typing import Callable, Dict, List
from urllib.parse import urlsplit

LAB_HOSTS = ("morrison-lab.github.io", "d-morrison.github.io", "ucd-serg.github.io")
LINK_RE = re.compile(
    r"(?<![!*])\[((?:[^\[\]]|\[[^\[\]]*\]){0,300})\]"
    r"\((https?://(?:[^()\s]|\([^()\s]*\))+)[^()]*\)")


def outside_links(text: str, normalize: Callable[[str], List[str]]) -> Dict[str, str]:
    """Each link of ``text`` to a page outside the lab's sites: its words and its address."""
    found: Dict[str, str] = {}
    for m in LINK_RE.finditer(text):
        words = " ".join(normalize(m.group(1)))
        if words and (urlsplit(m.group(2)).hostname or "") not in LAB_HOSTS:
            found.setdefault(words, m.group(2))
    return found


def replacement(words: str, links: Dict[str, str]) -> str:
    """The address that ``words`` link to in ``links``, alone or in a longer phrase, or ''."""
    return next((url for text, url in links.items() if f" {words} " in f" {text} "), "")
