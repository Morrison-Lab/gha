# check-one-function-per-file: allow-multiple
"""Shared diff scoping for the diff-scoped checks (gha#1856).

Most checks here report only lines a pull request adds, exempt a line that was
only moved, and skip when no base resolves.  Each one used to carry its own copy
of that machinery, so a fix to one copy stayed out of the others.  This module
is the one copy: a check puts this directory on ``sys.path`` and imports it.

A composite action runs from a checkout of this whole repository at the pinned
ref, so ``<action_path>/../check-common`` is always present beside the check.
Checks already rely on that when they load a sibling's script by relative path.

Stdlib only, like the checks that import it.
"""

import atexit
import json
import os
import re
import subprocess
import sys
import textwrap
from collections import Counter
from typing import Callable, Dict, Hashable, Iterable, List, Optional, Set, Tuple, TypeVar

# A check may load this file by path rather than through sys.path, so put this
# directory on the path before importing its sibling.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from spelling import american_variants, americanize_line  # noqa: E402


_Path = TypeVar("_Path", str, "os.PathLike[str]")


# Settings a caller's git config could hold that change what ``parse_diff``
# reads: ``diff.mnemonicPrefix`` prints ``w/`` for ``b/``, so every touched file
# reads as missing (gha#1355), and ``diff.noprefix`` drops the prefix, so a top
# directory named ``b`` would be stripped.  ``diff.srcPrefix`` and
# ``diff.dstPrefix`` (git 2.45) set the prefixes outright; an older git ignores
# them.  Pinned here, they hold for every ``git diff`` a check runs through
# ``run_git``.
_GIT_CONFIG = ["-c", "core.quotepath=false",
               "-c", "diff.mnemonicPrefix=false",
               "-c", "diff.noprefix=false",
               "-c", "diff.srcPrefix=a/",
               "-c", "diff.dstPrefix=b/"]


def run_git(args: List[str]) -> Optional[str]:
    """The stdout of ``git args``, or None when git exits non-zero."""
    res = subprocess.run(
        ["git", *_GIT_CONFIG, *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace",
    )
    return res.stdout if res.returncode == 0 else None


def current_base(base_ref: str) -> str:
    """The commit the pull request was merged onto, for a caller's stale base.

    On ``pull_request``, HEAD is GitHub's merge ref, built on the base branch's
    tip, while the event's ``pull_request.base.sha`` can stay at an older
    commit.  A diff from that commit blames the base's newer lines on the pull
    request (gha#1007), so when a caller passes it, the merge ref's first
    parent is returned instead.  Any other ref is returned as given.
    """
    try:
        with open(os.environ.get("GITHUB_EVENT_PATH", ""), encoding="utf-8") as handle:
            pull = json.load(handle)["pull_request"]
        stale, head = pull["base"]["sha"], pull["head"]["sha"]
    except (OSError, ValueError, KeyError, TypeError):
        return base_ref  # not a pull request run
    if base_ref != stale:
        return base_ref
    parents = (run_git(["rev-parse", "HEAD^@"]) or "").split()
    return parents[0] if len(parents) == 2 and parents[1] == head else base_ref


def git_paths(args: List[str]) -> Optional[List[str]]:
    """The paths ``git args`` lists, or None when git exits non-zero.

    For a listing command such as ``ls-files`` or ``diff --name-only``.  It
    runs with ``-z``, so a name holding ``"``, a backslash or a tab arrives
    unquoted; a plain line-per-path listing quotes such a name even under
    ``core.quotepath=false`` (gha#1923).  The run ends when a file that
    exists has a name that ``refuse_command_names`` refuses.
    """
    out = run_git([args[0], "-z", *args[1:]])
    if out is None:
        return None
    paths = [p for p in out.split("\0") if p]
    refuse_command_names(existing(paths))
    return paths


def existing(paths: Iterable[str]) -> List[str]:
    """The paths that exist, so that a pull request can remove a file whose name is refused.

    A name that is not UTF-8 is kept even when its file is gone: git's output
    holds U+FFFD in place of its bytes, so the disk cannot be asked for it.
    """
    return [path for path in paths if "\ufffd" in path or os.path.lexists(path)]


_COMMAND_NAME_RE = re.compile(r"::|##\[")


def refuse_command_names(paths: Iterable[_Path]) -> List[_Path]:
    """``paths`` as a list, or a failed run when a name holds a workflow command.

    GitHub Actions runs a log line that starts with ``::warning::``, and one
    that holds the older ``##[warning]`` anywhere, so a check that printed such
    a name could run it (gha#2918).  ``::`` is refused anywhere in the name,
    since a check can print the name after a line break or without its directory.
    """
    listed = list(paths)
    for path in listed:
        if _COMMAND_NAME_RE.search(str(path)):
            raise SystemExit(f"::error file={escape_property(path)}::Rename this file: its name holds '::' or "
                             "'##[', which GitHub Actions can run as a command when a check prints the name.")
    return listed


_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13,
              '"': 34, "\\": 92}


def unquote_git_path(target: str) -> str:
    """Undo git's C-style quoting of a path holding ``"``, a backslash or a
    control character (``"b/ch/q\\"u.qmd"``); any other target is returned as is.

    ``core.quotepath=false`` stops git quoting non-ASCII bytes, not these.
    """
    if len(target) < 2 or not (target.startswith('"') and target.endswith('"')):
        return target
    body = target[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        char = body[i]
        if char != "\\" or i + 1 >= len(body):
            out += char.encode("utf-8")
            i += 1
            continue
        nxt = body[i + 1]
        if nxt in _C_ESCAPES:
            out.append(_C_ESCAPES[nxt])
            i += 2
        elif nxt in "01234567":
            octal = ""
            for d in body[i + 1:i + 4]:
                if d not in "01234567":
                    break
                octal += d
            out.append(int(octal, 8) & 0xFF)
            i += 1 + len(octal)
        else:
            out += body[i:i + 2].encode("utf-8")
            i += 2
    return out.decode("utf-8", errors="replace")


# An inline Markdown link, not an image: ``[text](target)``.
# The text may hold one level of brackets (a linked image), the destination
# one level of balanced parentheses (``Closure_(topology)``), and the title
# may be double-quoted, single-quoted or parenthesized, as CommonMark allows.
# Each repeated alternative matches disjoint characters, so the pattern cannot
# backtrack catastrophically.
_LINK_RE = re.compile(
    r"(?<!!)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]"
    r"\((?:[^()\s]|\([^()\s]*\))*"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)"
)


def strip_links(text: str) -> str:
    """``text`` with each inline link reduced to its link text.

    Images keep their target, since changing an image changes the content.
    """
    return _LINK_RE.sub(r"\1", text)


def indent_of(text: str) -> int:
    """How many columns ``text`` is indented by, with a tab stop every four."""
    return len(text[:len(text) - len(text.lstrip())].expandtabs(4))


class DeletedTexts(set):
    """The deleted texts of a diff, where membership also passes a line whose
    only change is to its links (gha#2133) or a smaller indent (gha#3175).

    Repointing ``old.qmd#id`` to ``new.qmd#id`` after a page split, or wrapping
    an existing word in a link, leaves the prose as it was, so a diff-scoped
    check should read the line as moved, not as new text.  The same holds for
    a list item that becomes a section, since its lines lose the list's indent.
    A line that gained indentation is new, because indenting can bring in a
    fault, such as one list nested in another.  A check of nesting or section
    structure, which losing the indent can break too, asks ``at_same_indent``
    instead of ``in``, and a check of code asks ``exactly``.  The set's own contents stay the
    deleted texts as written; the link-free forms and their indents are kept
    beside them and consulted only by ``in`` and ``at_same_indent``.
    """

    def __init__(self, *args):
        super().__init__(*args)
        self._link_free: Set[str] = set()
        self._deepest: Dict[str, int] = {}
        for text in self:
            self._index(text)

    def _index(self, text):
        bare = strip_links(text)
        self._link_free.add(bare)
        body = bare.lstrip()
        self._deepest[body] = max(indent_of(bare), self._deepest.get(body, 0))

    def add(self, text):
        super().add(text)
        self._index(text)

    def update(self, *others):
        for other in others:
            for text in other:
                self.add(text)

    def __ior__(self, other):
        self.update(other)
        return self

    def __contains__(self, text):
        if super().__contains__(text):
            return True
        if not isinstance(text, str):
            return False
        bare = strip_links(text)
        return indent_of(bare) <= self._deepest.get(bare.lstrip(), -1)

    def at_same_indent(self, text: str) -> bool:
        """Whether a deleted line had this text, up to its links, at this indent."""
        return strip_links(text) in self._link_free

    def exactly(self, text: str) -> bool:
        """Whether a deleted line had this very text.

        For code, where ``table["key"](x)`` is a call, not an inline link.
        """
        return super().__contains__(text)


def parse_diff(diff: str) -> Tuple[Dict[str, Dict[int, str]], Set[str]]:
    """Added ``{path: {line_number: text}}`` and the set of deleted texts.

    Hunk header counts decide where a hunk ends, so an added line that begins
    with two plus signs is never mistaken for a ``+++`` file header.
    Take the diff with ``-U0``: a context line advances no line counter.
    Each deleted text is also recorded in its American spelling, so an added
    line whose only change is British to American spelling reads as moved
    (gha#2095).
    The returned set is a ``DeletedTexts``, so ``text in deleted`` also holds
    for an added line whose only change is to its links (gha#2133) or a
    smaller indent (gha#3175).
    """
    added: Dict[str, Dict[int, str]] = {}
    deleted: Set[str] = DeletedTexts()
    path: Optional[str] = None
    old_left = new_left = new_line = 0
    for line in diff.splitlines():
        if old_left > 0 or new_left > 0:
            if line.startswith("+"):
                if path is not None:
                    added[path][new_line] = line[1:]
                new_line += 1
                new_left -= 1
            elif line.startswith("-"):
                deleted.add(line[1:])
                # A line whose only change is British to American spelling is
                # not new (gha#2095): its American form counts as deleted too,
                # so the moved-line test passes it.
                deleted.update(american_variants(line[1:]))
                old_left -= 1
            continue
        if line.startswith("+++ "):
            target = unquote_git_path(line[4:].rstrip("\t"))
            path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            if path is not None:
                refuse_command_names(existing([path]))
                added.setdefault(path, {})
            continue
        m = _HUNK_RE.match(line)
        if m:
            old_left = int(m.group(1)) if m.group(1) is not None else 1
            new_line = int(m.group(2))
            new_left = int(m.group(3)) if m.group(3) is not None else 1
    return added, deleted


def spelling_only_lines(diff: str) -> Dict[str, Set[int]]:
    """Added line numbers whose only change is British to American spelling.

    For a check that judges every added line, moved ones included, but should
    still pass a spelling fix (gha#2095).
    """
    added, deleted = parse_diff(diff)
    raw = set(_deleted_texts(diff))
    only = deleted - raw
    return {path: {n for n, text in lines.items() if text in only}
            for path, lines in added.items()}


def new_lines(diff: str) -> Dict[str, Set[int]]:
    """Added line numbers per path, without blank lines and moved ones.

    A line counts as moved when the diff also deletes its text, alike or up to
    its spelling, its links, and a smaller indent.  For a check that judges
    what a line says: the text was there before, so moving it brings in no new
    fault (gha#2469).
    A line that lost a link counts as new, since the lost link can be the fault.
    """
    added, deleted = parse_diff(diff)
    fewest: Dict[str, int] = {}
    for text in deleted:
        body, links = strip_links(text).lstrip(), len(_LINK_RE.findall(text))
        fewest[body] = min(links, fewest.get(body, links))
    return {path: {n for n, text in lines.items() if text.strip()
                   and (text not in deleted
                        or len(_LINK_RE.findall(text)) < fewest[strip_links(text).lstrip()])}
            for path, lines in added.items()}


class AddedLines(Set[int]):
    """The numbers of a file's added lines, with what the whole diff deletes.

    For a check of a line too plain to identify itself, such as "Yes." or
    ``#| code-fold: false``: another copy deleted elsewhere says nothing, so
    ``moved`` asks for the lines around it too (gha#2469).
    """

    def __init__(self, numbers, deleted: List[List[DeletedTexts]]):
        super().__init__(numbers)
        self._deleted = deleted

    def moved(self, lines: List[str], first: int, last: int) -> bool:
        """Whether lines ``first`` to ``last`` are all added, and the diff
        deletes the same lines, one after another, from one file.

        Blank lines don't count, and a change to links or spelling alone
        doesn't either.
        """
        block = [(n, lines[n - 1]) for n in range(first, last + 1) if lines[n - 1].strip()]
        if not all(n in self for n, _ in block):
            return False
        return any(all(text in run[start + i] for i, (_, text) in enumerate(block))
                   for run in self._deleted for start in range(len(run) - len(block) + 1))


def added_blocks(diff: str) -> Dict[str, AddedLines]:
    """Each path's added lines, as ``AddedLines``."""
    deleted = [[DeletedTexts((text, *american_variants(text))) for text in texts if text.strip()]
               for _old, _new, texts in deleted_by_file(diff)]
    return {path: AddedLines(numbered, deleted) for path, numbered in parse_diff(diff)[0].items()}


def placed_lines(diff: str) -> Dict[str, Set[int]]:
    """Added line numbers per path, without blank lines and touched-up ones.

    A touched-up line is one whose only change is to its spelling or its links.
    For a check that judges where a line stands, such as the level of a heading
    or the order of two divs: a move can bring in the fault, so a line moved as
    it was still counts (gha#2469), and so does one that lost its indent.
    """
    added, deleted = parse_diff(diff)
    raw = set(_deleted_texts(diff))
    return {path: {n for n, text in lines.items()
                   if text.strip() and (text in raw or not deleted.at_same_indent(text))}
            for path, lines in added.items()}


def block_text(lines: List[str]) -> str:
    """The lines as one text, without blank lines, link targets, British
    spelling, or the indent that all of them share."""
    return textwrap.dedent("\n".join(
        strip_links(americanize_line(line.rstrip())) for line in lines if line.strip()))


class CarriedOver:
    """The faulty blocks that a diff moved without making any new one.

    ``faults(path, lines)`` gives a key for each faulty block of a file, such as
    its ``block_text``.  A key is in this collection when the changed files hold
    it no more often now than they did at the commit ``base``.  A fault that
    moved is then passed over, while a copy of one, one that changed on the way,
    and a block that was not faulty before are not.
    A path that ``ignores`` matches is not read, since its faults were never
    reported: a block that moves out of one is new.
    The files are read at the first ``in``, so a run with no finding reads none.
    """

    def __init__(self, base: str, globs: List[str], ignores: List["re.Pattern[str]"],
                 faults: Callable[[str, List[str]], Iterable[Hashable]]):
        self._base, self._globs, self._ignores, self._faults = base, globs, ignores, faults
        self._before: "Counter[Hashable]" = Counter()
        self._extra: Optional["Counter[Hashable]"] = None

    def _count(self) -> "Counter[Hashable]":
        """How many more of each key there are now; fills ``_before`` too."""
        now: "Counter[Hashable]" = Counter()
        for path in git_paths(["diff", "--name-only", "--no-renames", self._base,
                               "--", *self._globs]) or []:
            if ignored(path, self._ignores):
                continue
            old = run_git(["show", f"{self._base}:{path}"])
            self._before.update(self._faults(path, old.split("\n")) if old is not None else ())
            now.update(self._faults(path, read_lines(path) or []))
        return now - self._before

    def __contains__(self, key: Hashable) -> bool:
        if self._extra is None:
            self._extra = self._count()
        return self._before[key] > 0 and not self._extra[key]


def _deleted_texts(diff: str) -> List[str]:
    """The deleted lines of a ``-U0`` diff, as written."""
    return [text for _old, _new, texts in deleted_by_file(diff) for text in texts]


def deleted_by_file(diff: str) -> List[Tuple[Optional[str], Optional[str], List[str]]]:
    """``(old path, new path, deleted lines)`` for each file of a ``-U0`` diff.

    The lines are as written, one entry per deletion, and the hunk counts decide
    where a hunk ends.  A path is None on the side where the file does not
    exist; the two differ when the diff renames the file.
    """
    files: List[Tuple[Optional[str], Optional[str], List[str]]] = []
    old_path: Optional[str] = None
    out: List[str] = []
    old_left = new_left = 0
    for line in diff.splitlines():
        if old_left > 0 or new_left > 0:
            if line.startswith("+"):
                new_left -= 1
            elif line.startswith("-"):
                out.append(line[1:])
                old_left -= 1
            continue
        if line.startswith(("--- ", "+++ ")):
            target = unquote_git_path(line[4:].rstrip("\t"))
            path = None if target == "/dev/null" else target[2:]
            if line.startswith("--- "):
                old_path = path
            else:
                out = []
                files.append((old_path, path, out))
            continue
        m = _HUNK_RE.match(line)
        if m:
            old_left = int(m.group(1)) if m.group(1) is not None else 1
            new_left = int(m.group(3)) if m.group(3) is not None else 1
    return files


def parse_renames(status: str) -> List[Tuple[str, str]]:
    """``(old, new)`` pairs from ``git diff --name-status -M`` output."""
    pairs: List[Tuple[str, str]] = []
    for line in status.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R"):
            pairs.append((unquote_git_path(parts[1]),
                          unquote_git_path(parts[2])))
    return pairs


_INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\S+?)\s*>\}\}")


def _names(path: str, target: str) -> bool:
    """Whether an include ``target`` can name the repository file ``path``."""
    target = target.removeprefix("./")
    return path == target or path.endswith("/" + target)


def is_repointed_include(text: str, deleted: Set[str],
                         renames: List[Tuple[str, str]]) -> bool:
    """An added include line that only repoints at the same content is moved.

    It counts when a deleted line reads the same with the old target, and
    either the two targets differ only by a leading ``/`` (Quarto resolves
    ``/x`` against the project root, so a page at the root names the same
    file either way), or the diff renames a file the old target names to one
    the new target names.
    """
    m = _INCLUDE_RE.search(text)
    if not m:
        return False
    new_target = m.group(1)
    bare = new_target.lstrip("/")
    for form in {bare, "/" + bare} - {new_target}:
        if text[:m.start(1)] + form + text[m.end(1):] in deleted:
            return True
    for old, new in renames:
        if not _names(new, new_target):
            continue
        for line in deleted:
            o = _INCLUDE_RE.search(line)
            if (o and _names(old, o.group(1))
                    and line[:o.start(1)] + new_target + line[o.end(1):] == text):
                return True
    return False


def glob_to_regex(pat: str) -> "re.Pattern[str]":
    """Translate a path glob to an anchored regex; supports ``**``, ``*``, ``?``."""
    i, n, out = 0, len(pat), []
    while i < n:
        c = pat[i]
        if c == "*":
            if pat[i:i + 2] == "**":
                i += 2
                if pat[i:i + 1] == "/":
                    out.append("(?:.*/)?")
                    i += 1
                else:
                    out.append(".*")
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def compile_ignores(patterns: List[str]) -> List["re.Pattern[str]"]:
    """Regexes for ``paths-ignore``; a bare directory also ignores its contents."""
    compiled = []
    for pat in patterns:
        compiled.append(glob_to_regex(pat))
        if "*" not in pat and "?" not in pat:
            compiled.append(glob_to_regex(pat.rstrip("/") + "/**"))
    return compiled


def ignored(rel: str, ignores: List["re.Pattern[str]"]) -> bool:
    return any(r.match(rel) for r in ignores)


def split_list(value: str) -> List[str]:
    """Items of a comma- or newline-separated input, trimmed, blanks dropped."""
    return [p.strip() for p in re.split(r"[,\n]", value) if p.strip()]


_Kept = TypeVar("_Kept")


def drop_ignored(wanted: Optional[Dict[str, _Kept]], env: str
                 ) -> Optional[Dict[str, _Kept]]:
    """``wanted`` without the files that the ``paths-ignore`` in ``env`` names.

    None (no diff to read) stays None.
    """
    ignores = compile_ignores(split_list(os.environ.get(env, "")))
    if wanted is None or not ignores:
        return wanted
    return {rel: kept for rel, kept in wanted.items() if not ignored(rel, ignores)}


def escape_property(value: object) -> str:
    """A value for a property of a workflow command, such as ``file=``.

    GitHub ends a property at a comma and the properties at a colon, so a file
    name holding either one would break the annotation. The escapes are those
    of ``@actions/core``; ``%`` goes first, or it would escape the escapes.
    """
    text = str(value)
    for char, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A"),
                       (":", "%3A"), (",", "%2C")):
        text = text.replace(char, code)
    return text


SWEEP_REMINDER = (
    "This run read existing content, not one pull request's changes. "
    "File each real finding as an issue in the repository that holds it, in the same turn. "
    "Do not fix them without a request to sweep."
)


def _print_sweep_reminder() -> None:
    print(SWEEP_REMINDER, file=sys.stderr)


def remind_to_file_findings() -> None:
    """Say, as the run ends, that what a whole-site run finds gets filed (gha#3163).

    It is for a person or agent who starts a check by hand, so a workflow run prints nothing.
    It goes to stderr as plain text, never as an annotation, and prints once a run.
    """
    if os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true":
        return
    atexit.unregister(_print_sweep_reminder)
    atexit.register(_print_sweep_reminder)


def env_flag(name: str, default: bool) -> bool:
    """A boolean environment input; empty means ``default``.

    A ``*_WHOLE_TREE`` input that is on also arranges ``remind_to_file_findings``,
    so every check that reads one through here has the reminder.
    """
    value = os.environ.get(name, "").strip().lower()
    flag = value in ("1", "true", "yes", "on") if value else default
    if flag and name.endswith("_WHOLE_TREE"):
        remind_to_file_findings()
    return flag


def read_lines(path: str) -> Optional[List[str]]:
    """A file's lines without their newlines, or None when it cannot be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().split("\n")
    except OSError:
        return None
    if lines and lines[-1] == "":
        lines.pop()  # the newline ending the file does not start a line
    return lines
