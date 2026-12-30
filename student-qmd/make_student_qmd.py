#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Write the .qmd files a course can give to students.

A source that keeps each answer beside its question, in a div only the
answer key shows, can never be handed out itself, and neither can one whose
included fragments carry the answers. This writes a self-contained copy of
each source that students can open and render themselves:

- every {{< include >}} is inlined, recursively, resolved the way Quarto
  resolves it, and an included fragment's own front matter is dropped
  (Quarto merges it instead, so a key other than `filters` is warned
  about, unless --drop-front-matter-keys names it);
- every answer-key-only div is removed with everything inside it: a div
  with a hidden class (braced, or Pandoc's `::: sol` shorthand), and every
  div Quarto shows only under an answer profile;
- whole-line `#` comments in the front matter are removed;
- HTML comments outside code are removed first, since they carry
  instructor notes, and so that a `:::` line inside one cannot open or
  close a div (code blocks and code spans are left alone, and a comment
  that spans a `:::` line is an error);
- optionally, fenced code blocks holding a `quarto render` command are
  removed, with any div they leave empty;
- each link to a label on another lab site, `[text](@mcs:def-x)`, becomes a
  link to its address, since a student has no filter to resolve it
  (student_qmd_links.py), unless --resolve-site-links is false;
- blank runs left behind are collapsed.

It fails, rather than guess, on a missing include, unbalanced divs, a code
fence that is never closed, a comment that is never closed, or a code fence
that Pandoc may not read as one (`refuse_unsure_fences`).

It also fails on an answer written in a raw HTML `<div>` rather than a `:::`
div: a `<div>` with a hidden class, or a `content-visible` or
`content-hidden` one with a profile attribute. Pandoc reads such a tag as the
same div as `:::` syntax, so the assign filter hides it, but this removes
only `:::` divs and would copy the answer into the student file. The error
names the file and line and asks for `:::` syntax; it does not depend on the
check running. Code blocks, code spans and HTML comments are not scanned.

It works line by line; check_student_qmd.py reads its output with Pandoc
instead, so the two do not share the parser that removes divs and comments.
The raw HTML div refusal is the one scan they share, since both apply it to
the source rather than to the student file.

Ported from Morrison-Lab/mlg's tools/make_student_qmd.py (mlg#22), itself a
port of Morrison-Lab/epi204's scripts/generate-assign-qmd.R.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from student_qmd_common import (  # noqa: E402
    CODE_SPAN,
    DEFAULT_ANSWER_PROFILES,
    DEFAULT_HIDDEN_CLASSES,
    DEFAULT_STUDENT_PROFILE,
    Config,
    FENCE,
    LIST_MARKERS,
    StudentQmdError,
    check_unique_names,
    expand_includes,
    fence_closes,
    find_sources,
    front_matter_end,
    hides,
    output_path,
    parse_bool,
    raw_answer_divs,
    split_list,
)
from student_qmd_links import resolve_links  # noqa: E402
from student_qmd_macros import MacroError, macro_groups, prune_macros  # noqa: E402

DIV_OPEN = re.compile(r"^\s*:{3,}\s*\S")
DIV_CLOSE = re.compile(r"^\s*(:{3,})\s*$")
# A div opener's attributes: `::: {.a #b k="v"}`, or Pandoc's shorthand
# `::: a`, which means `::: {.a}`.
# A quoted value may hold a `}`, as in {data-note="}" .sol}.
BRACED = re.compile(r"""^\s*:{3,}\s*\{((?:[^}"']|"[^"]*"|'[^']*')*)\}""")
QUOTED = re.compile(r"""="[^"]*"|='[^']*'""")
BARE = re.compile(r"^\s*:{3,}\s*([\w-]+)\s*:*\s*$")
# Pandoc accepts the value quoted or, as a single word, bare.
PROFILE = re.compile(
    r"""(?<![\w-])(when|unless)-profile\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'}]+))"""
)
# A div fence, a raw div tag or a comment: what this script acts on outside code.
ACTED_ON = re.compile(r"\s*(?::{3,}|</?div\b|<!--)", re.IGNORECASE)
FOOTNOTE = re.compile(r"\[\^[^\]\s]+\]:\s*")
# A backtick or tilde run after a task-list box, as in "- [ ] ```python".
BOXED_FENCE = re.compile(r"\s*(?:%s)\[[ xX]\]\s+(?:%s)(?:`{3,}|~{3,})" % (LIST_MARKERS, LIST_MARKERS))
# Stands in for a removed render chunk until empty divs are dropped. It holds
# a NUL, which no source line can.
REMOVED = "\x00removed render chunk\x00"


def answer_only(line: str, cfg: Config) -> bool:
    """Whether a div opener starts content only the answer key shows."""
    if m := BARE.match(line):
        return hides({m.group(1)}, [], cfg)
    m = BRACED.match(line)
    if not m:
        return False
    attrs = m.group(1)
    bare = QUOTED.sub("=", attrs)  # so a value like ".sol" is not a class
    classes = set(re.findall(r"(?<![\w-])\.([\w-]+)", bare))
    profiles = [(f"{kind}-profile", "".join(values)) for kind, *values in PROFILE.findall(attrs)]
    return hides(classes, profiles, cfg)


def code_mask(lines: list[str]) -> list[bool]:
    """Mark each line that is a code fence or inside one."""
    mask = []
    fence: str | None = None
    for line in lines:
        if fence is None:
            if m := FENCE.match(line):
                fence = m.group(1)
            mask.append(fence is not None)
        else:
            mask.append(True)
            if fence_closes(line, fence):
                fence = None
    if fence is not None:
        raise StudentQmdError(f"a {fence} code fence is never closed")
    return mask


def opener(lines: list[str], i: int) -> str:
    """The div opener starting at line `i`, joined with any lines its
    attribute block continues onto, since Pandoc allows `{.sol` and `}` on
    separate lines."""
    text = lines[i]
    j = i
    while "{" in text and not BRACED.match(text):
        j += 1
        if j >= len(lines) or DIV_OPEN.match(lines[j]) or DIV_CLOSE.match(lines[j]):
            raise StudentQmdError(f"line {i + 1}: a div's attribute block is never closed")
        text += " " + lines[j]
    return text


def refuse_unsure_fences(lines: list[str]) -> None:
    """Refuse a code fence that Pandoc may read otherwise, when it matters.

    Whether "- ```" opens a fence depends on the lines around it: Pandoc reads
    it as text inside a paragraph, and ends the block with its list item. Taking
    such a line for a fence hides the `:::` lines up to the next closer, and so
    copies an answer. So the block must close before its item ends, and hold no
    line this script would act on outside code. A run of backticks indented four
    or more columns past the item's text is code to Pandoc, not the closer.
    After a task-list box Pandoc opens no block at all.

    Elsewhere, a run indented four or more columns is a fence only inside a list
    item, an indented fence or a tilde fence cannot interrupt a paragraph, and a
    fence right under an item's code block may still belong to the item. After
    any of these, which
    lines are code is unsure to the end of the file, so from there on no block
    may hold a line this script would act on outside code. The exception is a
    block whose fences are both indented four or more columns, with no other
    fence between: either both are fences or neither is, so it leaves no doubt.
    """
    fence = ""
    column = 0  # where the current fence's list item text starts, or 0
    start = 0
    blank = False
    unsure = 0  # the first line whose reading as a fence is unsure, or 0
    held = 0  # the current block's first line this script would act on, or 0
    in_item = False  # no blank line yet since a list item's block closed
    paired = False  # the block is unsure only by its indent, and holds no other fence
    for n, line in enumerate(lines, start=1):
        text = line.expandtabs(4)
        indent = len(text) - len(text.lstrip())
        if not fence:
            if BOXED_FENCE.match(line):
                raise StudentQmdError(
                    f"line {n}: Pandoc opens no code block after a task-list box; "
                    "put the code fence on its own line, after a blank line"
                )
            if m := FENCE.match(line):
                fence, start, blank, held = m.group(1), n, False, 0
                # A footnote's text continues at four columns, whatever its name.
                before = line[: m.start(1)]
                column = len(FOOTNOTE.sub("    ", before).expandtabs(4)) if before.strip() else 0
                interrupts = (fence[0] == "~" or indent) and n > 1 and lines[n - 2].strip()
                paired = False
                if not column and not unsure and (indent >= 4 or interrupts or in_item):
                    unsure = n
                    paired = indent >= 4 and not in_item
                if re.search(r"(?<!\S)[A-Z]\. $", before):
                    raise StudentQmdError(
                        f"line {n}: Pandoc reads {before.strip()!r} as a list marker only "
                        "before two spaces, so this code fence opens no block; add a space"
                    )
            in_item = in_item and bool(text.strip())
            continue
        if column:
            if fence_closes(line, fence) and indent >= column + 4:
                raise StudentQmdError(
                    f"line {n}: this fence is indented too far to close the code block "
                    f"opened on line {start}; indent it to the list item's text, or, if "
                    "it is part of the code, open the block with a longer fence"
                )
            left = blank and text.strip() and indent < column
            if left or ACTED_ON.match(line):
                raise StudentQmdError(
                    f"line {start}: the code fence after a list marker is not closed "
                    f"before line {n}, which looks like the end of its list item; close "
                    "it, or open the fence on its own line, indented to the item's text"
                )
            blank = not text.strip()
        elif not unsure and indent >= 4 and fence_closes(line, fence):
            unsure = n
        if not held and ACTED_ON.match(line):
            held = n
        if unsure and held:
            raise StudentQmdError(
                f"line {held}: this line looks like code only because of the fence on line "
                f"{unsure}, which Pandoc may not read as one; put a blank line "
                "before that fence, and don't indent it outside a list"
            )
        if fence_closes(line, fence):
            fence, in_item = "", bool(column)
            if paired and indent >= 4:
                unsure = 0
        elif FENCE.match(line):
            paired = False


def drop_hidden_divs(lines: list[str], cfg: Config) -> list[str]:
    """Remove every answer-key-only div, with everything inside it."""
    out: list[str] = []
    depth = 0  # div nesting depth, counting only lines outside code
    skip_from = 0  # the depth of the hidden div being dropped, or 0
    for i, (line, in_code) in enumerate(zip(lines, code_mask(lines))):
        if not in_code and DIV_CLOSE.match(line):
            depth -= 1
            if depth < 0:
                raise StudentQmdError(f"unmatched ::: closer: {line!r}")
            if skip_from:
                if depth < skip_from:
                    skip_from = 0
                continue
        elif not in_code and DIV_OPEN.match(line):
            depth += 1
            if not skip_from and answer_only(opener(lines, i), cfg):
                skip_from = depth
        if not skip_from:
            out.append(line)
    if depth != 0:
        raise StudentQmdError(f"unbalanced ::: divs (depth {depth} at end of document)")
    return out


def find_comment_start(line: str, start: int = 0) -> int:
    """Index of the first `<!--` at or after `start` outside a code span, or -1."""
    spans = [m.span() for m in CODE_SPAN.finditer(line)]
    i = line.find("<!--", start)
    while i >= 0 and any(a <= i < b for a, b in spans):
        i = line.find("<!--", i + 1)
    return i


def drop_html_comments(lines: list[str]) -> list[str]:
    """Remove <!-- ... --> comments, including multi-line ones, outside code.

    This runs before drop_hidden_divs, so a `:::` line inside a comment can
    never open or close a div there. A comment is not allowed to span a
    `:::` line at all: if one does, whether by design or because a stray
    `<!--` started one by accident, a div boundary would silently vanish, so
    this fails instead.
    """
    out: list[str] = []
    in_comment = False
    fence = ""
    for n, line in enumerate(lines, start=1):
        if fence:
            out.append(line)
            if fence_closes(line, fence):
                fence = ""
            continue
        if in_comment and (DIV_OPEN.match(line) or DIV_CLOSE.match(line)):
            raise StudentQmdError(
                f"line {n}: an HTML comment spans a ::: line; close the comment "
                "first, or put div syntax in a comment inside a code block"
            )
        if not in_comment and (m := FENCE.match(line)):
            fence = m.group(1)
            out.append(line)
            continue
        kept = ""
        rest = line
        while rest:
            if in_comment:
                end = rest.find("-->")
                if end < 0:
                    rest = ""
                else:
                    in_comment = False
                    rest = rest[end + 3 :]
            else:
                start = find_comment_start(rest)
                if start < 0:
                    kept += rest
                    rest = ""
                else:
                    kept += rest[:start]
                    in_comment = True
                    rest = rest[start + 4 :]
        # A line that held nothing but comment goes entirely: left blank, it
        # would split the paragraph it sat in.
        if kept.strip() or not line.strip():
            out.append(kept)
    if in_comment:
        raise StudentQmdError("unclosed <!-- comment")
    if fence:
        raise StudentQmdError(f"a {fence} code fence is never closed")
    return out


def replace_render_chunks(lines: list[str]) -> list[str]:
    """Replace each fenced code block holding `quarto render` with REMOVED.

    These are the commands an instructor keeps in a source to build its
    handouts; they mean nothing to a student.
    A chunk that opens a list item leaves the item's marker, so the item's
    later text and the numbering of the items after it stay as they were.
    """
    out: list[str] = []
    block: list[str] = []
    fence = ""
    marker = ""  # the list marker the current chunk's opener follows, if any
    for line in lines:
        if fence:
            block.append(line)
            if fence_closes(line, fence):
                fence = ""
                if any("quarto render" in b for b in block):
                    out.append(marker or REMOVED)
                else:
                    out.extend(block)
                block = []
            continue
        if m := FENCE.match(line):
            fence = m.group(1)
            marker = line[: m.start(1)].rstrip()
            block = [line]
            continue
        out.append(line)
    if fence:
        raise StudentQmdError(f"a {fence} code fence is never closed")
    return out


def drop_emptied_divs(lines: list[str]) -> list[str]:
    """Remove each div whose body is only blank lines and removed chunks,
    at least one of them, so a wrapper such as `::: hidden` around a render
    chunk goes too. A div that was empty in the source stays: `::: {#refs}`
    places the bibliography. A removed div counts as a removed chunk for the
    div around it."""
    changed = True
    while changed:
        changed = False
        mask = code_mask(lines)
        stack: list[int] = []
        for i, line in enumerate(lines):
            if mask[i]:
                continue
            if DIV_CLOSE.match(line):
                if not stack:
                    raise StudentQmdError(f"unmatched ::: closer: {line!r}")
                start = stack.pop()
                body = lines[start + 1 : i]
                if REMOVED in body and all(b == REMOVED or not b.strip() for b in body):
                    lines = lines[:start] + [REMOVED] + lines[i + 1 :]
                    changed = True
                    break
            elif DIV_OPEN.match(line):
                stack.append(i)
    return [line for line in lines if line != REMOVED]


def drop_render_chunks(lines: list[str]) -> list[str]:
    return drop_emptied_divs(replace_render_chunks(lines))


def tidy(text: str) -> str:
    """Collapse runs of blank lines outside code fences.

    Blank lines inside a code fence are kept as written: PEP 8 puts two
    between top-level definitions, and the checker compares code blocks
    exactly.
    Other trailing spaces are kept: two of them make a hard line break.
    """
    lines = [line if line.strip() else "" for line in text.splitlines()]
    in_code = code_mask(lines)
    kept: list[str] = []
    for line, code in zip(lines, in_code):
        if not code and not line and kept and not kept[-1]:
            continue
        kept.append(line)
    return "\n".join(kept).strip("\n") + "\n"


def drop_yaml_comments(lines: list[str]) -> list[str]:
    """Remove whole-line `#` comments from the document's front matter.

    A comment at the end of a line is left alone, because `#` can also sit
    inside a quoted value; check_student_qmd.py refuses those.
    """
    end = front_matter_end(lines)
    if not end:
        return lines
    kept = [line for line in lines[1:end] if not line.lstrip().startswith("#")]
    return [lines[0], *kept, *lines[end:]]


def drop_front_matter_keys(lines: list[str], keys: frozenset[str]) -> list[str]:
    """Remove the named top-level keys, with their values, from the front matter.

    A key starts on an unindented `key:` line, and its value runs until the next
    unindented line that is not a `- ` list item.
    Nested keys are never matched, so a `canvas` key under another key stays.
    """
    end = front_matter_end(lines)
    if not end or not keys:
        return lines
    kept: list[str] = []
    dropping = False
    for line in lines[1:end]:
        top = re.match(r"([A-Za-z0-9_-]+):(\s|$)", line)
        if top:
            dropping = top.group(1) in keys
        elif line.strip() and not line.startswith((" ", "\t", "-")):
            dropping = False
        if not dropping:
            kept.append(line)
    return [lines[0], *kept, *lines[end:]]


def student_qmd(src: Path, cfg: Config) -> str:
    raw: list[str] = []
    expanded = expand_includes(
        src,
        visit=lambda path, ls: raw.extend(raw_answer_divs(path, ls, cfg)),
        dropped_keys=cfg.drop_front_matter_keys,
    )
    if raw:
        raise StudentQmdError("; ".join(raw))
    lines = drop_html_comments(drop_yaml_comments(expanded))
    refuse_unsure_fences(lines)
    lines = drop_front_matter_keys(lines, cfg.drop_front_matter_keys)
    shown = drop_hidden_divs(lines, cfg)
    if cfg.drop_render_chunks:
        shown = drop_render_chunks(shown)
    if cfg.prune_macros:
        shown = prune_student_macros(lines, shown)
    if cfg.resolve_site_links:
        shown = resolve_links(shown, code_mask(shown))
    return tidy("\n".join(shown))


def body_mask(lines: list[str]) -> list[bool]:
    """Mark the front matter and code, where no macro definition starts."""
    end = front_matter_end(lines)
    return [i < end or in_code for i, in_code in enumerate(code_mask(lines))]


def prune_student_macros(lines: list[str], shown: list[str]) -> list[str]:
    """Drop the macro definitions that neither `shown` nor `lines` uses.

    `lines` is the whole document, answers included, so a macro that only
    an answer uses keeps its definition: a student writing an answer has
    the notation the answer key uses.

    A definition inside an answer-key-only div is refused rather than
    dropped with the div: the check takes definitions out of its comparison,
    so an answer written into one would reach nothing that notices.
    """
    try:
        groups = macro_groups(lines, body_mask(lines))
        before = Counter(g.name for g in groups)
        after = Counter(g.name for g in macro_groups(shown, body_mask(shown)))
    except MacroError as err:
        raise StudentQmdError(f"{err} (counting from the top, includes inlined)") from err
    if hidden := sorted(before - after):
        raise StudentQmdError(
            "a macro definition inside an answer-key-only div, which prune-macros "
            f"refuses: \\{hidden[0]}; move it out of the div, or turn prune-macros off"
        )
    in_def = {i for g in groups for i in range(g.start, g.end)}
    whole = "\n".join(line for i, line in enumerate(lines) if i not in in_def)
    return prune_macros(shown, body_mask(shown), also_used_in=whole)


def write_index(out_dir: Path, names: list[str], title: str, back_href: str) -> None:
    items = "\n".join(
        f'    <li><a href="{html.escape(n)}" download>{html.escape(n)}</a></li>' for n in names
    )
    back = (
        f'  <a class="back" href="{html.escape(back_href)}">&larr; Back</a>\n' if back_href else ""
    )
    (out_dir / "index.html").write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="robots" content="noindex">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: sans-serif; max-width: 600px; margin: 4em auto; color: #333; }}
    h1 {{ font-size: 1.8em; margin-bottom: 0.5em; }}
    p {{ color: #666; margin-bottom: 1.5em; }}
    ul {{ list-style: none; padding: 0; }}
    li {{ margin: 0.5em 0; }}
    a {{ color: #0066cc; text-decoration: none; font-size: 1.05em; }}
    a:hover {{ text-decoration: underline; }}
    .back {{ display: inline-block; margin-bottom: 2em; color: #666; font-size: 0.95em; }}
  </style>
</head>
<body>
{back}  <h1>{html.escape(title)}</h1>
  <p>
    Each file has every question and no solutions, with nothing left to
    include, so a student can open and render it on its own.
    Click a file to download it.
  </p>
  <ul>
{items}
  </ul>
</body>
</html>
""",
        encoding="utf-8",
    )


def config_args(parser: argparse.ArgumentParser) -> None:
    """The options both scripts take, so they cannot disagree about them."""
    parser.add_argument("sources", nargs="+", help="source .qmd paths or globs")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--hidden-classes", default=" ".join(DEFAULT_HIDDEN_CLASSES))
    parser.add_argument("--answer-profiles", default=" ".join(DEFAULT_ANSWER_PROFILES))
    parser.add_argument("--student-profile", default=DEFAULT_STUDENT_PROFILE)
    parser.add_argument("--drop-render-chunks", default="false")
    parser.add_argument("--prune-macros", default="false")
    parser.add_argument("--drop-front-matter-keys", default="")
    parser.add_argument("--resolve-site-links", default="true")


def config_from(args: argparse.Namespace) -> Config:
    return Config(
        hidden_classes=frozenset(split_list(args.hidden_classes)),
        answer_profiles=frozenset(split_list(args.answer_profiles)),
        student_profile=args.student_profile.strip(),
        drop_render_chunks=parse_bool(args.drop_render_chunks, "drop-render-chunks"),
        prune_macros=parse_bool(args.prune_macros, "prune-macros"),
        drop_front_matter_keys=frozenset(split_list(args.drop_front_matter_keys)),
        resolve_site_links=parse_bool(args.resolve_site_links, "resolve-site-links"),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    config_args(parser)
    parser.add_argument("--index-title", default="", help="write an index.html with this title")
    parser.add_argument("--index-back-href", default="", help="the index page's back link")
    parser.add_argument(
        "--list-file",
        type=Path,
        help="also write the absolute path of each file written, one per line",
    )
    args = parser.parse_args(argv)
    try:
        cfg = config_from(args)
        sources = find_sources(args.sources)
        check_unique_names(sources)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        names = []
        for src in sources:
            dest = output_path(args.output_dir, src)
            try:
                dest.write_text(student_qmd(src, cfg), encoding="utf-8")
            except StudentQmdError as err:
                raise StudentQmdError(f"{src}: {err}") from err
            names.append(dest.name)
            print(f"{src} -> {dest}")
        if args.index_title:
            write_index(args.output_dir, names, args.index_title, args.index_back_href)
        if args.list_file:
            args.list_file.write_text(
                "".join(f"{output_path(args.output_dir.resolve(), Path(n))}\n" for n in names),
                encoding="utf-8",
            )
    except StudentQmdError as err:
        print(f"::error::{err}")
        return 1
    print(f"Wrote {len(names)} student .qmd file(s) to {args.output_dir}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
