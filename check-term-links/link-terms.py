#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Link the first use of each defined term that check-term-links flags.

`check-term-links` reports a defined term whose first use in a div, or in a
section outside divs, is not linked to its definition.  A corpus that adopts the
check, or a page that never linked its terms, can carry thousands of such uses
(3,334 in Morrison-Lab/mcsg on 2026-12-10), so this tool writes the links instead
of an author typing each one.

It loads `check-term-links.py` by path and reuses its parsing, so it links
exactly the uses the check flags as `unlinked-first-use`.
A use the check would not flag (inside a link, a code span, math, a heading, or on
a line with an allow pragma) is left alone.

Where a link points:
- `--site DIR=URL` (repeatable) names a notes site's checkout and its published
  root.  Its `.qmd` files say which `#def-` div defines each term, and the site's
  published `anchor-index.json` (written by qwt's `anchor-index.py`) says which
  page holds that div.  `DIR=URL=FILE` reads a saved copy of the index instead.
  Definitions are read from every site's sources together, and each is linked
  on the first site, in priority order, that publishes it, since one site can
  publish another's subfiles.
  An empty DIR (`=URL`) adds a site that only publishes: its ids can be link
  targets, but it teaches no terms, for a site whose ids a linked page or a
  subfile cites but whose whole vocabulary the corpus should not adopt.
- On a page whose project loads qwx's `cross-site-xrefs.lua`, a link to another
  lab site is written in the short form `@site:def-x`, as `check-cross-site-links`
  asks, and as a full address everywhere else (gha#2764).
- When several definitions name the term, the one whose title is the term wins,
  then the one whose id is `def-<term>`, then the first site given.
  A caller's `--config` JSON file can put a site first for some paths
  (`"prefer": {"exercises/graphs/**": ["../dsc"]}`), for a word whose sense
  depends on the topic, such as "graph" (graph theory, or the graph of a function).
- `"scopes": {"run": ["exercises/automata/**"]}` links a term only in files that
  match one of its globs, for a word that is a term in one topic and ordinary
  English elsewhere ("run" a program, the "run" of an automaton).
  A use left unlinked by a scope is still a finding of the check on any line a
  later pull request adds, so give that line an allow pragma with a reason.
  A word that is ordinary English everywhere in the corpus goes in the check's
  `allow-file` instead, which this tool reads too (`--allow-file`).

Every term the check knows but no site can place is reported, not guessed.
Read the diff afterwards: a tool can choose a definition, but only a reader can
confirm that the sense fits the sentence.
"""

import argparse
import fnmatch
import importlib.util
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

HERE = Path(__file__).resolve().parent


def load_checker(name: str, path: Path):
    """Import a check, whose file name is not a module name."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ctl = load_checker("check_term_links", HERE / "check-term-links.py")
ccsl = load_checker("check_cross_site_links",
                    HERE.parent / "check-cross-site-links" / "check-cross-site-links.py")


def load_index(url: str, saved: str) -> dict:
    """A site's anchor index, from a saved file or from the published site."""
    if saved:
        return json.loads(Path(saved).read_text(encoding="utf-8"))
    req = urllib.request.Request(
        url.rstrip("/") + "/anchor-index.json",
        headers={"User-Agent": "Morrison-Lab/gha check-term-links link-terms"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def def_titles(masked: Sequence[str]) -> Dict[str, str]:
    """Map def id -> the term key of its title heading."""
    titles: Dict[str, str] = {}
    stack: List[Optional[str]] = []
    fences: List[int] = []
    for line in masked:
        s = line.strip()
        m_close = ctl.DIV_CLOSE_RE.match(s)
        m_open = None if m_close else ctl.DIV_OPEN_RE.match(s)
        if m_open:
            d = ctl.DEF_ID_RE.search(m_open.group("attrs") or "")
            stack.append(d.group("id") if d else None)
            fences.append(len(m_open.group("fence")))
            continue
        if m_close:
            if fences and len(m_close.group("fence")) >= fences[-1]:
                stack.pop()
                fences.pop()
            continue
        if stack and stack[-1] and stack[-1] not in titles:
            h = ctl.HEADING_RE.match(s)
            if h:
                title = re.sub(r"\([^)]*\)", "", ctl.mask_inline(h.group("title")))
                titles[stack[-1]] = ctl.term_key(title)
    return titles


class Site:
    """One notes site: its checkout and the page of each id it publishes."""

    def __init__(self, spec: str):
        parts = spec.split("=", 2)
        if len(parts) < 2:
            raise SystemExit(f"link-terms: --site wants DIR=URL, got '{spec}'")
        self.dir = parts[0]
        self.url = parts[1].rstrip("/")
        if self.dir and not Path(self.dir).is_dir():
            raise SystemExit(f"link-terms: site directory '{self.dir}' not found")
        index = load_index(self.url, parts[2] if len(parts) > 2 else "")
        self.pages: Dict[str, str] = index.get("ids", {})

    def url_of(self, def_id: str) -> str:
        return f"{self.url}/{self.pages[def_id]}#{def_id}"

    def short_name(self, path: Path, lines: List[str]) -> str:
        """The name to write in `@site:id` on the page at `path`, or "" for a full address."""
        lab = re.fullmatch(r"https?://morrison-lab\.github\.io/([a-z][a-z0-9]*)", self.url, re.IGNORECASE)
        settings = ccsl.project(str(path.resolve().parent))
        loads = settings.loads_filter or ccsl.names_filter(ccsl.front_matter(lines))
        name = lab.group(1).lower() if lab else ""
        return name if loads and name not in settings.own_sites else ""


def harvest_sources(dirs: Sequence[str], allowed_out: Set[str]):
    """Term -> def ids, def id -> title key, and def id -> alias ids, over every site's sources together.

    A site may publish a definition written in another site's sources (dsc
    includes mcs subfiles), so a definition is matched to the site that
    publishes it only when a link is chosen.
    """
    terms: Dict[str, Set[str]] = {}
    titles: Dict[str, str] = {}
    aliases: Dict[str, Set[str]] = {}
    for d in dirs:
        for f in sorted(Path(d).rglob("*.qmd")):
            if ".git" in f.parts or ".quarto" in f.parts:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            if ctl.FILE_OPT_OUT_RE.search(text):
                continue
            masked, _ = ctl.preprocess(text.splitlines())
            for key, ids in ctl.harvest_terms(masked, allowed_out).items():
                terms.setdefault(key, set()).update(ids)
            for def_id, title in def_titles(masked).items():
                titles.setdefault(def_id, title)
            for def_id, names in ctl.harvest_aliases(masked).items():
                aliases.setdefault(def_id, set()).update(names)
    return terms, titles, aliases


def choose(key: str, ids: Set[str], titles: Dict[str, str],
           sites: Sequence[Site]) -> Optional[Tuple[Site, str]]:
    """The definition a term links to: title match, then id match, then site order.

    Each candidate id goes to the first site, in `sites` order, that publishes it.
    """
    best = None
    best_rank = None
    for def_id in sorted(ids):
        site = next((s for s in sites if def_id in s.pages), None)
        if site is None:
            continue
        rank = (
            0 if titles.get(def_id) == key else 1,
            0 if def_id == "def-" + key.replace(" ", "-") else 1,
            sites.index(site),
        )
        if best_rank is None or rank < best_rank:
            best, best_rank = (site, def_id), rank
    return best


def matches(path: str, globs: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def sites_for(path: str, sites: Sequence[Site], prefer: Dict[str, List[str]]) -> List[Site]:
    """The sites in the order that applies to `path`: preferred ones first."""
    first: List[Site] = []
    for glob, dirs in prefer.items():
        if matches(path, [glob]):
            first += [s for d in dirs for s in sites if s.dir == d and s not in first]
    return first + [s for s in sites if s not in first]


def first_uses(lines: Sequence[str], terms: Dict[str, Set[str]], rx) -> List[Tuple[int, int, str, str]]:
    """(line, column, matched text, term key) of each use the check flags as unlinked-first-use.

    Mirrors `scan_passage`'s term loop; a use that spans a line break is returned
    with column -1, since one link cannot be written across it safely.
    """
    if ctl.FILE_OPT_OUT_RE.search("\n".join(lines)):
        return []
    masked, opted = ctl.preprocess(lines)
    passages = ctl.split_passages(masked)
    own_defs = {p.div_id for p in passages if p.div_id}
    out: List[Tuple[int, int, str, str]] = []
    for passage, seen in ctl.with_seen(passages):
        line_of: List[int] = []
        col_of: List[int] = []
        chunks: List[str] = []
        for n, text in passage.lines:
            chunks.append(text + "\n")
            line_of.extend([n] * (len(text) + 1))
            col_of.extend(range(len(text) + 1))
        text = ctl.mask_inline("".join(chunks))
        link_spans = [m.span() for m in ctl.LINK_RE.finditer(text)]
        link_spans += [m.span() for m in ctl.CROSSREF_RE.finditer(text)]
        prose = ctl.CITATION_RE.sub(lambda m: " " * len(m.group(0)), text)
        prose = ctl.LINK_TARGET_RE.sub(lambda m: " " * len(m.group(0)), prose)
        chars = list(prose)
        for lm in ctl.LINK_RE.finditer(text):
            chars[lm.start()] = " "
            chars[lm.start() + 1 + len(lm.group("text"))] = " "
        prose = "".join(chars)
        for m in rx.finditer(prose):
            key = ctl.lookup(m.group(0), terms)
            if key is None or key in seen or ctl.is_inflection_of_met(key, terms, seen):
                continue
            seen.add(key)
            if passage.div_id and passage.div_id in terms[key]:
                continue
            if (passage.in_div and own_defs and terms[key] & own_defs
                    and not ctl.is_worked_div(passage.attrs)):
                continue
            start, end = m.span()
            if any(a < end and start < b for a, b in link_spans):
                continue
            n = line_of[start]
            if n in opted:
                seen.discard(key)
                continue
            if ctl.FOLLOWING_CROSSREF_RE.match(prose, end):
                continue  # a trailing crossref: the check asks for a rewrite, not a link
            col = col_of[start] if line_of[end - 1] == n else -1
            out.append((n, col, m.group(0), key))
    return out


def link_file(path: Path, rel: str, terms, rx, sites, config, defs, titles, aliases) -> Tuple[int, List[str]]:
    """Write the links into one file; return the count and the uses left unlinked."""
    lines = path.read_text(encoding="utf-8").split("\n")
    ordered = sites_for(rel, sites, config.get("prefer", {}))
    scopes = {ctl.term_key(k): v for k, v in config.get("scopes", {}).items()}
    notes: List[str] = []
    edits = []
    for n, col, word, key in first_uses(lines, terms, rx):
        if key in scopes and not matches(rel, scopes[key]):
            continue
        if col < 0:
            notes.append(f"{rel}:{n}: '{word}' runs across a line break; link it by hand")
            continue
        target = choose(key, defs.get(key, set()), titles, ordered)
        if target is None:
            notes.append(f"{rel}:{n}: '{word}' has no definition on a published site")
            continue
        site, def_id = target
        # "natural numbers" links to the alias id it names, as the check asks (gha#2581).
        alias = ctl.alias_named(word, aliases.get(def_id, set()))
        def_id = alias if alias in site.pages else def_id
        short = site.short_name(path, lines)
        edits.append((n, col, word, f"@{short}:{def_id}" if short else site.url_of(def_id)))
    count = 0
    for n, col, word, url in sorted(edits, key=lambda e: (e[0], -e[1])):
        line = lines[n - 1]
        if line[col:col + len(word)] != word:
            notes.append(f"{rel}:{n}: '{word}' not found where the check saw it; link it by hand")
            continue
        lines[n - 1] = f"{line[:col]}[{word}]({url}){line[col + len(word):]}"
        count += 1
    if count:
        path.write_text("\n".join(lines), encoding="utf-8")
    return count, notes


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--site", action="append", default=[], required=True,
                    help="DIR=URL (or DIR=URL=SAVED_INDEX) of a notes site; repeatable, in priority order")
    ap.add_argument("--config", default="", help="JSON file with prefer and scopes")
    ap.add_argument("--allow-file", default="", help="terms that are ordinary English here, as for the check")
    ap.add_argument("--paths-ignore", default="", help="the check's paths-ignore")
    ap.add_argument("files", nargs="*", help="files to link (default: every tracked *.qmd)")
    args = ap.parse_args(argv)

    root = Path.cwd()
    config = json.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else {}
    allowed_out = ctl.read_term_list(args.allow_file)
    sites = [Site(spec) for spec in args.site]
    defs, titles, aliases = harvest_sources([s.dir for s in sites if s.dir], allowed_out)
    ignores = ctl.ignore_regexes(args.paths_ignore)
    files = [Path(f).resolve() for f in args.files] or ctl.tracked_files(root, ["*.qmd"])
    files = [f for f in files
             if not any(rx.match(str(f.relative_to(root)).replace("\\", "/")) for rx in ignores)]

    # The terms the check knows: the sites' terms plus what the files themselves define or link.
    terms: Dict[str, Set[str]] = {k: set() for k in ctl.harvest_dirs([s.dir for s in sites if s.dir], allowed_out)}
    contents = {}
    for f in files:
        contents[f] = f.read_text(encoding="utf-8").split("\n")
        masked, _ = ctl.preprocess(contents[f])
        for k, ids in ctl.harvest_terms(masked, allowed_out).items():
            terms.setdefault(k, set()).update(ids)
            defs.setdefault(k, set()).update(ids)
    rx = ctl.scan_regex(terms, allowed_out) or ctl.term_regex([])

    total = 0
    notes: List[str] = []
    for f in files:
        rel = str(f.relative_to(root)).replace("\\", "/")
        n, extra = link_file(f, rel, terms, rx, sites, config, defs, titles, aliases)
        total += n
        notes += extra
    print(f"link-terms: linked {total} first use(s) in {len(files)} file(s).")
    for note in notes:
        print(f"  {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
