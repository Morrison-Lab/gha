#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Report content that a merge commit silently dropped.

For every merge commit ``M`` in a range, with parents ``P1``, ``P2`` (and any
further parents of an octopus merge) and merge base ``B``, collect the lines
each side added since ``B`` (``git diff B Pi``, added lines only) and report
those that are absent from ``M``.

That is the signature of a conflict resolved by taking one side of a whole
file ("ours" or "theirs"): every line the other side added in that file
vanishes, while the merge result itself reads as a clean, plausible file that
no content check can fault. A rule saying "resolve hunk by hunk" does not stop
it; this check is the mechanical backstop.

Design notes:
- **A clean merge reports nothing.** A line added on one side since ``B`` is
  new to the history, so the other side cannot have deleted it; a merge that
  keeps both sides' hunks keeps it. Only a resolution that discards one side
  (or an "evil merge" editing content by hand) can drop it.
- **Moved, rewrapped, or bullet-split content is not a drop.** Each file is
  compared as one string with every whitespace run collapsed (and with
  line-leading list item markers optionally stripped), and a line is
  reported only when its normalised text occurs nowhere in ``M``'s tree. So a
  paragraph the resolution moved to another file, rewrapped at different line
  breaks, or split into bullet items, passes.
- **A heading moved to another level is not a drop.** A section that becomes a
  page of its own usually goes up a level (``## T`` to ``# T``), so a heading
  is compared by its text, but only with other headings: the same words in a
  plain sentence do not count.
- **A reworded line is not a drop.** When both sides edited the same line
  and the resolution wrote a third version combining them, neither side's
  line survives verbatim, yet nothing was lost. So a line is reported only
  when no line of ``M``'s copy of the same file that is **new in the merge**
  (not present in any parent) is at least ``MERGE_DROPS_SIMILARITY`` similar
  to it (word-level ``difflib.SequenceMatcher`` ratio, default 0.6; 1 means
  exact matches only). Unrelated lines from other parents or the merge base
  cannot mask a dropped line as a near-twin. A paragraph dropped wholesale
  has no such near-twin.
- **A line the merge kept a longer version of is not a drop**, when another
  parent's hunk at the same place in ``B`` added that line with one run of
  words inserted (a list extended by one item) and the run holds no
  negation. Lines of fewer than four words are never exempt this way.
- **A line whose edit the merge combined with another is not a drop.** When
  this parent and another both rewrote the same line of ``B``, a merge that
  keeps both edits holds neither version (gha#2844). The line is exempt when
  the merge's version of that line is exactly the three-way merge of the two,
  word by word. Old and new lines are paired by position, so the exemption
  covers no hunk that changes the number of lines and no file that a side
  renamed. It also covers no two edits without an unchanged word between
  them, which git calls a conflict.
- **A drop someone meant is opted out by name.** A line
  ``merge-drop-ok: <merge sha> <reason>`` in the message of any commit in the
  range lists that merge's drops in the report with the reason instead of
  warning about them.
- **A kept deletion is not a drop.** When another parent deleted a file
  outright since ``B`` and the file is absent from ``M``, the merge resolved
  a modify/delete conflict by keeping the deletion, so the lines this parent
  added to that file are not reported. A file the merge alone deleted, while
  both parents still have it, is still reported, and so is a file one side
  newly added (the other side never had it to delete). Renames are found
  down to 30% similarity, to any name, so a renamed file is not a deletion,
  and a file the merge itself moved away from this parent's copy is still
  checked.
  Two limits: a rename rewritten below 30% reads as a deletion, so a drop
  from it is not reported; and a rename/delete conflict resolved as delete
  is still reported, since the renaming side deleted nothing.
- **Short and blank lines are skipped** (``MERGE_DROPS_MIN_LENGTH``, default
  20 characters after normalisation): fences, list markers, ``---``, closing
  ``:::`` and similar boilerplate recur everywhere and would add noise
  without evidence.
- **Warn-only by default** (``MERGE_DROPS_FAIL`` defaults to false). A merge
  can legitimately drop a line one side added -- the other side superseded
  it -- so this reports for a human to read rather than blocking. The full
  report goes to the job summary; each affected merge also gets one
  ``::warning::`` annotation. Annotations carry no ``file``/``line``: the
  dropped lines live in a parent's version of the file, not in the checked-out
  tree, so a line number would point at unrelated content.
- **No base ref, or an unreadable range, skips the check** with a warning,
  like the other diff-scoped checks here, instead of walking all of history.

Configuration (environment variables, set by the composite action; the
command-line flags of the same names override them for a local run):
  MERGE_DROPS_BASE_REF      Range start (exclusive). Empty => skip.
  MERGE_DROPS_HEAD_REF      Range end (inclusive). Default: HEAD.
  MERGE_DROPS_GLOBS         Space-separated git pathspecs whose added lines
                            are checked (default: '*.md *.qmd').
  MERGE_DROPS_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  MERGE_DROPS_MIN_LENGTH    Minimum normalised line length, inclusive
                            (default: 20).
  MERGE_DROPS_SIMILARITY    Word-level similarity, 0 to 1, at or above which
                            a line of M's copy of the same file counts as a
                            rewording of the missing line (default: 0.6;
                            1 => exact matches only).
  MERGE_DROPS_FAIL          "true" => exit 1 when a drop is found; default
                            "false" => report only.
"""

import argparse
import difflib
import os
import re
import subprocess
import sys
import tempfile
from typing import Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Set, Tuple, Union

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

_DEFAULT_GLOBS = "*.md *.qmd"
_DEFAULT_MIN_LENGTH = 20
_DEFAULT_FAIL = False
_DEFAULT_SIMILARITY = 0.6
# Rename-detection threshold for "this parent deleted the file" (see check_merge).
_DELETION_RENAME_THRESHOLD = "30%"
# Fewest words a dropped line needs before a longer kept line can supersede it.
_SUPERSET_MIN_WORDS = 4
# Words that flip a line's meaning when inserted (as does any "...n't" word).
_NEGATIONS = frozenset("not no never none nor cannot without neither ! != ~".split())

# Blobs larger than this are not read when searching M's tree for moved
# content: a multi-megabyte file is data or generated output, not prose a
# paragraph would have moved into.
_MAX_BLOB_BYTES = 2_000_000

# How many dropped lines to print per file before summarising the rest.
_MAX_LINES_SHOWN_PER_FILE = 15

_NULL_SHA = re.compile(r"^0+$")


class Drop(NamedTuple):
    """One file's worth of lines a merge dropped from one of its parents."""

    merge: str
    subject: str
    parent_index: int  # 1-based, as in `git show M^2`
    parent: str
    path: str
    lines: List[str]


# ── git helpers ─────────────────────────────────────────────────────────────

def _git(args: Sequence[str], cwd: Optional[str] = None) -> Optional[str]:
    try:
        return subprocess.run(
            ["git", "-c", "core.quotepath=off", *args],
            capture_output=True, check=True, cwd=cwd,
            encoding="utf-8", errors="replace",
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def normalise(line: str) -> str:
    """Collapse every whitespace run to one space and trim both ends."""
    return " ".join(line.split())


# ── diff parsing ────────────────────────────────────────────────────────────

def parse_added_lines(diff: str) -> Dict[str, List[str]]:
    """Map each post-image path in a ``git diff`` to the lines it adds."""
    return {path: [raw for hunk in hunks for raw in hunk.added]
            for path, hunks in parse_added_hunks(diff).items()}


_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


class Hunk(NamedTuple):
    """One ``-U0`` hunk: the pre-image lines it replaces and the lines it adds."""

    old_start: int  # first replaced pre-image line (or the line before an insertion)
    old_end: int    # last replaced pre-image line (== old_start for an insertion)
    added: List[str]
    removed: List[str]


def parse_added_hunks(diff: str) -> Dict[str, List[Hunk]]:
    """Map each post-image path in a ``-U0`` ``git diff`` to its hunks.

    Each hunk records which pre-image lines it replaced, so two parents'
    edits to the same place in the merge base can be paired. The ``+++``
    header is honoured only before a file's first hunk, so an added content
    line that itself starts with ``++`` plus a space is never mistaken for a
    new file header.
    """
    hunks: Dict[str, List[Hunk]] = {}
    path: Optional[str] = None
    in_header = False
    current: Optional[Hunk] = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_header, path, current = True, None, None
            continue
        if in_header:
            if line.startswith("+++ "):
                # git ends the header of a name with a space in a tab (gha#2892).
                target = diffscope.unquote_git_path(line[4:].rstrip("\t"))
                path = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            if not line.startswith("@@"):
                continue
            in_header = False
        if line.startswith("@@"):
            match = _HUNK_RE.match(line)
            current = None
            if match and path is not None:
                start = int(match.group(1))
                count = 1 if match.group(2) is None else int(match.group(2))
                current = Hunk(start, start + max(count, 1) - 1, [], [])
                hunks.setdefault(path, []).append(current)
            continue
        if current is not None and line.startswith("+"):
            current.added.append(line[1:])
        elif current is not None and line.startswith("-"):
            current.removed.append(line[1:])
    return hunks


def _hunks_touch(a: Hunk, b: Hunk) -> bool:
    """True when two hunks replace overlapping or adjacent pre-image lines."""
    return a.old_start <= b.old_end + 1 and b.old_start <= a.old_end + 1


def _removed_on(parent: str, base: str, path: str, index: "_TreeIndex",
                cwd: Optional[str]) -> FrozenSet[str]:
    """Lines ``path`` held at some commit in ``base..parent`` but not at ``parent``.

    Such a line was added and later removed on that parent's own side, so a
    merge keeping that side's version did not lose it: the side superseded
    it. This is the stacked-branch case, where the lower PR was squash-merged
    into the base branch and the upper branch had already rewritten its lines
    (Morrison-Lab/lds#3828).
    """
    revs = _git(["--literal-pathspecs", "rev-list", f"{base}..{parent}", "--", path], cwd=cwd)
    if revs is None:
        raise _Unreadable(f"{base}..{parent}:{path}")
    seen: Set[str] = set()
    for rev in revs.split():
        seen.update(index.at_path(rev, path).lines)
    return frozenset(seen - index.at_path(parent, path).lines)


def _counterparts(own: List[Hunk], others: List[Hunk], kept: FrozenSet[str]) -> Set[str]:
    """Kept lines another parent added in a hunk at the same place as ``own``."""
    lines: Set[str] = set()
    for other in others:
        if any(_hunks_touch(mine, other) for mine in own):
            lines.update(normalise(raw) for raw in other.added)
    return lines & kept


# ── the check ───────────────────────────────────────────────────────────────

def unbullet_line(line: str) -> str:
    """Strip line-leading markdown list item markers (-, *, +, 1.)."""
    return re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line).strip()


def heading_as_level_one(line: str) -> str:
    """Return a Markdown heading with one ``#``, and any other line unchanged.

    ``# T`` is part of ``## T`` and of every deeper level, so finding the
    result in a tree finds the heading at any level.
    """
    return re.sub(r"^#{1,6} ", "# ", line)


def _unbullet_text(text: str) -> str:
    """Flatten text after stripping line-leading markdown list item markers."""
    stripped = [re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line) for line in text.splitlines()]
    return " ".join(" ".join(stripped).split())


class _Blob(NamedTuple):
    lines: FrozenSet[str]  # long-enough normalised lines, for rewording checks
    flat: str              # the whole text with every whitespace run collapsed
    flat_unbulleted: str   # whole text with line-leading list markers stripped


_EMPTY_BLOB = _Blob(frozenset(), "", "")


class _Unreadable(Exception):
    """Git could not read an object the check needs (Morrison-Lab/lds#3319).

    Reading such an object as an empty file reports every line either side
    added there as dropped, so the merge is skipped as unreadable instead.
    """


class _TreeIndex:
    """Normalised blob contents, cached by blob SHA across merges."""

    def __init__(self, cwd: Optional[str], min_length: int):
        self._cwd = cwd
        self._min_length = min_length
        self._blobs: Dict[str, _Blob] = {}
        self._tree_key: Optional[str] = None
        self._tree_flat: Tuple[str, str] = ("", "")

    def blob(self, sha: str) -> _Blob:
        if sha not in self._blobs:
            text = _git(["cat-file", "blob", sha], cwd=self._cwd)
            if text is None:
                raise _Unreadable(sha)
            if "\0" in text[:8000]:
                self._blobs[sha] = _EMPTY_BLOB
            else:
                lines = {n for n in map(normalise, text.splitlines()) if len(n) >= self._min_length}
                self._blobs[sha] = _Blob(frozenset(lines), normalise(text), _unbullet_text(text))
        return self._blobs[sha]

    def at_path(self, commit: str, path: str) -> _Blob:
        """The blob at ``path`` in ``commit``, empty when the path is absent.

        ``ls-tree`` prints nothing and exits 0 for an absent path, so an
        absent file stays distinguishable from a tree git cannot read.
        """
        out = _git(["--literal-pathspecs", "ls-tree", "-z", commit, "--", path],
                   cwd=self._cwd)
        if out is None:
            raise _Unreadable(f"{commit}:{path}")
        for entry in out.split("\0"):
            meta, _, name = entry.partition("\t")
            fields = meta.split()
            if name == path and len(fields) == 3 and fields[1] == "blob":
                return self.blob(fields[2])
        return _EMPTY_BLOB

    def tree_flat(self, commit: str) -> Tuple[str, str]:
        """Every text blob in ``commit``'s tree, flattened, one per line.

        Returns ``(flat, flat_unbulleted)``. Only the latest tree is kept:
        consecutive lookups are for the same merge, and holding every merge's
        tree would grow without bound.
        """
        if self._tree_key != commit:
            listing = _git(["ls-tree", "-r", "-l", "-z", commit], cwd=self._cwd)
            if listing is None:
                raise _Unreadable(commit)
            flats: List[str] = []
            unbulleted_flats: List[str] = []
            for entry in listing.split("\0"):
                meta = entry.partition("\t")[0].split()
                if len(meta) < 4 or meta[1] != "blob":
                    continue
                if not meta[3].isdigit() or int(meta[3]) > _MAX_BLOB_BYTES:
                    continue
                b = self.blob(meta[2])
                flats.append(b.flat)
                unbulleted_flats.append(b.flat_unbulleted)
            self._tree_key = commit
            self._tree_flat = ("\n".join(flats), "\n".join(unbulleted_flats))
        return self._tree_flat


def has_near_twin(line: str, others: Union[Set[str], FrozenSet[str]], threshold: float) -> bool:
    """True when some line in ``others`` is a rewording of ``line``.

    Compared word by word, so a changed number or link target costs one token
    rather than a character run. ``threshold >= 1`` disables the test.
    """
    if threshold >= 1:
        return False
    words = line.split()
    matcher = difflib.SequenceMatcher(autojunk=False)
    matcher.set_seq2(words)
    for other in others:
        matcher.set_seq1(other.split())
        if (matcher.real_quick_ratio() >= threshold
                and matcher.quick_ratio() >= threshold
                and matcher.ratio() >= threshold):
            return True
    return False


def has_superset(line: str, others: Union[Set[str], FrozenSet[str]]) -> bool:
    """True when a line in ``others`` is ``line`` with one run of words inserted.

    That is, ``line`` is a prefix plus a suffix of the longer line, as when a
    list gains an item. The run must hold no negation, so "must pass" is not
    superseded by "must not pass", and a line under ``_SUPERSET_MIN_WORDS``
    words is never exempt. The caller passes only lines from another
    parent's hunk at the same place (:func:`_counterparts`).
    """
    words = line.split()
    n = len(words)
    if n < _SUPERSET_MIN_WORDS:
        return False
    for other in others:
        other_words = other.split()
        extra = len(other_words) - n
        if extra <= 0:
            continue
        # Longest shared prefix; the rest of ``line`` must then be a suffix.
        prefix = 0
        while prefix < n and words[prefix] == other_words[prefix]:
            prefix += 1
        # Any split point k <= prefix works when words[k:] ends ``other``.
        for k in range(prefix + 1):
            if other_words[k + extra:] == words[k:]:
                inserted = other_words[k:k + extra]
                if not any(_negates(w) for w in inserted):
                    return True
    return False


def _negates(word: str) -> bool:
    """True when ``word``, stripped of punctuation and markup, is a negation."""
    bare = word.strip("`*_.,;:!?()[]{}\"'").lower()
    return word in _NEGATIONS or bare in _NEGATIONS or bare.endswith("n't")


def combine_edits(old: List[str], new: List[str], other: List[str]) -> Optional[List[str]]:
    """The three-way merge, word by word, of ``old -> new`` and ``old -> other``.

    None when the two edits touch, since git then calls them a conflict.
    """
    with tempfile.TemporaryDirectory() as folder:
        paths = [os.path.join(folder, name) for name in ("new", "old", "other")]
        for path, words in zip(paths, (new, old, other)):
            with open(path, "w", encoding="utf-8") as handle:
                handle.writelines(f"{word}\n" for word in words)
        merged = _git(["merge-file", "-p", *paths])
    return None if merged is None else merged.split()


def line_edits(hunks: Sequence[Hunk]) -> Dict[int, Tuple[List[str], List[str]]]:
    """Map a base line's number to its words before and after, line for line.

    Only hunks that replace lines with as many lines are read: in any other
    hunk, which new line replaced which old one would be a guess.
    """
    return {hunk.old_start + k: (old.split(), new.split())
            for hunk in hunks if len(hunk.removed) == len(hunk.added)
            for k, (old, new) in enumerate(zip(hunk.removed, hunk.added))}


def combined_lines(own: List[Hunk], others: List[List[Hunk]], merged: List[Hunk],
                   wanted: Sequence[str]) -> List[str]:
    """The ``wanted`` lines ``own`` added whose edit the merge combined with another's.

    ``own`` are this parent's hunks, ``others`` each other parent's and
    ``merged`` the merge's, all in one file and against one merge base. A line
    is listed once for each place where the merge combined it.
    """
    in_merge = line_edits(merged)
    in_others = [line_edits(hunks) for hunks in others]
    return [" ".join(new) for n, (old, new) in line_edits(own).items()
            if " ".join(new) in wanted and n in in_merge and any(
                n in edits and combine_edits(old, new, edits[n][1]) == in_merge[n][1]
                for edits in in_others)]


def _hunks_since(base: str, commit: str, globs: List[str],
                 cwd: Optional[str]) -> Dict[str, List[Hunk]]:
    """The hunks ``commit`` added since ``base``, by path."""
    diff = _git(
        ["diff", "--no-color", "--no-ext-diff", "-U0", "-M", base, commit, "--", *globs],
        cwd=cwd,
    )
    if diff is None:
        raise _Unreadable(f"{base}..{commit}")
    return parse_added_hunks(diff)


def _exists(commit: str, path: str, cwd: Optional[str]) -> Optional[bool]:
    """Whether ``path`` is in ``commit``'s tree, or None when git fails.

    ``ls-tree`` prints nothing and exits 0 for an absent path, so a git
    failure stays distinguishable from absence and cannot arm the skip.
    """
    out = _git(["--literal-pathspecs", "ls-tree", "--name-only", "-z", commit, "--", path],
               cwd=cwd)
    if out is None:
        return None
    return path in out.split("\0")


def _moved_by_merge(parent: str, merge: str, cwd: Optional[str]) -> Optional[Set[str]]:
    """Paths of ``parent`` that ``merge`` renamed, or None when git fails.

    Uses the same rename threshold and limit as the deletion list, so a file
    the merge moved (and perhaps trimmed) is not taken for a kept deletion.
    """
    out = _git(
        ["diff", "--no-color", "--no-ext-diff", "--name-status", "-z", "-l0",
         "--diff-filter=R", f"--find-renames={_DELETION_RENAME_THRESHOLD}",
         parent, merge],
        cwd=cwd,
    )
    if out is None:
        return None
    fields = out.split("\0")
    # Each record is "R<score>", old path, new path.
    return {fields[k + 1] for k in range(0, len(fields) - 2, 3) if fields[k].startswith("R")}


def list_merges(base: str, head: str, cwd: Optional[str] = None) -> Optional[List[List[str]]]:
    """``[[merge, parent1, parent2, ...], ...]`` for merges in base..head, oldest first."""
    out = _git(["rev-list", "--reverse", "--merges", "--parents", f"{base}..{head}"], cwd=cwd)
    if out is None:
        return None
    return [line.split() for line in out.splitlines() if line.strip()]


def check_merge(
    shas: List[str],
    globs: List[str],
    ignores: List["re.Pattern[str]"],
    min_length: int,
    index: _TreeIndex,
    cwd: Optional[str] = None,
    similarity: float = _DEFAULT_SIMILARITY,
) -> Optional[List[Drop]]:
    """Return what merge ``shas[0]`` dropped from each parent, or None if unreadable."""
    try:
        return _check_merge(shas, globs, ignores, min_length, index, cwd, similarity)
    except _Unreadable:
        return None


def _check_merge(
    shas: List[str],
    globs: List[str],
    ignores: List["re.Pattern[str]"],
    min_length: int,
    index: _TreeIndex,
    cwd: Optional[str],
    similarity: float,
) -> Optional[List[Drop]]:
    """:func:`check_merge`, raising :class:`_Unreadable` on an object git cannot read."""
    merge, parents = shas[0], shas[1:]
    base_out = _git(["merge-base", "--octopus", *parents], cwd=cwd)
    if not base_out or not base_out.strip():
        return None
    base = base_out.strip()
    subject = (_git(["log", "-1", "--format=%s", merge], cwd=cwd) or "").strip()

    # Paths each parent deleted outright since the base. Rename detection
    # reports a rename as R, not D, so a renamed file is not a deletion here.
    # The threshold sits below git's default 50% on purpose: a rename edited
    # past it would read as a deletion and arm the skip below, hiding a drop,
    # while a spurious pairing only keeps the path reported. No pathspec:
    # git prunes by pathspec before pairing renames, so a rename to a name
    # outside ``globs`` would otherwise read as a deletion. ``-l0`` lifts
    # diff.renameLimit, past which git silently stops pairing renames.
    deleted_by: List[Set[str]] = []
    for parent in parents:
        names = _git(
            ["diff", "--no-color", "--no-ext-diff", "--name-only", "-z", "-l0",
             "--diff-filter=D", f"--find-renames={_DELETION_RENAME_THRESHOLD}",
             base, parent],
            cwd=cwd,
        )
        if names is None:
            return None
        deleted_by.append({n for n in names.split("\0") if n})

    # Hunks each parent added since the base, by path. A dropped line's
    # superseding version must come from another parent's hunk at the same
    # place in the base, so every parent's hunks are read before any check.
    hunks_by = [_hunks_since(base, parent, globs, cwd) for parent in parents]
    merge_hunks: Optional[Dict[str, List[Hunk]]] = None

    drops: List[Drop] = []
    resolution_cache: Dict[str, Set[str]] = {}
    for i, parent in enumerate(parents, start=1):
        moved: Optional[Set[str]] = None
        for path, own_hunks in hunks_by[i - 1].items():
            if diffscope.ignored(path, ignores):
                continue
            candidates: List[str] = []
            hunks_of: Dict[str, List[Hunk]] = {}
            for hunk in own_hunks:
                for raw in hunk.added:
                    norm = normalise(raw)
                    if len(norm) < min_length:
                        continue
                    if norm not in hunks_of:
                        candidates.append(norm)
                    hunks_of.setdefault(norm, []).append(hunk)
            if not candidates:
                continue
            if any(path in deleted for j, deleted in enumerate(deleted_by, start=1)
                   if j != i):
                # Another parent deleted this file. If the merge kept the
                # deletion (a modify/delete conflict resolved as delete), skip
                # it -- unless the merge itself moved this parent's copy.
                in_merge = _exists(merge, path, cwd)
                if in_merge is None:
                    return None
                if not in_merge:
                    if moved is None:
                        moved = _moved_by_merge(parent, merge, cwd)
                        if moved is None:
                            return None
                    if path not in moved:
                        continue
            same_file = index.at_path(merge, path)
            missing = [c for c in candidates
                       if c not in same_file.flat
                       and unbullet_line(c) not in same_file.flat_unbulleted]
            if not missing:
                continue
            anywhere, anywhere_unbulleted = index.tree_flat(merge)
            if path not in resolution_cache:
                parent_lines: Set[str] = set()
                for p in parents:
                    parent_lines.update(index.at_path(p, path).lines)
                resolution_cache[path] = same_file.lines - parent_lines
            resolution_lines = resolution_cache[path]
            hunks_by_other = [by_path.get(path, []) for j, by_path in enumerate(hunks_by, start=1)
                              if j != i]
            other_hunks = [h for hunks in hunks_by_other for h in hunks]
            removed_elsewhere: Set[str] = set()
            for j, other in enumerate(parents, start=1):
                if j != i:
                    removed_elsewhere |= _removed_on(other, base, path, index, cwd)
            missing = [c for c in missing
                       if heading_as_level_one(c) not in anywhere
                       and c not in removed_elsewhere
                       and unbullet_line(c) not in anywhere_unbulleted
                       and not has_near_twin(c, resolution_lines, similarity)
                       and not has_superset(
                           c, _counterparts(hunks_of[c], other_hunks, same_file.lines))]
            if missing:
                if merge_hunks is None:
                    merge_hunks = _hunks_since(base, merge, globs, cwd)
                combined = combined_lines(
                    own_hunks, hunks_by_other, merge_hunks.get(path, []), missing)
                # Every copy of the line this parent added must have been combined.
                missing = [c for c in missing if combined.count(c) < len(hunks_of[c])]
            if missing:
                drops.append(Drop(merge, subject, i, parent, path, missing))
    return drops


def find_drops(
    base: str,
    head: str,
    globs: List[str],
    ignores: List["re.Pattern[str]"],
    min_length: int,
    cwd: Optional[str] = None,
    similarity: float = _DEFAULT_SIMILARITY,
):
    """Return ``(drops, merges_examined, unreadable_merges)``, or None to skip."""
    merges = list_merges(base, head, cwd=cwd)
    if merges is None:
        return None
    index = _TreeIndex(cwd, min_length)
    drops: List[Drop] = []
    unreadable: List[str] = []
    for shas in merges:
        if len(shas) < 3:
            continue
        found = check_merge(shas, globs, ignores, min_length, index, cwd=cwd,
                            similarity=similarity)
        if found is None:
            unreadable.append(shas[0])
        else:
            drops.extend(found)
    return drops, len(merges), unreadable


# ── opting out ──────────────────────────────────────────────────────────────

_OK_RE = re.compile(r"^merge-drop-ok:[ \t]*([0-9a-f]{7,40})[ \t]+([^\s<].*)$", re.I | re.M)


def allowed_merges(base: str, head: str, merges: Set[str],
                   cwd: Optional[str] = None) -> Dict[str, str]:
    """Map each of ``merges`` that a commit message opts out to the reason given.

    A marker must name its merge by SHA, so it never covers another one. A
    reason that starts with ``<`` is the report's own template, not a reason.
    """
    messages = _git(["log", "--reverse", "--format=%B", f"{base}..{head}"], cwd=cwd) or ""
    return {merge: reason.strip() for sha, reason in _OK_RE.findall(messages)
            for merge in merges if merge.startswith(sha.lower())}


# ── reporting ───────────────────────────────────────────────────────────────

def _md_escape(text: str) -> str:
    return text.replace("`", "'")


def render_report(drops: List[Drop], merges_examined: int, base: str, head: str,
                  allowed: Optional[Dict[str, str]] = None) -> str:
    allowed = allowed or {}
    total = sum(len(d.lines) for d in drops)
    merges_hit = len({d.merge for d in drops})
    out = [
        "## Content dropped by merge commits",
        "",
        f"Examined {merges_examined} merge commit(s) in `{base}..{head}`.",
    ]
    if not drops:
        out.append("No merge dropped a line either side had added.")
        return "\n".join(out) + "\n"
    out += [
        f"**{merges_hit} merge(s) dropped {total} line(s)** that one side added "
        "since the merge base and that appear nowhere in the merge's tree.",
        "",
        "This is what resolving a conflict by keeping one side of a whole file "
        "looks like. Check each file below: restore what was lost, or confirm "
        "the other side deliberately superseded it.",
        "",
        "When both sides edited a line, look for this side's edit in the "
        "merge's version of it: the check could not confirm that the merge "
        "kept both edits. "
        "If the drop is meant, write `merge-drop-ok: <merge sha> <reason>` on a "
        "line of its own in the message of a later commit on the branch.",
    ]
    current = None
    for d in drops:
        if d.merge != current:
            current = d.merge
            out += ["", f"### `{d.merge[:12]}` {_md_escape(d.subject)}"]
            if d.merge in allowed:
                out += ["", f"Allowed by `merge-drop-ok`: {_md_escape(allowed[d.merge])}"]
        out += ["", f"From parent {d.parent_index} (`{d.parent[:12]}`), "
                    f"`{d.path}`: {len(d.lines)} line(s)", "", "```text"]
        for line in d.lines[:_MAX_LINES_SHOWN_PER_FILE]:
            out.append(line.replace("```", "'''"))
        if len(d.lines) > _MAX_LINES_SHOWN_PER_FILE:
            out.append(f"... and {len(d.lines) - _MAX_LINES_SHOWN_PER_FILE} more")
        out.append("```")
    return "\n".join(out) + "\n"


def _write_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)


# ── configuration ───────────────────────────────────────────────────────────

def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw not in ("true", "false"):
        print(f"::warning::{name}={raw!r} is not 'true' or 'false'; using default ({default}).")
        return default
    return raw == "true"


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        print(f"::warning::{name}={raw!r} is not an integer; using {default} instead.")
        return default
    if value < 1:
        print(f"::warning::{name}={raw!r} is below 1; using {default} instead.")
        return default
    return value


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = -1.0
    if not 0 <= value <= 1:
        print(f"::warning::{name}={raw!r} is not a number from 0 to 1; using {default} instead.")
        return default
    return value


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--base", default=os.environ.get("MERGE_DROPS_BASE_REF", ""))
    parser.add_argument("--head", default=os.environ.get("MERGE_DROPS_HEAD_REF", "") or "HEAD")
    parser.add_argument("--globs", default=os.environ.get("MERGE_DROPS_GLOBS", "") or _DEFAULT_GLOBS)
    parser.add_argument("--paths-ignore", default=os.environ.get("MERGE_DROPS_PATHS_IGNORE", ""))
    parser.add_argument("--min-length", type=int,
                        default=_env_int("MERGE_DROPS_MIN_LENGTH", _DEFAULT_MIN_LENGTH))
    parser.add_argument("--similarity", type=float,
                        default=_env_float("MERGE_DROPS_SIMILARITY", _DEFAULT_SIMILARITY))
    parser.add_argument("--fail", action=argparse.BooleanOptionalAction,
                        default=_env_flag("MERGE_DROPS_FAIL", _DEFAULT_FAIL))
    parser.add_argument("-C", dest="cwd", default=None, help="Repository to run in.")
    args = parser.parse_args(argv)

    base = args.base.strip()
    if not base or _NULL_SHA.match(base):
        print("::warning::Skipping the merge-drops check: no base ref to start the range from.")
        return 0
    globs = args.globs.split() or _DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(diffscope.split_list(args.paths_ignore))
    min_length = max(1, args.min_length)

    result = find_drops(base, args.head, globs, ignores, min_length, cwd=args.cwd,
                        similarity=args.similarity)
    if result is None:
        print(f"::warning::Skipping the merge-drops check: could not list merges in "
              f"'{base}..{args.head}' (shallow clone, or an unknown ref?). "
              f"Check out with fetch-depth: 0.")
        return 0
    drops, merges_examined, unreadable = result
    diffscope.refuse_command_names(diffscope.existing(d.path for d in drops))
    for sha in unreadable:
        print(f"::warning::Could not examine merge {sha[:12]} (no merge base found, "
              f"or a parent is missing from this clone); it was skipped.")

    allowed = allowed_merges(base, args.head, {d.merge for d in drops}, cwd=args.cwd)
    report = render_report(drops, merges_examined, base, args.head, allowed)
    print(report)
    _write_summary(report)

    drops = [d for d in drops if d.merge not in allowed]
    if not drops:
        return 0
    severity = "error" if args.fail else "warning"
    by_merge: Dict[str, List[Drop]] = {}
    for d in drops:
        by_merge.setdefault(d.merge, []).append(d)
    for merge, ds in by_merge.items():
        files = ", ".join(sorted({d.path for d in ds}))
        count = sum(len(d.lines) for d in ds)
        print(f"::{severity} title=Merge dropped content::Merge {merge[:12]} "
              f"({ds[0].subject}) dropped {count} line(s) one side added, in: {files}. "
              f"Restore them, or write 'merge-drop-ok: {merge[:12]} <reason>' in a later "
              f"commit's message. See the job summary.")
    return 1 if args.fail else 0


if __name__ == "__main__":
    sys.exit(main())
