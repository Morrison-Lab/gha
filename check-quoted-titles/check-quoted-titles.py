#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a quoted string that cites a titled div or section by its title.

A page that points to an exercise, an example, a theorem or a section writes
a crossref, such as ``@exr-squares``, which Quarto numbers and keeps right
when the title changes. A quoted title ("see the exercise "Squares: the
sum" above") reads the same on the day it is written and breaks silently
when the title is renamed (Morrison-Lab/mcsg#288, csci201g#452). So a quote
whose text is the title of a div or section that some ``.qmd`` or ``.md``
file of the repository defines, under one of the ``prefixes``, is reported
with the crossref to write instead.

A title is the ``title="..."`` attribute on a div's opening fence, or the
first heading inside the div, as Quarto reads it; a section's title is the
text of a heading that carries an id with a listed prefix (``## Proofs
{#sec-proofs}``). Links keep only their text, whitespace collapses and case is
ignored, so a quote matches a title whether or not either links a term or
breaks over lines. A title of fewer than ``min-words`` words is not matched,
so a quoted "Sets" is not read as a section named Sets.

Two optional rules, for a question bank whose titles read
``<Group><separator><part>`` (csci201g sets ``group-separator: ': '``):

- A quote that starts with a group some title has, then the separator, is
  reported even when the whole title is not in the bank.
- A quote with the separator that a cue word (``cue-words``, by default
  "above", "below" and "earlier") follows is reported even when its group is
  gone, as when a whole group was renamed.

Quotes are straight or curly double quotes and curly single quotes, from 3
to 200 characters, and may span lines; straight single quotes are left out,
since they are apostrophes far more often. Front matter, HTML comments, code
blocks and code spans are not read.

- **Diff-scoped by default.** The check reads the tree at HEAD and at the
  merge base, and reports the findings the base lacks, matched by file and
  quote. So a quote that a renamed title newly matches is reported too.
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``CQT_WHOLE_TREE=true`` reports every finding.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).

``<!-- check-quoted-titles: allow: <reason> -->`` on the quote's first line,
or on the line before it, exempts it. A pragma with no reason exempts nothing.

Configuration (environment variables, set by the composite action):
  CQT_BASE_REF, CQT_WHOLE_TREE, CQT_GLOBS, CQT_PATHS_IGNORE, CQT_FAIL,
  CQT_PREFIXES, CQT_MIN_WORDS, CQT_GROUP_SEPARATOR, CQT_CUE_WORDS.
"""

import fnmatch
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import basetree  # noqa: E402
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
DEFAULT_PREFIXES = "sec thm lem cor prp cnj exm exr rem alg"
DEFAULT_MIN_WORDS = 5
DEFAULT_CUE_WORDS = "above below earlier"
ALLOW_RE = re.compile(r"<!--\s*check-quoted-titles:\s*allow:\s*[^\s>-][^>]*-->")
FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\n.*?\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
DIV_OPEN_RE = re.compile(r"^\s*:::+\s*\{([^}]*)\}")
DIV_CLOSE_RE = re.compile(r"^\s*:::+\s*$")
BARE_DIV_OPEN_RE = re.compile(r"^\s*:::+\s*[\w.-]")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*(?:\{([^{}]*)\})?\s*$")
TITLE_ATTR_RE = re.compile(r"""(?<![\w-])title\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# A quoted string, in straight or curly double quotes or curly single quotes.
QUOTED_RE = re.compile("[\"\u201c]([^\"\u201c\u201d]{3,200}?)[\"\u201d]|\u2018([^\u2018\u2019]{3,200}?)\u2019")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
SKIP_DIRS = {"_site", "_freeze", "node_modules", "site_libs"}


class Finding(NamedTuple):
    """A quote that names a title."""

    path: str
    line: int
    quote: str
    ids: Tuple[str, ...]


class Rules(NamedTuple):
    """What counts as a title, and the optional group rules."""

    prefixes: Tuple[str, ...]
    min_words: int
    separator: str
    cues: Tuple[str, ...]


def norm(text: str) -> str:
    """A title or a quote, ready to compare: link text only, spaces collapsed, case folded."""
    return " ".join(LINK_RE.sub(r"\1", text).split()).casefold()


def masked(text: str) -> str:
    """``text`` with front matter, comments, code blocks and code spans blanked.

    Blanked characters become spaces and newlines stay, so offsets keep their
    line numbers.
    """
    def blank(m: "re.Match[str]") -> str:
        return re.sub(r"[^\n]", " ", m.group(0))

    text = FRONT_MATTER_RE.sub(blank, text, count=1)
    text = COMMENT_RE.sub(blank, text)
    out, fence = [], ""
    for line in text.split("\n"):
        mark = mdmask.FENCE_RE.match(line)
        if fence:
            closing = line.strip()
            if closing and set(closing) == {fence[0]} and len(closing) >= len(fence):
                fence = ""
            out.append(" " * len(line))
            continue
        if mark:
            fence = mark.group(1)
            out.append(" " * len(line))
            continue
        out.append(mdmask.mask_code_spans(line))
    return "\n".join(out)


def own_id(attrs: str, prefixes: Tuple[str, ...]) -> Optional[str]:
    """The id in an attribute block, when it has one of ``prefixes``."""
    for token in attrs.split():
        if token.startswith("#") and token[1:].split("-", 1)[0] in prefixes and "-" in token:
            return token[1:]
    return None


def titles_in(text: str, prefixes: Tuple[str, ...]) -> List[Tuple[str, str]]:
    """The (id, title) of each titled div and section in one file's text."""
    found: List[Tuple[str, str]] = []
    pending: List[Optional[str]] = []  # per open div: its id until its title is seen
    for line in masked(text).split("\n"):
        opened = DIV_OPEN_RE.match(line)
        if opened:
            id_ = own_id(opened.group(1), prefixes)
            attr = TITLE_ATTR_RE.search(opened.group(1))
            if id_ and attr:
                found.append((id_, attr.group(1) or attr.group(2)))
                id_ = None
            pending.append(id_)
            continue
        if DIV_CLOSE_RE.match(line):
            if pending:
                pending.pop()
            continue
        if BARE_DIV_OPEN_RE.match(line):
            # A div opened with a bare class (``::: hint``) has no id, but its
            # closing fence still closes it, so it takes a place on the stack.
            pending.append(None)
            continue
        heading = HEADING_RE.match(line)
        if not heading:
            continue
        if pending and pending[-1]:
            found.append((pending[-1], heading.group(1)))
            pending[-1] = None
            continue
        id_ = own_id(heading.group(2) or "", prefixes)
        if id_:
            found.append((id_, heading.group(1)))
    return found


def all_sources(root: Path) -> List[Path]:
    """Every ``.qmd`` and ``.md`` file under ``root``, submodules included, links not followed."""
    found = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
                   and not os.path.islink(os.path.join(directory, d))]
        found.extend(Path(directory) / f for f in files if f.endswith((".qmd", ".md")))
    return sorted(found)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def index(root: Path, rules: Rules) -> Dict[str, Set[str]]:
    """Each title of at least ``min_words`` words, normalized, mapped to the ids that carry it."""
    found: Dict[str, Set[str]] = {}
    for path in all_sources(root):
        for id_, title in titles_in(read(path), rules.prefixes):
            key = norm(title)
            if len(key.split()) >= rules.min_words:
                found.setdefault(key, set()).add(id_)
    return found


def groups_of(titles: Dict[str, Set[str]], separator: str) -> Set[str]:
    """The groups that the titles in ``titles`` start with."""
    sep = separator.casefold()
    return {t.split(sep, 1)[0] for t in titles if sep and sep in t}


def cited(quote: str, cued: bool, titles: Dict[str, Set[str]], groups: Set[str],
          separator: str) -> bool:
    """Whether ``quote`` (normalized) names a title, by the rules above."""
    if quote in titles:
        return True
    sep = separator.casefold()
    if not sep or sep not in quote:
        return False
    return cued or quote.split(sep, 1)[0] in groups


def file_findings(rel: str, text: str, titles: Dict[str, Set[str]], groups: Set[str],
                  rules: Rules) -> List[Finding]:
    """The quotes in one file that name a title."""
    lines = text.split("\n")
    body = masked(text)
    cue = re.compile(r"\s*[),]*\s*(?:%s)\b" % "|".join(map(re.escape, rules.cues))) \
        if rules.cues else None
    out: List[Finding] = []
    for m in QUOTED_RE.finditer(body):
        quote = norm(m.group(1) or m.group(2))
        cued = bool(cue and cue.match(body, m.end()))
        if not cited(quote, cued, titles, groups, rules.separator):
            continue
        line = body.count("\n", 0, m.start()) + 1
        near = lines[line - 1] + (lines[line - 2] if line > 1 else "")
        if ALLOW_RE.search(near):
            continue
        out.append(Finding(rel, line, quote, tuple(sorted(titles.get(quote, ())))))
    return out


def tree_findings(root: Path, names: List[str], rules: Rules) -> List[Finding]:
    """The findings in the tree at ``root`` for the files named, relative to it."""
    titles = index(root, rules)
    groups = groups_of(titles, rules.separator)
    found: List[Finding] = []
    for name in names:
        found.extend(file_findings(name, read(root / name), titles, groups, rules))
    return found


def matched(names: Optional[List[str]], globs: List[str], ignores: List["re.Pattern[str]"],
            root: Path) -> List[str]:
    """The files among ``names`` that a glob matches and no ignore pattern skips."""
    # As in a git pathspec, a * also matches a slash.
    return sorted(n for n in names or [] if any(fnmatch.fnmatchcase(n, g) for g in globs)
                  and not diffscope.ignored(n, ignores) and (root / n).is_file())


def report(findings: List[Finding], fail: bool) -> None:
    """Print one annotation for each finding."""
    severity = "error" if fail else "warning"
    for f in sorted(findings):
        fix = (f"write @{f.ids[0]}" if len(f.ids) == 1
               else "write a crossref to it, such as @exr-<id>")
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::"
              f"\"{f.quote}\" cites a titled div or section by quoting its title, which "
              f"breaks silently when the title changes; {fix} instead, which Quarto "
              "numbers. Mark a deliberate quote with "
              "<!-- check-quoted-titles: allow: <reason> -->.")


def env_rules() -> Rules:
    """The rules the environment sets."""
    prefixes = os.environ.get("CQT_PREFIXES", "").replace(",", " ").split() \
        or DEFAULT_PREFIXES.split()
    raw_min = os.environ.get("CQT_MIN_WORDS", "").strip()
    min_words = int(raw_min) if raw_min.isdigit() else DEFAULT_MIN_WORDS
    cues = os.environ.get("CQT_CUE_WORDS")
    cues = DEFAULT_CUE_WORDS if cues is None or not cues.strip() else cues
    return Rules(tuple(prefixes), min_words, os.environ.get("CQT_GROUP_SEPARATOR", ""),
                 tuple(cues.split()))


def main() -> int:
    base_ref = os.environ.get("CQT_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CQT_WHOLE_TREE", False)
    fail = diffscope.env_flag("CQT_FAIL", _DEFAULT_FAIL)
    globs = os.environ.get("CQT_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CQT_PATHS_IGNORE", "")))
    rules = env_rules()

    if not whole_tree and not base_ref:
        print("Skipping the quoted-titles check for this run (no base-ref given; "
              "not falling back to a whole-tree scan).")
        return 0
    here = Path.cwd()
    files_now = matched(diffscope.git_paths(
        ["ls-files", "--cached", "--others", "--exclude-standard"]), globs, ignores, here)
    findings = tree_findings(here, files_now, rules)
    if not whole_tree:
        with tempfile.TemporaryDirectory() as tmp:
            base_root = basetree.base_snapshot(base_ref, Path(tmp))
            if base_root is None:
                print(f"::warning::Skipping the quoted-titles check for this run (could "
                      f"not read the tree at the merge base of '{base_ref}'; not falling back "
                      "to a whole-tree scan).")
                return 0
            files_then = matched(basetree.base_paths(base_ref), globs, ignores, base_root)
            known = {(f.path, f.quote) for f in tree_findings(base_root, files_then, rules)}
        findings = [f for f in findings if (f.path, f.quote) not in known]

    span = "whole tree" if whole_tree else f"findings the merge base of {base_ref} does not have"
    print(f"Read {len(files_now)} file(s) ({span}).")
    if not findings:
        print("No quote cites a title.")
        return 0
    report(findings, fail)
    print(f"\n{len(findings)} finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
