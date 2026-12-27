#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a definition that does not cite the Wiktionary or Wikipedia entries of
its defined name.

The lab's rule (psw "Cite the Wiktionary or Wikipedia entries for a defined
name"; Ezra, 2026-12-16: "instead of hyperlinking definitions to
Wiktionary/Wikipedia, let's just cite them normally"): in a ``#def-`` div,
the entry for each longest run of words in a defined name is cited as an
ordinary ``[@key]`` citation, and the bolded name carries no link. This
replaced the rule of 2026-11-06 (Morrison-Lab/psw#505), which linked the bold.
The names are the comma-separated names in the div title. Math in a title is
ignored, and a name holding math is skipped.

A name of several words is split into its longest subphrases that have a
Wiktionary entry or a Wikipedia article, read left to right (Ezra,
2026-12-09): "standard deviation" stays whole, while "strongly connected
component" becomes "strongly connected" and "component" when only those have
entries. At each length Wiktionary is tried first, then Wikipedia. Whole
words only: a word is never split into a prefix or a root. Function words
("of", "the", "a", ...) on their own need no entry. A Wikipedia
disambiguation page does not count as an article.

A citation counts when its key's bibliography entry has the entry's URL.
Keys are read from the tracked ``*.bib`` files (submodules included), or from
the files ``DWK_BIB`` names.

A definition is flagged when

- the first bolded instance of a name links to Wiktionary or Wikipedia,
- the definition cites no key whose URL is a subphrase's entry,
- a content word of that instance has neither entry and the definition does
  not say so with ``<!-- wiktionary-link: no-entry: <word>, ... -->``,
- the Wikipedia title of a subphrase redirects to an article whose title
  shares no word with it, and the definition does not cite that article's own
  URL (gha#2389). "Big-Omega" redirects to "Omega function", a function in
  number theory, while "Bell curve" redirects to "Normal distribution", which
  is right, so a person has to look; the fix cites neither, or
- it cites a Wiktionary page, or a Wikipedia article, that does not exist.

``<!-- wiktionary-link: wrong-sense: <phrase>, ... -->`` names a subphrase
whose entry has another meaning; it is treated as having none, so the split
falls back to shorter spans.

Wiktionary page titles are case-sensitive, so the lower-cased text is tried
first, then the text with only its first letter lowered, then the text as
written. Wikipedia capitalizes a title's first letter, so the text is tried
with its first letter raised, then also with the rest lowered. A network
failure never fails the run: the definition is skipped with a warning.

Cache and title-list keys for Wikipedia carry the prefix ``wikipedia:``.

Diff-scoped: a definition is examined when the diff adds a line inside it.
``DWK_WHOLE_TREE=true`` scans every tracked matching file.
``<!-- wiktionary-link: allow: <reason> -->`` inside a definition exempts it.

Configuration (environment variables, set by the composite action):
  DWK_BASE_REF    Git ref/SHA to diff against. Empty and not whole-tree => skip.
  DWK_GLOBS       Space-separated git pathspecs (default: '*.qmd').
  DWK_PATHS_IGNORE  Comma/newline-separated glob patterns of files to
                    skip, matched against the repo-relative path.
  DWK_FAIL        "true" => exit 1 on a finding; default "false" => warnings.
  DWK_WHOLE_TREE  "true" => scan every tracked matching file in full.
  DWK_OFFLINE     "true" => skip the lookups (used by tests and offline runs).
  DWK_CACHE       Path of a JSON object {title: true|false} consulted before
                  the network, for runs where Wiktionary is unreachable. For
                  a Wikipedia redirect, give the target's title as a string.
  DWK_LIST_TITLES "true" => print every title the run would look up, one per
                  line, and exit; feed the answers back through DWK_CACHE.
  DWK_FIX         "true" => in place, drop the wiki links from each flagged
                  bolded name, cite the missing entries at the end of the
                  defining sentence, and append their entries to DWK_BIB_FILE.
  DWK_BIB         Space-separated bibliography files to read keys from
                  (default: every tracked ``*.bib`` file, submodules included).
  DWK_BIB_FILE    Where the fix writes new entries (default: references.bib);
                  read too when DWK_BIB names other files.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple, Union

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
API = "https://en.wiktionary.org/w/api.php"
WIKI_PREFIX = "https://en.wiktionary.org/wiki/"
WP_API = "https://en.wikipedia.org/w/api.php"
WP_PREFIX = "https://en.wikipedia.org/wiki/"
WP_KEY = "wikipedia:"
BATCH = 50
RETRIES = 3
# Wikimedia's User-Agent policy asks for a tool name, version and contact URL;
# a request without contact details may be refused from cloud addresses.
USER_AGENT = ("Morrison-Lab-gha-check-def-wiktionary/2 "
              "(https://github.com/Morrison-Lab/gha; check-def-wiktionary)")
# Why the last API call failed, for the "could not reach" message.
LAST_ERROR = {"reason": ""}

DEF_OPEN_RE = re.compile(r"^ {0,3}:{3,}\s*\{[^}]*#def-[^}]*\}")
FENCE_LINE_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
TITLE_ATTR_RE = re.compile(r"""title\s*=\s*(?:"([^"]*)"|'([^']*)')""")
MATH_RE = re.compile(r"\$[^$]*\$")
ALLOW_RE = re.compile(r"<!--\s*wiktionary-link\s*:\s*allow\b", re.IGNORECASE)
NO_ENTRY_RE = re.compile(r"<!--\s*wiktionary-link\s*:\s*no-entry\s*:(.*?)-->",
                         re.IGNORECASE | re.DOTALL)
WRONG_SENSE_RE = re.compile(r"<!--\s*wiktionary-link\s*:\s*wrong-sense\s*:(.*?)-->",
                            re.IGNORECASE | re.DOTALL)
# Group 1/2: link around bold text; 3: bold text, which may hold links.
BOLD_RE = re.compile(r"\[\*\*(.+?)\*\*\]\(([^)\s]*)\)|\*\*(.+?)\*\*")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]*)\)")
WORD_RE = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
FUNCTION_WORDS = frozenset(
    "a an the of in on to for and or by with at from as is are be into onto "
    "over under its their that which".split())
# A Pandoc citation key: ``@key`` or ``-@key`` not preceded by a word
# character, ``@`` or ``.`` (so an email address is not read as one).
CITE_RE = re.compile(r"(?<![\w@.])-?@([A-Za-z0-9_][\w:.#$%&+?<>~/-]*)")
BIB_ENTRY_RE = re.compile(r"@\s*(\w+)\s*\{\s*([^,\s{}]+)\s*,")
BIB_URL_RE = re.compile(r"""\burl\s*=\s*[{"]\s*([^}"\s]+)""", re.IGNORECASE)
SENTENCE_END_RE = re.compile(r"[.!?](?=\s|$)")
RULE_URL = ("https://morrison-lab.github.io/psw/chapters/defining-terms.html"
            "#cite-defined-name-entries")

# Whether a page exists. For a Wikipedia redirect, the title it leads to,
# with "#section" when it names one. None when the lookup failed.
Answer = Union[bool, str]
Lookup = Callable[[str], Optional[Answer]]
Link = Tuple[str, str]


def title_names(title: str) -> List[str]:
    plain = MATH_RE.sub("", title)
    return [n.strip() for n in plain.split(",") if n.strip()]


def raw_title_names(title: str) -> List[str]:
    """Names as written, math kept, so a name holding math can be skipped."""
    return [n.strip() for n in title.split(",") if n.strip()]


def def_blocks(lines: List[str]) -> List[Tuple[int, int, str, str]]:
    """``(start, end, title, body)`` per outermost ``#def-`` div; 1-based line numbers."""
    blocks = []
    depth, start = 0, None
    for idx, raw in enumerate(lines):
        m = FENCE_LINE_RE.match(raw)
        if not m:
            continue
        if m.group(2):
            if depth == 0 and DEF_OPEN_RE.match(raw):
                start = idx
            depth += 1
        elif depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                inner = lines[start + 1:idx]
                title = ""
                attr = TITLE_ATTR_RE.search(lines[start])
                if attr:
                    title = attr.group(1) or attr.group(2)
                else:
                    for text in inner:
                        if text.strip():
                            h = HEADING_RE.match(text)
                            title = h.group(1) if h else ""
                            break
                blocks.append((start + 1, idx + 1, title, "\n".join(inner)))
                start = None
    return blocks


def bold_spans(body: str) -> List[Tuple[str, List[Link], Tuple[int, int]]]:
    """``(plain text, links, (start, end))`` of each bolded span, in order."""
    found = []
    for m in BOLD_RE.finditer(body):
        if m.group(1) is not None:
            text = m.group(1).strip()
            found.append((text, [(text, m.group(2))], m.span()))
            continue
        inner = m.group(3)
        links = [(lm.group(1), lm.group(2)) for lm in LINK_RE.finditer(inner)]
        plain = LINK_RE.sub(lambda lm: lm.group(1), inner).strip()
        found.append((plain, links, m.span()))
    return found


def bold_instances(body: str) -> List[Tuple[str, Optional[str]]]:
    """``(plain text, first link target or None)`` of each bolded span."""
    return [(t, links[0][1] if links else None) for t, links, _ in bold_spans(body)]


def candidates(text: str) -> List[str]:
    out = [text.lower()]
    first_lowered = text[:1].lower() + text[1:]
    for cand in (first_lowered, text):
        if cand not in out:
            out.append(cand)
    return out


def wp_candidates(text: str) -> List[str]:
    """Wikipedia title forms of ``text``: first letter raised, then rest lowered."""
    out = [text[:1].upper() + text[1:]]
    lowered = text[:1].upper() + text[1:].lower()
    if lowered not in out:
        out.append(lowered)
    return out


def entry_for(text: str, lookup: Lookup) -> Optional[str]:
    """The Wiktionary page title for ``text``, or None; raises on lookup failure."""
    for cand in candidates(text):
        result = lookup(cand)
        if result is None:
            raise RuntimeError("lookup unavailable")
        if result:
            return cand
    return None


def entry_url(text: str, lookup: Lookup) -> Optional[str]:
    """The Wiktionary URL for ``text``, else its Wikipedia URL, else None.

    Raises on lookup failure.
    """
    page = entry_for(text, lookup)
    if page:
        return wiki_url(page)
    for cand in wp_candidates(text):
        result = lookup(WP_KEY + cand)
        if result is None:
            raise RuntimeError("lookup unavailable")
        if result:
            return wp_url(cand)
    return None


def words(text: str) -> List[Tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in WORD_RE.finditer(text)]


def subphrases(text: str) -> Iterable[str]:
    """Every contiguous run of whole words in ``text``, as written."""
    toks = words(text)
    for i in range(len(toks)):
        for j in range(i + 1, len(toks) + 1):
            yield text[toks[i][1]:toks[j - 1][2]]


def segments(text: str, lookup: Lookup) -> List[Tuple[int, int, Optional[str]]]:
    """Greedy longest-match split of ``text`` into ``(start, end, url)``.

    ``url`` is the span's Wiktionary or Wikipedia URL, or None for a content
    word with neither. Lone function words are left out. Raises on lookup
    failure.
    """
    toks = words(text)
    out: List[Tuple[int, int, Optional[str]]] = []
    i = 0
    while i < len(toks):
        i = _next_segment(text, toks, i, lookup, out)
    return out


def _next_segment(text: str, toks: List[Tuple[str, int, int]], i: int,
                  lookup: Lookup, out: List[Tuple[int, int, Optional[str]]]) -> int:
    """Append the longest segment starting at token ``i``; return the next index."""
    for j in range(len(toks), i, -1):
        span = text[toks[i][1]:toks[j - 1][2]]
        if j - i == 1 and span.lower() in FUNCTION_WORDS:
            return i + 1
        if j - i > 1 and (toks[i][0].lower() in FUNCTION_WORDS
                          or toks[j - 1][0].lower() in FUNCTION_WORDS):
            continue
        url = entry_url(span, lookup)
        if url:
            out.append((toks[i][1], toks[j - 1][2], url))
            return j
    out.append((toks[i][1], toks[i][2], None))
    return i + 1


def wiki_url(page: str) -> str:
    return WIKI_PREFIX + urllib.parse.quote(page.replace(" ", "_"))


def wiktionary_title(url: str) -> str:
    return urllib.parse.unquote(url[len(WIKI_PREFIX):].split("#")[0]).replace("_", " ")


def no_entry_words(body: str) -> Set[str]:
    return {w.strip().lower() for m in NO_ENTRY_RE.finditer(body)
            for w in m.group(1).split(",") if w.strip()}


def wrong_sense_phrases(body: str) -> Set[str]:
    return {w.strip().lower() for m in WRONG_SENSE_RE.finditer(body)
            for w in m.group(1).split(",") if w.strip()}


def skipping(lookup: Lookup, phrases: Set[str]) -> Lookup:
    """``lookup`` that answers no entry for each phrase in ``phrases``.

    A phrase whose Wiktionary entry or Wikipedia article has another meaning
    (Wikipedia's "Inner function" is about Hardy spaces) is then split into
    shorter spans, as if it had no entry.
    """
    def inner(key: str) -> Optional[Answer]:
        bare = key[len(WP_KEY):] if key.startswith(WP_KEY) else key
        if bare.lower() in phrases:
            return False
        return lookup(key)
    return inner


def is_wikt(url: str) -> bool:
    return url.startswith(WIKI_PREFIX)


def is_wp(url: str) -> bool:
    return url.startswith(WP_PREFIX)


def wikipedia_title(url: str) -> str:
    return urllib.parse.unquote(url[len(WP_PREFIX):].split("#")[0]).replace("_", " ")


def topic_words(text: str) -> Set[str]:
    """The words of a title, lower-cased, hyphens dropped, function words out."""
    joined = re.sub(r"[-\u2010-\u2015'\u2019]", "", text.lower())
    return set(re.findall(r"[^\W_]+", joined)) - FUNCTION_WORDS


def singulars(word: str) -> Set[str]:
    """``word`` and what it could be the plural of."""
    forms = {word}
    for ending, single in (("s", ""), ("es", ""), ("es", "is"), ("ies", "y"), ("ices", "ex"), ("ices", "ix")):
        if word.endswith(ending) and len(word) - len(ending) >= 2:
            forms.add(word[:-len(ending)] + single)
    return forms


def same_topic(text: str, target: str) -> bool:
    """Whether a redirect's target shares a word with ``text``, in the singular
    or plural ("Trees" and "Tree (graph theory)"), or the first five letters
    of one ("orthogonal" and "Orthogonality")."""
    return any(singulars(a) & singulars(b) or (len(a) >= 5 and a[:5] == b[:5])
               for a in topic_words(text) for b in topic_words(target))


def redirect_target(url: str, lookup: Lookup) -> str:
    """The title a Wikipedia URL redirects to, or "" when it doesn't."""
    if not is_wp(url):
        return ""
    answer = lookup_quiet(lookup, WP_KEY + wikipedia_title(url))
    return answer if isinstance(answer, str) else ""


def wp_url(title: str) -> str:
    return WP_PREFIX + urllib.parse.quote(title.split("#")[0].replace(" ", "_"))


def norm_url(url: str) -> str:
    """A wiki URL reduced to compare equal across spellings of one page."""
    page = urllib.parse.unquote(url.strip()).split("#")[0].rstrip("/")
    return page.replace("_", " ").lower()


def parse_bib(text: str) -> Dict[str, str]:
    """``{key: url}`` for each BibTeX entry in ``text`` that has a ``url`` field."""
    out: Dict[str, str] = {}
    starts = list(BIB_ENTRY_RE.finditer(text))
    for i, m in enumerate(starts):
        if m.group(1).lower() in ("comment", "string", "preamble"):
            continue
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        url = BIB_URL_RE.search(text, m.end(), end)
        if url:
            out[m.group(2)] = url.group(1)
    return out


def cited_keys(body: str) -> List[str]:
    """Every ``@key`` in ``body``, in order, with trailing punctuation dropped."""
    return [m.group(1).rstrip(".:") for m in CITE_RE.finditer(body)]


def entry_title(url: str) -> str:
    if is_wikt(url):
        return wiktionary_title(url)
    return wikipedia_title(url)


def proposed_key(url: str, bib: Dict[str, str]) -> str:
    """The key of the entry ``bib`` holds for ``url``, else a new one.

    New keys follow psw: ``wiktionary_<entry>`` or ``wikipedia_<article>``.
    """
    want = norm_url(url)
    for key, have in bib.items():
        if norm_url(have) == want:
            return key
    site = "wiktionary_" if is_wikt(url) else "wikipedia_"
    stem = site + re.sub(r"[^a-z0-9-]+", "_", entry_title(url).lower()).strip("_")
    key, n = stem, 2
    while key in bib:
        key, n = f"{stem}_{n}", n + 1
    return key


def bib_entry(key: str, url: str, today: Optional[time.struct_time] = None) -> str:
    """A ``@misc`` entry for a Wiktionary entry or Wikipedia article, in psw's form."""
    today = today or time.localtime()
    title = entry_title(url)
    if is_wikt(url):
        who, name = "Wiktionary contributors", "{Wiktionary}{,} The Free Dictionary"
    else:
        who, name = "Wikipedia contributors", "{Wikipedia}{,} The Free Encyclopedia"
    accessed = f"{today.tm_mday}-{time.strftime('%B', today)}-{today.tm_year}"
    return (f"@misc{{{key},\n  author = {{{{{who}}}}},\n"
            f"  title = {{{title} --- {name}}},\n  year = {{{today.tm_year}}},\n"
            f"  url = {{{url}}},\n  note = {{[Online; accessed {accessed}]}}\n}}\n")


def _mask(text: str) -> str:
    """``text`` with math, code spans and comments blanked, same length."""
    def blank(m: "re.Match[str]") -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    for pattern in (r"\$\$.*?\$\$", r"\$[^$\n]*\$", r"`[^`\n]*`", r"<!--.*?-->"):
        text = re.sub(pattern, blank, text, flags=re.DOTALL)
    return text


def citation_spot(body: str, after: int) -> Optional[Tuple[int, bool]]:
    """Where to cite for a sentence holding offset ``after``.

    Returns ``(offset, inside)``: ``inside`` means ``offset`` is just before
    the ``]`` of a citation bracket that already ends the sentence, so keys
    join it; otherwise a new bracket goes at ``offset``, before the period.
    None when the paragraph has no sentence end after ``after``.
    """
    masked = _mask(body)
    para_end = masked.find("\n\n", after)
    para_end = len(masked) if para_end == -1 else para_end
    for m in SENTENCE_END_RE.finditer(masked, after, para_end):
        if masked[max(0, m.start() - 3):m.start() + 1].lower() in ("e.g.", "i.e."):
            continue
        if masked.rfind("[", 0, m.start()) > masked.rfind("]", 0, m.start()):
            continue  # inside a bracket, such as a locator "p. 4"
        stop = m.start()
        before = masked[:stop].rstrip()
        if before.endswith("]"):
            open_at = before.rfind("[")
            if open_at != -1 and "@" in masked[open_at:len(before)] \
                    and "](" not in masked[open_at:len(before)]:
                return len(before) - 1, True
        return stop, False
    return None


def check_block(title: str, body: str, lookup: Lookup,
                fixes: Optional[List[Tuple[Tuple[int, int], str]]] = None,
                bib: Optional[Dict[str, str]] = None,
                new_entries: Optional[Dict[str, str]] = None) -> List[str]:
    """Messages for one definition; empty when it follows the rule.

    ``bib`` maps citation keys to URLs. When ``fixes`` is a list, each fix is
    appended as ``((start, end), new_text)``, offsets into ``body``; when
    ``new_entries`` is a dict, each bibliography entry the fixes cite and
    ``bib`` lacks is added to it as ``{key: entry}``.
    """
    if ALLOW_RE.search(body):
        return []
    bib = dict(bib or {})
    messages: List[str] = []
    spans = bold_spans(body)
    exempt = no_entry_words(body)
    wrong = wrong_sense_phrases(body)
    if wrong:
        lookup = skipping(lookup, wrong)
    cited = cited_keys(body)
    cited_urls = {norm_url(bib[k]) for k in cited if k in bib}
    inserts: Dict[Tuple[int, bool], List[str]] = {}
    raw = raw_title_names(title)
    for name in title_names(title):
        if any(MATH_RE.search(r) and MATH_RE.sub("", r).strip() == name for r in raw):
            continue
        first = next((s for s in spans if s[0].lower() == name.lower()), None)
        if first is None:
            continue
        text, links, span = first
        wiki_links = [url for _t, url in links if is_wikt(url) or is_wp(url)]
        if wiki_links:
            messages.append(
                f"The bolded '{text}' links to Wiktionary or Wikipedia. "
                f"Fix: write **{text}** with no link, and cite the entry at the end "
                f"of the sentence that defines it ({RULE_URL}).")
            if fixes is not None:
                fixes.append((span, f"**{text}**"))
        LAST_ERROR["reason"] = ""
        try:
            segs = segments(text, lookup)
        except RuntimeError:
            reason = LAST_ERROR["reason"] or "no answer"
            messages.append(f"::NOTE::could not reach Wiktionary or Wikipedia to look up "
                            f"'{name}' ({reason}); skipped.")
            continue
        missing = []
        for s, e, p in segs:
            target = redirect_target(p, lookup) if p else ""
            if not p or (target and norm_url(wp_url(target)) in cited_urls):
                continue
            if target and not same_topic(text[s:e], target):
                messages.append(
                    f"Wikipedia's '{entry_title(p)}' redirects to '{target}', which shares no "
                    f"word with it and may be another topic. Fix: if the article is about "
                    f"'{text[s:e]}', cite it by its own URL ({wp_url(target)}); otherwise add "
                    f"<!-- wiktionary-link: wrong-sense: {text[s:e]} --> ({RULE_URL}).")
            elif norm_url(p) not in cited_urls:
                missing.append((text[s:e], p))
        if missing:
            # Propose an entry only where the fix can insert its citation,
            # so the fix never leaves an unused entry in the bibliography.
            spot = citation_spot(body, span[1])
            keys = []
            for _seg, url in missing:
                key = proposed_key(url, bib)
                if key not in bib:
                    bib[key] = url
                    if new_entries is not None and spot is not None:
                        new_entries[key] = bib_entry(key, url)
                keys.append(key)
            cites = "; ".join(f"@{k}" for k in keys)
            wanted = ", ".join(f"'{t}' ({u})" for t, u in missing)
            messages.append(
                f"The definition of '{text}' does not cite the entry for {wanted}. "
                f"Fix: cite [{cites}] at the end of the sentence that defines it, "
                f"with a bibliography entry for each key ({RULE_URL}), or add "
                f"<!-- wiktionary-link: wrong-sense: <phrase> --> if an entry has another meaning.")
            if spot is not None:
                inserts.setdefault(spot, []).extend(k for k in keys
                                                    if k not in inserts.get(spot, []))
        no_entry = [text[s:e] for s, e, p in segs
                    if p is None and text[s:e].lower() not in exempt]
        if no_entry:
            listed = ", ".join(no_entry)
            messages.append(
                f"Neither Wiktionary nor Wikipedia has an entry for {listed} "
                f"in the bolded '{text}'. "
                f"Say so in the definition with <!-- wiktionary-link: no-entry: {listed} -->.")
    if fixes is not None:
        for (pos, inside), keys in inserts.items():
            cites = "; ".join(f"@{k}" for k in keys)
            fixes.append(((pos, pos), f"; {cites}" if inside else f" [{cites}]"))
    for key in dict.fromkeys(cited):
        url = bib.get(key, "")
        if is_wikt(url) and lookup_quiet(lookup, wiktionary_title(url)) is False:
            messages.append(f"The cited entry {key} ({url}) is a Wiktionary page that does not exist.")
        if is_wp(url) and lookup_quiet(lookup, WP_KEY + wikipedia_title(url)) is False:
            messages.append(f"The cited entry {key} ({url}) is no Wikipedia article "
                            "(or is a disambiguation page).")
    return messages


def lookup_quiet(lookup: Lookup, key: str) -> Optional[Answer]:
    """``lookup(key)``, or None when the lookup raises."""
    try:
        return lookup(key)
    except Exception:  # noqa: BLE001 - a lookup failure must not fail the run
        return None


def titles_to_look_up(title: str, body: str,
                      bib: Optional[Dict[str, str]] = None) -> Set[str]:
    """Every key a check of this definition could look up.

    Wiktionary titles are bare; Wikipedia titles carry the ``wikipedia:`` prefix.
    """
    out: Set[str] = set()
    spans = bold_spans(body)
    for name in title_names(title):
        first = next((s for s in spans if s[0].lower() == name.lower()), None)
        if first is None:
            continue
        for sub in subphrases(first[0]):
            out.update(candidates(sub))
            out.update(WP_KEY + c for c in wp_candidates(sub))
    for key in cited_keys(body):
        url = (bib or {}).get(key, "")
        if is_wikt(url):
            out.add(wiktionary_title(url))
        elif is_wp(url):
            out.add(WP_KEY + wikipedia_title(url))
    return out


def api_query(titles: List[str]) -> Optional[Dict[str, Answer]]:
    """Existence of each key, in one API call per site; None on a network error.

    A ``wikipedia:`` key asks Wikipedia, where a disambiguation page, or a
    redirect to one, counts as no article, and any other redirect gives the
    title it leads to; any other key asks Wiktionary.
    """
    wp = [t for t in titles if t.startswith(WP_KEY)]
    wikt = [t for t in titles if not t.startswith(WP_KEY)]
    result: Dict[str, Answer] = {}
    if wikt:
        got = _site_query(API, wikt, {})
        if got is None:
            return None
        result.update(got)
    if wp:
        got = _site_query(WP_API, [t[len(WP_KEY):] for t in wp],
                          {"prop": "pageprops", "ppprop": "disambiguation",
                           "redirects": "1"})
        if got is None:
            return None
        result.update({WP_KEY + t: v for t, v in got.items()})
    return result


def _site_query(api: str, titles: List[str], extra: Dict[str, str]
                ) -> Optional[Dict[str, Answer]]:
    """Existence of each title on one wiki, in one API call."""
    query = urllib.parse.urlencode({"action": "query", "format": "json",
                                    "titles": "|".join(titles), **extra})
    req = urllib.request.Request(f"{api}?{query}", headers={"User-Agent": USER_AGENT})
    data = None
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.load(resp)
            break
        except urllib.error.HTTPError as err:
            LAST_ERROR["reason"] = f"HTTP {err.code} {err.reason}"
            # Wikimedia rate-limits shared cloud addresses (429 measured from a
            # cloud session, 2026-12-09); wait as asked, then try again.
            if err.code not in (429, 503) or attempt == RETRIES:
                return None
            time.sleep(_retry_after(err, attempt))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as err:
            LAST_ERROR["reason"] = f"{type(err).__name__}: {err}"
            return None
    if data is None:
        return None
    q = data.get("query", {})
    normalized = {n["from"]: n["to"] for n in q.get("normalized", [])}
    redirects = {r["from"]: r for r in q.get("redirects", [])}
    exists = {page.get("title", ""): ("missing" not in page and "invalid" not in page
                                      and "disambiguation" not in page.get("pageprops", {}))
              for page in q.get("pages", {}).values()}
    result: Dict[str, Answer] = {}
    for title in titles:
        name, section, seen = normalized.get(title, title), "", set()
        while name in redirects and name not in seen:
            seen.add(name)
            section = redirects[name].get("tofragment", "")
            name = redirects[name]["to"]
        found = exists.get(name, False)
        result[title] = f"{name}#{section}".rstrip("#") if found and seen else found
    return result


def _retry_after(err: urllib.error.HTTPError, attempt: int) -> float:
    """Seconds to wait before retrying: the Retry-After header, capped, else a backoff."""
    header = err.headers.get("Retry-After") if err.headers else None
    try:
        return min(float(header), 60.0)
    except (TypeError, ValueError):
        return 5.0 * (attempt + 1)


def api_lookup(title: str) -> Optional[Answer]:
    """True/False for whether the page exists (``wikipedia:`` keys ask
    Wikipedia, and give a redirect's target); None on a network error."""
    result = api_query([title])
    return None if result is None else result.get(title, False)


class CachedLookup:
    """Answers from a cache first, then from the API in batches."""

    def __init__(self, cache: Optional[Dict[str, Answer]] = None, online: bool = True):
        self.cache: Dict[str, Answer] = dict(cache or {})
        self.online = online

    def prefetch(self, titles: Iterable[str]) -> None:
        todo = sorted(t for t in set(titles) if t not in self.cache)
        if not self.online:
            return
        for i in range(0, len(todo), BATCH):
            got = api_query(todo[i:i + BATCH])
            if got is None:
                return
            self.cache.update(got)

    def __call__(self, title: str) -> Optional[Answer]:
        if title in self.cache:
            return self.cache[title]
        if not self.online:
            return None
        found = api_lookup(title)
        if found is not None:
            self.cache[title] = found
        return found


def added_lines(diff: str) -> Dict[str, Set[int]]:
    """Added line numbers per path from ``git diff -U0`` output.

    A line whose text the diff also deleted (a moved line, or one whose only
    change is to its spelling or inline links) is not new, so it is left out.
    """
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in numbered.items() if text not in deleted}
            for path, numbered in added.items()}


def wanted_lines(base_ref: str, globs: List[str], whole_tree: bool
                 ) -> Optional[Dict[str, Optional[Set[int]]]]:
    """Files to scan, each with its added lines (None = every line)."""
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        return None if paths is None else {p: None for p in paths}
    if not base_ref:
        return None
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    return None if diff is None else added_lines(diff)


def load_cache(path: str) -> Dict[str, Answer]:
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        return {str(k): v if isinstance(v, str) else bool(v)
                for k, v in json.load(handle).items()}


def scan(wanted: Dict[str, Optional[Set[int]]]):
    """Yield ``(path, lines, start, end, title, body)`` per examined definition."""
    for rel in sorted(wanted):
        try:
            with open(rel, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().split("\n")
        except OSError:
            continue
        keep = wanted[rel]
        for start, end, title, body in def_blocks(lines):
            if keep is not None and not any(start <= n <= end for n in keep):
                continue
            yield rel, lines, start, end, title, body


def apply_fixes(rel: str, lines: List[str], start: int, end: int, body: str,
                fixes: List[Tuple[Tuple[int, int], str]]) -> None:
    new_body = body
    for (a, b), text in sorted(fixes, reverse=True):
        new_body = new_body[:a] + text + new_body[b:]
    lines[start:end - 1] = new_body.split("\n")


def load_bibs(spec: str) -> Dict[str, str]:
    """``{key: url}`` from the files ``spec`` names, else every tracked ``*.bib``."""
    paths: Optional[List[str]] = spec.split()
    if not paths:
        paths = diffscope.git_paths(["ls-files", "--recurse-submodules", "--", "*.bib"])
    if paths is None:
        # An environment can refuse to enter a submodule. An empty bibliography would
        # call every citation missing, so read this repository's own files.
        paths = diffscope.git_paths(["ls-files", "--", "*.bib"]) or []
    bib: Dict[str, str] = {}
    for rel in paths:
        try:
            with open(rel, encoding="utf-8", errors="replace") as handle:
                for key, url in parse_bib(handle.read()).items():
                    bib.setdefault(key, url)
        except OSError:
            continue
    return bib


def append_entries(path: str, entries: Dict[str, str]) -> None:
    """Append each new bibliography entry to ``path``, creating it if needed."""
    try:
        with open(path, encoding="utf-8") as handle:
            old = handle.read()
    except FileNotFoundError:
        old = ""
    sep = "" if not old or old.endswith("\n\n") else ("\n" if old.endswith("\n") else "\n\n")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(sep + "\n".join(entries.values()))


def main() -> int:
    env = os.environ.get
    base_ref = env("DWK_BASE_REF", "").strip()
    globs = env("DWK_GLOBS", DEFAULT_GLOBS).split() or [DEFAULT_GLOBS]
    truthy = ("1", "true", "yes", "on")
    flag = lambda name: env(name, "").strip().lower() in truthy  # noqa: E731
    fail, whole, offline = flag("DWK_FAIL"), flag("DWK_WHOLE_TREE"), flag("DWK_OFFLINE")
    list_titles, fix = flag("DWK_LIST_TITLES"), flag("DWK_FIX")
    wanted = diffscope.drop_ignored(wanted_lines(base_ref, globs, whole),
                                    "DWK_PATHS_IGNORE")
    if wanted is None and whole:
        print(f"::error::git could not list the files matching {' '.join(globs)}; "
              "check the pathspecs (write ':(exclude)_dir', not ':!_dir').")
        return 2
    if wanted is None or (offline and not list_titles):
        print("Skipping the Wiktionary citation check for this run "
              f"({'offline' if offline else 'no base to diff against'}).")
        return 0
    found = list(scan(wanted))
    bib_file = env("DWK_BIB_FILE", "").strip() or "references.bib"
    bib_spec = env("DWK_BIB", "").split()
    # Read back the file the fix writes to, so its entries count as cited next run.
    if bib_spec and bib_file not in bib_spec:
        bib_spec.append(bib_file)
    bib = load_bibs(" ".join(bib_spec))
    if list_titles:
        titles: Set[str] = set()
        for *_rest, title, body in found:
            titles |= titles_to_look_up(title, body, bib)
        print("\n".join(sorted(titles)))
        return 0
    cache_path = env("DWK_CACHE", "").strip()
    # A cache stands in for an unreachable Wiktionary, so it is the only source:
    # a title it lacks is skipped with a note rather than retried online.
    lookup = CachedLookup(load_cache(cache_path), online=not cache_path)
    lookup.prefetch(t for *_r, title, body in found for t in titles_to_look_up(title, body, bib))
    severity = "error" if fail else "warning"
    findings = 0
    edited: Dict[str, List[str]] = {}
    new_entries: Dict[str, str] = {}
    for rel, lines, start, end, title, body in reversed(found):
        fixes: List[Tuple[Tuple[int, int], str]] = []
        added: Dict[str, str] = {}
        messages = check_block(title, body, lookup, fixes, bib, added)
        for entry in added.values():
            bib.update(parse_bib(entry))
        new_entries.update(added)
        for msg in messages:
            if msg.startswith("::NOTE::"):
                print(f"::warning file={diffscope.escape_property(rel)},line={start}::{msg[8:]}")
                continue
            findings += 1
            print(f"::{severity} file={diffscope.escape_property(rel)},line={start}::{msg}")
        if fix and fixes:
            apply_fixes(rel, lines, start, end, body, fixes)
            edited[rel] = lines
    for rel, lines in edited.items():
        with open(rel, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines))
    if fix and edited and new_entries:
        append_entries(bib_file, new_entries)
    print(f"Examined {len(found)} definition(s) in {len(wanted)} file(s); {findings} flagged"
          + (f"; fixed {len(edited)} file(s), adding {len(new_entries)} entry(ies) "
             f"to {bib_file}." if fix else "."))
    return 1 if findings and fail and not fix else 0


if __name__ == "__main__":
    sys.exit(main())
