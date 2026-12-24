#!/usr/bin/env python3
"""Keep CLAUDE.md small, and keep the notes moved out of it reachable (gha#1861).

A coding agent loads CLAUDE.md into every session.
At 509 KB it crowded out the instruction files of every other repository
a session had open, so three things fail here:

- CLAUDE.md is longer than ``MAX_CHARS`` characters;
- a Markdown file under ``docs/`` has no link from CLAUDE.md,
  so no reader of CLAUDE.md would find it;
- a relative link in CLAUDE.md, a ``docs/`` file, or a ``NOTES.md``
  names a file that does not exist.

Usage: ``audit_agent_context.py [root]`` (the current directory by default).
Exits 0 when all three hold, 1 with one ``::error`` line per problem,
and 2 when CLAUDE.md is missing.
"""

import pathlib
import re
import sys

MAX_CHARS = 40_000

# A code span or fence can show a link without making one.
CODE_RE = re.compile(r"^(```|~~~).*?^\1|(`+)(?!`).+?(?<!`)\2(?!`)", re.M | re.S)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
SCHEME_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)
SKIP_DIRS = {".git", "node_modules"}


def relative_links(path: pathlib.Path) -> list[pathlib.Path]:
    """Return the files that ``path`` links to by relative path."""
    # Keep link text that holds a code span: only the backticks' content goes.
    text = CODE_RE.sub("", path.read_text(encoding="utf-8"))
    targets = [target for target in LINK_RE.findall(text) if not SCHEME_RE.match(target)]
    return [path.parent / target.split("#")[0] for target in targets]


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

    linked = {target.resolve() for target in relative_links(manual)}
    for doc in docs:
        if doc.resolve() not in linked:
            name = doc.relative_to(root)
            problems.append(f"::error file={name}::{name} has no link from CLAUDE.md, so no agent will find it.")

    for source in [manual, *docs, *notes_files(root)]:
        for target in relative_links(source):
            if not target.exists():
                name = source.relative_to(root)
                problems.append(f"::error file={name}::{name} links to {target.name}, which does not exist at that path.")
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
