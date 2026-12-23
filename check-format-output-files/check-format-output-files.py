#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a Quarto page that a per-format render would write over another format.

``quarto render --to FORMAT`` renders every page, even one whose front
matter does not list FORMAT, and names the output after the page. A page
with no ``revealjs`` entry therefore writes its deck to ``<stem>.html``,
replacing the notes page (mds ``linear-algebra.html``, 2026-10-28).

For each page, and each format in ``CFO_FORMATS``
(default ``revealjs pdf docx``), the page must:

- list the format under ``format:``; and
- give that entry an ``output-file`` (so it cannot reuse the HTML name).
  Quarto reads the key only directly under the entry, not deeper.

A page with no ``format:`` key, or with no front matter at all, is flagged too,
since ``--to`` renders it as well. So is a page that opens with a byte order
mark, because Quarto 1.8 does not read the front matter after one (gha#1299).
A page that sets ``redirect-stub: true`` or ``html-only: true`` in its
front matter is exempt.
It is an html-only redirect, and the per-format publish skips it for other
formats. The files that a Quarto project leaves out are skipped: any file or
directory whose name starts with ``_`` or ``.``, and a ``README``.
``action.yml`` sets the ``CFO_*`` environment variables the script reads.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_FORMATS = "revealjs pdf docx"
# The ignore list of Quarto's projectHiddenIgnoreGlob, for .qmd files.
DEFAULT_IGNORE = "**/_* **/_*/** **/.* **/.*/** **/README.qmd"
BOM = "\ufeff"
KEY = re.compile(r"""^\s*(?:"([^"]+)"|'([^']+)'|([\w.+-]+))\s*:(?:\s+(.*))?$""")


class Finding(NamedTuple):
    path: str
    line: Optional[int]
    message: str


def front_matter(lines: List[str]) -> Optional[Tuple[int, List[str]]]:
    """The first metadata block, as (0-based index of its first line, lines).

    Quarto reads a block below other text too, unless a blank line follows its
    ``---`` or it stands inside a code fence or an HTML comment. None when the
    page has no such block.
    """
    fence = None
    in_comment = False
    for i, raw in enumerate(lines):
        text = raw.strip()
        mark = re.match(r"(`{3,}|~{3,})(.*)$", text)
        if not fence and (in_comment or "<!--" in text):
            in_comment = text.rfind("-->") < (text.rfind("<!--") if "<!--" in text else 0)
        elif fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                fence = None
        elif mark:
            fence = mark.group(1)
        elif raw.rstrip() == "---" and i + 1 < len(lines) and lines[i + 1].strip():
            for j in range(i + 1, len(lines)):
                if lines[j].rstrip() in ("---", "..."):
                    return i + 1, lines[i + 1:j]
    return None


def is_redirect_stub(offset: int, fm: List[str]) -> bool:
    """True when the front matter sets ``redirect-stub`` or ``html-only`` true.

    The publish (quarto-publish/redirect-stubs.py) looks only at front matter
    on the page's first line, so a stub lower down is still rendered.
    """
    return offset == 1 and any(re.match(r"^(?:redirect-stub|html-only)\s*:\s*[\"']?true[\"']?\s*(#.*)?$", raw)
               for raw in fm)


def uncomment(text: str) -> str:
    """``text`` without its YAML comments (a ``#`` at the start or after a space)."""
    return re.sub(r"""("[^"\n]*"|'[^'\n]*')|(?:^|(?<=\s))#[^\n]*""",
                  lambda m: m.group(1) or "", text, flags=re.M).strip()


def without_anchor(text: str) -> str:
    """``text`` without the YAML anchor (``&name``) or tag (``!name``) it opens with."""
    return re.sub(r"^\s*(?:[&!][^\s,{}\[\]]*[ \t]*)+", "", text)


def flow_mapping(text: str) -> Dict[str, str]:
    """Each key of a ``{...}`` mapping and the text of its value."""
    parts, depth, quote = [""], 0, ""
    for char in text:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in "{[":
            depth += 1
            if depth == 1:
                continue
        elif char in "}]":
            depth -= 1
            if depth == 0:
                break
        elif char == "," and depth == 1:
            parts.append("")
            continue
        parts[-1] += char
    keys = (KEY.match(" ".join(part.split())) for part in parts)
    return {k.group(1) or k.group(2) or k.group(3): (k.group(4) or "").strip()
            for k in keys if k}


def block_mapping(lines: List[str]) -> Dict[str, Tuple[int, str]]:
    """Each top key of indented YAML: the 0-based index of its line, and its value.

    The value holds what follows the colon and the more deeply indented lines
    below it, so a nested key never reads as a top one.
    """
    found: Dict[str, Tuple[int, str]] = {}
    indent = current = None
    for i, raw in enumerate(lines):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        depth = len(raw) - len(raw.lstrip())
        indent = depth if indent is None else indent
        key = KEY.match(raw) if depth <= indent else None
        if key:
            current = key.group(1) or key.group(2) or key.group(3)
            found[current] = (i, without_anchor(uncomment(key.group(4) or "")))
        elif current:
            line, value = found[current]
            found[current] = (line, value + "\n" + raw)
    return found


def values(text: str) -> Dict[str, str]:
    """The keys directly under a value, whether it is a flow or a block mapping."""
    if without_anchor(uncomment(text)).startswith("{"):
        return flow_mapping(without_anchor(uncomment(text)))
    if text.split("\n")[0].strip():
        return {}
    return {key: value for key, (_, value) in block_mapping(text.split("\n")).items()}


def parse_formats(fm: List[str]) -> Optional[Dict[str, Dict]]:
    """Map each ``format:`` entry to {line, output_file}; None if no ``format:``.

    A line counts from 1 within ``fm``. A scalar such as ``format: html`` gives
    one entry, with ``scalar`` set.
    """
    top = block_mapping(fm)
    if "format" not in top:
        return None
    start, value = top["format"]
    if uncomment(value).startswith("{"):
        entries = {name: (start, body) for name, body in values(value).items()}
    elif value.split("\n")[0].strip():
        name = value.split("\n")[0].strip().strip("\"'")
        return {name: {"line": start + 1, "output_file": False, "scalar": True}}
    else:
        entries = {name: (start + line, body) for name, (line, body)
                   in block_mapping(value.split("\n")).items()}
    return {name: {"line": line + 1,
                   "output_file": uncomment(values(body).get("output-file", "")).lower()
                   not in ("", "~", "null", '""', "''")}
            for name, (line, body) in entries.items()}


def check_page(path: str, lines: List[str], required: List[str]) -> List[Finding]:
    marked = bool(lines) and lines[0].startswith(BOM)
    found = None if marked else front_matter(lines)
    if found is None or "format" not in block_mapping(found[1]):
        if found and is_redirect_stub(*found):
            return []
        lack = ("a byte order mark hides the front matter from Quarto" if marked
                else "no `format:` key" if found else "no front matter")
        remedy = "remove the mark" if marked else (
            "list %s with an `output-file`, or, if the project's `render:` list leaves this page out, "
            "name it in `paths-ignore`" % ", ".join(required))
        return [Finding(path, 1, "%s, so `--to %s` writes `<page>.html` over the notes page; %s"
                        % (lack, required[0], remedy))]
    offset, fm = found
    if is_redirect_stub(offset, fm):
        return []
    formats = parse_formats(fm) or {}
    for name, entry in formats.items():
        if entry.get("scalar"):
            return [Finding(path, offset + entry["line"],
                            "`format: %s` names one format and no options, but a per-format "
                            "publish renders %s under the default name; list each under "
                            "`format:` with an `output-file`" % (name, ", ".join(required)))]
    findings = []
    for fmt in required:
        if fmt not in formats:
            findings.append(Finding(
                path, 1,
                "`format:` omits %s, but a per-format publish renders it "
                "anyway under the default name; add `%s:` with an `output-file:` key"
                % (fmt, fmt)))
        elif not formats[fmt]["output_file"]:
            findings.append(Finding(
                path, offset + formats[fmt]["line"],
                "%s has no `output-file`, so it can overwrite the HTML page"
                % fmt))
    return findings


def tracked_files(globs: List[str]) -> List[str]:
    paths = diffscope.git_paths(["ls-files", "--"] + globs)
    if paths is None:
        raise SystemExit("check-format-output-files: git ls-files failed; run it inside a git checkout")
    return paths


def run(globs: List[str], patterns: List[str], required: List[str]) -> List[Finding]:
    ignores = diffscope.compile_ignores(patterns + DEFAULT_IGNORE.split())
    findings = []
    for path in tracked_files(globs):
        if diffscope.ignored(path, ignores):
            continue
        if not path.endswith(".qmd") or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            findings.extend(check_page(path, handle.read().splitlines(), required))
    return findings


def main() -> int:
    globs = os.environ.get("CFO_GLOBS", "").split() or ["*.qmd"]
    required = os.environ.get("CFO_FORMATS", "").split() or DEFAULT_FORMATS.split()
    ignore = os.environ.get("CFO_PATHS_IGNORE", "")
    patterns = diffscope.split_list(ignore)
    fail = os.environ.get("CFO_FAIL", "true").lower() != "false"
    findings = run(globs, patterns, required)
    level = "error" if fail else "warning"
    for f in findings:
        print("::%s file=%s,line=%d,title=Format output file::%s"
              % (level, diffscope.escape_property(f.path), f.line or 1, f.message))
    if not findings:
        print("check-format-output-files: every page names an output-file for %s"
              % ", ".join(required))
        return 0
    print("check-format-output-files: %d finding(s)" % len(findings))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
