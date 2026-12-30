#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag a definition or result with no example, and an example in the wrong place.

The lab's notes follow each definition and each result with an example of it
(Morrison-Lab/lds#279), right after what it illustrates. Six rules:

- ``missing-example``: a definition or result div (``#def-``, ``#thm-``,
  ``#lem-``, ``#cor-``, ``#prp-``) that no example (``#exm-``) or exercise
  (``#exr-``) follows. A run of adjacent definitions shares the example after
  the run (gha#2500).
- ``exercise-only-definition``: a definition that an exercise follows, but no
  example (Morrison-Lab/lds#3446). An exercise is enough for a result.
- ``misplaced-example``: an example after a run of definitions that links to
  exactly one of them, and not to the last, so it belongs earlier
  (Morrison-Lab/lds#3972, gha#2500).
- ``joint-example``: an example whose title joins the names of two definitions
  on the page ("Frequency and relative frequency"), when it follows one of them
  and either has no example of its own (Ezra on Morrison-Lab/sds#820,
  Morrison-Lab/ai-config#7774). Each term gets its own example.
- ``orphan-example``: an example that had a definition or result before it at
  the merge base and lost it, with no new link to say what it illustrates
  and no link to the definition or result it follows now (gha#2411, gha#3013). Moving a theorem to another page, or commenting out its include,
  leaves its examples like that. It needs a base to compare with, so a
  whole-tree run does not report it.
- ``stray-example``: a new example in a section where no definition or result
  comes before it, or where an exercise comes between them, and that links to
  no definition, result, or example (gha#2153). It is probably a worked
  question, which should stay an exercise. Whether an example illustrates
  something stated elsewhere needs judgment, so this rule only ever warns.

Pages are read with their includes expanded, by ``build-dependency-graph``'s
``expand_traced``, so a finding names the subfile line that holds the div.
Between a definition and its example the check skips supporting content: proofs,
speaker notes, remarks, figures, callouts, reading and video boxes, slide and
page breaks, and comments. Only divs at the top level of the page are read, so a
definition inside another div, such as a tabset, is not.

- **Diff-scoped by default.** The check reads the pages at HEAD and at the
  merge base, and reports the findings the base lacks, matched by rule and id.
  So it reports an example that a moved, deleted, or commented-out include
  leaves behind, and nothing for a file that was only renamed.
- **Skip, not fall back.** With no base ref, or an unreadable merge base, the
  check skips. ``CEP_WHOLE_TREE=true`` reports every finding.
- **Warn-only by default** (``CEP_FAIL`` defaults to false).

``<!-- check-example-placement: allow: <reason> -->`` inside the div, or on the
line before it, exempts it. A pragma with no reason exempts nothing.

Configuration (environment variables, set by the composite action):
  CEP_BASE_REF, CEP_WHOLE_TREE, CEP_GLOBS, CEP_PATHS_IGNORE, CEP_FAIL, CEP_RULES.
"""

import fnmatch
import importlib.util
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "check-common"))
import basetree  # noqa: E402
import diffscope  # noqa: E402
import mdmask  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "build_dependency_graph_engine",
    HERE.parent / "build-dependency-graph" / "build_dependency_graph.py")
assert _spec is not None and _spec.loader is not None
bdg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bdg)

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
RULES = ("missing-example", "exercise-only-definition", "misplaced-example",
         "joint-example", "orphan-example", "stray-example")
WARN_ONLY = {"stray-example"}

TARGETS = ("def", "thm", "lem", "cor", "prp")
SUPPORTING_CLASSES = {"proof", "notes", "reading", "videos", "recall"}
SUPPORTING_IDS = ("rem", "fig", "sol")
# Pandoc reads "::: name" and "::: {...}" as opening fences, whose attributes
# may run over lines; other text after the colons is a paragraph.
DIV_RE = re.compile(r"^(\s*):{3,}[ \t]*(\{.*|[^\s:{}][^\s{}]*[ \t]*:*[ \t]*)?$")
ID_RE = re.compile(r"#([A-Za-z][\w:.-]*)")
CLASS_RE = re.compile(r"\.([A-Za-z][\w-]*)")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s")
TITLE_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*(?:\{[^{}]*\})?\s*$", re.M)
# Names of definitions that a title also uses as plain words.
CONNECTIVES = {"and", "or", "not"}
BREAK_RE = re.compile(r"^\s*\{\{<\s*(?:slide|page)break\b.*>\}\}\s*$")
# A line such as `---`, `***` or `* * *`. Pandoc reads it as a horizontal rule,
# and in revealjs it starts a new slide.
RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
CHUNK_FIG_RE = re.compile(r"^\s*(?:#\||%%\||//\|)\s*label:\s*[\"']?fig-", re.M)
# An image, or a linked image, whose paragraph ends with its #fig- attributes.
IMAGE_FIG_RE = re.compile(r"\s*\[?!\[.*\{[^\n]*#fig-.*\}\s*", re.S)
# @def-x and @mcs:def-x, or a link target such as #def-x, page.qmd#def-x, or
# https://.../page.html#def-x. The first group is what comes before the id.
REF_RE = re.compile(r"(@(?:[\w-]+:)?|\]\([^)\s#]*#)((?:%s)-[\w:.-]*\w)" % "|".join((*TARGETS, "exm")))
ALLOW_RE = re.compile(r"<!--\s*check-example-placement:\s*allow:\s*[^\s>-][^>]*-->")


class Block(NamedTuple):
    """One top-level block of a page."""

    kind: str  # a div id's prefix ("def", "exm", ...), "support", "heading", or "text"
    id: str
    text: str  # masked, with the fences of any nested div left out
    source: str
    line: int
    allowed: bool
    inner: Tuple[str, ...] = ()  # the ids of the divs nested in it

    @property
    def title(self) -> str:
        """The heading written inside the div, without its attributes."""
        found = TITLE_RE.search(self.text)
        return found.group(1) if found else ""

    @property
    def refs(self) -> List[Tuple[bool, str]]:
        """(whether it names this site, id) of each definition, result, or example it links to."""
        return [("://" not in where and not where.endswith(":"), ident)
                for where, ident in REF_RE.findall(self.text)]


class Finding(NamedTuple):
    rule: str
    id: str
    source: str
    line: int
    message: str


def div_kind(attributes: str) -> Tuple[str, str]:
    """(kind, id) of a div from the text after its opening colons."""
    found = ID_RE.search(attributes)
    ident = found.group(1) if found else ""
    prefix = ident.split("-")[0] if "-" in ident else ""
    if prefix in TARGETS or prefix in ("exm", "exr"):
        return prefix, ident
    classes = CLASS_RE.findall(attributes) if "{" in attributes else attributes.split()[:1]
    supporting = prefix in SUPPORTING_IDS or any(
        c in SUPPORTING_CLASSES or c.startswith("callout") for c in classes)
    return ("support" if supporting else "text"), ident


def front_matter_end(lines: List[Tuple[str, str, int]], start: int) -> int:
    """The index after the YAML block that opens at ``start``, or ``start`` when a rule does."""
    source = lines[start][1]
    for i in range(start + 1, len(lines)):
        text, here, _ = lines[i]
        if here != source or (i == start + 1 and not text.strip()):
            break
        if text.rstrip() in ("---", "..."):
            return i + 1
    return start


def page_blocks(page: Path, root: Path) -> List[Block]:
    """The page's top-level blocks, in order, without slide breaks and comments."""
    lines = [(text, os.path.relpath(source, root), number)
             for text, source, number, _ in bdg.expand_traced(page, (page,))]
    blocks: List[Block] = []
    inner: List[str] = []  # the ids of the divs nested in the open div
    body: List[str] = []   # the open div's text, or the paragraph being read
    start = 0              # index of that block's first line
    depth = 0
    kind = ident = fence = ""
    in_comment = pragma = False
    skip_to = 0            # index of the first line after a file's front matter

    def close(block_kind: str, block_id: str = "") -> None:
        nonlocal body, inner, pragma
        text = "\n".join(body)
        if block_kind == "text" and IMAGE_FIG_RE.fullmatch(text):
            block_kind = "support"
        blocks.append(Block(block_kind, block_id, text, lines[start][1], lines[start][2],
                            pragma, tuple(inner)))
        body, inner, pragma = [], [], False

    for i, (raw, source, number) in enumerate(lines):
        if number == 1 and raw.rstrip() == "---" and not fence:
            skip_to = front_matter_end(lines, i)
        if i < skip_to:
            continue
        if not fence and ALLOW_RE.search(raw):
            if body and not depth:
                close("text")
            pragma = True  # for the open div, or else for the next block
        mark = None if in_comment else mdmask.FENCE_RE.match(raw)
        if mark and not fence and mark.group(1)[0] == "`" and "`" in raw.strip().lstrip("`"):
            mark = None  # a code span, since a backtick fence's info string holds no backtick
        if fence:
            body.append(raw)
            if mark and mark.group(1).startswith(fence) and not raw.strip().strip(fence[0]):
                fence = ""
                if not depth:
                    figure = CHUNK_FIG_RE.search("\n".join(body))
                    close("support" if figure else "text")
            continue
        if mark:
            if not depth:
                if body:
                    close("text")
                start = i
            fence = mark.group(1)
            body.append(raw)
            continue
        # Code spans first, so that a comment mark in one opens no comment.
        text, in_comment = mdmask.mask_markdown_line(
            raw if in_comment else mdmask.mask_code_spans(raw), in_comment)
        opener = DIV_RE.match(text)
        if opener and (depth or len(opener.group(1).expandtabs(4)) < 4):
            attributes = (opener.group(2) or "").strip()
            if attributes:
                if not depth:
                    if body:
                        close("text")
                    start = i
                    kind, ident = div_kind(attributes)
                else:
                    inner.append(div_kind(attributes)[1])
                depth += 1
            elif depth:
                depth -= 1
                if not depth:
                    close(kind, ident)
            continue
        if depth:
            body.append(text)
            continue
        # Right under a paragraph, `---` underlines a heading, so the rule needs
        # a blank line, a div, or a heading before it.
        if not text.strip() or BREAK_RE.match(text) or (not body and RULE_RE.match(text)):
            if body:
                close("text")
            continue
        if HEADING_RE.match(text):
            if body:
                close("text")
            start = i
            body = [text]
            close("heading")
            continue
        if not body:
            start = i
        body.append(text)
    if body or depth:
        close(kind if depth else "text", ident if depth else "")
    return blocks


def missing_examples(blocks: List[Block]) -> Iterator[Finding]:
    """Definition and result divs that no example or exercise follows."""
    content = [b for b in blocks if b.kind != "support"]
    for k, block in enumerate(content):
        if block.kind not in TARGETS or block.allowed:
            continue
        j = k + 1
        if block.kind == "def":
            while j < len(content) and content[j].kind == "def":
                j += 1
        if j == len(content) or content[j].kind not in ("exm", "exr"):
            yield Finding(
                "missing-example", block.id, block.source, block.line,
                f"No example follows #{block.id}. Add an example or an exercise "
                "right after it (lds#279).")


def exercise_only_definitions(blocks: List[Block]) -> Iterator[Finding]:
    """Definitions that only exercises follow, before the next block of another kind."""
    content = [b for b in blocks if b.kind != "support"]
    for k, block in enumerate(content):
        if block.kind != "def" or block.allowed:
            continue
        j = k + 1
        while j < len(content) and content[j].kind == "def":
            j += 1
        after = []
        while j < len(content) and content[j].kind in ("exm", "exr"):
            after.append(content[j].kind)
            j += 1
        if after and "exm" not in after:
            yield Finding(
                "exercise-only-definition", block.id, block.source, block.line,
                f"Only an exercise follows #{block.id}. Add an example right after "
                "the definition (lds#3446).")


def misplaced_examples(blocks: List[Block]) -> Iterator[Finding]:
    """Examples that follow a later definition than the only one they link to."""
    content = [b for b in blocks if b.kind != "support"]
    on_page = {b.id for b in content if b.kind in TARGETS}
    for k, block in enumerate(content):
        # An example that cites another example continues it, and stays with it.
        refs = {ident for local, ident in block.refs if local}
        if block.kind != "exm" or block.allowed or any(r.startswith("exm-") for r in refs):
            continue
        linked = refs & on_page
        if len(linked) != 1:
            continue
        j = k - 1
        while j >= 0 and content[j].kind in ("exm", "exr"):
            j -= 1
        run: List[str] = []
        while j >= 0 and content[j].kind in TARGETS:
            run.insert(0, content[j].id)
            if content[j].kind != "def":
                break
            j -= 1
        (target,) = linked
        # An example after an unrelated definition is often an example of that
        # definition, which it need not link, so only the run itself counts.
        if target in run[:-1]:
            yield Finding(
                "misplaced-example", block.id, block.source, block.line,
                f"#{block.id} links only to #{target}, but sits after #{run[-1]}. "
                f"Move it directly after #{target}, or after that div's own "
                "examples (lds#3972).")


def title_words(title: str) -> str:
    """``title`` in lower case, one space apart, with commas as words and no parentheses.

    Each word loses a plural ending, so that "frequencies" matches "frequency".
    """
    plain = re.sub(r"\([^)]*\)|\$[^$]*\$", " ", title.lower())
    return " ".join(re.sub(r"s$", "", re.sub(r"ies$", "y", word))
                    for word in re.findall(r"[\w'-]+|,", plain))


def joined_names(title: str, names: Dict[str, str]) -> Set[str]:
    """The ids of the definitions that ``title`` lists as "x and y" or "x, y, and z"."""
    if not names:
        return set()
    any_name = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    item = rf"(?:(?:an?|the) )?(?:{any_name})(?!\S)"
    found = re.search(rf"(?<!\S){item}(?: , {item})*(?: ,)? and {item}", title_words(title))
    if not found:
        return set()
    return {names[n] for n in re.findall(rf"(?<!\S)({any_name})(?!\S)", found.group())}


def joint_examples(blocks: List[Block]) -> Iterator[Finding]:
    """Examples whose title joins the names of two definitions that lack an example of their own."""
    content = [b for b in blocks if b.kind != "support"]
    names = {title_words(name): b.id for b in content if b.kind == "def"
             for name in b.title.split(",")}
    names = {name: ident for name, ident in names.items() if name and name not in CONNECTIVES}
    runs: Dict[int, List[str]] = {}  # each example's index, with the definitions right before it
    run: List[str] = []
    for k, block in enumerate(content):
        if block.kind == "def":
            run = run + [block.id] if k and content[k - 1].kind == "def" else [block.id]
        elif block.kind == "exm":
            runs[k] = run
        elif block.kind != "exr":
            run = []
    joined = {k: joined_names(content[k].title, names) for k in runs}
    alone = {runs[k][-1] for k in runs if runs[k] and len(joined[k]) < 2}
    for k, both in joined.items():
        block = content[k]
        if len(both) < 2 or block.allowed or not both & set(runs[k]) or both <= alone:
            continue
        listed = " and ".join(f"#{i}" for i in sorted(both))
        yield Finding(
            "joint-example", block.id, block.source, block.line,
            f"#{block.id} illustrates {listed} together. Split it, so that each definition "
            "has its own example right after it (ai-config#7774).")


def stray_examples(blocks: List[Block]) -> Iterator[Finding]:
    """Examples that follow no definition or result in their section, or an exercise after it."""
    # The headings around the block, each with the last definition, result, or
    # exercise read in its section. A subsection starts with its parent's.
    open_sections: List[Tuple[int, str]] = [(0, "")]
    for block in blocks:
        if block.kind == "heading":
            level = len(block.text.split(None, 1)[0])
            while open_sections[-1][0] >= level:
                open_sections.pop()
            open_sections.append((level, open_sections[-1][1]))
            continue
        nested = [i for i in block.inner if i.split("-")[0] in (*TARGETS, "exr")]
        last = block.id if block.kind in (*TARGETS, "exr") else nested[-1] if nested else ""
        if last and block.kind != "exm":
            open_sections[-1] = (open_sections[-1][0], last)
        if block.kind != "exm" or block.allowed or block.refs:
            continue
        before = open_sections[-1][1]
        if before and not before.startswith("exr-"):
            continue
        why = (f"follows the exercise #{before}" if before
               else "has no definition or result before it in its section")
        yield Finding(
            "stray-example", block.id, block.source, block.line,
            f"#{block.id} {why}. If it is a worked question, make it an exercise "
            "with a solution. If it illustrates a definition or result, link to that "
            "in the example (psw#682).")


def partners(blocks: List[Block]) -> Dict[str, str]:
    """Each example's id, with the definition or result it follows.

    A heading ends the reach of a definition, and so does the end of the page.
    Prose may lead into the example, so it does not.
    """
    out: Dict[str, str] = {}
    last = ""
    for block in blocks:
        if block.kind in TARGETS:
            last = block.id
        elif block.kind == "heading":
            last = ""
        elif block.kind == "exm" and last:
            out[block.id] = last
    return out


def orphan_examples(old: Dict[str, List[Block]], new: Dict[str, List[Block]]) -> Iterator[Finding]:
    """Examples in the pages ``new`` that lost the definition or result they followed in ``old``."""
    before: Dict[str, Set[str]] = {}
    old_refs: Dict[str, Set[Tuple[bool, str]]] = {}
    for blocks in old.values():
        for example, partner in partners(blocks).items():
            before.setdefault(example, set()).add(partner)
        for block in blocks:
            if block.kind == "exm":
                old_refs.setdefault(block.id, set()).update(block.refs)
    old_ids, ids = ({i for blocks in pages.values() for b in blocks for i in (b.id, *b.inner)}
                    for pages in (old, new))
    for blocks in new.values():
        now = partners(blocks)
        seen: Set[str] = set()
        for block in blocks:
            seen.update((block.id, *block.inner))
            lost = before.get(block.id, set()) if block.kind == "exm" else set()
            # A partner that is new to the site is the old one renamed, or its replacement.
            replaced = now.get(block.id, "") not in old_ids | {""}
            if not lost or lost & seen or replaced or block.allowed:
                continue
            # A link counts when it leads somewhere, and names the lost partner or
            # the new one, or was added by the change that moved the example.
            links = {(local, r) for local, r in block.refs
                     if not r.startswith("exm-") and (not local or r in ids)}
            settled = any(r in lost for _, r in links) or (True, now.get(block.id, "")) in links
            if settled or links - old_refs[block.id]:
                continue
            gone = " and ".join(f"#{r}" for r in sorted(lost))
            yield Finding(
                "orphan-example", block.id, block.source, block.line,
                f"#{block.id} followed {gone}, which no longer comes before it. Move the "
                "example with it, or open the example with a sentence that says what it "
                "applies, with a link (psw#806).")


def read_pages(root: Path, names: List[str]) -> Dict[str, List[Block]]:
    """The blocks of each page in ``names`` under ``root``, without the subfiles."""
    return {name: page_blocks((root / name).resolve(), root.resolve()) for name in names
            if not Path(name).name.startswith("_") and (root / name).is_file()}


def page_findings(pages: Dict[str, List[Block]], rules: Set[str]) -> List[Finding]:
    """The findings that need one tree only, each reported once however many pages include it."""
    found: List[Finding] = []
    placed: Set[str] = set()  # examples that have their partner on some page
    for blocks in pages.values():
        if "missing-example" in rules:
            found.extend(missing_examples(blocks))
        if "exercise-only-definition" in rules:
            found.extend(exercise_only_definitions(blocks))
        if "misplaced-example" in rules:
            found.extend(misplaced_examples(blocks))
        if "joint-example" in rules:
            found.extend(joint_examples(blocks))
        if "stray-example" in rules:
            stray = list(stray_examples(blocks))
            found.extend(stray)
            placed.update({b.id for b in blocks if b.kind == "exm"} - {f.id for f in stray})
    return [f for f in dict.fromkeys(found) if f.rule != "stray-example" or f.id not in placed]


def main() -> int:
    base_ref = os.environ.get("CEP_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CEP_WHOLE_TREE", False)
    fail = diffscope.env_flag("CEP_FAIL", _DEFAULT_FAIL)
    globs = os.environ.get("CEP_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CEP_PATHS_IGNORE", "")))
    rules = set(os.environ.get("CEP_RULES", "").replace(",", " ").split()) or set(RULES)
    unknown = rules - set(RULES)
    if unknown:
        print(f"::error::unknown rule(s): {' '.join(sorted(unknown))}. "
              f"The rules are {', '.join(RULES)}.")
        return 2

    def pages(names: Optional[List[str]]) -> List[str]:
        # As in a git pathspec, a * also matches a slash.
        return [n for n in names or [] if any(fnmatch.fnmatchcase(n, g) for g in globs)]

    if not whole_tree and not base_ref:
        print("Skipping the example-placement check for this run (no base-ref given; "
              "not falling back to a whole-tree scan).")
        return 0
    pages_now = read_pages(Path.cwd(), pages(
        diffscope.git_paths(["ls-files", "--cached", "--others", "--exclude-standard"])))
    findings = page_findings(pages_now, rules)
    if not whole_tree:
        with tempfile.TemporaryDirectory() as tmp:
            base_root = basetree.base_snapshot(base_ref, Path(tmp))
            if base_root is None:
                print(f"::warning::Skipping the example-placement check for this run (could not "
                      f"read the tree at the merge base of '{base_ref}'; not falling back to a "
                      "whole-tree scan).")
                return 0
            pages_then = read_pages(base_root, pages(basetree.base_paths(base_ref)))
        before = page_findings(pages_then, rules | {"missing-example"})
        known = {(f.rule, f.id) for f in before}
        # A definition that had nothing after it is no worse for a new exercise.
        known |= {("exercise-only-definition", f.id) for f in before if f.rule == "missing-example"}
        # An older example is no worse for an exercise put before it.
        old = {i for blocks in pages_then.values() for b in blocks for i in (b.id, *b.inner)}
        findings = [f for f in findings if (f.rule, f.id) not in known
                    and not (f.rule == "stray-example" and f.id in old)]
        if "orphan-example" in rules:
            # A subfile may sit on one page with its definition and on another without.
            apart = {f.id for f in orphan_examples(pages_then, pages_then)}
            findings.extend(f for f in dict.fromkeys(orphan_examples(pages_then, pages_now))
                            if f.id not in apart)
    findings = [f for f in findings if not diffscope.ignored(f.source, ignores)]

    scope = "whole tree" if whole_tree else f"findings the merge base of {base_ref} does not have"
    print(f"Read {len(pages_now)} page(s) (scope: {scope}).")
    for f in findings:
        severity = "error" if fail and f.rule not in WARN_ONLY else "warning"
        print(f"::{severity} file={diffscope.escape_property(f.source)},line={f.line}::{f.rule}: {f.message} Mark a deliberate "
              "case with <!-- check-example-placement: allow: <reason> -->.")
    if not findings:
        print("Every new definition, result, and example has its partner.")
        return 0
    print(f"\n{len(findings)} finding(s).")
    return 1 if fail and any(f.rule not in WARN_ONLY for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
