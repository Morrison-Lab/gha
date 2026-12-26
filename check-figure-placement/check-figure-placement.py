#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a figure that no prose cites, or that sits just outside its example.

The lab's rule (Ezra, 2026-11-02; psw ``chapters/teaching.qmd``): every figure
is discussed and cross-referenced in prose, and a figure specific to one
example or exercise is nested inside that example's or exercise's div.

Two findings, each reported for a figure that holds a line the diff adds:

- **Uncited.** No ``@fig-id`` (or ``](#fig-id)`` link) appears on the page
  outside the figure itself.
- **Unnested.** The figure is not inside an ``#exm-``, ``#exr-`` or ``#sol-``
  div, and either the nearest non-blank line before it closes one, or every
  citation of it sits inside one such div that ended before the figure. A
  figure shared by several examples sits outside every div and follows prose,
  so it is not hit, and neither is one the page shows before the example.

What counts as a figure: a div or image labelled ``{#fig-id}``, or a code chunk
with ``#| label: fig-id``. A figure inside a code fence, an HTML comment or a
blockquote is not counted, nor is a chunk the page shows instead of running
(one inside a longer fence, or opened with ``{{r}}``).

``<!-- figure-placement: allow -->`` on the figure's own line or inside its
div exempts it from both findings.

Design notes, in the model of ``check-exm-figures``, whose parsing and git
helpers come from ``check-one-div-per-subfile``:

- **Diff-scoped by default.** The whole file is parsed, since a citation sits
  far from the figure; a figure is reported only when its span holds an added
  line. No base ref, or an uncomputable diff, skips with a warning.
  ``FPL_WHOLE_TREE=true`` measures a corpus.
- **Per page, not per site.** A citation on another page does not count. A
  page is read with its ``{{< include >}}`` subfiles in place (gha#2001,
  gha#2529), through ``build-dependency-graph``'s ``expand_traced``, so a
  figure in its own subfile is judged on each page that includes it, except a
  page ``FPL_PATHS_IGNORE`` names. A subfile no page includes is read through
  the outermost subfile that includes it, or alone. An added include line puts
  the figures it brings in in scope. A figure whose own lines only moved, or
  that an include line brings in, is reported when more pages have the same
  finding for the same figure than at the merge base: splitting a page into
  subfiles moves its uncited figures and does not make them.
- **Fails by default** (``FPL_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  FPL_BASE_REF, FPL_GLOBS, FPL_PATHS_IGNORE, FPL_FAIL, FPL_WHOLE_TREE.
"""

import contextlib
import importlib.util
import io
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str, script: str = ""):
    """Import a sibling directory's script, whose name may have hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, (script or name) + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ods = _load_sibling("check-one-div-per-subfile")
bdg = _load_sibling("build-dependency-graph", "build_dependency_graph")

# The git and file helpers come from check-common (gha#1856);
# the div and fence parsing still comes from check-one-div-per-subfile.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import basetree  # noqa: E402
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True

FIG_ID_RE = re.compile(r"\{[^}]*#(fig-[\w:.-]+)")
# A chunk Quarto runs opens with `{r}`; `{{r}}` and `{.r}` only show code.
RUN_CHUNK_RE = re.compile(r"^\s*\{[A-Za-z]")
CHUNK_LABEL_RE = re.compile(r"^\s*#\|\s*label:\s*(fig-[\w:.-]+)")
OWNER_RE = re.compile(r"#(?:exm|exr|sol)-")
ALLOW_RE = re.compile(r"<!--\s*figure-placement:\s*allow(?:\s*:.*?)?\s*-->")

UNCITED = ("Figure {id} is never cited. Fix: cite it with @{id} in a sentence "
           "that says what the reader should see in it")
UNNESTED = ("Figure {id} sits directly after an example or exercise div "
            "instead of inside it. Fix: move it into that div, or add "
            "<!-- figure-placement: allow --> if several examples share it")
OTHER_DIV = ("Figure {id} is cited only inside one example or exercise div, but "
             "sits after it. Fix: move it into that div, cite it in the prose "
             "too, or add <!-- figure-placement: allow --> if it needs a place "
             "of its own")


class Figure(NamedTuple):
    start: int            # 1-based first line of the figure
    end: int              # 1-based last line of the figure
    ident: str
    owned: bool           # inside an #exm-, #exr- or #sol- div
    after_owner: bool     # nearest non-blank line before it closes one


def scan_figures(lines: List[str]) -> Tuple[List[Figure], List[str], List[int]]:
    """Figures outside comments, the prose a citation is looked for in, and for
    each line the line that opens the outermost example, exercise or solution
    div around it (else 0).

    The prose is the page text with the figures' own lines, code blocks, code
    spans and comments blanked, since none of them cites a figure."""
    fence: Optional[Tuple[str, int, int, Optional[str]]] = None
    runs = False
    in_comment = False
    stack: List[Tuple[int, str, Optional[str]]] = []
    closed_owner: Dict[int, bool] = {}
    figures: List[Figure] = []
    prose = [""] * len(lines)
    owners = [0] * len(lines)
    last_close = max((i for i, line in enumerate(lines) if "-->" in line), default=-1)
    for idx, raw in enumerate(lines):
        owners[idx] = next((n for n, a, _ in stack if OWNER_RE.search(a)), 0)
        if fence is None:
            shown, opens = ods.strip_comments(raw, in_comment)
            # Pandoc prints a `<!--` that nothing closes, so it hides nothing.
            if in_comment or not opens or idx < last_close:
                raw, in_comment = shown, opens
        m = ods.FENCE_RE.match(raw)
        if fence is not None:
            if runs and fence[3] is None:
                lab = CHUNK_LABEL_RE.match(raw)
                if lab:
                    fence = (fence[0], fence[1], fence[2], lab.group(1))
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                if fence[3]:
                    figures.append(_make(fence[2], idx + 1, fence[3], stack,
                                         after_owner(fence[2], lines, closed_owner)))
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)), idx + 1, None)
            runs = bool(RUN_CHUNK_RE.match(m.group(2)))
            continue
        prose[idx] = mdmask.mask_code_spans(raw)
        if not raw.strip():
            continue
        dm = ods.DIV_RE.match(raw)
        if dm:
            if dm.group(2):
                fm = FIG_ID_RE.search("{" + dm.group(2) + "}") if "#fig-" in dm.group(2) else None
                stack.append((idx + 1, dm.group(2), fm.group(1) if fm else None))
            elif stack:
                start, attrs, fid = stack.pop()
                if fid:
                    figures.append(_make(start, idx + 1, fid, stack,
                                         after_owner(start, lines, closed_owner)))
                    for k in range(start - 1, idx + 1):
                        prose[k] = ""
                else:
                    closed_owner[idx + 1] = bool(OWNER_RE.search(attrs))
            continue
        im = FIG_ID_RE.search(raw)
        if im and "![" in raw:
            figures.append(_make(idx + 1, idx + 1, im.group(1), stack,
                                 after_owner(idx + 1, lines, closed_owner)))
            prose[idx] = ""
    return figures, prose, owners


def after_owner(start: int, lines: List[str],
                closed_owner: Dict[int, bool]) -> bool:
    """Whether the nearest non-blank line before ``start`` closed an owner."""
    k = start - 2
    while k >= 0 and not lines[k].strip():
        k -= 1
    return closed_owner.get(k + 1, False)


def _make(start: int, end: int, ident: str,
          stack: List[Tuple[int, str, Optional[str]]], after: bool) -> Figure:
    owned = any(OWNER_RE.search(a) for _, a, _ in stack)
    return Figure(start, end, ident, owned, after and not owned)


def citations(ident: str, prose: List[str]) -> List[int]:
    """The 0-based lines that cite the figure."""
    pat = re.compile(r"@" + re.escape(ident) + r"(?![\w:.-]*\w)|\]\(#" + re.escape(ident) + r"\)")
    return [i for i, line in enumerate(prose) if pat.search(line)]


def scan_file(lines: List[str], keep: Optional[Set[int]]
              ) -> Tuple[List[Tuple[Figure, str]], List[Figure]]:
    """(figure, message) for each finding on a kept line, and figures seen."""
    figures, prose, owners = scan_figures(lines)
    out: List[Tuple[Figure, str]] = []
    for fig in figures:
        if any(ALLOW_RE.search(line) for line in lines[fig.start - 1:fig.end]):
            continue
        if keep is not None and not any(fig.start <= n <= fig.end for n in keep):
            continue
        citing = {owners[i] for i in citations(fig.ident, prose)}
        if not citing:
            out.append((fig, UNCITED.format(id=fig.ident)))
        if fig.after_owner:
            out.append((fig, UNNESTED.format(id=fig.ident)))
        elif not fig.owned and len(citing) == 1 and 0 < max(citing) < fig.start:
            out.append((fig, OTHER_DIV.format(id=fig.ident)))
    return out, figures


class Line(NamedTuple):
    """One line of a page with its includes in place."""

    text: str
    rel: str                     # the file that holds it
    number: int                  # 1-based in that file
    via: Tuple[Tuple[str, int], ...]  # the include lines that brought it in


def expand_page(rel: str, root: Path = Path()) -> List[Line]:
    """The page's lines, included subfiles in place of their shortcodes.

    A broken include on a page nobody touched is not this check's news, so the
    warnings ``expand_traced`` prints are dropped; the render reports them.
    """
    def name(path: Path) -> str:
        return os.path.relpath(path, root).replace(os.sep, "/")

    root = root.resolve()
    page = (root / rel).resolve()
    with contextlib.redirect_stderr(io.StringIO()):
        return [Line(text, name(src), n, tuple((name(p), k) for p, k in via))
                for text, src, n, via in bdg.expand_traced(page, (page,))]


def files_held(rel: str, page: List[Line]) -> Set[str]:
    """The files a page is made of, one holding only include lines among them."""
    return ({rel} | {line.rel for line in page}
            | {via for line in page for via, _ in line.via})


def is_page(rel: str) -> bool:
    """Whether Quarto renders the file by itself: no part of its path starts with ``_``."""
    return not any(p.startswith("_") for p in rel.split("/"))


def outermost(alone: Dict[str, List[Line]], left: Set[str]) -> Iterator[str]:
    """The files to read alone so that each file in ``left`` is read.

    The outermost subfiles come first, then what two that include each other hold.
    """
    left = set(left)
    inner = {held for rel, page in alone.items() for held in files_held(rel, page) - {rel}}
    for rel in sorted(alone, key=lambda r: (r in inner, r)):
        held = files_held(rel, alone[rel])
        if held & left and (rel not in inner or rel in left):
            left -= held
            yield rel


def pages_with(wanted: Set[str], ignores: list) -> Iterator[Tuple[str, List[Line]]]:
    """Each page holding a wanted file, by name, then the wanted files no page holds.

    A page is a tracked .qmd for which ``is_page`` holds. A wanted file that no
    page holds is read through the outermost subfile that includes it, or
    alone. An ignored page is not judged, and a file only it holds is not read
    alone either.
    """
    if not wanted:
        return
    tracked = [rel for rel in diffscope.git_paths(["ls-files", "--", "*.qmd"]) or []
               if os.path.isfile(rel)]
    unread = {rel for rel in tracked if not is_page(rel)}
    left = {rel for rel in wanted if os.path.isfile(rel)}
    for rel in tracked:
        if rel in unread:
            continue
        page = expand_page(rel)
        held = files_held(rel, page)
        left -= held
        if held & wanted and not diffscope.ignored(rel, ignores):
            yield rel, page
    if not left:
        return
    # Quarto never renders these files, so a broken include in one is not news.
    with contextlib.redirect_stderr(io.StringIO()):
        alone = {rel: expand_page(rel) for rel in sorted(unread | left)}
    for rel in outermost(alone, left):
        if not diffscope.ignored(rel, ignores):
            yield rel, alone[rel]


# A finding by its message and its figure's text.
Key = Tuple[str, str]


def figure_text(page: List[Line], fig: Figure) -> str:
    return diffscope.block_text([ln.text for ln in page[fig.start - 1:fig.end]])


class Judged(NamedTuple):
    """What a page holds: its figures' texts, and its findings."""

    figures: Set[str]
    findings: Set[Key]


def judge_all(root: Path, tracked: List[str], ignores: list) -> Dict[str, Judged]:
    """Each page under ``root``, judged in full.

    A subfile that no page includes is read as ``pages_with`` reads it.
    """
    judged: Dict[str, Judged] = {}

    def judge(rel: str, page: List[Line]) -> None:
        if not diffscope.ignored(rel, ignores):
            found, figures = scan_file([ln.text for ln in page], None)
            judged[rel] = Judged({figure_text(page, fig) for fig in figures},
                                 {(msg, figure_text(page, fig)) for fig, msg in found})

    files = [rel for rel in tracked if rel.endswith(".qmd") and (root / rel).is_file()]
    left = {rel for rel in files if not is_page(rel)}
    for rel in filter(is_page, files):
        page = expand_page(rel, root)
        left -= files_held(rel, page)
        judge(rel, page)
    alone = {rel: expand_page(rel, root) for rel in left}
    for rel in outermost(alone, left):
        judge(rel, alone[rel])
    return judged


def not_at_base(findings: Dict[Tuple[str, int, str], Set[Tuple[bool, Key]]], base_ref: str,
                ignores: list) -> Set[Tuple[str, int, str]]:
    """The findings that more pages have now than could have passed them on.

    Each finding comes with its key and whether a page has it, once for each
    page and subfile that was judged. A page passes its finding on when it had
    the finding at the merge base and still has it or no longer holds the
    figure; a page that now cites the figure was fixed, which excuses no other
    page. A subfile that no page includes is not on the site, so its finding
    does not excuse a page's, while a page's excuses its own.
    All of them when the tree at the merge base cannot be read.
    """
    if not findings:
        return set()
    with tempfile.TemporaryDirectory() as tmp:
        root = basetree.base_snapshot(base_ref, Path(tmp))
        if root is None:
            return set(findings)
        before = judge_all(root, basetree.base_paths(base_ref) or [], ignores)
    now = judge_all(Path(), diffscope.git_paths(["ls-files", "--", "*.qmd"]) or [], ignores)

    def new(on_page: bool, key: Key) -> bool:
        def counted(rel: str) -> bool:
            return is_page(rel) or not on_page
        had = sum(counted(rel) and key in was.findings
                  and (rel not in now or key in now[rel].findings or key[1] not in now[rel].figures)
                  for rel, was in before.items())
        return sum(counted(rel) and key in it.findings for rel, it in now.items()) > had

    return {f for f, keys in findings.items() if any(new(*key) for key in keys)}


class Report(NamedTuple):
    findings: List[Tuple[str, int, str]]  # (path, line, message)
    files: int
    lines: int
    figures: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    moved: Dict[str, Set[int]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        status = diffscope.run_git(["diff", "--name-status", "-M", base.strip()])
        if diff is None or status is None:
            return Report([], 0, 0, 0, True)
        renames = diffscope.parse_renames(status)
        added, deleted = diffscope.parse_diff(diff)
        moved = diffscope.placed_lines(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted
                           and not diffscope.is_repointed_include(text, deleted, renames)}

    def placed(rel: str, number: int) -> bool:
        return added(rel, number) or number in moved.get(rel, ())

    def added(rel: str, number: int) -> bool:
        return rel in wanted and (wanted[rel] is None or number in wanted[rel])

    findings: Set[Tuple[str, int, str]] = set()
    # Findings on a figure none of whose own lines is new, for not_at_base.
    carried: Dict[Tuple[str, int, str], Set[Tuple[bool, Key]]] = {}
    seen: Set[Tuple[str, int]] = set()
    lines: Set[Tuple[str, int]] = set()
    for name, page in pages_with(set(wanted), ignores):
        lines |= {(ln.rel, ln.number) for ln in page if added(ln.rel, ln.number)}
        keep = {i for i, ln in enumerate(page, start=1)
                if placed(ln.rel, ln.number) or any(placed(*v) for v in ln.via)}
        found, figures = scan_file([ln.text for ln in page], keep)
        seen |= {(page[f.start - 1].rel, page[f.start - 1].number) for f in figures}
        for fig, msg in found:
            at = page[fig.start - 1]
            if not diffscope.ignored(at.rel, ignores):
                finding = (at.rel, at.number, msg)
                if whole_tree or any(added(ln.rel, ln.number) for ln in page[fig.start - 1:fig.end]):
                    findings.add(finding)
                else:
                    carried.setdefault(finding, set()).add(
                        (is_page(name), (msg, figure_text(page, fig))))
    findings |= not_at_base(carried, base_ref, ignores)
    return Report(sorted(findings), len(wanted), len(lines), len(seen), False)


def main() -> int:
    base_ref = os.environ.get("FPL_BASE_REF", "").strip()
    globs = os.environ.get("FPL_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("FPL_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("FPL_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("FPL_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the figure-placement check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every figure the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s), "
        f"{report.figures} figure(s) (scope: {scope})."
    )
    severity = "error" if fail else "warning"
    for rel, line, msg in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={line}::{msg}")
    if not report.findings:
        print("Every examined figure is cited and nested.")
        return 0
    print(f"\n{len(report.findings)} figure finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
