#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Fail a PR that credits an outside source only in its description or commits.

The lab's rule (ai-config ``shared/writing/visible-attributions.md``): credit a
source where the document's readers can see it. A PR description or a commit
message is not an attribution, since no reader of the rendered page sees it.
Trigger case: Morrison-Lab/csci201#64 linked Stanford CS103's syllabus in its
PR body as the model for a new syllabus section, and the section credited
CS103 only after a follow-up commit (gha#2359).

What counts as a source the PR names, read from the PR body and, unless
``CSRC_COMMITS`` is false, the messages of the PR's commits:

- **An external URL**, except one whose host (or host and path) starts with an
  entry of ``CSRC_IGNORE_HOSTS`` or of the ``urls`` list in the own-works
  config (``.github/own-works.yml``, shared with ``check-self-credits``).
  The repository owner's ``github.com/<owner>`` and ``<owner>.github.io`` are
  always ignored: those are the group's own work, which is never credited.
- **A named source after a credit phrase** ("adapted from", "based on",
  "inspired by", "borrowed from", "taken from", "modeled on" or "modelled
  after", "ported from", "credit to"): the distinctive words of the next few
  words, up to the end of the sentence. A word is distinctive when it starts
  with a capital letter or holds a digit, has at least three characters, and
  is not a common word, a tool name or an entry of ``CSRC_IGNORE_NAMES`` or of
  the own-works ``names``. A phrase followed by no distinctive word ("based on
  the review") names no source.

HTML comments, code spans and fenced code in the body and messages are skipped,
so quoting an example names nothing.

A source is credited when a changed content file (one the diff adds a line to,
matched by ``CSRC_GLOBS``) or a tracked bibliography file (``CSRC_BIB_GLOBS``)
holds, case-insensitively:

- for a URL: the URL itself, its host, its registrable domain (such as
  ``stanford.edu``), or a path word mixing letters and digits (such as
  ``cs103``) as a whole word;
- for a named source: any of its distinctive words, as a whole word.

The whole text of each changed file is searched, not only its added lines, so a
page that already credited the source passes.

When the diff adds no line to a content file the check passes: an
infrastructure PR may link what it likes. With no base ref it skips.
``source-credit-ok: reason`` in the PR body opts the whole PR out.

Environment variables (set by the composite action):
  CSRC_BASE_REF      Git ref/SHA to diff against. Empty => skip.
  CSRC_PR_BODY       The pull request body.
  CSRC_COMMITS       "true" (default) => also read the PR's commit messages.
  CSRC_GLOBS         Space-separated git pathspecs of content files
                     (default '*.qmd *.md').
  CSRC_PATHS_IGNORE  Comma/newline-separated globs of files that are not
                     pages (default: agent and contributor docs, changelogs,
                     .github).
  CSRC_BIB_GLOBS     Space-separated git pathspecs of bibliography files
                     searched whole (default '*.bib').
  CSRC_IGNORE_HOSTS  Space- or comma-separated host or host/path prefixes
                     whose URLs are not sources.
  CSRC_IGNORE_NAMES  Space- or comma-separated words that never name a source.
  CSRC_CONFIG        Own-works config path (default .github/own-works.yml).
  CSRC_REPOSITORY    owner/name of the repository (default $GITHUB_REPOSITORY).
  CSRC_FAIL          "true" (default) => exit 1 on a finding.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md"
DEFAULT_BIB_GLOBS = "*.bib"
DEFAULT_CONFIG = ".github/own-works.yml"
OK_RE = re.compile(r"source-credit-ok:", re.I)
ADVICE = ("credit the source on the page itself, as a 'Source' callout or a "
          "'Source:' line in the item it credits, or write "
          "'source-credit-ok: reason' in the PR body if the omission is deliberate")

URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`|]+", re.I)
CREDIT_RE = re.compile(
    r"\b(?:adapted|adapting|adapts|borrowed|taken|ported|derived)\s+from\b"
    r"|\bbased\s+on\b|\binspired\s+by\b|\bmodell?ed\s+(?:on|after)\b"
    r"|\bcredit(?:ed|s)?\s+to\b",
    re.I)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n")
WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9&'’-]*")
NAME_WINDOW = 8
STOPWORDS = {
    "the", "this", "that", "these", "those", "and", "for", "with", "from",
    "its", "his", "her", "their", "our", "your", "what", "which", "who",
    "how", "why", "when", "where", "each", "every", "all", "any", "some",
    "one", "two", "three", "first", "second", "last", "new", "old", "same",
    "issue", "issues", "pull", "request", "commit", "commits", "branch",
    "main", "review", "reviews", "reviewer", "feedback", "comment", "comments",
    "readme", "changelog", "agents", "claude", "copilot", "gemini", "codex",
    "cursor", "bugbot", "github", "gitlab", "quarto", "pandoc", "markdown",
    "python", "racket", "latex", "html", "pdf", "yaml", "json", "csv",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday", "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
}
DEFAULT_IGNORE_HOSTS = (
    "claude.ai claude.com anthropic.com github.com/Morrison-Lab "
    "github.com/d-morrison morrison-lab.github.io d-morrison.github.io"
)
DEFAULT_IGNORE_NAMES = "Ezra Morrison Morrison-Lab"
# Files readers of the site never see: agent and contributor instructions,
# changelogs, and the forge's own folder.
DEFAULT_PATHS_IGNORE = (
    "**/AGENTS.md, **/CLAUDE.md, **/GEMINI.md, **/CONTRIBUTING.md, "
    "**/CHANGELOG.md, **/NEWS.md, .github, changelog.d, news.d"
)
TWO_PART_SUFFIXES = {"ac", "co", "com", "edu", "gov", "net", "org"}


class Source(NamedTuple):
    """One source the PR names, with the strings that would credit it."""

    label: str
    origin: str
    snippet: str
    phrases: Tuple[str, ...]
    words: Tuple[str, ...]


def _load_self_credits():
    """``check-self-credits`` as a module, for its own-works config parser."""
    path = os.path.join(_HERE, os.pardir, "check-self-credits",
                        "check-self-credits.py")
    spec = importlib.util.spec_from_file_location("check_self_credits", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def own_works(path: str) -> Tuple[List[str], List[str]]:
    """The ``urls`` and ``names`` of the own-works config, or empty lists."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            text = handle.read()
    except OSError:
        return [], []
    lists = _load_self_credits().parse_lists(text)
    return ([u for u in lists.get("urls", []) if u],
            [n for n in lists.get("names", []) if n])


def strip_markup(text: str) -> str:
    """``text`` with HTML comments, fenced code and code spans removed."""
    text = mdmask.replace_comments(text)
    kept: List[str] = []
    fence = ""
    for line in text.split("\n"):
        m = mdmask.FENCE_RE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = ""
            kept.append("")
            continue
        if m:
            fence = m.group(1)
            kept.append("")
            continue
        kept.append(line)
    return mdmask.PARAGRAPH_CODE_SPAN_RE.sub(" ", "\n".join(kept))


def _prefixes(items: List[str]) -> List[str]:
    out = []
    for item in items:
        item = re.sub(r"^https?://", "", item.strip().lower()).rstrip("/")
        if item:
            out.append(item[4:] if item.startswith("www.") else item)
    return out


def url_source(url: str, ignore: List[str], origin: str,
               snippet: str) -> Optional[Source]:
    """The source a URL names, or None when its host is ignored."""
    url = url.rstrip(".,;:!?*_'’")
    bare = re.sub(r"^https?://", "", url, flags=re.I)
    host, _, path = bare.partition("/")
    host = host.lower().split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not host or "." not in host:
        return None
    hostpath = (host + "/" + path).lower().rstrip("/")
    for prefix in ignore:
        if hostpath == prefix or hostpath.startswith(prefix.rstrip("/") + "/") \
                or host == prefix or host.endswith("." + prefix):
            return None
    labels = host.split(".")
    keep = 3 if (len(labels) >= 3 and labels[-2] in TWO_PART_SUFFIXES
                 and len(labels[-1]) == 2) else 2
    domain = ".".join(labels[-keep:])
    phrases = {hostpath, host, domain}
    # A DOI in the URL (doi.org, a publisher's page) also matches the
    # bibliography entry that carries the DOI without the resolver.
    doi = re.search(r"10\.\d{4,9}/[^\s?#]+", path)
    if doi:
        phrases.add(doi.group(0).lower().rstrip("/"))
    words = {w for w in re.split(r"[/._\-?#=&+%~]+", path.lower())
             if len(w) >= 3 and re.search(r"[a-z]", w) and re.search(r"\d", w)}
    return Source(url, origin, snippet, tuple(sorted(phrases)),
                  tuple(sorted(words)))


def distinctive(word: str, ignore: Set[str]) -> bool:
    word = re.sub(r"['’]s?$", "", word)
    if len(word) < 3 or word.lower() in STOPWORDS or word.lower() in ignore:
        return False
    if word.isdigit():
        return False
    return word[0].isupper() or bool(re.search(r"\d", word))


def named_words(after: str, ignore: Set[str]) -> List[str]:
    """Distinctive words in the first few words of ``after``."""
    words = WORD_RE.findall(after)[:NAME_WINDOW]
    return [re.sub(r"['’]s?$", "", w) for w in words if distinctive(w, ignore)]


def sources_in(text: str, origin: str, ignore_hosts: List[str],
               ignore_names: Set[str]) -> List[Source]:
    """Every source a PR body or commit message names."""
    found: List[Source] = []
    for sentence in SENTENCE_RE.split(strip_markup(text)):
        sentence = sentence.strip()
        if not sentence:
            continue
        snippet = sentence if len(sentence) <= 120 else sentence[:117] + "..."
        has_url = False
        for url in URL_RE.findall(sentence):
            src = url_source(url, ignore_hosts, origin, snippet)
            if src:
                found.append(src)
                has_url = True
        if has_url:
            continue
        for m in CREDIT_RE.finditer(sentence):
            plain = URL_RE.sub(" ", sentence[m.end():])
            plain = re.sub(r"\]\([^)]*\)", " ", plain)
            words = named_words(plain, ignore_names)
            if words:
                found.append(Source(" ".join(words), origin, snippet, (),
                                    tuple(dict.fromkeys(w.lower() for w in words))))
    return found


def credited(src: Source, corpus: str) -> bool:
    """Whether the lower-cased ``corpus`` names ``src``."""
    if any(p and p in corpus for p in src.phrases):
        return True
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", corpus)
               for w in src.words)


def merge_base(base_ref: str) -> Optional[str]:
    out = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    return out.strip() if out and out.strip() else None


def commit_messages(base: str) -> List[str]:
    out = diffscope.run_git(["log", "--no-merges", "--format=%B%x00", f"{base}..HEAD"])
    return [m for m in (out or "").split("\0") if m.strip()]


def changed_content(base: str, globs: List[str],
                    ignores: List["re.Pattern[str]"]) -> Optional[List[str]]:
    """Content files the diff adds a new (not moved) line to."""
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", "-M",
                              base, "HEAD", "--", *globs])
    if diff is None:
        return None
    added, deleted = diffscope.parse_diff(diff)
    return sorted(p for p, lines in added.items()
                  if not diffscope.ignored(p, ignores)
                  and any(t.strip() and t not in deleted for t in lines.values()))


def corpus_of(paths: List[str], bib_globs: List[str]) -> str:
    texts = []
    bibs = diffscope.git_paths(["ls-files", "--", *bib_globs]) if bib_globs else []
    for path in list(paths) + list(bibs or []):
        lines = diffscope.read_lines(path)
        if lines is not None:
            texts.append("\n".join(lines))
    return "\n".join(texts).lower()


def _items(value: str) -> List[str]:
    return [p for p in re.split(r"[\s,]+", value) if p]


def ignore_lists(repo: str, config: str) -> Tuple[List[str], Set[str]]:
    hosts = _items(os.environ.get("CSRC_IGNORE_HOSTS", DEFAULT_IGNORE_HOSTS))
    names = _items(os.environ.get("CSRC_IGNORE_NAMES", DEFAULT_IGNORE_NAMES))
    own_urls, own_names = own_works(config)
    owner = repo.split("/")[0] if "/" in repo else ""
    if owner:
        hosts += [f"github.com/{owner}", f"{owner}.github.io"]
        names.append(owner)
    names += [w for n in own_names for w in WORD_RE.findall(n)]
    return _prefixes(hosts + own_urls), {n.lower() for n in names}


def main() -> int:
    base_ref = os.environ.get("CSRC_BASE_REF", "").strip()
    body = os.environ.get("CSRC_PR_BODY", "")
    fail = diffscope.env_flag("CSRC_FAIL", True)
    globs = _items(os.environ.get("CSRC_GLOBS", DEFAULT_GLOBS)) or DEFAULT_GLOBS.split()
    bib_globs = _items(os.environ.get("CSRC_BIB_GLOBS", DEFAULT_BIB_GLOBS))
    repo = os.environ.get("CSRC_REPOSITORY", "") or os.environ.get("GITHUB_REPOSITORY", "")
    config = os.environ.get("CSRC_CONFIG", "") or DEFAULT_CONFIG

    ignores = diffscope.compile_ignores(diffscope.split_list(
        os.environ.get("CSRC_PATHS_IGNORE", DEFAULT_PATHS_IGNORE)))
    base = merge_base(base_ref)
    paths = changed_content(base, globs, ignores) if base else None
    if base is None or paths is None:
        level = "::warning::" if base_ref else ""
        why = f"could not diff against {base_ref!r}" if base_ref else "no base-ref given"
        print(f"{level}Skipping the source-credit check for this run ({why}).")
        return 0
    if OK_RE.search(body):
        print("source-credit-ok marker found in the PR body; sources not checked.")
        return 0
    if not paths:
        print("The PR adds no line to a content file; no source needs a credit.")
        return 0

    ignore_hosts, ignore_names = ignore_lists(repo, config)
    texts = [("the PR description", body)]
    if diffscope.env_flag("CSRC_COMMITS", True):
        texts += [("a commit message", m) for m in commit_messages(base)]
    sources: Dict[str, Source] = {}
    for origin, text in texts:
        for src in sources_in(text, origin, ignore_hosts, ignore_names):
            sources.setdefault(src.label.lower(), src)

    corpus = corpus_of(paths, bib_globs)
    missing = [s for s in sources.values() if not credited(s, corpus)]
    severity = "error" if fail else "warning"
    for src in missing:
        print(f"::{severity} title=Source credited only in the PR::{src.origin} "
              f"names {src.label} (\"{src.snippet}\"), but no changed page "
              f"credits it. Fix: {ADVICE}")
    print(f"Read {len(texts)} text(s); found {len(sources)} source(s); "
          f"searched {len(paths)} changed content file(s); "
          f"{len(missing)} source(s) not credited on a page.")
    return 1 if missing and fail else 0


if __name__ == "__main__":
    sys.exit(main())
