#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a Mermaid diagram whose visual styles carry meaning that no key explains.

psw's rule (Morrison-Lab/psw#864): every visual encoding that carries meaning
in a figure gets a key, on the figure or in its caption. A plotting library
usually draws a legend; a Mermaid diagram does not, which is how the CSCI 201
calendar's week diagrams shipped solid and dashed arrows with no key
(Morrison-Lab/gha#2568).

A diagram is a ``{mermaid}`` chunk or a ``mermaid`` fence in a Markdown file,
with its body read from a ``%%| file:`` path when the chunk names one. Only
``flowchart`` and ``graph`` diagrams are read: in a sequence, class or state
diagram a dashed line follows UML's own convention.

Four encodings are detected, each only when the diagram uses more than one
style of it (a diagram drawn with every link dashed, or every node the same
fill, needs no key):

- dashed: a dotted link (``-.->``, ``-.-``) beside a solid or thick one, a
  ``linkStyle`` with ``stroke-dasharray``, or nodes whose
  ``stroke-dasharray`` differs;
- thick: a thick link (``==>``, ``===``) beside a thin one, a ``linkStyle``
  with ``stroke-width``, or nodes whose ``stroke-width`` differs;
- color: nodes whose ``fill``, ``stroke`` or ``color`` differs, or a
  ``linkStyle`` with ``stroke`` or ``color``;
- bold: nodes whose ``font-weight`` differs.

A node's style comes from ``style`` lines, from ``classDef`` through ``class``
lines and ``:::name``, and from ``classDef default``; a node with none takes
the default.

A key counts when its words appear in the chunk's ``fig-cap``, in the text
of an enclosing ``#fig-`` div (where Quarto takes the caption from), or in
the 3 non-blank lines of text before the opening fence. Each encoding needs
its own words (``KEY_WORDS``).

``<!-- check-figure-keys: allow: <reason> -->`` on the line before the
opening fence, or before the enclosing ``#fig-`` div, exempts the diagram. A
pragma with no reason exempts nothing.

Design notes, in the model of ``check-equation-labels``:

- **Diff-scoped by default.** A diagram is reported when the diff adds a line
  from its opening fence through its closing one. A moved line (deleted with
  the same text) is not new. A change to a ``file:`` diagram alone is not
  seen.
- **Skip, not fall back.** With no base ref, or an uncomputable diff, the
  check skips with a warning. ``CFK_WHOLE_TREE=true`` measures a corpus.
- **Warn-only by default** (``CFK_FAIL`` defaults to false) until a measured
  corpus shows its findings are real.

Configuration (environment variables, set by the composite action):
  CFK_BASE_REF, CFK_GLOBS, CFK_PATHS_IGNORE, CFK_FAIL, CFK_WHOLE_TREE.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md *.Rmd"
_DEFAULT_FAIL = False
KINDS = ("dashed", "thick", "color", "bold")

ALLOW_RE = re.compile(r"<!--\s*check-figure-keys:\s*allow:\s*(\S[^>]*?)\s*-->")
MERMAID_INFO_RE = re.compile(r"^\{?\s*\.?mermaid\b")
OPTION_RE = re.compile(r"^\s*%%\|\s*([\w.-]+)\s*:\s*(.*?)\s*$")
OPTION_LINE_RE = re.compile(r"^\s*%%\|( *)(\S.*?)\s*$")
DIV_OPEN_RE = re.compile(r"^\s*(:{3,})\s*(\{[^}]*\}|[\w-]+)\s*$")
DIV_CLOSE_RE = re.compile(r"^\s*:{3,}\s*$")
DIAGRAM_TYPE_RE = re.compile(r"^\s*(flowchart|graph)\b", re.I)

_COLOR_NAMES = (r"red|blue|green|yellow|orange|purple|pink|gr[ae]y|black|white|"
                r"brown|cyan|magenta|teal|violet|gold|navy|maroon|olive|lime")
KEY_WORDS = {
    "dashed": re.compile(r"\b(dash\w*|dott\w*|broken)\b", re.I),
    "thick": re.compile(r"\b(thick\w*|bold\w*|heav\w*|double|wide|wider)\b", re.I),
    "color": re.compile(rf"\b(colou?r\w*|shad\w*|fill\w*|tint\w*|{_COLOR_NAMES})\b",
                        re.I),
    "bold": re.compile(r"\bbold\w*\b", re.I),
}

# Per kind: what the diagram does, what the key must explain, and an example.
_WORDING = {
    "dashed": ("a dashed line", "line style", "A dashed arrow marks ..."),
    "thick": ("a thick line", "line width", "A thick border marks ..."),
    "color": ("each color", "color", "Blue boxes are ..."),
    "bold": ("bold text", "text weight", "Topics in bold are ..."),
}

# Statements that are not node or link lines.
_KEYWORD_RE = re.compile(
    r"^\s*(style|classDef|class|click|linkStyle|subgraph|end|direction|"
    r"flowchart|graph|%%)\b", re.I)
_QUOTED_RE = re.compile(r'"[^"]*"')
_BRACKETS = (re.compile(r"\[[^\[\]]*\]"), re.compile(r"\([^()]*\)"),
             re.compile(r"\{[^{}]*\}"))
_EDGE_TEXT_RE = re.compile(r"\|[^|]*\|")
# Links with text written inline: `-. text .->`, `== text ==>`, `-- text -->`.
_TEXT_LINKS = (
    (re.compile(r"(?<![-.=])-\.\s[^>=]*?\s\.+-(>?)"), r" -.-\1 "),
    (re.compile(r"(?<![-=])==\s[^->=]*?\s={2,}(>?)"), r" ===\1 "),
    (re.compile(r"(?<![-.=])--\s[^->=]*?\s-{2,}(>?)"), r" ---\1 "),
)
LINK_RE = re.compile(r"(?:<|(?<!\w)[ox])?(?:-\.+-|={2,}|-{2,}|~{3,})(?:>|[ox](?!\w))?")
_ID_RE = re.compile(r"^(\w+)")
_CLASS_SHORT_RE = re.compile(r"(\w+)\s*(?:\[\]|\(\)|\{\})*:::(\w+)")


class Finding(NamedTuple):
    start: int     # 1-based opening fence line
    end: int       # 1-based closing fence line
    kind: str      # one of KINDS
    evidence: str  # the Mermaid source that uses the encoding


class _Fence(NamedTuple):
    start: int  # 0-based
    end: int    # 0-based closing line (last line when unclosed)
    info: str


def _props(spec: str) -> Dict[str, str]:
    """``fill:#fff,stroke-width:4px`` as a dict of lower-case keys and values."""
    out: Dict[str, str] = {}
    for part in spec.split(","):
        if ":" in part:
            key, value = part.split(":", 1)
            value = value.replace("!important", "").strip().lower()
            out[key.strip().lower()] = value
    return out


def _strip_labels(line: str) -> str:
    text = _QUOTED_RE.sub('""', line)
    changed = True
    while changed:
        changed = False
        for pat in _BRACKETS:
            new = pat.sub(lambda m: m.group(0)[0] + m.group(0)[-1], text)
            changed = changed or new != text
            text = new
    text = _EDGE_TEXT_RE.sub(" ", text)
    for pat, repl in _TEXT_LINKS:
        text = pat.sub(repl, text)
    return text


def _link_kind(token: str) -> str:
    if "~" in token:
        return "invisible"
    if "." in token:
        return "dotted"
    if "=" in token:
        return "thick"
    return "solid"


def _node_value(props: Dict[str, str], kind: str) -> Tuple[str, ...]:
    keys = {"dashed": ("stroke-dasharray",), "thick": ("stroke-width",),
            "color": ("fill", "stroke", "color"), "bold": ("font-weight",)}[kind]
    values = tuple(props.get(k, "") for k in keys)
    if kind == "bold":
        weight = values[0]
        bold = weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600)
        return ("bold" if bold else "",)
    return values


def encodings(body: List[str]) -> Dict[str, str]:
    """The styled encodings a flowchart uses, each with its evidence."""
    lines = [ln for ln in body if not ln.strip().startswith("%%")]
    first = next((ln for ln in lines if ln.strip()), "")
    if not DIAGRAM_TYPE_RE.match(first):
        return {}
    class_defs: Dict[str, Dict[str, str]] = {}
    node_styles: Dict[str, Dict[str, str]] = {}
    node_classes: Dict[str, List[str]] = {}
    nodes: Set[str] = set()
    link_kinds: List[str] = []
    found: Dict[str, str] = {}

    for raw in lines:
        stripped = raw.strip()
        head = stripped.split(None, 1)
        word = head[0] if head else ""
        rest = head[1] if len(head) > 1 else ""
        if word == "classDef" and rest:
            names, _, spec = rest.partition(" ")
            for name in names.split(","):
                class_defs.setdefault(name, {}).update(_props(spec))
            continue
        if word == "class" and rest:
            ids, _, names = rest.partition(" ")
            for node in ids.split(","):
                nodes.add(node)
                node_classes.setdefault(node, []).extend(names.split(","))
            continue
        if word == "style" and rest:
            node, _, spec = rest.partition(" ")
            nodes.add(node)
            node_styles.setdefault(node, {}).update(_props(spec))
            continue
        if word == "linkStyle" and rest:
            which, _, spec = rest.partition(" ")
            if which == "default":
                continue
            props = _props(spec)
            if "stroke-dasharray" in props:
                found.setdefault("dashed", "linkStyle stroke-dasharray")
            if "stroke-width" in props:
                found.setdefault("thick", "linkStyle stroke-width")
            if "stroke" in props or "color" in props:
                found.setdefault("color", "linkStyle stroke")
            continue
        if _KEYWORD_RE.match(raw):
            continue
        text = _strip_labels(raw)
        for m in _CLASS_SHORT_RE.finditer(text):
            node_classes.setdefault(m.group(1), []).append(m.group(2))
        text = text.replace(":::", " ::: ")
        link_kinds.extend(_link_kind(t.group(0)) for t in LINK_RE.finditer(text))
        for piece in re.split(LINK_RE.pattern + r"|&", text):
            m = _ID_RE.match(piece.strip())
            if m:
                nodes.add(m.group(1))

    visible = [k for k in link_kinds if k != "invisible"]
    if "dotted" in visible and any(k != "dotted" for k in visible):
        tokens = sorted({t.group(0) for raw in lines for t in
                         LINK_RE.finditer(_strip_labels(raw)) if "." in t.group(0)})
        found["dashed"] = " ".join(tokens) or "-.->"
    if "thick" in visible and any(k != "thick" for k in visible):
        found["thick"] = "==>"

    default = dict(class_defs.get("default", {}))
    for kind, evidence in (("dashed", "stroke-dasharray"), ("thick", "stroke-width"),
                           ("color", "fill/stroke"), ("bold", "font-weight:bold")):
        if kind in found:
            continue
        values = set()
        for node in nodes:
            props = dict(default)
            for name in node_classes.get(node, []):
                props.update(class_defs.get(name, {}))
            props.update(node_styles.get(node, {}))
            values.add(_node_value(props, kind))
        if len(values) >= 2:
            found[kind] = evidence
    return found


def _dashed_arrows(evidence: str) -> bool:
    return "." in evidence and "linkStyle" not in evidence


def _what(kind: str, evidence: str) -> str:
    if kind == "dashed":
        noun = "arrows" if _dashed_arrows(evidence) else "lines"
        return f"draws dashed {noun} ({evidence})"
    if kind == "thick":
        return f"draws thick lines ({evidence})"
    if kind == "color":
        return f"draws nodes or links in different colors ({evidence})"
    return f"sets some labels in bold ({evidence})"


def format_message(f: Finding) -> str:
    meaning, aspect, example = _WORDING[f.kind]
    if f.kind == "dashed" and _dashed_arrows(f.evidence):
        meaning = "a dashed arrow"
    return (f"This Mermaid diagram {_what(f.kind, f.evidence)}, but its caption "
            f"and the 3 lines of text before it never say what {meaning} means. "
            f"Say what each {aspect} means in the fig-cap, for example "
            f"\"{example}\". If the key is drawn inside the diagram, or the "
            f"encoding means nothing, add <!-- check-figure-keys: allow: "
            f"<reason> --> on the line before the fence.")


def _chunk_options(body: List[str]) -> Dict[str, str]:
    opts: Dict[str, str] = {}
    key_indent: Optional[int] = None
    last_key: Optional[str] = None
    for raw in body:
        cm = OPTION_LINE_RE.match(raw)
        if not cm:
            continue
        indent = len(cm.group(1))
        om = OPTION_RE.match(raw)
        if last_key is not None and key_indent is not None and indent > key_indent:
            opts[last_key] += " " + cm.group(2)
        elif om:
            key_indent, last_key = indent, om.group(1).replace(".", "-").lower()
            opts[last_key] = om.group(2)
    return opts


def _structure(lines: List[str]):
    """Fences, ``#fig-`` div spans, and each line's text with comments masked."""
    fences: List[_Fence] = []
    fig_divs: List[Tuple[int, int]] = []
    masked: List[str] = [""] * len(lines)
    stack: List[Tuple[int, bool]] = []
    fence: Optional[Tuple[int, str, str]] = None  # (start, delimiter, info)
    in_comment = False
    for i, raw in enumerate(lines):
        if fence is not None:
            m = mdmask.FENCE_RE.match(raw)
            if m and m.group(1)[0] == fence[1][0] and len(m.group(1)) >= len(fence[1]) \
                    and not m.group(2):
                fences.append(_Fence(fence[0], i, fence[2]))
                fence = None
            continue
        text, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        m = mdmask.FENCE_RE.match(text)
        if m:
            fence = (i, m.group(1), raw[m.end(1):].strip())
            continue
        if DIV_CLOSE_RE.match(text):
            if stack:
                start, is_fig = stack.pop()
                if is_fig:
                    fig_divs.append((start, i))
            continue
        dm = DIV_OPEN_RE.match(text)
        if dm:
            stack.append((i, "#fig-" in dm.group(2)))
            continue
        masked[i] = text
    if fence is not None:
        fences.append(_Fence(fence[0], len(lines) - 1, fence[2]))
    return fences, fig_divs, masked


def _read_file_body(path: str, ref: str) -> List[str]:
    target = os.path.normpath(os.path.join(os.path.dirname(path), ref.strip("\"' ")))
    return diffscope.read_lines(target) or []


def scan_file(lines: List[str], path: str = "") -> List[Finding]:
    """Each encoding a Mermaid diagram in ``lines`` uses with no key."""
    fences, fig_divs, masked = _structure(lines)
    fence_ends = {f.end for f in fences}
    findings: List[Finding] = []
    for fence in fences:
        if not MERMAID_INFO_RE.match(fence.info):
            continue
        body = lines[fence.start + 1:fence.end]
        opts = _chunk_options(body)
        if opts.get("file") and path:
            body = _read_file_body(path, opts["file"])
        used = encodings(body)
        if not used:
            continue
        div = next((d for d in sorted(fig_divs, key=lambda d: d[0], reverse=True)
                    if d[0] < fence.start and d[1] > fence.end), None)
        allow_lines = [fence.start - 1] + ([div[0] - 1] if div else [])
        if any(0 <= j and ALLOW_RE.search(lines[j]) for j in allow_lines):
            continue
        key_text = [opts.get("fig-cap", "")]
        if div:
            key_text += [masked[j] for j in range(div[0] + 1, div[1])]
        prior: List[str] = []
        j = fence.start - 1
        while j >= 0 and len(prior) < 3 and j not in fence_ends:
            if masked[j].strip():
                prior.append(masked[j])
            j -= 1
        key_text += prior
        joined = " ".join(key_text)
        for kind in KINDS:
            if kind in used and not KEY_WORDS[kind].search(joined):
                findings.append(Finding(fence.start + 1, fence.end + 1, kind,
                                        used[kind]))
    return findings


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for f in scan_file(content, rel):
            if keep is None or any(f.start <= n <= f.end for n in keep):
                findings.append((rel, f))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CFK_BASE_REF", "").strip()
    globs = os.environ.get("CFK_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CFK_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CFK_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CFK_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the figure key check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every diagram the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"(scope: {scope}).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.start}::{format_message(f)}")
    if not report.findings:
        print("Every examined Mermaid diagram keys the styles it uses.")
        return 0
    print(f"\n{len(report.findings)} styled encoding(s) with no key.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
