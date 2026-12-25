#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Fail a PR that edits a published page and doesn't say whether it fixed an error.

A course site's Corrections page lists each PR that fixed an error in a
published page. It finds them by the ``errata`` label, and takes its text from
an ``Errata:`` line in the PR's description (Morrison-Lab/csci201#204). A fix
merged without either never reaches that page (gha#2527).

A PR that edits a page needs one of these in its description:

- ``Errata: [Page title](https://morrison-lab.github.io/<site>/<page>.html):
  what changed.`` for each corrected page, with the label;
- ``Errata: none: <reason>``, such as "none: a reworded explanation", without it.

The label and an ``Errata:`` line go together, so a PR with only one of them
fails whatever it changes.

csci201's ``tools/errata.py`` builds the Corrections page, and one line that it
cannot read stops the update for every site (gha#2860). So a correction has to
have the one form that script reads: no bullet, no bold, and a page on
``morrison-lab.github.io``. The script also reads comments and code blocks, so a
labeled PR cannot have an ``Errata:`` line in one.

What is not an edit: a new page, a deleted page, text that moves to another
file, a link whose text stays, a comment, and a change in the line breaks or
spaces of prose. Code is compared line by line, since its order and indentation
matter. A subfile (``_name.qmd``) is part of a page, so a new one counts unless
its text moved there, and so does an include of another file.

- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a log line or a warning.
- **Its own caller only.** ``content-checks`` runs it as a no-op, since a site
  with no Corrections page has no use for the label.

Configuration (environment variables, set by the composite action):
  ERRL_BASE_REF       Git ref/SHA to diff against. Empty => skip.
  ERRL_PR_BODY        The description from the event. With PR_BODY_TOKEN set,
                      the current one is read from the API instead.
  ERRL_PR_LABELS      The event's label names, as a JSON list; read again too.
  ERRL_LABEL          The label (default: errata).
  ERRL_CONTENT_PATHS  Comma/newline-separated globs of the published pages and
                      their subfiles (default: chapters/**/*.qmd).
  ERRL_PATHS_IGNORE   Comma/newline-separated globs to skip.
  ERRL_FAIL           "false" => warn only; default "true".
"""

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import prbody  # noqa: E402

DEFAULT_CONTENT_PATHS = "chapters/**/*.qmd"
DEFAULT_LABEL = "errata"
_DEFAULT_FAIL = True

ERRATA_RE = re.compile(r"\s*(?:[-*]\s+)?(?:\*\*)?Errata(?:\*\*)?:(?:\*\*)?\s*(.*)", re.I)
# The lines that csci201's tools/errata.py reads (BARE_RE there), and the only
# form it accepts (LINE_RE there), less a URL that still has a placeholder.
READ_RE = re.compile(r"Errata:", re.I)
CORRECTION_RE = re.compile(r"Errata:\s*\[[^\]]+\]\(https://morrison-lab\.github\.io/[^\s)<>]+\):\s*\S")
NONE_RE = re.compile(r"none\b[\s:;,.()–—-]*(.*)", re.I)
# A slide or page break changes the layout, not what the page says.
BREAK_RE = re.compile(r"\{\{<\s*(?:slide|page)break\s*>\}\}")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+[\"']?([^\s>\"']+)[^>]*>\}\}")
FORM = "Errata: [Page title](https://morrison-lab.github.io/<site>/<page>.html): what changed."


class Lines(NamedTuple):
    """The ``Errata:`` lines of a description, by kind."""

    corrections: List[str]
    reasons: List[str]
    unclear: List[str]
    hidden: List[str]  # in a comment or code, where the Corrections page still reads it


def errata_lines(body: str) -> Lines:
    """The description's ``Errata:`` lines, with those in comments and code apart."""
    # splitlines, as in errata.py, ends a line at a lone carriage return too.
    body = "\n".join(body.splitlines())
    shown = mdmask.replace_comments(body, lambda comment: "\n" * comment.count("\n"))
    found, fence = Lines([], [], [], []), ""
    for raw, line in zip(body.split("\n"), shown.split("\n")):
        raw = raw.strip()
        mark = mdmask.FENCE_RE.match(line)
        match = None if fence or mark else ERRATA_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence):
                fence = ""
        elif mark:
            fence = mark.group(1)
        if not match:
            if READ_RE.match(raw):
                found.hidden.append(raw)
            continue
        none = NONE_RE.match(match.group(1))
        if CORRECTION_RE.match(raw):
            found.corrections.append(raw)
        elif none and re.search(r"[A-Za-z]{3}", none.group(1)):
            found.reasons.append(raw)
        else:
            found.unclear.append(raw)
    return found


class Side(NamedTuple):
    """One side of the diff: its changed lines by path, and how to read a file."""

    changed: Dict[str, Dict[int, str]]
    read: Callable[[str], List[str]]


def key(text: str) -> str:
    """What a line that moved to another file still has in common."""
    return " ".join(diffscope.strip_links(text).split())


def words(lines: List[str], dropped: Set[int], settled: Set[str]) -> List[str]:
    """What a page says, without the line numbers in ``dropped``.

    Prose gives its words, and code its lines, since order and indentation
    matter there. An include gives its target, unless the diff adds, deletes,
    or renames that file (``settled``), whose own text then counts.
    """
    out: List[str] = []
    prose: List[str] = []
    fence = ""

    def flush() -> None:
        text = mdmask.replace_comments("\n".join(prose))
        text = BREAK_RE.sub("", text)
        text = INCLUDE_RE.sub(lambda m: "" if Path(m.group(1)).name in settled else m.group(0), text)
        # In one line, so that a link whose text wraps is still a link.
        out.extend(diffscope.strip_links(" ".join(text.split())).split())
        prose.clear()

    for number, line in enumerate(lines, 1):
        mark = mdmask.FENCE_RE.match(line)
        code = bool(fence or mark)
        if fence:
            if mark and mark.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif mark:
            fence = mark.group(1)
        if number in dropped:
            continue
        if not code:
            prose.append(line)
            continue
        flush()
        if line.strip():
            out.append(line.rstrip())
    flush()
    return out


def moved(here: Side, there: Side, path: str, other: str) -> Set[int]:
    """The changed lines of ``path`` that the other side has in another file."""
    left = Counter(key(t) for name, lines in there.changed.items() if name != other for t in lines.values())
    found = set()
    for number, text in here.changed.get(path, {}).items():
        if left[key(text)] > 0:
            left[key(text)] -= 1
            found.add(number)
    return found


def edited_pages(base: str, content: list, ignores: list) -> Optional[List[str]]:
    """The pages whose words the diff changes, or None when git cannot tell."""
    # parse_diff takes a path from a b/ prefix, which -R would swap for a/.
    options = ["-U0", "-M", "--no-color", "--no-ext-diff", "--src-prefix=b/", "--dst-prefix=b/", base, "--"]
    diff, back = (diffscope.run_git(["diff", *extra, *options]) for extra in ([], ["-R"]))
    names = diffscope.run_git(["diff", "--name-status", "-M", "--no-ext-diff", base, "--"])
    if diff is None or back is None or names is None:
        return None
    new = Side(diffscope.parse_diff(diff)[0], lambda path: diffscope.read_lines(path) or [])
    old = Side(diffscope.parse_diff(back)[0],
               lambda path: (diffscope.run_git(["show", f"{base}:{path}"]) or "").split("\n"))
    pairs = []  # (old path, new path) of each file; "" where it does not exist
    for before, after, _ in diffscope.deleted_by_file(diff):
        pairs.append((before or "", after or ""))
    renamed = {name for pair in diffscope.parse_renames(names) for name in pair}
    settled = {Path(p).name for before, after in pairs if not (before and after) for p in (before, after) if p}
    settled |= {Path(p).name for p in renamed}
    pages = []
    for before, after in pairs:
        path = after or before
        if not any(r.match(path) for r in content) or diffscope.ignored(path, ignores):
            continue
        if not (before and after) and not Path(path).name.startswith("_"):
            continue  # a new page corrects nothing, and a deleted one can't be linked
        said = [words(side.read(name), moved(side, far, name, far_name), settled) if name else []
                for side, far, name, far_name in ((old, new, before, after), (new, old, after, before))]
        if said[0] != said[1]:
            pages.append(path)
    return sorted(pages)


def problem(pages: List[str], lines: Lines, labeled: bool, label: str) -> str:
    """What the PR lacks, or "" when the label and the description agree."""
    if lines.unclear:
        return (f"Cannot read this line of the description: '{lines.unclear[0]}'. Write "
                f"'{FORM}', with no bullet or bold, for a corrected error, or 'Errata: none: <reason>'")
    if lines.corrections and lines.reasons:
        return "The description both lists a correction and says 'Errata: none'. Keep the one that is true"
    if lines.corrections and not labeled:
        return f"The description lists a correction, but the PR has no '{label}' label. Add the label"
    if labeled and not lines.corrections:
        return (f"The PR has the '{label}' label, but its description lists no correction. Add '{FORM}' "
                "for each corrected page, or take the label off")
    if labeled and lines.hidden:
        return (f"The Corrections page reads this line of the description too, though it is in a comment or "
                f"a code block: '{lines.hidden[0]}'. Remove it")
    if pages and not lines.corrections and not lines.reasons:
        shown = ", ".join(pages[:3]) + (f" and {len(pages) - 3} more" if len(pages) > 3 else "")
        return (f"This PR edits published pages ({shown}) and does not say whether it corrects an error. "
                f"If it does, add the '{label}' label and '{FORM}' to the description. If not, add "
                "'Errata: none: <reason>'")
    return ""


def main() -> int:
    base_ref = os.environ.get("ERRL_BASE_REF", "").strip()
    label = os.environ.get("ERRL_LABEL", "").strip() or DEFAULT_LABEL
    if os.environ.get("CONTENT_CHECKS_BUNDLE") == "true":
        print("This check needs its own caller, since it fits only a site with a Corrections page.")
        return 0
    if not base_ref:
        print("Skipping the errata check for this run (no base-ref given).")
        return 0
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    content = [diffscope.glob_to_regex(g) for g in diffscope.split_list(
        os.environ.get("ERRL_CONTENT_PATHS", "")) or [DEFAULT_CONTENT_PATHS]]
    ignores = diffscope.compile_ignores(diffscope.split_list(os.environ.get("ERRL_PATHS_IGNORE", "")))
    pages = edited_pages(base.strip(), content, ignores) if base and base.strip() else None
    if pages is None:
        print(f"::warning::Skipping the errata check for this run (could not diff against '{base_ref}').")
        return 0
    labels = prbody.current_labels(json.loads(os.environ.get("ERRL_PR_LABELS", "").strip() or "[]") or [])
    lines = errata_lines(prbody.current_body(os.environ.get("ERRL_PR_BODY", "")))
    print(f"The PR edits {len(pages)} published page(s), and lists {len(lines.corrections)} correction(s).")
    found = problem(pages, lines, label.lower() in {str(name).lower() for name in labels}, label)
    if not found:
        return 0
    fail = diffscope.env_flag("ERRL_FAIL", _DEFAULT_FAIL)
    print(f"::{'error' if fail else 'warning'} title=Errata::{found}.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
