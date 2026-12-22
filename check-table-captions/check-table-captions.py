#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a table with no ``#tbl-`` label and caption.

Every table needs a numbered caption (psw, "Captions are captions, not
headings"). Two bare pipe tables reached a practice midterm because nothing
checked for one (gha#1948). A caption that exists is judged by
``check-self-contained-captions``; this check asks whether there is one.

What counts as a table:

- a pipe table (a header row, then a row of dashes) or a grid table, at any
  indent, in a list item, or in a blockquote;
- an executable ``{r}`` or ``{julia}`` chunk that calls a function that prints
  a table (``kable``, ``gt``, ``flextable``, ``tbl_summary``, and the others in
  ``PRINTERS``), or a ``{python}`` chunk that calls ``.to_markdown()``. A chunk
  whose options hide the output passes, and so does a call whose result is
  assigned.

What satisfies it:

- a ``#tbl-`` or ``#fig-`` div around the table, with a caption as its last
  paragraph or in a ``tbl-cap`` (or ``fig-cap``) attribute;
- a caption, ``: Caption {#tbl-x}``, right after a Markdown table, or right
  before it when no other table takes it;
- on a chunk, a ``label`` that starts with ``tbl-`` and a ``tbl-cap`` option
  (or a ``caption`` argument to the call).

A table is reported when the diff adds any of its lines. The allow comment,
``<!-- check-table-captions: allow: <reason> -->``, goes on the line before
the table or chunk, or inside it. It needs a reason.

Not seen: simple, multiline, and HTML tables, a data frame printed by its
name, and a table from a function that is not listed. A subfile's table is
reported even when the page that includes the subfile puts it inside a
captioned div, so that table takes the allow comment.

The diff model, the globs, and the reporting come from ``check-write-idiom``'s
engine, and the float parsing from ``check-self-contained-captions``.

Configuration (environment variables, set by the composite action):
  CTC_BASE_REF, CTC_GLOBS, CTC_PATHS_IGNORE, CTC_FAIL, CTC_WHOLE_TREE: see
  ``check-write-idiom``. ``CTC_FAIL`` defaults to true.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    path = Path(__file__).resolve().parent.parent / name / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_for_tables", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


engine = _load_sibling("check-write-idiom")
captions = _load_sibling("check-self-contained-captions")

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"<!--\s*check-table-captions:\s*allow:\s*[^\s>-][^>]*-->")

QUOTE_RE = re.compile(r"^(?:\s*>)+")
DELIMITER_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:[|+]\s*:?-+:?\s*)*\|?\s*$")
GRID_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?\+(?:[-=:]+\+)+\s*$")
CAPTION_START_RE = re.compile(r"^\s*(?::|[Tt]able:)\s+(?=\S)")
CAPTION_ID_RE = re.compile(r"[{\s]#tbl-")
CAPTION_ATTR_RE = {kind: re.compile(rf"\b{kind}-cap\s*=\s*[\"'][^\"']") for kind in ("tbl", "fig")}

EXECUTABLE_RE = re.compile(r"^\s*\{(r|python|julia)\b([^}]*)\}", re.IGNORECASE)
OPTION_RE = re.compile(r"^\s*#\|\s?([\w.-]+)\s*:\s*(.*?)\s*$")
NESTED_OPTION_RE = re.compile(r"^\s*#\|\s{2,}\S")
PRINTERS = (
    "kable", "kbl", "gt", "flextable", "as_flex_table", "as_gt", "datatable",
    "tbl_summary", "tbl_regression", "tbl_merge", "tbl_stack", "pander", "print_md")
CALL_RE = {
    "r": re.compile(r"(?<![\w.])(?:[\w.]+::)?(?:" + "|".join(PRINTERS) + r")\s*\("),
    "python": re.compile(r"\.to_markdown\s*\("),
}
ASSIGN_RE = re.compile(r"^\s*[\w.$@\[\]\"']+\s*(?:<<?-|=(?!=))")
CONTINUES_RE = re.compile(r"(?:\|>|%>%|[-+*/,(\[{&|=~]|<-)\s*$")
CODE_COMMENT_RE = re.compile(r"(?:^|\s)#.*")
STRING_RE = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'")
CAPTION_ARG_RE = re.compile(r"\bcaption\s*=\s*(?!NULL\b|None\b)\S")
LABS_RE = re.compile(r"\blabs\s*\([^)]*\)")
HIDDEN = {("eval", "false"), ("include", "false"), ("output", "false"), ("results", "hide")}
FALSE_WORDS = {"f", "false", "no"}

MESSAGE = (
    "This {what} has no numbered caption (gha#1948). Fix: {fix}, or mark a "
    "deliberate exception, such as a layout table, with "
    "<!-- check-table-captions: allow: <reason> --> on the line before it."
)
FIX_MARKDOWN = "put it in a `::: {#tbl-...}` div whose last paragraph is the caption"
FIX_CHUNK = "give the chunk `#| label: tbl-...` and `#| tbl-cap: ...`"


class Table(NamedTuple):
    start: int  # 1-based first line
    end: int  # 1-based last line
    what: str  # "table" or "chunk that prints a table"


class Finding(NamedTuple):
    line: int
    what: str


def visible_lines(lines: List[str]) -> List[str]:
    """Each line outside code blocks, with comments removed, or an empty one."""
    ods = captions.ods
    out: List[str] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    for text in lines:
        if fence is None:
            text, in_comment = ods.strip_comments(text, in_comment)
        m = ods.FENCE_RE.match(text)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
            out.append("")
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            out.append("")
        else:
            out.append(text)
    return out


def markdown_tables(text: List[str]) -> List[Table]:
    """The pipe and grid tables in the visible lines ``text``."""
    found: List[Table] = []
    i = 0
    while i < len(text):
        below = text[i + 1] if i + 1 < len(text) else ""
        if GRID_RE.match(text[i]):
            pattern = re.compile(r"^\s*[+|]")
        elif "|" in text[i] and "|" in below and DELIMITER_RE.match(below):
            pattern = re.compile(r"\|")
        else:
            i += 1
            continue
        end = i + 1
        while end < len(text) and pattern.search(text[end]) and not CAPTION_START_RE.match(text[end]):
            end += 1
        found.append(Table(i + 1, end, "table"))
        i = end
    return found


def caption_spans(text: List[str]) -> List[Tuple[int, int, bool]]:
    """(first line, last line, numbered) of each ``: Caption`` paragraph."""
    found: List[Tuple[int, int, bool]] = []
    for start, line in enumerate(text, 1):
        m = CAPTION_START_RE.match(line)
        if not m or line[m.end():].startswith("{"):
            continue
        end = start
        while end < len(text) and text[end].strip():
            end += 1
        last = text[end - 1].rstrip()
        attrs = last[last.rfind("{"):] if last.endswith("}") and "{" in last else ""
        found.append((start, end, bool(CAPTION_ID_RE.search(attrs))))
    return found


def captioned_by_line(tables: List[Table], text: List[str]) -> Set[int]:
    """Start lines of the tables that a numbered caption paragraph belongs to.

    Pandoc gives a caption to the table before it, and otherwise to the one
    after it.
    """
    owners: Set[int] = set()
    for start, end, numbered in caption_spans(text):
        before = [t for t in tables if t.end < start and not "".join(text[t.end:start - 1]).strip()]
        after = [t for t in tables if t.start > end and not "".join(text[end:t.start - 1]).strip()]
        owner = (before or after or [None])[0]
        if owner is not None and numbered:
            owners.add(owner.start)
    return owners


def chunk_options(header: str, body: List[str]) -> dict:
    """A chunk's options, from its header and its ``#|`` lines."""
    options = {}
    label = re.match(r"\s*,?\s*([\w-]+)\s*(?:,|$)", header)
    if label:
        options["label"] = label.group(1)
    for name, value in re.findall(r"([\w.-]+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^,\s]+)", header):
        options[name.replace(".", "-")] = value.strip("\"'")
    for index, line in enumerate(body):
        m = OPTION_RE.match(line)
        if not m:
            continue
        value = m.group(2)
        if not value.startswith(("\"", "'")):
            value = CODE_COMMENT_RE.sub("", value)
        if not value and index + 1 < len(body) and NESTED_OPTION_RE.match(body[index + 1]):
            value = body[index + 1].strip()
        options[m.group(1).replace(".", "-")] = value.strip().strip("\"'")
    return options


def is_hidden(options: dict) -> bool:
    """Whether the options keep the chunk's output off the page."""
    def norm(value: str) -> str:
        return "false" if value.lower() in FALSE_WORDS else value.lower()
    return any(norm(options.get(name, "")) == value for name, value in HIDDEN)


def prints_table(engine_name: str, code: List[str]) -> bool:
    """Whether a statement calls a table printer and does not assign it."""
    pattern = CALL_RE["python" if engine_name == "python" else "r"]
    depth = 0
    assigned = continued = False
    for line in code:
        if depth <= 0 and not continued:
            depth = 0
            assigned = bool(ASSIGN_RE.match(line))
        if not assigned and pattern.search(line):
            return True
        depth += sum(line.count(c) for c in "([{") - sum(line.count(c) for c in ")]}")
        continued = bool(CONTINUES_RE.search(line))
    return False


def table_chunks(lines: List[str]) -> List[Tuple[Table, bool]]:
    """Each chunk that prints a table, and whether it carries its own caption."""
    ods = captions.ods
    found: List[Tuple[Table, bool]] = []
    fence: Optional[Tuple[str, int, int, Optional[Tuple[str, str]]]] = None
    in_comment = False
    for number, text in enumerate(lines, 1):
        if fence is None:
            text, in_comment = ods.strip_comments(text, in_comment)
        m = ods.FENCE_RE.match(text)
        if fence is None:
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                info = EXECUTABLE_RE.match(m.group(2))
                fence = (m.group(1)[0], len(m.group(1)), number,
                         (info.group(1).lower(), info.group(2)) if info else None)
            continue
        if not (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip()):
            continue
        start, info_parts = fence[2], fence[3]
        fence = None
        if info_parts is None:
            continue
        body = lines[start:number - 1]
        code = [CODE_COMMENT_RE.sub("", STRING_RE.sub("''", line)) for line in body]
        options = chunk_options(info_parts[1], body)
        if not prints_table(info_parts[0], code) or is_hidden(options):
            continue
        own = options.get("label", "").startswith("tbl-") and (
            bool(options.get("tbl-cap"))
            or bool(CAPTION_ARG_RE.search(LABS_RE.sub("", "\n".join(code)))))
        found.append((Table(start, number, "chunk that prints a table"), own))
    return found


def in_captioned_float(table: Table, floats) -> bool:
    """Whether a ``#tbl-`` or ``#fig-`` div around ``table`` has a caption."""
    for start, end, attrs, caption in floats:
        if not start < table.start <= table.end < end:
            continue
        if any(f"#{kind}-" in attrs and attr.search(attrs) for kind, attr in CAPTION_ATTR_RE.items()):
            return True
        if caption is not None and (caption.start > table.end or caption.end < table.start):
            return True
    return False


def scan_file(lines: List[str], keep: Optional[Set[int]] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``: the kept tables with no caption."""
    lines = [QUOTE_RE.sub("", line) for line in lines]
    text = visible_lines(lines)
    # A caption paragraph's own attributes are read here, not by scan_floats,
    # whose pattern for them is slow on a long line of open braces.
    floats = captions.scan_floats(
        [line.replace("{", "(") if CAPTION_START_RE.match(line) else line for line in lines])
    tables = markdown_tables(text)
    captioned = captioned_by_line(tables, text)
    candidates = [(table, table.start in captioned) for table in tables] + table_chunks(lines)
    found: List[Finding] = []
    for table, own in sorted(candidates):
        if keep is not None and not any(table.start <= n <= table.end for n in keep):
            continue
        if own or in_captioned_float(table, floats):
            continue
        if any(ALLOW_RE.search(line) for line in lines[max(0, table.start - 2):table.end]):
            continue
        found.append(Finding(table.start, table.what))
    return found, len(lines)


scan_file.wants_scope = True


def format_message(finding: Finding) -> str:
    fix = FIX_MARKDOWN if finding.what == "table" else FIX_CHUNK
    return MESSAGE.format(what=finding.what, fix=fix)


def main() -> int:
    os.environ.setdefault("CTC_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CTC_", name="table-captions",
        clean="Every examined table has a numbered caption.",
        summary="hold a table with no numbered caption.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
