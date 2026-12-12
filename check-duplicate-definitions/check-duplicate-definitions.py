#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a definition or result that a PR adds or edits when it duplicates one
that already exists, in this repository or on another lab notes site.

The rule (psw, "Link an earlier site's definition instead of defining a
concept again"; Morrison-Lab/gha#1994; Ezra, 2026-12-09: "should we add
checks for duplication any time a PR adds or edits a definition or result?")
is that each concept is defined once, on the earliest site in the course
sequence that needs it, and every other page links that definition.

A definition or result is a ``#def-``, ``#thm-``, ``#lem-``, ``#cor-`` or
``#prp-`` div (``prefixes``). Its names are:

- its title (the first heading inside the div, or a ``title=`` attribute),
  split for a ``#def-`` div into the term and the aliases listed in
  parentheses or after commas ("Risk (expected loss, true risk)");
- for a ``#def-`` div, every bold term in its body.

A div the diff touches is reported when:

1. **Same id, same repository**: another div in another file has its id.
2. **Same name, same repository**: another div of the same kind
   (definition, or result) shares one of its names.
3. **Same id or name on another site**: a site named in ``sites`` lists
   the id, or a title with one of its names, in its published
   ``anchor-index.json`` (version 2 carries titles, Morrison-Lab/qwt#231).
   ``sites`` lists the sites earlier in the course sequence, whose
   definitions this one should link; ``warn-sites`` lists later or sibling
   sites, which only warn, since the fix there may be to move their copy here.

Divs whose prefix is in ``id-prefixes`` (such as ``exm rem exr``) are
compared by id only, rule 1 and the id half of rule 3, since their titles
("Further reading", "Example") repeat on purpose (Morrison-Lab/mcs#235).

Names are compared exactly after normalization: lower case, Markdown, math
and punctuation removed, and a plural ``s`` dropped from each word.
A near match (a reworded title) is left to review.

A div whose concept really differs carries
``<!-- local-definition-ok: <how this one differs> -->`` inside it,
and ``paths-ignore`` exempts whole paths, such as outtakes.

Design notes, in the model of ``check-tree-lists``:

- **Diff-scoped by default.** A div is reported only when it holds a line
  the diff adds, so the corpus's existing duplicates are not reflagged until
  someone edits them. The whole repository is parsed, since the other copy
  can sit in any file. ``CDD_WHOLE_TREE=true`` checks every div, which
  measures a corpus.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning.
- **Blocking by default** (``CDD_FAIL`` defaults to true).
- **A site index that cannot be read is a warning**, never a silent pass:
  the run says which site it could not check.

Configuration (environment variables, set by the composite action):
  CDD_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CDD_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CDD_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CDD_FAIL          "false" => warn only; default "true".
  CDD_WHOLE_TREE    "true" => check every div, not only touched ones.
  CDD_PREFIXES      Space-separated div id prefixes
                    (default: 'def thm lem cor prp').
  CDD_ID_PREFIXES   Space-separated div id prefixes compared by id only
                    (default: none).
  CDD_SITES         Space/comma-separated sites whose matches fail.
  CDD_WARN_SITES    Space/comma-separated sites whose matches warn.
  CDD_INDEX_URL     URL template with {site} (default: the lab's Pages URL).
  CDD_INDEX_FILES   Space/comma-separated site=path pairs read from disk
                    instead of the URL (tests and offline runs).
"""

import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ods = _load_sibling("check-one-div-per-subfile")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
DEFAULT_PREFIXES = "def thm lem cor prp"
DEFAULT_INDEX_URL = "https://morrison-lab.github.io/{site}/anchor-index.json"
_DEFAULT_FAIL = True
MIN_NAME_LEN = 3

ADVICE = (
    "link that definition instead of defining the concept again "
    "(psw: \"Link an earlier site's definition instead of defining a concept "
    "again\"), or, if the concept differs, add "
    "<!-- local-definition-ok: <how this one differs> --> inside the div"
)

ID_RE = re.compile(r"#([A-Za-z]+)-[\w:.-]+")
TITLE_ATTR_RE = re.compile(r"""\btitle\s*=\s*(?:"([^"]*)"|'([^']*)')""")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
EXEMPT_RE = re.compile(r"<!--\s*local-definition-ok:\s*(?!-->)\S")
MATH_RE = re.compile(r"\$\$.*?\$\$|\$[^$]*\$|\\\(.*?\\\)|\\\[.*?\\\]", re.S)
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
CROSSREF_RE = re.compile(r"@[A-Za-z]+-[\w.-]+")


class Div(NamedTuple):
    path: str
    start: int   # 1-based line of the opening fence
    end: int     # 1-based line of the closing fence
    ident: str   # without the leading '#'
    prefix: str
    names: Tuple[str, ...]  # normalized
    exempt: bool


def kind(prefix: str) -> str:
    """Definitions are compared with definitions, results with results."""
    return "definition" if prefix == "def" else "result"


def normalize(text: str) -> str:
    """Lower case, with Markdown, math and punctuation removed."""
    text = mdmask.replace_comments(text, " ")
    text = LINK_RE.sub(r"\1", text)
    text = MATH_RE.sub(" ", text)
    text = CROSSREF_RE.sub(" ", text)
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9' -]+", " ", text)
    text = re.sub(r"(?<![a-z])'|'(?![a-z])", " ", text)
    words = []
    for word in text.replace("-", " ").split():
        if word.endswith("'s"):
            word = word[:-2]
        # "bias", "basis" and "class" are not plurals.
        if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is", "us", "ias")):
            word = word[:-1]
        words.append(word)
    return " ".join(words)


def split_title(title: str, prefix: str) -> List[str]:
    """A definition title's term and aliases; a result title whole."""
    title = mdmask.replace_comments(title, " ")
    if prefix != "def":
        return [title]
    parts: List[str] = []
    depth = 0
    current = ""
    for ch in title:
        if ch in "([" :
            depth += 1
            if depth == 1:
                parts.append(current)
                current = ""
                continue
        elif ch in ")]":
            depth = max(depth - 1, 0)
            if depth == 0:
                parts.append(current)
                current = ""
                continue
        elif ch in ",;" and depth <= 1:
            parts.append(current)
            current = ""
            continue
        current += ch
    parts.append(current)
    out = []
    for part in parts:
        part = re.sub(r"^\s*(?:also called|or|aka)\s+", "", part.strip())
        if part:
            out.append(part)
    return out


def usable(name: str) -> bool:
    return len(name.replace(" ", "")) >= MIN_NAME_LEN


def names_from(raw: List[str]) -> Tuple[str, ...]:
    """Normalized names, skipping any that hold math.

    A name with math in it ("$\\ell_1$ regularization") loses its symbols
    when normalized, and the rest ("regularization") names something else.
    """
    names: List[str] = []
    for item in raw:
        if MATH_RE.search(item) or "\\" in item:
            continue
        name = normalize(item)
        if usable(name) and name not in names:
            names.append(name)
    return tuple(names)


def div_names(prefix: str, attrs: str, body: List[str]) -> Tuple[str, ...]:
    """Normalized names of one div: title parts, and bold terms for a def."""
    raw: List[str] = []
    m = TITLE_ATTR_RE.search(attrs)
    title = (m.group(1) or m.group(2)) if m else ""
    depth = 0
    for line in body[1:-1]:
        dm = ods.DIV_RE.match(line)
        if dm:
            depth += 1 if dm.group(2) else -1
            continue
        if not title and depth == 0:
            hm = HEADING_RE.match(line)
            if hm:
                title = hm.group(1)
    if title:
        raw.extend(split_title(title, prefix))
    if prefix == "def":
        text = "\n".join(body[1:-1])
        text = mdmask.replace_comments(text, " ")
        for bm in BOLD_RE.finditer(text):
            raw.append(bm.group(1) or bm.group(2))
    return names_from(raw)


def scan_divs(path: str, lines: List[str], prefixes: Set[str]) -> List[Div]:
    """Every labelled definition or result div outside code and comments."""
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    stack: List[Tuple[int, str]] = []
    found: List[Div] = []
    for idx, raw in enumerate(lines):
        if fence is None:
            raw, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = ods.DIV_RE.match(raw)
        if not dm:
            continue
        if dm.group(2):
            stack.append((idx + 1, dm.group(2)))
            continue
        if not stack:
            continue
        start, attrs = stack.pop()
        im = ID_RE.search(attrs)
        if not im or im.group(1) not in prefixes:
            continue
        body = lines[start - 1:idx + 1]
        found.append(Div(
            path=path, start=start, end=idx + 1,
            ident=im.group(0)[1:], prefix=im.group(1),
            names=div_names(im.group(1), attrs, body),
            exempt=any(EXEMPT_RE.search(line) for line in body),
        ))
    return found


class Entry(NamedTuple):
    """One definition or result on another site."""
    site: str
    ident: str
    page: str
    prefix: str
    names: Tuple[str, ...]


def parse_index(site: str, data: dict, prefixes: Set[str]) -> List[Entry]:
    """The definition and result entries of one site's anchor-index.json."""
    entries: List[Entry] = []
    xrefs = data.get("xrefs") or {}
    ids = data.get("ids") or {}
    for ident in sorted(set(xrefs) | set(ids)):
        prefix = ident.split("-", 1)[0]
        if prefix not in prefixes or "-" not in ident:
            continue
        info = xrefs.get(ident) or {}
        page = info.get("page") or ids.get(ident) or ""
        if isinstance(page, list):
            page = page[0] if page else ""
        title = re.sub(r"\\\(.*?\\\)", "$x$", info.get("title") or "")
        names = names_from(split_title(title, prefix))
        entries.append(Entry(site, ident, page, prefix, names))
    return entries


def load_index(site: str, url_template: str,
               files: Dict[str, str]) -> Optional[dict]:
    """Read one site's index from disk or the web; None when it fails."""
    if site in files:
        try:
            with open(files[site], encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError) as err:
            print(f"::warning::Could not read the index file for site "
                  f"'{site}' ({err}); its definitions were not checked.")
            return None
    url = url_template.replace("{site}", site)
    last = ""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:  # network, HTTP or JSON error
            last = str(err)
            time.sleep(2 * (attempt + 1))
    print(f"::warning::Could not fetch {url} ({last}); "
          f"site '{site}' was not checked for duplicate definitions.")
    return None


def site_url(url_template: str, entry: Entry) -> str:
    base = url_template.replace("{site}", entry.site)
    base = base.rsplit("/", 1)[0]
    return f"{base}/{entry.page}#{entry.ident}" if entry.page else base


class Finding(NamedTuple):
    path: str
    line: int
    severity: str   # "error" or "warning" (before CDD_FAIL)
    message: str


def local_findings(div: Div, divs: List[Div],
                   id_only: Set[str] = frozenset()) -> List[Finding]:
    """Duplicates of one div elsewhere in this repository."""
    out: List[Finding] = []
    for other in divs:
        if other is div or (other.path == div.path and other.start == div.start):
            continue
        if other.ident == div.ident and other.path != div.path:
            out.append(Finding(div.path, div.start, "error", (
                f"#{div.ident} is also defined at {other.path}:{other.start}; "
                f"an id names one div. Keep one and link it from the other page.")))
            continue
        if kind(other.prefix) != kind(div.prefix) or other.ident == div.ident:
            continue
        if div.prefix in id_only or other.prefix in id_only:
            continue
        shared = [n for n in div.names if n in other.names]
        if shared:
            out.append(Finding(div.path, div.start, "error", (
                f"#{div.ident} defines \"{shared[0]}\", which #{other.ident} "
                f"at {other.path}:{other.start} also defines. Fix: keep one "
                f"definition and {ADVICE}.")))
    return out


def site_findings(div: Div, entries: List[Entry], blocking: bool,
                  url_template: str,
                  id_only: Set[str] = frozenset()) -> List[Finding]:
    """Duplicates of one div on another site."""
    out: List[Finding] = []
    severity = "error" if blocking else "warning"
    for entry in entries:
        if entry.ident == div.ident:
            why = f"the id #{div.ident}"
        elif (kind(entry.prefix) == kind(div.prefix)
              and div.prefix not in id_only and entry.prefix not in id_only):
            shared = [n for n in div.names if n in entry.names]
            if not shared:
                continue
            why = f"\"{shared[0]}\""
        else:
            continue
        where = site_url(url_template, entry)
        if blocking:
            text = (f"#{div.ident} repeats {why}, which {entry.site} already "
                    f"defines as #{entry.ident} ({where}). Fix: {ADVICE}.")
        else:
            text = (f"#{div.ident} repeats {why}, which {entry.site} also "
                    f"defines as #{entry.ident} ({where}). Decide which site "
                    f"owns it (the earliest in the course sequence that needs "
                    f"it), and link it from the other.")
        out.append(Finding(div.path, div.start, severity, text))
    return out


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    divs: int
    touched: int
    skipped: bool


def touched_lines(base_ref: str, globs: List[str],
                  ignores: list) -> Optional[Dict[str, Set[int]]]:
    """Added, non-moved, non-blank lines per file; None when no diff."""
    if not base_ref:
        return None
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if base is None or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    if diff is None:
        return None
    added, deleted = diffscope.parse_diff(diff)
    wanted: Dict[str, Set[int]] = {}
    for rel, numbered in added.items():
        if diffscope.ignored(rel, ignores):
            continue
        keep = {n for n, text in numbered.items()
                if text.strip() and text not in deleted}
        if keep:
            wanted[rel] = keep
    return wanted


def run_check(base_ref: str, globs: List[str], ignores: list, whole_tree: bool,
              prefixes: Set[str], sites: List[str], warn_sites: List[str],
              url_template: str, index_files: Dict[str, str],
              id_prefixes: Set[str] = frozenset()) -> Report:
    id_only = set(id_prefixes) - set(prefixes)
    prefixes = set(prefixes) | id_only
    wanted: Optional[Dict[str, Set[int]]] = None
    if not whole_tree:
        wanted = touched_lines(base_ref, globs, ignores)
        if wanted is None:
            return Report([], 0, 0, 0, True)
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], 0, 0, 0, True)
    divs: List[Div] = []
    files = 0
    for rel in sorted(p for p in paths if p and not diffscope.ignored(p, ignores)):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        divs.extend(scan_divs(rel, content, prefixes))

    def is_touched(div: Div) -> bool:
        if wanted is None:
            return True
        keep = wanted.get(div.path)
        return bool(keep) and any(div.start <= n <= div.end for n in keep)

    targets = [d for d in divs if is_touched(d) and not d.exempt]
    findings: List[Finding] = []
    if targets:
        indexes: List[Tuple[List[Entry], bool]] = []
        for group, blocking in ((sites, True), (warn_sites, False)):
            for site in group:
                data = load_index(site, url_template, index_files)
                if data is not None:
                    indexes.append((parse_index(site, data, prefixes), blocking))
        for div in targets:
            findings.extend(local_findings(div, divs, id_only))
            for entries, blocking in indexes:
                findings.extend(site_findings(div, entries, blocking,
                                              url_template, id_only))
    return Report(findings, files, len(divs), len(targets), False)


def parse_files(value: str) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for item in re.split(r"[\s,]+", value.strip()):
        if "=" in item:
            site, path = item.split("=", 1)
            pairs[site.strip()] = path.strip()
    return pairs


def main() -> int:
    base_ref = os.environ.get("CDD_BASE_REF", "").strip()
    globs = os.environ.get("CDD_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CDD_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CDD_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CDD_WHOLE_TREE", False)
    prefixes = set((os.environ.get("CDD_PREFIXES", "") or DEFAULT_PREFIXES).split())
    id_prefixes = set(os.environ.get("CDD_ID_PREFIXES", "").split())
    sites = [s for s in re.split(r"[\s,]+", os.environ.get("CDD_SITES", "")) if s]
    warn_sites = [s for s in re.split(r"[\s,]+", os.environ.get("CDD_WARN_SITES", ""))
                  if s and s not in sites]
    url_template = os.environ.get("CDD_INDEX_URL", "").strip() or DEFAULT_INDEX_URL
    index_files = parse_files(os.environ.get("CDD_INDEX_FILES", ""))

    report = run_check(base_ref, globs, ignores, whole_tree, prefixes, sites,
                       warn_sites, url_template, index_files, id_prefixes)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the duplicate-definition check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every duplicate the corpus already carries).")
        return 0

    scope = "every div" if whole_tree else f"divs holding lines added since {base_ref}"
    print(f"Examined {report.touched} of {report.divs} definition and result "
          f"div(s) across {report.files} file(s) (scope: {scope}); "
          f"sites checked: {', '.join(sites + warn_sites) or 'none'}.")
    errors = 0
    for finding in report.findings:
        severity = finding.severity if fail else "warning"
        errors += severity == "error"
        print(f"::{severity} file={finding.path},line={finding.line}::{finding.message}")
    if not report.findings:
        print("No examined definition or result duplicates another.")
        return 0
    print(f"\n{len(report.findings)} duplicate(s) found.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
