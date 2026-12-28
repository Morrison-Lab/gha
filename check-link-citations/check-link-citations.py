#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a link in parentheses that stands in for a citation.

In a project that keeps a bibliography, a source that supports a sentence is
cited from it, so that it gets a number and an entry in the reference list.
Morrison-Lab/mcs#274 shipped six sentences that ended in a link instead, as in

    The checksum confirms the download
    ([Ubuntu's tutorial on checking a download](https://ubuntu.com/...)).

(Morrison-Lab/ai-config#6605).

What is flagged, in ``.qmd`` files: a sentence that ends in parentheses
holding only links to outside web pages, one or several, with or without
"see" in front, when the line holds no citation. The fix is a bibliography
entry and ``[@key]``, or, when the source is the page of a theorem, method, or
dataset that the sentence names, a link on the name itself.

What is not flagged:

- a repository with no ``bibliography:`` key in any tracked ``.yml``,
  ``.yaml``, or ``.qmd`` file, since it has nowhere to put the entry;
- a link in the sentence itself, ``see [the guide](url)``, which sends a
  reader somewhere rather than crediting a source;
- parentheses that hold other words, or that sit inside the sentence;
- a link to a host in ``CLC_SKIP_HOSTS``: by default GitHub, for issues and
  source code, and the lab's own sites, which are never credited formally;
- code fences and code spans, HTML comments, and YAML front matter;
- a line carrying, or following,
  ``<!-- check-link-citations: allow: <reason> -->``. The reason is required.

The diff model (moved lines exempt, skip-not-fall-back) and the Markdown
masking come from ``check-write-idiom``, whose engine this script reuses.
Blocks by default (``CLC_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CLC_BASE_REF, CLC_GLOBS, CLC_PATHS_IGNORE, CLC_FAIL, CLC_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring), and
  CLC_SKIP_HOSTS  space-separated hosts whose links pass, subdomains included.
"""

import importlib.util
import os
import re
import subprocess
import sys
from functools import partial
from pathlib import Path
from typing import List, NamedTuple, Tuple
from urllib.parse import urlsplit

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = "*.qmd"
DEFAULT_SKIP_HOSTS = "github.com morrison-lab.github.io ucd-serg.github.io"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-link-citations:\s*allow:\s*[^\s>-][^>]*-->")

# An inline link to a web page. The text may hold one level of brackets, and
# the URL one level of parentheses.
_LINK = (
    r"\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"\(<?https?://(?:[^\s()<>]|\([^\s()]*\))+>?(?:\s+\"[^\"]*\")?\)")
# Parentheses that hold only links and end a sentence. A closing emphasis or
# quotation mark may sit between them and the end of the sentence.
GROUP_RE = re.compile(
    rf"\((?:see\s+(?:also\s+)?)?(?P<links>{_LINK}(?:\s*(?:[,;]|,?\s+and)\s*{_LINK})*)\)"
    r"(?=[.?!][\"'*_\u201d]*(?:\s|$))")
URL_RE = re.compile(r"\]\(<?(https?://(?:[^\s()<>]|\([^\s()]*\))+)")
CITATION_RE = re.compile(r"\[[^\[\]]*(?<![\w@])-?@[A-Za-z_][^\[\]]*\](?![(\[{])")

MESSAGE = (
    "The sentence credits {links} with a link in parentheses. This project "
    "keeps a bibliography, so add the source to it and cite the entry, as in "
    '"[@key]" (ai-config#6605). A link to the page of a theorem, method, or '
    "dataset that the sentence names goes on the name itself. "
    "Mark a deliberate use with <!-- check-link-citations: allow: <reason> -->."
)


class Finding(NamedTuple):
    line: int
    links: str  # the URLs, since a link's text can hold masked code


def skipped(url: str, hosts: List[str]) -> bool:
    """Whether the URL's host is one of ``hosts`` or a subdomain of one."""
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


def find_in_line(masked: str, hosts: List[str]) -> List[str]:
    """The URLs of each group that stands in for a citation in one masked line."""
    if CITATION_RE.search(masked):
        return []
    groups = [URL_RE.findall(m.group("links")) for m in GROUP_RE.finditer(masked)]
    return [" and ".join(urls) for urls in groups
            if not all(skipped(url, hosts) for url in urls)]


def scan_file(lines: List[str], hosts: List[str]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)`` for a Markdown-family file."""
    hits, examined = engine.scan_markdown(lines, partial(find_in_line, hosts=hosts), ALLOW_RE)
    return [Finding(number, links) for number, links in hits], examined


def format_message(finding: Finding) -> str:
    return MESSAGE.format(links=finding.links)


def has_bibliography() -> bool:
    """Whether a tracked YAML or Quarto file sets ``bibliography:``."""
    done = subprocess.run(
        ["git", "grep", "-qE", r"^\s*bibliography:", "--", "*.yml", "*.yaml", "*.qmd"],
        stderr=subprocess.PIPE, encoding="utf-8", check=False)
    if done.returncode > 1:
        raise RuntimeError(f"git grep failed: {done.stderr.strip()}")
    return done.returncode == 0


def main() -> int:
    if not has_bibliography():
        print("Skipping the link-citations check: no tracked .yml, .yaml, or .qmd file "
              "sets `bibliography:`, so there is nowhere to add an entry.")
        return 0
    hosts = os.environ.get("CLC_SKIP_HOSTS", DEFAULT_SKIP_HOSTS).lower().split()
    # The engine's own default also reads .md files, where links are the norm.
    os.environ["CLC_GLOBS"] = os.environ.get("CLC_GLOBS", "").strip() or DEFAULT_GLOBS
    return engine.main(
        scan=partial(scan_file, hosts=hosts), prefix="CLC_", name="link-citations",
        clean="No sentence uses a link in parentheses as its citation.",
        summary="cite a source with a link in parentheses, not from the bibliography.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
