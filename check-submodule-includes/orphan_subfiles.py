# check-one-function-per-file: allow-multiple
"""Find page fragments that no page of the repository shows (gha#2404).

A subfile is a ``.qmd`` file in a ``_subfiles`` directory. Quarto never renders
one by itself, so it is shown only when a page includes it, directly or through
another subfile. When a page moves to another site, its subfiles can stay
behind, and another site may keep including them through a submodule.

A page is a tracked file with no directory or file name that starts with ``_``.
A subfile also counts as shown when a page's code names it in quotes
(``knit_child("_subfiles/_a.qmd")``) or a config file or script names it, so
the rule stays silent where it can't tell. A file under a folder or file name
that holds "outtake" is kept on purpose, so it is never an orphan.
"""

import posixpath
import re
from typing import Dict, Iterable, List, Set

import diffscope
import includes

PAGE_GLOBS = ["*.qmd", "*.md", "*.Rmd", "*.ipynb"]
CODE_GLOBS = ["*.yml", "*.yaml", "*.R", "*.r", "*.py", "*.jl", "*.lua", "*.js", "*.mjs", "*.sh"]
# No escaped-shortcode case: `{{</* include */>}}` has no space after `{{<`.
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\"[^\"]+\"|'[^']+'|[^\s>]+)\s*>\}\}")
QUOTED_RE = re.compile(r"[\"']([^\"'\n]+\.qmd)\\?[\"']")
# The lookbehind starts one match per word, so a long data URI costs linear time.
NAMED_RE = re.compile(r"(?<![^\s\"'()\[\]{},:;=])[^\s\"'()\[\]{},:;=]+\.qmd\b")
ALLOW_RE = re.compile(r"<!--\s*check-submodule-includes:\s*allow-orphan:\s*(\S[^>]*?)\s*-->")


def is_subfile(rel: str) -> bool:
    return (rel.endswith(".qmd") and "_subfiles" in rel.split("/")[:-1]
            and "outtake" not in rel.lower())


def included_paths(text: str) -> List[str]:
    """The targets of the include shortcodes in ``text``, as written."""
    return [m.group(1).strip("\"'") for m in INCLUDE_RE.finditer(text)]


def shown_files(pages: Iterable[str], code: Iterable[str]) -> Set[str]:
    """Every file that a page, a config file or a script reaches."""
    texts: Dict[str, str] = {}

    def read(rel: str) -> str:
        if rel not in texts:
            texts[rel] = "\n".join(diffscope.read_lines(rel) or [])
        return texts[rel]

    named = {includes.resolve_include(rel, target)
             for rel in code for target in NAMED_RE.findall(read(rel))}
    queue = [*pages, *named]
    shown: Set[str] = set()
    while queue:
        rel = queue.pop()
        if rel in shown:
            continue
        shown.add(rel)
        text = read(rel)
        queue += [includes.resolve_include(rel, target)
                  for target in included_paths(text) + QUOTED_RE.findall(text)]
    return shown


def orphan_subfiles() -> List[str]:
    """The tracked subfiles that no page shows, without the ones allowed."""
    subfiles = [rel for rel in diffscope.git_paths(["ls-files", "--", "*.qmd"]) or []
                if is_subfile(rel)]
    if not subfiles:
        return []
    pages = [rel for rel in diffscope.git_paths(["ls-files", "--", *PAGE_GLOBS]) or []
             if not any(part.startswith(("_", ".")) for part in rel.split("/"))]
    code = diffscope.git_paths(["ls-files", "--", *CODE_GLOBS]) or []
    shown = shown_files(pages, code)
    return [rel for rel in subfiles if rel not in shown
            and not ALLOW_RE.search("\n".join(diffscope.read_lines(rel) or []))]


def touched(orphans: List[str], changed: Set[str], deleted_lines: Iterable[str]) -> List[str]:
    """The orphans that the diff changes, or whose include it removes."""
    dropped = {posixpath.basename(target)
               for line in deleted_lines for target in included_paths(line)}
    return [rel for rel in orphans if rel in changed or posixpath.basename(rel) in dropped]


def orphan_message(rel: str) -> str:
    return (f"No page of this repository includes {rel}, directly or through another subfile, "
            "so no reader sees it. Fix: include it in a page, delete it, move it to an outtakes "
            "folder, or move it to the site that shows it. To keep it here, add "
            "<!-- check-submodule-includes: allow-orphan: <reason> --> to it (Morrison-Lab/gha#2404)")
