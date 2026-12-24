#!/usr/bin/env python3
"""Keep CLAUDE.md small, and keep the notes moved out of it reachable (gha#1861).

A coding agent loads CLAUDE.md into every session.
At 509 KB it crowded out the instruction files of every other repository
a session had open, so three things fail here:

- CLAUDE.md is longer than ``MAX_CHARS`` characters;
- a Markdown file under ``docs/`` has no link from CLAUDE.md,
  so no reader of CLAUDE.md would find it;
- a relative link in CLAUDE.md, a ``docs/`` file, or a ``NOTES.md``
  names a file that does not exist (its ``#anchor`` is not checked).

Usage: ``audit_agent_context.py [root]`` (the current directory by default).
Exits 0 when all three hold, 1 with one ``::error`` line per problem,
and 2 when CLAUDE.md is missing.
"""

import pathlib
import re
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "check-common"))

import diffscope
import mdmask

MAX_CHARS = 40_000

# An inline link's target, up to a title: a bare one may hold one level of parentheses.
INLINE_RE = re.compile(r"\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))")
# A reference definition, such as ``[notes]: docs/a.md``.
DEFINITION_RE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(?:<([^>]+)>|(\S+))")
SCHEME_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)
SKIP_DIRS = {".git", "node_modules"}


def prose_lines(text: str) -> list[str]:
    """Return the lines outside code fences, with code spans and comments blanked."""
    lines, fence, in_comment = [], "", False
    for raw in text.splitlines():
        marker = mdmask.FENCE_RE.match(raw)
        if fence:
            # Only a bare run of the opening character, at least as long, closes it.
            if marker and marker[1].startswith(fence) and not raw.strip().strip(fence[0]):
                fence = ""
            continue
        if marker and not in_comment and "`" not in raw[marker.end(1):]:
            fence = marker[1]
            continue
        line, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        lines.append(line)
    return lines


def relative_links(path: pathlib.Path, root: pathlib.Path) -> dict[str, pathlib.Path]:
    """Map each relative link target in ``path``, as written, to the file it names."""
    links = {}
    for line in prose_lines(path.read_text(encoding="utf-8")):
        for angled, bare in INLINE_RE.findall(line) + DEFINITION_RE.findall(line):
            target = angled or bare
            if SCHEME_RE.match(target):
                continue
            name = urllib.parse.unquote(re.split("[?#]", target)[0])
            # GitHub reads a leading slash as the repository's root.
            links[target] = root / name.lstrip("/") if name.startswith("/") else path.parent / name
    return links


def notes_files(root: pathlib.Path) -> list[pathlib.Path]:
    """Return every NOTES.md outside the skipped directories."""
    found = root.rglob("NOTES.md")
    return sorted(p for p in found if not SKIP_DIRS & set(p.relative_to(root).parts))


def audit(root: pathlib.Path) -> list[str]:
    """Return one ``::error`` line per problem under ``root``."""
    manual = root / "CLAUDE.md"
    docs = sorted((root / "docs").rglob("*.md"))
    problems = []

    size = len(manual.read_text(encoding="utf-8"))
    if size > MAX_CHARS:
        problems.append(
            f"::error file=CLAUDE.md::CLAUDE.md is {size} characters, over the {MAX_CHARS} limit. "
            "Move notes to the capability's NOTES.md or to docs/, and leave a pointer."
        )

    linked = {target.resolve() for target in relative_links(manual, root).values()}
    for doc in docs:
        if doc.resolve() not in linked:
            name = doc.relative_to(root)
            problems.append(f"::error file={diffscope.escape_property(name)}::{name} has no link from CLAUDE.md, so no agent will find it.")

    for source in [manual, *docs, *notes_files(root)]:
        for target, file in relative_links(source, root).items():
            if not file.exists():
                name = source.relative_to(root)
                problems.append(f"::error file={diffscope.escape_property(name)}::{name} links to {target}, which does not exist.")
    return problems


def main() -> int:
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    if not (root / "CLAUDE.md").is_file():
        print("::error::CLAUDE.md is missing, so there is nothing to audit.")
        return 2
    problems = audit(root)
    print("\n".join(problems) or "CLAUDE.md is within its size limit, and every note is reachable.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
