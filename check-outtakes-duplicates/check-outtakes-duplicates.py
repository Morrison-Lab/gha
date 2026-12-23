#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a block of text that is both on a live page and in an outtakes file.

The lab's rule (Ezra, 2026-12-14; Morrison-Lab/gha#2445,
Morrison-Lab/ai-config#6722): content copied from an outtakes file back to a
live page is deleted from the outtakes file in the same pull request, and
content sent to the outtakes is deleted from the live page. Otherwise the same
block lives twice, and the next edit to one copy forks it from the other.

Two directions, both diff-scoped by default:

- text a PR adds to a live page that an outtakes file also holds
  (copied back without trimming the outtakes copy), and
- text a PR adds to an outtakes file that a live page also holds
  (sent to the outtakes without being removed).

How text is matched. Each file is cut into paragraphs at blank lines after
fenced code, HTML comments (so a disabled include) and code spans are blanked
with ``check-source-overlap``'s shielding, which this script imports rather
than copies; that check's markup stripping then drops math, tables,
shortcodes (so an enabled include), citations and div fences. In diff mode
only the added text is scored: each run of added lines inside a paragraph
(comment lines between them skipped) is compared on its own. A run (or, in
whole-tree mode, a paragraph) shorter than ``OTD_MIN_WORDS`` words is not
compared. It is flagged when one file on the other side shares at least
``OTD_MIN_RUN`` verbatim words with it, or shares at least ``OTD_DENSITY`` of
its word 6-grams and at least as many 6-grams as a run of ``OTD_MIN_RUN`` words
holds, so a reflowed or lightly edited copy still counts. Nothing shorter than
the larger of the two settings is flagged, and ``OTD_MIN_RUN`` below 6 is an
error.

Only new duplication counts in diff mode. In a changed file, a 6-gram is not
scored when that file held it at the merge base outside an opted-out
paragraph, or when it moved: at least one changed file on the same side
(ignored paths left out) held it at the base outside an opted-out paragraph
and no longer does, and no more changed files there newly hold it outside an
opted-out paragraph than lost it. Files are counted, not copies. An
opted-out paragraph covers no new copy of itself, in its own file or by
moving to another. Both sets come from shielded
paragraphs, so text inside a comment counts as neither.
Editing a word of a paragraph that is already duplicated, or reflowing it,
adds no new shared 6-gram and passes, and so does moving a paragraph between
files on one side. Copying a passage into a file that did not hold it is
scored in full unless the same change takes it off as many other files on
that side, so one file's deletion does not cover two other files' new
copies. Every added line
stays in its run, so a moved line between restored lines does not split the
run; only the 6-grams that are not new go unscored.

Opt-out: ``<!-- outtakes-duplicate-ok: reason -->`` in a paragraph (on either
side, outside a code span, closed, and on one line or across several) leaves
that paragraph out, for a duplicate kept on purpose.

Known gaps: only added lines are scored, so a change that adds no line of a
duplicate is not seen. That covers restoring a passage by deleting or moving
only the comment markers around a commented-out copy on a live page,
deleting an opt-out comment (on its own line, or inline, where the edited
line alone is too short to score), reordering paragraphs within a file when
git diffs the neighbours rather than the paragraph, and adding a second copy
to a file that already held one. A stale disabled include is not checked.
Moves are counted by 6-gram, not by passage, so a same-side edit that drops
a few 6-grams of a passage from one file can leave too few scored 6-grams in
a full copy added to another. And a diff whose added lines start and end on
the ``$$`` delimiters of two display equations is read as one equation.

Live pages are the tracked files the globs match, leaving out the outtakes and
the paths ``OTD_PATHS_IGNORE`` matches. Outtakes files are the tracked files
the globs match that ``OTD_OUTTAKES`` matches; ``OTD_PATHS_IGNORE`` never
removes them, so a caller whose shared ignore list holds ``**/outtakes/**``
still has them read.

Configuration (environment variables, set by the composite action):
  OTD_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  OTD_WHOLE_TREE    "true" => compare every live paragraph with the outtakes,
                    which counts the duplicates a corpus carries.
  OTD_GLOBS         Space-separated git pathspecs (default: '*.qmd *.md').
  OTD_PATHS_IGNORE  Comma/newline-separated glob patterns of live paths to skip.
  OTD_OUTTAKES      Comma/newline-separated glob patterns of outtakes files
                    (default: '**/outtakes/**').
  OTD_MIN_WORDS     Fewest words of compared text (default 15).
  OTD_MIN_RUN       Verbatim words that flag text (default 15).
  OTD_DENSITY       Share of 6-grams that flags text (default 0.6).
  OTD_FAIL          "false" => warn only; default "true".

Exit status: 0 when clean or skipped, 1 on a finding with fail on, 2 when the
tracked files cannot be listed or a number setting is malformed.
"""

import importlib.util
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Dict, Iterator, List, NamedTuple, Optional, Pattern, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402


def _load_overlap():
    """Import check-source-overlap's script for its shielding and n-gram helpers."""
    path = os.path.join(_HERE, os.pardir, "check-source-overlap",
                        "check_source_overlap.py")
    spec = importlib.util.spec_from_file_location("check_source_overlap", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sov = _load_overlap()
N = sov.N

DEFAULT_GLOBS = "*.qmd *.md"
DEFAULT_OUTTAKES = "**/outtakes/**"
DEFAULT_MIN_WORDS = 15
DEFAULT_MIN_RUN = 15
DEFAULT_DENSITY = 0.6
OK_RE = re.compile(r"<!--\s*outtakes-duplicate-ok:\s*(?!-->)\S.*?-->", re.S)
LIVE, OUT = "live", "outtakes"

LIVE_ADVICE = (
    "content copied back from the outtakes is deleted from the outtakes file: "
    "delete it from {other} (the whole file when nothing is left there) and "
    "remove the disabled include of a deleted file, or add "
    "<!-- outtakes-duplicate-ok: reason --> to the paragraph"
)
OUTTAKES_ADVICE = (
    "content sent to the outtakes is deleted from the live page: delete it "
    "from {other}, or add <!-- outtakes-duplicate-ok: reason --> to the "
    "paragraph"
)

Patterns = List[Pattern[str]]


class Chunk(NamedTuple):
    """Text to compare: its file, the line to report, and its words."""

    path: str
    line: int
    words: List[str]


class Finding(NamedTuple):
    """A chunk that one file on the other side also holds."""

    path: str
    line: int
    other: str
    run: int
    density: float
    outtakes_side: bool


class Report(NamedTuple):
    """What a run found and examined; ``status`` is ok, skipped or error."""

    findings: List[Finding]
    examined: int
    files: int
    status: str


OPT_MARK = "<!-- outtakes-duplicate-opt-out -->"


def shield(m: re.Match) -> str:
    """Shield a construct as check-source-overlap does, keeping spans whole.

    A code span that wraps across lines keeps a non-space mark on each
    continuation line, so it does not leave a blank line that would split
    its paragraph in two. A closed opt-out comment gets ``OPT_MARK`` on its
    first and last lines, so the one file-wide pass that shields fences,
    comments and code spans also decides which comments are opt-outs: an
    opt-out quoted in a code span or inside another comment does not count,
    a reason written in backticks still does, and a comment holding a blank
    line marks the paragraph that its closing line joins.
    """
    if m.group("tick"):
        return "`_`" + ("\n" + sov.KEEP) * m.group(0).count("\n")
    if m.group("fence") or not OK_RE.fullmatch(m.group(0)):
        return sov.shield_construct(m)
    lines = [sov.KEEP if line.strip() else ""
             for line in m.group(0).split("\n")]
    lines[0] = lines[-1] = OPT_MARK
    return "\n".join(lines)


def paragraphs(raw: List[str], opted_in: bool = False
               ) -> Iterator[Tuple[List[int], List[str]]]:
    """Yield (line numbers, shielded lines) for each paragraph of ``raw``.

    Fenced code, HTML comments and code spans are shielded the way
    check-source-overlap shields them, so a comment keeps its paragraph whole
    and a fence splits it. A paragraph holding a line that ``shield`` marked
    as part of a closed opt-out comment, outside a code span (either may run
    across lines), is left out unless ``opted_in`` is set.
    """
    joined = "\n".join(raw)
    shielded = sov.CONSTRUCT.sub(shield, joined).split("\n")
    block: List[int] = []
    for number in range(1, len(shielded) + 2):
        text = shielded[number - 1] if number <= len(shielded) else ""
        if text.strip():
            block.append(number)
            continue
        if not block:
            continue
        if opted_in or not any(OPT_MARK in shielded[n - 1] for n in block):
            yield block, [shielded[n - 1] for n in block]
        block = []


def words_of(lines: List[str]) -> List[str]:
    """Normalized words of shielded lines, with markup stripped."""
    text = "\n".join(lines)
    stripped = sov.strip_markup(text)
    return sov.normalize_words(stripped)


def runs_of(numbers: List[int], keep: Set[int]) -> Iterator[List[int]]:
    """Each maximal run of the lines in ``numbers`` that ``keep`` holds.

    Args:
        numbers: The line numbers to walk, in order. Adjacent entries count
            as consecutive, so a caller that leaves out comment lines keeps
            the text on either side of a comment in one run.
        keep: The line numbers that belong in a run.

    Yields:
        Each maximal run of line numbers.
    """
    run: List[int] = []
    for n in numbers:
        if n in keep:
            run.append(n)
            continue
        if run:
            yield run
        run = []
    if run:
        yield run


OVERLAP_MARK = "<!-- overlap-ok -->"


def is_content(line: str) -> bool:
    """Whether a shielded line holds text, not only a blanked comment.

    ``check-source-overlap`` writes its opt-out marker onto the first and
    last line of an ``overlap-ok`` comment, and ``shield`` writes
    ``OPT_MARK`` onto an opt-out comment's, so neither marker is text.
    """
    rest = (line.replace(sov.KEEP, "").replace(OVERLAP_MARK, "")
            .replace(OPT_MARK, ""))
    return bool(rest.strip())


def file_chunks(rel: str, keep: Optional[Set[int]], min_words: int,
                raw: Optional[List[str]] = None,
                opted_in: bool = False) -> List[Chunk]:
    """Chunks of one file.

    Args:
        rel: The file's path, reported in each chunk.
        keep: The added line numbers, or None for whole paragraphs.
        min_words: Fewest words a chunk holds.
        raw: The file's lines; read from ``rel`` when None.
        opted_in: Keep the paragraphs that carry the opt-out comment.

    Returns:
        Whole paragraphs when ``keep`` is None, else each run of added
        lines inside a paragraph, comment lines between them skipped.
    """
    if raw is None:
        raw = diffscope.read_lines(rel)
    if raw is None:
        return []
    out = []
    for numbers, lines in paragraphs(raw, opted_in):
        text_of = dict(zip(numbers, lines))
        if keep is None:
            groups = [numbers]
        else:
            content = [n for n in numbers if is_content(text_of[n])]
            groups = list(runs_of(content, keep))
        for group in groups:
            group_lines = [text_of[n] for n in group]
            words = words_of(group_lines)
            if len(words) >= min_words:
                out.append(Chunk(rel, group[0], words))
    return out


def grams(words: List[str]) -> Iterator[Tuple[str, ...]]:
    """Every run of N consecutive words."""
    for k in range(len(words) - N + 1):
        yield tuple(words[k:k + N])


def build_index(files: List[str]) -> Tuple[Dict[int, List[int]], List[str]]:
    """Map each hashed 6-gram to the ids of the files that hold it.

    Whole paragraphs of every length are indexed, so a long added chunk still
    matches a short outtakes paragraph. ``hash`` of a tuple of strings is
    salted per process, so the index is built and used in one run only.
    """
    index: Dict[int, List[int]] = {}
    names: List[str] = []
    for rel in files:
        chunks = file_chunks(rel, None, N)
        if not chunks:
            continue
        sid = len(names)
        names.append(rel)
        for chunk in chunks:
            for gram in grams(chunk.words):
                if not sov.wordy(gram):
                    continue
                holders = index.setdefault(hash(gram), [])
                if not holders or holders[-1] != sid:
                    holders.append(sid)
    return index, names


def best_match(words: List[str], index: Dict[int, List[int]], min_run: int,
               density: float, old: Set[int]) -> Tuple[bool, int, float, int]:
    """Score ``words`` against the file that matches them best.

    Each file is scored alone, so 6-grams from two files never add up to a
    block that neither holds. Only files that share a 6-gram are scored. A
    6-gram in ``old`` was already on this side before the change, so it
    makes no new duplicate and is not counted.

    Args:
        words: The chunk's normalized words.
        index: Hashed 6-gram to the ids of the files that hold it.
        min_run: Verbatim words that flag the chunk.
        density: Share of the chunk's 6-grams that flags it.
        old: Hashed 6-grams this side held at the base.

    Returns:
        (flagged, run, density, file id) for the best file, or
        (False, 0, 0.0, -1) when none shares a new 6-gram.
    """
    hits: Dict[int, List[int]] = defaultdict(list)
    total = 0
    for k, gram in enumerate(grams(words)):
        total += 1
        key = hash(gram)
        if key in old:
            continue
        for sid in index.get(key, ()):
            hits[sid].append(k)
    min_hits = max(1, min_run - N + 1)
    best = (False, 0, 0.0, -1)
    for sid, positions in hits.items():
        run = sov.longest_run(positions)
        share = len(positions) / max(1, total)
        enough = len(positions) >= min_hits
        flagged = run >= min_run or (share >= density and enough)
        if (flagged, run, share) > best[:3]:
            best = (flagged, run, share, sid)
    return best


def compare(chunks: List[Chunk], files: List[str], min_run: int,
            density: float, outtakes_side: bool,
            old: Dict[str, Set[int]]) -> List[Finding]:
    """Findings for each chunk that one file of ``files`` duplicates.

    Args:
        chunks: The chunks of one side.
        files: The files of the other side.
        min_run: Verbatim words that flag a chunk.
        density: Share of a chunk's 6-grams that flags it.
        outtakes_side: Whether ``chunks`` come from the outtakes.
        old: For each chunk's file, the hashed 6-grams not scored there.

    Returns:
        One finding per flagged chunk.
    """
    if not chunks:
        return []
    index, names = build_index(files)
    found = []
    for chunk in chunks:
        skip = old.get(chunk.path, set())
        hit, run, share, sid = best_match(chunk.words, index, min_run, density,
                                          skip)
        if not hit:
            continue
        other = names[sid]
        found.append(Finding(chunk.path, chunk.line, other, run, share,
                             outtakes_side))
    return found


def paragraph_grams(rel: str, raw: Optional[List[str]] = None,
                    opted_in: bool = True) -> Set[int]:
    """Hashed 6-grams in the paragraphs of one file, shielded as for scoring.

    Args:
        rel: The file's path.
        raw: The file's lines; read from ``rel`` when None.
        opted_in: Include the paragraphs that carry the opt-out comment. They
            are included only in a file's current text when counting its
            losses, so adding the opt-out to a paragraph does not count as
            moving its text away.

    Returns:
        The hash of each 6-gram of each paragraph; none for a missing file.
    """
    held: Set[int] = set()
    for chunk in file_chunks(rel, None, N, raw, opted_in=opted_in):
        held.update(hash(gram) for gram in grams(chunk.words))
    return held


def base_grams(base: str, rel: str) -> Set[int]:
    """Hashed 6-grams in the base version of one file, opt-outs left out.

    Args:
        base: The merge-base commit.
        rel: A file the diff touches.

    Returns:
        The 6-grams of ``rel`` at ``base``, shielded as for scoring and
        without the opted-out paragraphs; empty when the base lacks the
        file. Leaving those paragraphs out means an opted-out paragraph
        does not cover a new, un-opted copy of itself, in the same file or
        through a move.
    """
    text = diffscope.run_git(["show", f"{base}:{rel}"])
    if text is None:
        return set()
    return paragraph_grams(rel, text.splitlines(), opted_in=False)


def moved_grams(bases: Dict[str, Set[int]]) -> Set[int]:
    """Hashed 6-grams that moved between the changed files of one side.

    A 6-gram moved when at least one changed file no longer holds it and
    no more changed files newly hold it than lost it, so one file's
    deletion covers one other file's new copy and not two. Files are
    counted, not copies, so two copies added to one file count once.
    Losses and gains are both taken from text outside opted-out
    paragraphs: deleting an opted-out copy covers nothing, a file that
    held only an opted-out copy and adds an un-opted one gains it, and
    adding an opt-out to a paragraph loses nothing, because the loss is
    measured against all of the file's current paragraphs.

    Args:
        bases: Each changed file of the side, with its 6-grams at the base
            outside opted-out paragraphs, as ``base_grams`` returns them.

    Returns:
        The 6-grams some changed file lost and no more files newly hold.
    """
    lost: Counter = Counter()
    gained: Counter = Counter()
    for rel, scored in bases.items():
        now = paragraph_grams(rel)
        now_scored = paragraph_grams(rel, opted_in=False)
        lost.update(scored - now)
        gained.update(now_scored - scored)
    return {gram for gram, count in lost.items() if gained[gram] <= count}


def side_of(rel: str, ignores: Patterns, outtakes: Patterns) -> Optional[str]:
    """``OUT`` for an outtakes file, ``LIVE`` for a live page, None when ignored."""
    if diffscope.ignored(rel, outtakes):
        return OUT
    if diffscope.ignored(rel, ignores):
        return None
    return LIVE


def file_diffs(diff: str) -> Iterator[Tuple[str, str]]:
    """Yield (path, text) for each file section of a ``git diff``."""
    sections = re.split(r"(?m)^(?=diff --git )", diff)
    for section in sections:
        new = re.search(r"(?m)^\+\+\+ (.*)$", section)
        old = re.search(r"(?m)^--- (.*)$", section)
        target = new.group(1) if new else ""
        if not new or target.rstrip("\t") == "/dev/null":
            target = old.group(1) if old else ""
        target = diffscope.unquote_git_path(target.rstrip("\t"))
        if target[:2] in ("a/", "b/"):
            target = target[2:]
        if target and target != "/dev/null":
            yield target, section


Added = Tuple[Dict[str, Tuple[str, Set[int]]], Dict[str, Set[int]]]


def added_lines(base_ref: str, globs: List[str], ignores: Patterns,
                outtakes: Patterns) -> Optional[Added]:
    """Added lines since the merge base, and the 6-grams not scored per file.

    Args:
        base_ref: The ref to diff against.
        globs: Git pathspecs of the files to read.
        ignores: Live paths to skip.
        outtakes: Paths of outtakes files.

    Returns:
        ``({path: (side, added line numbers)}, {path: old 6-grams})``, or
        None when the base cannot be diffed. A file's old 6-grams, which are
        not scored, are those it held at the base and those that the
        changed files on its side moved between them (``moved_grams``). Both
        are taken from shielded paragraphs, so a comment's text counts as
        neither.
    """
    base_out = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    base = base_out.strip() if base_out else ""
    if not base:
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              "--no-renames", base, "--", *globs])
    if diff is None:
        return None
    by_side: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    for rel, section in file_diffs(diff):
        side = side_of(rel, ignores, outtakes)
        if side is not None:
            by_side[side].append((rel, section))
    kept: Dict[str, Tuple[str, Set[int]]] = {}
    old: Dict[str, Set[int]] = {}
    for side, entries in by_side.items():
        sections = "".join(section for _, section in entries)
        added, _deleted = diffscope.parse_diff(sections)
        bases = {rel: base_grams(base, rel) for rel, _section in entries}
        moved = moved_grams(bases)
        for rel, numbered in added.items():
            keep = {n for n, text in numbered.items() if text.strip()}
            if not keep:
                continue
            kept[rel] = (side, keep)
            old[rel] = bases.get(rel, set()) | moved
    return kept, old


def run_check(base_ref: str, globs: List[str], ignores: Patterns,
              outtakes: Patterns, whole_tree: bool, min_words: int,
              min_run: int, density: float) -> Report:
    """Compare added (or, whole-tree, all live) text with the other side.

    Args:
        base_ref: The ref to diff against; empty skips a diff-mode run.
        globs: Git pathspecs of the files to read.
        ignores: Live paths to skip.
        outtakes: Paths of outtakes files.
        whole_tree: Compare every live paragraph instead of added lines.
        min_words: Fewest words of compared text.
        min_run: Verbatim words that flag text.
        density: Share of 6-grams that flags text.

    Returns:
        A report whose status is ok, skipped (no diffable base) or error
        (the tracked files could not be listed).
    """
    tracked = diffscope.git_paths(["ls-files", "--", *globs])
    if tracked is None:
        return Report([], 0, 0, "error")
    sides = {p: side_of(p, ignores, outtakes) for p in tracked if p}
    out_files = [p for p, side in sides.items() if side == OUT]
    live_files = [p for p, side in sides.items() if side == LIVE]

    wanted: Dict[str, Tuple[str, Optional[Set[int]]]] = {}
    old: Dict[str, Set[int]] = {}
    if whole_tree:
        wanted = {p: (LIVE, None) for p in live_files}
    elif not base_ref:
        return Report([], 0, 0, "skipped")
    else:
        found = added_lines(base_ref, globs, ignores, outtakes)
        if found is None:
            return Report([], 0, 0, "skipped")
        kept, old = found
        wanted = dict(kept)

    live_chunks: List[Chunk] = []
    out_chunks: List[Chunk] = []
    for rel in sorted(wanted):
        side, keep = wanted[rel]
        chunks = file_chunks(rel, keep, min_words)
        target = out_chunks if side == OUT else live_chunks
        target.extend(chunks)
    findings = compare(live_chunks, out_files, min_run, density, False, old)
    findings += compare(out_chunks, live_files, min_run, density, True, old)
    examined = len(live_chunks) + len(out_chunks)
    return Report(findings, examined, len(wanted), "ok")


def format_message(f: Finding) -> str:
    """The annotation text for a finding."""
    where = "live page" if f.outtakes_side else "outtakes file"
    template = OUTTAKES_ADVICE if f.outtakes_side else LIVE_ADVICE
    advice = template.format(other=f.other)
    return (f"This text is also in the {where} {f.other} ({f.run} verbatim "
            f"words, {f.density:.0%} of its {N}-word sequences shared). "
            f"Fix: {advice}")


def env_number(name: str, default, kind):
    """A number setting, or exit 2 with an error when it does not parse."""
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        return kind(value)
    except ValueError:
        print(f"::error::{name}={value!r} is not a {kind.__name__}")
        sys.exit(2)


def env_patterns(name: str, default: str) -> Patterns:
    """Compiled glob patterns from a comma/newline-separated setting."""
    value = os.environ.get(name, "") or default
    patterns = diffscope.split_list(value)
    return diffscope.compile_ignores(patterns)


def main() -> int:
    """Run the check from the environment and print annotations."""
    base_ref = os.environ.get("OTD_BASE_REF", "").strip()
    globs_value = os.environ.get("OTD_GLOBS", DEFAULT_GLOBS)
    globs = globs_value.split() or DEFAULT_GLOBS.split()
    ignores = env_patterns("OTD_PATHS_IGNORE", "")
    outtakes = env_patterns("OTD_OUTTAKES", DEFAULT_OUTTAKES)
    fail = diffscope.env_flag("OTD_FAIL", True)
    whole_tree = diffscope.env_flag("OTD_WHOLE_TREE", False)
    min_words = env_number("OTD_MIN_WORDS", DEFAULT_MIN_WORDS, int)
    min_run = env_number("OTD_MIN_RUN", DEFAULT_MIN_RUN, int)
    density = env_number("OTD_DENSITY", DEFAULT_DENSITY, float)
    if min_run < N:
        print(f"::error::OTD_MIN_RUN={min_run} is below {N}, the length of "
              f"the word sequences the check matches")
        return 2

    report = run_check(base_ref, globs, ignores, outtakes, whole_tree,
                       min_words, min_run, density)

    if report.status == "error":
        print("::error::check-outtakes-duplicates could not list the tracked "
              "files (git ls-files failed), so nothing was checked.")
        return 2
    if report.status == "skipped":
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else "::notice::"
        print(f"{level}Skipping the outtakes-duplicates check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every duplicate the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.examined} block(s) of text across {report.files} "
          f"file(s) (scope: {scope}).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        message = format_message(f)
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{message}")
    if not report.findings:
        print("No examined text is both on a live page and in an outtakes file.")
        return 0
    files = len({f.path for f in report.findings})
    others = len({f.other for f in report.findings})
    print(f"\n{len(report.findings)} block(s) in {files} file(s) duplicate "
          f"text in {others} other file(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
