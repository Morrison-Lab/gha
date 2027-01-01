#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a page that a pull request adds to when the page has grown too long.

A long Quarto page is slow: MathJax typesets every formula in the browser, so
a page with a thousand formulas takes many seconds to finish rendering, and
a very tall page shrinks the scroll bar to its smallest length, which makes
the bar useless for finding a place (Ezra, 2026-10-31). The lab's rule is to
split such a page into several pages (psw ``chapters/teaching.qmd``, "Split a
page before it grows too long").

The goal is that a page loads and finishes rendering its math in under 5
seconds, and that its scroll bar is not at its smallest length. The check runs
without a browser, so it measures two proxies of the *expanded* page, which is
the page's own text with every ``{{< include >}}`` shortcode replaced by the
file it names. Quarto reads a path in an included file from the page's folder,
so the check does too (gha#3429). For each page that the diff adds to and the
check measures, the log lists the includes that name no file, since their text
is not counted:

- ``CPL_MAX_MATH`` (default 600): math expressions, display and inline. About
  8 ms each puts 600 expressions near the 5-second goal on a mid-range laptop.
- ``CPL_MAX_LINES`` (default 5000): source lines, a coarse proxy for rendered
  height. Semantic line breaks put one sentence on a line, so a line is
  roughly one rendered line to three. A line that defines a TeX macro shows
  nothing on the page, so it does not count: the shared macros file alone has
  about 2,000 of them, and every page of a notes site includes it.

A third limit is about reading rather than loading, and is off until a caller
sets it:

- ``CPL_MAX_WORDS`` (default 0, no limit): words of prose. A long page of plain
  text renders quickly, yet it is hard to search and to read (gha#3356).

The first two are estimates to be tuned against measured render times.
The decision and its calibration are recorded in
``website/reference/check-page-length.qmd``.

What is flagged: a page (a ``.qmd`` file with a ``title:``) whose expanded text
passes a limit, when the diff adds a line to the page or to a file it
includes. The finding sits on the first added line. A moved line, and a line
whose only change is to its spelling or its inline links, does not count as
added (``diffscope.DeletedTexts``), so repointing links on a long page is not
flagged. Nor does an include line whose only change is to the folder of a file
that moved, since the page includes the same file as before (gha#2624). Nor
does an include line whose path is only written differently, such as with a
leading ``/``, and still names the same file (gha#2685). Nor does a line that
holds only an HTML comment, or one whose only change is a comment at its end,
since a comment shows nothing (gha#2746).

What is not flagged: a page the diff did not touch, and a page carrying
``<!-- check-page-length: allow -->`` anywhere in its own file.

Design notes, in the model of ``check-heading-levels``:

- **Diff-scoped by default.** Existing long pages are not reflagged until an
  edit adds to them; nothing is swept.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CPL_WHOLE_TREE=true`` scans
  every page, to measure a corpus.
- **Fails by default** (``CPL_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CPL_BASE_REF      Git ref/SHA to diff against.
  CPL_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CPL_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CPL_FAIL          "true" => exit 1 on a finding; default "true" (set "false" to warn only).
  CPL_WHOLE_TREE    "true" => scan every tracked matching page in full.
  CPL_MAX_MATH      Math-expression limit (default 600).
  CPL_MAX_LINES     Source-line limit (default 5000).
  CPL_MAX_WORDS     Word limit (default 0, which sets no limit).
"""

import os
import re
import sys
from collections import Counter
from typing import (Callable, Collection, Dict, Iterator, List, NamedTuple, Optional,
                    Set, Tuple)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
from includes import include_folders  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
DEFAULT_MAX_MATH = 600
DEFAULT_MAX_LINES = 5000
DEFAULT_MAX_WORDS = 0
ALLOW_MARKER = "check-page-length: allow"

INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\S+?)\s*>\}\}")
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DISPLAY_RE = re.compile(r"\$\$.+?\$\$", re.DOTALL)
INLINE_RE = re.compile(r"(?<![\\$])\$(?!\$)[^$\n]+?(?<!\\)\$")
# A line of a block quote, or the first line of a definition.
QUOTED_RE = re.compile(r"^\s*(?:[-*+]\s+)*(?:>|[:~]\s)")
TITLE_RE = re.compile(r"^title:", re.MULTILINE)
# A line that starts by defining a TeX macro, which shows nothing on the page.
MACRO_DEF_RE = re.compile(
    r"\s*\\(?:(?:new|renew|provide)command|DeclareMathOperator|g?def|let)(?![A-Za-z])")

# What a page's text holds that a reader does not read as words: the front
# matter, link targets, attribute blocks and shortcodes, tags, addresses, and
# citations.
FRONT_MATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
NOT_PROSE_RES = (
    re.compile(r"(?<=\])\([^)\s]*\)"),
    re.compile(r"\{[^{}\n]*\}"),
    re.compile(r"</?[A-Za-z][^>\n]*>|https?://\S+"),
    re.compile(r"-?@[\w:.-]+"),
)
WORD_RE = re.compile(r"[^\W\d_][\w'\u2019-]*")


class Finding(NamedTuple):
    line: int
    kind: str
    count: int
    limit: int
    math: int
    lines: int
    words: int = 0


def read_text(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def is_page(text: str) -> bool:
    """A page has a ``title:`` in its front matter; anything else is an include."""
    if not text.startswith("---"):
        return False
    end = text.find("\n---", 3)
    return end > 0 and bool(TITLE_RE.search(text[:end]))


def include_paths(target: str, current: str, root: str,
                  page: Optional[str] = None) -> Iterator[str]:
    """Each path that an include in ``current`` may name, the likeliest first.

    Quarto reads a target that starts with ``/`` from the project root, and
    ``os.path.join`` would read it from the filesystem root (gha#2402). It reads
    any other target from the folder of ``page``, the page being expanded.
    """
    folders = ((root,) if target.startswith("/")
               else include_folders(current, root, page))
    for folder in folders:
        yield os.path.normpath(os.path.join(folder, target.lstrip("/")))


def resolve_include(target: str, current: str, root: str,
                    gone: Collection[str] = (),
                    page: Optional[str] = None) -> Optional[str]:
    """The first file there is among ``include_paths``.

    None when the target would have read a file in ``gone`` (repository paths
    of deleted files) before any that is still there.
    """
    for cand in include_paths(target, current, root, page):
        if os.path.isfile(cand):
            return cand
        if gone and _repo_path(cand, root) in gone:
            return None
    return None


def expand(path: str, root: str, seen: Tuple[str, ...] = (),
           page: Optional[str] = None,
           missing: Optional[Set[Tuple[str, str]]] = None) -> Tuple[str, Set[str]]:
    """The page's text with includes inlined, and every file it read.

    ``page`` is the page that ``path`` is part of, and is ``path`` itself when
    not given. ``missing``, when given, collects (file, target) for each
    include that names no file.
    """
    page = path if page is None else page
    real = os.path.realpath(path)
    files = {os.path.normpath(path)}
    text = read_text(path)
    if text is None or real in seen:
        return "", files
    out: List[str] = []
    pos = 0
    for m in INCLUDE_RE.finditer(text):
        out.append(text[pos:m.start()])
        target = resolve_include(m.group(1), path, root, page=page)
        if target:
            sub, sub_files = expand(target, root, seen + (real,), page, missing)
            out.append(sub)
            files |= sub_files
        elif missing is not None:
            missing.add((os.path.normpath(path), m.group(1)))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), files


Fence = Optional[Tuple[str, int]]


def read_fence(line: str, fence: Fence) -> Tuple[bool, Fence]:
    """Whether ``line`` belongs to a fenced block, and the fence open after it."""
    m = FENCE_RE.match(line)
    if fence is not None:
        closes = (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                  and not m.group(2).strip())
        return True, None if closes else fence
    if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
        return True, (m.group(1)[0], len(m.group(1)))
    return False, None


def strip_code(text: str) -> str:
    """Drop fenced code blocks and HTML comments, which hold no math."""
    kept: List[str] = []
    fence: Fence = None
    for line in text.split("\n"):
        in_code, fence = read_fence(line, fence)
        if not in_code:
            kept.append(line)
    return mdmask.replace_comments("\n".join(kept))


def comment_closes(lines: List[str], start: int) -> bool:
    """Whether the comment left open at the end of ``lines[start]`` closes.

    Pandoc prints an opener that never closes as text. It reads a block quote
    and a definition on their own, so there a blank line comes too late as well.
    """
    first = start
    while first and lines[first - 1].strip():
        first -= 1
    own_text = any(QUOTED_RE.match(line) for line in lines[first:start + 1])
    for line in lines[start + 1:]:
        if "-->" in line:
            return True
        if own_text and not line.strip():
            return False
    return False


def shown_lines(text: str) -> List[str]:
    """The lines of ``text`` with HTML comments blanked, and code kept as it is."""
    lines = text.split("\n")
    shown: List[str] = []
    fence: Fence = None
    in_comment = False
    for i, line in enumerate(lines):
        if not in_comment:
            in_code, fence = read_fence(line, fence)
            if in_code:
                shown.append(line)
                continue
        masked, still_open = mdmask.mask_markdown_line(line, in_comment, "\0")
        if still_open and (not in_comment or "-->" in line):
            if not comment_closes(lines, i):
                masked, still_open = line, False
        in_comment = still_open
        # mask_markdown_line filled the code spans; put their text back.
        shown.append("".join(old if new == "\0" else new
                             for old, new in zip(line, masked)))
    return shown


def count_math(text: str) -> int:
    """Display and inline math expressions outside code and comments."""
    bare = mdmask.CODE_SPAN_RE.sub("", strip_code(text))
    display = len(DISPLAY_RE.findall(bare))
    rest = DISPLAY_RE.sub("", bare)
    return display + len(INLINE_RE.findall(rest))


def count_lines(text: str) -> int:
    """Source lines, leaving out macro definitions outside code blocks."""
    count = 0
    fence: Fence = None
    for line in text.splitlines():
        in_code, fence = read_fence(line, fence)
        if in_code or not MACRO_DEF_RE.match(line):
            count += 1
    return count


def count_words(text: str) -> int:
    """Words a reader reads as prose: no code, math, markup, or comments."""
    shown = "\n".join(line for line in FRONT_MATTER_RE.sub("", text).split("\n")
                      if not MACRO_DEF_RE.match(line))
    prose = mdmask.CODE_SPAN_RE.sub(" ", strip_code(shown))
    for pattern in (DISPLAY_RE, INLINE_RE, *NOT_PROSE_RES):
        prose = pattern.sub(" ", prose)
    return len(WORD_RE.findall(prose))


def measure(text: str) -> Tuple[int, int]:
    """(math expressions, source lines) of an expanded page."""
    return count_math(text), count_lines(text)


def over_limit(math: int, lines: int, max_math: int, max_lines: int,
               words: int = 0, max_words: int = DEFAULT_MAX_WORDS
               ) -> Optional[Tuple[str, int, int]]:
    """The first limit passed, as (kind, count, limit), or None.

    A ``max_words`` of 0 sets no word limit.
    """
    if math > max_math:
        return "math", math, max_math
    if lines > max_lines:
        return "lines", lines, max_lines
    if 0 < max_words < words:
        return "words", words, max_words
    return None


SPLIT_FIX = ("Fix: split the page into several pages, each a coherent topic; "
             "keep the old section ids as stubs that link to the new pages")


def format_message(f: Finding) -> str:
    if f.kind == "words":
        return (f"This page now has {f.words} words of prose once its includes "
                f"are expanded, over the limit of {f.limit}, so it is hard to "
                f"search and to read. {SPLIT_FIX}")
    what = ("math expressions" if f.kind == "math" else "source lines")
    return (f"This page now has {f.math} math expressions and {f.lines} "
            f"source lines once its includes are expanded, over the limit of "
            f"{f.limit} {what}, so it may take longer than 5 seconds to finish "
            f"rendering its math or shrink the scroll bar to its smallest "
            f"length. {SPLIT_FIX}")


def include_names(text: str) -> str:
    """``text`` with each include's folder dropped, leaving the file name."""
    return INCLUDE_RE.sub(
        lambda m: f"{{{{< include {os.path.basename(m.group(1))} >}}}}", text)


def follows_moved_file(text: str, deleted: Set[str], path: str, root: str) -> bool:
    """Whether ``text`` only repoints an include at a file that moved.

    A deleted line must match it in all but the include's folder, and the file
    that line named must be gone. If the old file is still there, the new path
    names a different file, which may be longer.
    """
    if not INCLUDE_RE.search(text):
        return False
    names = include_names(text)
    return any(include_names(old) == names
               and not any(resolve_include(m.group(1), path, root)
                           for m in INCLUDE_RE.finditer(old))
               for old in deleted)


def only_file_named(target: str, path: str, root: str,
                    gone: Collection[str] = ()) -> Optional[str]:
    """The file that an include in ``path`` names, or None when unsure.

    A page reads the include from its own folder. The page that includes any
    other file is not known here, so there a target counts only when a single
    file, and no deleted one, is at the paths it may name. The folder's symlinks
    are resolved, as ``include_identity`` needs.
    """
    if is_page(read_text(os.path.join(root, path)) or ""):
        found = resolve_include(target, path, root, gone)
        names = {found} if found else set()
    else:
        paths = list(include_paths(target, path, root))
        if any(_repo_path(cand, root) in gone for cand in paths):
            return None
        names = {cand for cand in paths if os.path.isfile(cand)}
    real = {os.path.join(os.path.realpath(folder), name)
            for folder, name in map(os.path.split, names)}
    return real.pop() if len(real) == 1 else None


def include_identity(text: str, path: str, root: str,
                     gone: Collection[str] = ()) -> Optional[str]:
    """``text`` with each include's path replaced by the file it names.

    None when ``text`` has no include, or when one names no file or may name
    more than one (``only_file_named``). ``path`` is the file holding ``text``,
    and ``gone`` lists the files the diff deleted: an include that would have
    read one of them named that file, not the one it finds now. The folder's
    symlinks are resolved, since the notes sites reach their own files through
    one, but a symlinked file keeps its own name, because its includes are
    looked up beside the link.
    """
    if not INCLUDE_RE.search(text):
        return None
    out: List[str] = []
    pos = 0
    for m in INCLUDE_RE.finditer(text):
        found = only_file_named(m.group(1), path, root, gone)
        if found is None:
            return None
        out += [text[pos:m.start(1)], found]
        pos = m.end(1)
    return "".join(out) + text[pos:]


def respelled_includes(lines: Dict[int, str], old_path: str, new_path: str,
                       old_lines: List[str], root: str,
                       gone: Collection[str] = ()) -> Set[int]:
    """The added lines of one file that only write an include's path another way.

    Each one uses up a line the diff deleted from the same file that includes
    the same file, so including a file once more still counts as added. A line
    moved word for word uses up its own deletion first.
    """
    left = Counter(include_identity(old, old_path, root, gone) for old in old_lines)
    del left[None]
    moved = Counter(old_lines)
    rest: List[Tuple[int, str]] = []
    for n, text in sorted(lines.items()):
        identity = include_identity(text, new_path, root)
        if identity is None:
            continue
        if moved[text] > 0:
            moved[text] -= 1
            left[identity] -= 1
        else:
            rest.append((n, identity))
    found: Set[int] = set()
    for n, identity in rest:
        if left[identity] > 0:
            left[identity] -= 1
            found.add(n)
    return found


def comment_only_changes(lines: Dict[int, str], path: str, deleted: Set[str],
                         root: str, before: str) -> Set[int]:
    """The added lines of one file that add only an HTML comment.

    Such a line shows nothing, or shows what a deleted line held. ``before`` is
    the file's text at the base. When a line that the diff did not add shows
    now and did not then, a changed comment delimiter uncovered it, so no line
    of the file is excused.
    """
    shown = shown_lines(read_text(os.path.join(root, path)) or "")
    trimmed = diffscope.DeletedTexts(old.rstrip() for old in deleted)
    found: Set[int] = set()
    for n, text in lines.items():
        left = shown[n - 1] if n <= len(shown) else text
        if not left.strip() or left.rstrip() in trimmed:
            found.add(n)
    if not found:
        return found
    kept = Counter(text.strip() for n, text in enumerate(shown, 1)
                   if n not in lines and text.strip())
    uncovered = kept - Counter(text.strip() for text in shown_lines(before))
    return set() if uncovered else found


def parse_diff(diff: str, root: str = ".", gone: Collection[str] = (),
               read_base: Callable[[str], Optional[str]] = lambda path: None
               ) -> Dict[str, List[int]]:
    """``{path: [added line numbers]}`` of non-blank added lines.

    A line whose text the diff also deleted (a moved line, a spelling-only
    fix, or a line whose only change is to its inline links) adds nothing to
    the page, so it is left out: a link repoint does not lengthen a page. An
    include line that only follows a moved file is left out too (gha#2624), and
    so is one that names the same file by another path (gha#2685). So is a line
    that adds only an HTML comment (gha#2746). ``gone`` lists the files the diff
    deleted, and ``read_base`` gives a file's text at the base.
    """
    added, deleted = diffscope.parse_diff(diff)
    excused: Dict[str, Set[int]] = {}
    for old, new, texts in diffscope.deleted_by_file(diff):
        if new is None:
            continue
        before = (read_base(old) or "") if old is not None else ""
        excused[new] = comment_only_changes(added[new], new, deleted, root, before)
        if old is not None:
            excused[new] |= respelled_includes(added[new], old, new, texts, root, gone)
    return {path: [n for n, text in sorted(lines.items())
                   if text.strip() and text not in deleted
                   and n not in excused.get(path, ())
                   and not follows_moved_file(text, deleted, path, root)]
            for path, lines in added.items()}


def _env_int(name: str, default: int) -> int:
    """A limit from the environment; stop on text that is not a whole number.

    Falling back to the default would turn a mistyped word limit off unseen.
    """
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw or default)
    except ValueError:
        sys.exit(f"::error::{name} must be a whole number, not {raw!r}.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    pages: int
    skipped: bool
    missing: Collection[Tuple[str, str]] = ()


def _repo_path(path: str, root: str) -> str:
    """``path`` as git names it: relative to ``root``, with symlinks resolved.

    The notes sites reach their own subfiles as ``/<site>/_subfiles/...``
    through a symlink named after the site that points at the root.
    """
    return os.path.relpath(os.path.realpath(path), os.path.realpath(root))


def scan_page(path: str, root: str, touched: Optional[Dict[str, List[int]]],
              max_math: int, max_lines: int,
              max_words: int = DEFAULT_MAX_WORDS,
              missing: Optional[Set[Tuple[str, str]]] = None) -> Optional[Finding]:
    """A finding for ``path`` if it is over a limit and the diff touched it.

    ``touched`` maps a file to its added lines; None means scan regardless
    (whole-tree), reporting on line 1. ``missing``, when given, collects the
    includes of a scanned page that name no file, as in ``expand``.
    """
    unread: Set[Tuple[str, str]] = set()
    text, files = expand(path, root, missing=unread)
    if not text or ALLOW_MARKER in (read_text(path) or ""):
        return None
    line = 1
    if touched is not None:
        own = touched.get(os.path.normpath(path))
        if own:
            line = own[0]
        elif not any(touched.get(os.path.relpath(f, root))
                     or touched.get(_repo_path(f, root)) for f in files):
            return None
    if missing is not None:
        missing |= unread
    math, lines = measure(text)
    words = count_words(text)
    hit = over_limit(math, lines, max_math, max_lines, words, max_words)
    if hit is None:
        return None
    return Finding(line, hit[0], hit[1], hit[2], math, lines, words)


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, max_math: int, max_lines: int,
              max_words: int = DEFAULT_MAX_WORDS) -> Report:
    root = os.getcwd()
    touched: Optional[Dict[str, List[int]]] = None
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, True)
        candidates = paths
    else:
        if not base_ref:
            return Report([], 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", "*.qmd"])
        if diff is None:
            return Report([], 0, True)
        gone = set(diffscope.git_paths(["diff", "--name-only", "--no-renames",
                                        "--diff-filter=D", base.strip()]) or [])
        added = parse_diff(diff, gone=gone, read_base=lambda path: diffscope.run_git(
            ["show", f"{base.strip()}:{path}"]))
        touched = {os.path.normpath(k): v for k, v in added.items()}
        candidates = diffscope.git_paths(["ls-files", "--", *globs]) or []
    findings: List[Tuple[str, Finding]] = []
    missing: Set[Tuple[str, str]] = set()
    pages = 0
    for rel in sorted(candidates):
        if diffscope.ignored(rel, ignores):
            continue
        text = read_text(rel)
        if text is None or not is_page(text):
            continue
        pages += 1
        found = scan_page(rel, root, touched, max_math, max_lines, max_words,
                          missing)
        if found:
            findings.append((rel, found))
    return Report(findings, pages, False, missing)


def missing_lines(missing: Collection[Tuple[str, str]], root: str) -> List[str]:
    """Log lines that name each include whose file is not there, once each.

    They go to the log only. An annotation would block a merge where
    annotation-gate runs, and a submodule that the job did not check out, or
    an include shown as an example, lands here too. The runner reads ``::``
    and ``##[`` in a log line as a command, so both are broken up.
    """
    by_target: Dict[str, List[str]] = {}
    for path, target in sorted(missing):
        by_target.setdefault(target, []).append(os.path.relpath(path, root))
    if not by_target:
        return []
    listed = [f"  {target} (in {files[0]}"
              + (f" and {len(files) - 1} more)" if len(files) > 1 else ")")
              for target, files in by_target.items()]
    return ["Includes that name no file, so their text is not counted:"] + [
        line.replace("::", ": :").replace("##[", "# #[") for line in listed]


def main() -> int:
    base_ref = os.environ.get("CPL_BASE_REF", "").strip()
    globs = os.environ.get("CPL_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignore_list = diffscope.split_list(os.environ.get("CPL_PATHS_IGNORE", ""))
    ignores = diffscope.compile_ignores(ignore_list)
    fail = diffscope.env_flag("CPL_FAIL", True)
    whole_tree = diffscope.env_flag("CPL_WHOLE_TREE", False)
    max_math = _env_int("CPL_MAX_MATH", DEFAULT_MAX_MATH)
    max_lines = _env_int("CPL_MAX_LINES", DEFAULT_MAX_LINES)
    max_words = _env_int("CPL_MAX_WORDS", DEFAULT_MAX_WORDS)

    report = run_check(base_ref, globs, ignores, whole_tree, max_math, max_lines,
                       max_words)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the page-length check for this run ({reason}; "
              f"not falling back to a whole-tree scan, which would reflag "
              f"every long page the corpus already carries).")
        return 0
    scope = "whole tree" if whole_tree else f"pages touched since {base_ref}"
    print(f"Measured {report.pages} page(s) (scope: {scope}; limits: "
          f"{max_math} math expressions, {max_lines} source lines, "
          f"{max_words if max_words > 0 else 'any number of'} words).")
    for line in missing_lines(report.missing, os.getcwd()):
        print(line)
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.line}::{format_message(f)}")
    if not report.findings:
        print("No touched page is over the length limits.")
        return 0
    print(f"\n{len(report.findings)} page(s) are over the length limits.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
