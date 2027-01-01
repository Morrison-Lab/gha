#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a new or changed definition that its PR does not compare with published ones.

A definition can read well and still leave out a condition that textbooks state.
mcs let a proof use any assumption, because its definition never said which
(Morrison-Lab/mcs#627), and nobody had compared it with a published definition.
psw's "Compare a definition with published ones before you settle it" asks for
that comparison, and this check asks for its record (Morrison-Lab/gha#3372).

For each ``::: {#def-...}`` div that a PR adds or changes, the description needs
one line that names the term:

- ``Definition compared: <term>: <link> "<its defining words>", <link> "<its
  defining words>". Difference: <none, or what differs and why>.`` The links are
  to two sources outside the lab, and each link has quoted words after it.
- ``Definition compared: <term>: <link> "<its defining words>", none other:
  <names searched>. Difference: ...`` when only one source defines the term.
- ``Definition compared: <term>: none: <names searched>`` when no source does.
- ``Definition compared: <term>, <term>: same meaning: <reason>`` for a
  rewording that leaves what each definition requires as it was.

What is not a change: a definition whose words and math stay the same. So a div
that moves to another file or takes a new id passes, and so does a change to
links, labels, citations, comments, emphasis, line breaks, or the punctuation at
the end of a word.

The check cannot tell whether the quotations are right or the comparison is
sound. That part is the reviewer's.

- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a log line or a warning.
- **Its own caller only.** ``content-checks`` runs it as a no-op, since a caller
  of the bundle does not run again when the description changes.

Configuration (environment variables, set by the composite action):
  DEFINITION_COMPARISON_BASE_REF      Git ref/SHA to diff against. Empty => skip.
  DEFINITION_COMPARISON_PR_BODY       The description from the event. With
                                      PR_BODY_TOKEN set, the current one is read
                                      from the API instead.
  DEFINITION_COMPARISON_GLOBS         Space-separated git pathspecs
                                      (default: '*.qmd').
  DEFINITION_COMPARISON_PATHS_IGNORE  Comma/newline-separated globs to skip.
  DEFINITION_COMPARISON_OWN_SITES     Comma/newline-separated starts of URLs,
                                      without the scheme, that are the lab's own.
  DEFINITION_COMPARISON_FAIL          "false" => warn only; default "true".
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import prbody  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
DEFAULT_OWN_SITES = (
    "morrison-lab.github.io,github.com/morrison-lab,raw.githubusercontent.com/morrison-lab,"
    "ucd-serg.github.io,github.com/ucd-serg,d-morrison.github.io,github.com/d-morrison")
_DEFAULT_FAIL = True
RULE = "https://morrison-lab.github.io/psw/chapters/defining-terms.html#compare-with-published-definitions"

DEF_ID_RE = re.compile(r"#def-([\w-]+)")
# Parts that say nothing about what the definition requires: an id, a footnote mark,
# a bracketed citation, and parentheses that hold only citations.
LAYOUT_RE = re.compile(
    r"\{#[^{}]*\}|\[\^[^\[\]]+\]|\[[^\[\]]*@[^\[\]]*\]"
    r"|\((?:[\s,;]|\b(?:and|or|see)\b|-?@[\w:][\w:.-]*\w)*\)")
CHUNK_LABEL_RE = re.compile(r"\s*#\|\s*label:")
LINK_ATTRS_RE = re.compile(r"(\]\((?:[^()]|\([^()]*\))*\))\{[^{}]*\}")
# A reference link, "[text][id]", or a span, "[text]{#id}".
REFERENCE_LINK_RE = re.compile(r"\[([^\[\]]+)\](?:\[[^\[\]]*\]|\{[^{}]*\})")
# "a @def-tree" reads as "a tree"; any other bare citation says nothing.
DEF_REF_RE = re.compile(r"(?<![\w\\])@(?:\w+:)?def-([\w-]*\w)")
CITATION_RE = re.compile(r"(?<![\w\\])-?@[\w:][\w:.-]*\w")
VERBATIM_RE = re.compile(r"```.*?```|`[^`]*`|\$\$.*?\$\$|\$[^$]+\$")
EMPHASIS_RE = re.compile(r"\*|(?<!\w)_+(?=\S)|(?<=\S)_+(?!\w)|(?<!\S)#{1,6}(?=\s)")
BOLD_RE = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.*)")
ARTICLE_RE = re.compile(r"^(?:an?|the)\s+")

# A wrapped line can start with a number, so only "1." starts a list there, as in Markdown.
ITEM_RE = re.compile(r"[\s>]*(?:[-*+]|1[.)])\s+")
COMPARED_RE = re.compile(r"(?:[\s>]*(?:[-*+]|\d+[.)])\s+)?[\s>]*Definition compared:\s*(.*)", re.I)
# The text of a Markdown link is part of the link, so a quotation in it is not the source's words.
URL_RE = re.compile(r"(?:\[[^\[\]]*\]\()?https?://([^\s<>\"“”]+)", re.I)
LINK_TITLE_RE = re.compile(r"\s+\"[^\"]*\"\)")
# From the first quotation mark to the last, since a quotation can hold another.
QUOTED_RE = re.compile(r"[\"“](.+)[\"”]")
# The last one, with its capital, since a source can say "symmetric difference:" itself.
DIFFERENCE_RE = re.compile(r"(.*)\bDifference:\s*(.*)", re.S)
REASON_RE = re.compile(r"(?:none|same meaning):\s*(.*)", re.I | re.S)
NONE_OTHER_RE = re.compile(r"\bnone other:\s*([^.]*)", re.I)
WORD_RE = re.compile(r"[^\W\d_]{3}")
# A part of the template that nobody filled in.
PLACEHOLDER_RE = re.compile(
    r"<(?:its (?:defining )?words|none, or what differs and why|(?:the )?names (?:you )?searched(?: for)?|reason)>", re.I)


class Definition(NamedTuple):
    """One definition div."""

    div_id: str
    line: int
    # What a description may call its term: the id, then the title, then other words.
    names: Tuple[Set[str], Set[str], Set[str]]
    meaning: str  # its words and math, without links, labels, and layout


class Finding(NamedTuple):
    path: str
    definition: Definition
    lack: str


def plain(text: str) -> str:
    """A term as it is compared: lower case, with no markup, article, or plural."""
    text = re.sub(r"[*_`$#@\"“”]", "", diffscope.strip_links(text))
    text = ARTICLE_RE.sub("", " ".join(text.split()).strip(" .,;:").casefold())
    return re.sub(r"(?<=[^\W\d_]{3})s$", "", text)


def term_names(slug: str, body: List[str]) -> Tuple[Set[str], Set[str], Set[str]]:
    """What the definition's id, its title, and its other words call its term."""
    title = [m.group(1) for m in map(HEADING_RE.match, body) if m][:1]
    others = [part for name in title for part in re.split(r"[()]", name)]
    others += BOLD_RE.findall(diffscope.strip_links(" ".join(body)))
    names = ([slug, f"def-{slug}", slug.replace("-", " ")], title, others)
    by_id, by_title, by_word = ({plain(name) for name in group} - {""} for group in names)
    return by_id, by_title, by_word


def verbatim(span: str) -> str:
    """A code span as written, or a formula without its layout and label."""
    if span.startswith("`"):
        return span
    return re.sub(r"[.,;:]+(?=\$)", "", "".join(re.sub(r"\\label\{[^{}]*\}", "", span).split()))


def meaning(body: List[str]) -> str:
    """The definition's words and math, in one line."""
    text = " ".join(" ".join(line for line in body if not CHUNK_LABEL_RE.match(line)).split())
    # Math and code stand aside as "\0" while the prose around them is stripped.
    spans = [verbatim(span) for span in VERBATIM_RE.findall(text)]
    text = REFERENCE_LINK_RE.sub(r"\1", LINK_ATTRS_RE.sub(r"\1", VERBATIM_RE.sub("\0", text)))
    text = LAYOUT_RE.sub("", diffscope.strip_links(text))
    text = DEF_REF_RE.sub(lambda ref: ref.group(1).replace("-", " "), text)
    text = EMPHASIS_RE.sub("", CITATION_RE.sub(" ", text))
    text = " ".join(re.sub(r"[.,;:]+(?=[\s)]|$)", " ", text).replace(" )", ")").split())
    rest = iter(spans)
    return re.sub("\0", lambda _: next(rest, ""), text)


def opens_fence(line: str) -> str:
    """The marker of the code fence that the line opens, or ""."""
    mark = mdmask.FENCE_RE.match(line)
    # "```r``` is code" holds a code span; a backtick fence has no later backtick.
    return mark.group(1) if mark and "`" not in line.strip().lstrip("`") else ""


def definitions(text: str) -> List[Definition]:
    """Each definition div of a page, less those inside a recall div."""
    lines = mdmask.replace_comments(text, lambda comment: "\n" * comment.count("\n")).split("\n")
    found: List[Definition] = []
    # Each open div: the slug of a definition or "", its line, and where its body starts.
    stack: List[tuple] = []
    fence, recall, index = "", 0, 0
    while index < len(lines):
        line, used = mdmask.join_div_attrs(lines, index)
        mark = mdmask.FENCE_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif opens_fence(line):
            fence = opens_fence(line)
        elif mdmask.DIV_CLOSE_RE.match(line):
            if stack:
                slug, start, body_start = stack.pop()
                if slug and not recall:
                    body = lines[body_start:index]
                    found.append(Definition(f"def-{slug}", start, term_names(slug, body), meaning(body)))
                recall = recall if len(stack) >= recall else 0
        else:
            opened = mdmask.DIV_OPEN_RE.match(line)
            if opened:
                if mdmask.RECALL_DIV_RE.match(line) and not recall:
                    recall = len(stack) + 1
                slug = DEF_ID_RE.search(opened.group("attrs") or "")
                stack.append((slug.group(1) if slug else "", index + 1, index + used))
        index += used
    return sorted(found, key=lambda definition: definition.line)


def compared_lines(body: str) -> Dict[str, str]:
    """What the description records for each term, by the term's plain name."""
    shown = mdmask.replace_comments("\n".join(body.splitlines()), "")
    entries: List[List[str]] = []
    fence, is_open = "", False
    for line in shown.split("\n"):
        mark = mdmask.FENCE_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence):
                fence = ""
            continue
        fence = opens_fence(line)
        if fence:
            is_open = False
            continue
        line = re.sub(r"`|\*\*", "", line)
        start = COMPARED_RE.match(line)
        if start:
            entries.append([start.group(1)])
            is_open = True
        elif not line.strip() or ITEM_RE.match(line):
            is_open = False
        elif is_open:
            entries[-1].append(line.strip())
    recorded: Dict[str, str] = {}
    for entry in entries:
        # A title can hold a colon, so the term may end at any of them.
        parts = " ".join(entry).split(": ")
        for end in range(1, len(parts)):
            term, record = ": ".join(parts[:end]), ": ".join(parts[end:])
            # One reason can cover several rewordings; a comparison is for one term.
            terms = [term, *term.split(",")] if record.casefold().startswith("same meaning:") else [term]
            recorded.update({plain(name): record.strip() for name in terms})
    return recorded


def filled(text: str) -> bool:
    """Whether the text says something, rather than being empty or the template's."""
    return bool(WORD_RE.search(text)) and not PLACEHOLDER_RE.search(text)


def lacks(record: str, own_sites: List[str]) -> str:
    """What a term's record lacks, or "" when it is complete."""
    reason = REASON_RE.match(record)
    if reason:
        return "" if filled(reason.group(1)) else "gives no reason or searched names after the colon"
    quoted: Set[str] = set()
    # The difference often quotes the page's own words, which are not a source's.
    difference = DIFFERENCE_RE.match(record)
    record = difference.group(1) if difference else record
    links = list(URL_RE.finditer(record))
    for link, following in zip(links, [*links[1:], None]):
        address = re.sub(r"^www\.", "", link.group(1).split("#")[0].rstrip(").,;/").casefold())
        address = address.replace(".m.wikipedia.org", ".wikipedia.org", 1)
        if any(address == site or address.startswith((f"{site}/", f"{site}#")) for site in own_sites):
            continue
        title = LINK_TITLE_RE.match(record, link.end())
        words = QUOTED_RE.search(record[title.end() if title else link.end():following.start() if following else None])
        # A quotation can be a formula alone, so it needs no word.
        if words and len(words.group(1)) >= 3 and not PLACEHOLDER_RE.search(words.group(1)):
            quoted.add(address)
    other = NONE_OTHER_RE.search(record)
    wanted = 1 if other and filled(other.group(1)) else 2
    if len(quoted) < wanted:
        return (f"has {len(quoted)} of the {wanted} sources it needs "
                "(a link outside the lab, followed by the source's defining words in quotation marks)")
    if not difference or not filled(difference.group(2)):
        return "does not end with 'Difference: none' or what differs and why"
    return ""


def changed_definitions(base: str, globs: List[str], ignores: list) -> Optional[Dict[str, List[Definition]]]:
    """The new or changed definitions of each file, or None when git cannot tell."""
    before = diffscope.git_paths(["diff", "--name-only", "--no-renames", "--diff-filter=MD", base, "--", *globs])
    after = diffscope.git_paths(["diff", "--name-only", "--no-renames", "--diff-filter=AM", base, "--", *globs])
    if before is None or after is None:
        return None
    known: Set[str] = set()
    for path in before:
        if not diffscope.ignored(path, ignores):
            known |= {d.meaning for d in definitions(diffscope.run_git(["show", f"{base}:{path}"]) or "")}
    changed = {}
    for path in after:
        if diffscope.ignored(path, ignores):
            continue
        new = [d for d in definitions("\n".join(diffscope.read_lines(path) or [])) if d.meaning not in known]
        if new:
            changed[path] = new
    return changed


def usable_names(definition: Definition, others: List[Definition]) -> Set[str]:
    """The definition's names, less those that suit another changed definition as well or better."""
    usable = set(definition.names[0])
    for rank in (1, 2):
        taken = {name for other in others for group in other.names[:rank + 1] for name in group}
        usable |= definition.names[rank] - taken
    return usable


def find(changed: Dict[str, List[Definition]], recorded: Dict[str, str], own_sites: List[str]) -> List[Finding]:
    """Each changed definition whose comparison is missing or incomplete."""
    findings = []
    every = [definition for found in changed.values() for definition in found]
    for path, found in changed.items():
        for definition in found:
            names = usable_names(definition, [other for other in every if other is not definition])
            records = [recorded[name] for name in sorted(names) if name in recorded]
            gaps = [lacks(record, own_sites) for record in records]
            if not gaps:
                findings.append(Finding(path, definition, "has no 'Definition compared:' line in the description"))
            elif all(gaps):
                findings.append(Finding(path, definition, f"has a 'Definition compared:' line that {gaps[0]}"))
    return findings


def message(finding: Finding) -> str:
    """What the finding is, and how to fix it."""
    term = finding.definition.div_id[len("def-"):].replace("-", " ")
    return (f"This pull request adds or changes the definition of '{term}', which {finding.lack}. "
            "Read the Wikipedia article and a textbook or other reference, compare their definitions with this one, "
            f"and add 'Definition compared: {term}: <link> \"<its defining words>\", <link> \"<its defining words>\". "
            "Difference: <none, or what differs and why>.' to the description. "
            f"For a rewording alone, add 'Definition compared: {term}: same meaning: <reason>'. See {RULE}")


def main() -> int:
    if os.environ.get("CONTENT_CHECKS_BUNDLE") == "true":
        print("This check needs its own caller, which runs again when the description changes.")
        return 0
    base_ref = os.environ.get("DEFINITION_COMPARISON_BASE_REF", "").strip()
    if not base_ref:
        print("Skipping the definition-comparison check for this run (no base-ref given).")
        return 0
    base = (diffscope.run_git(["merge-base", base_ref, "HEAD"]) or "").strip()
    globs = os.environ.get("DEFINITION_COMPARISON_GLOBS", "").split() or [DEFAULT_GLOBS]
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("DEFINITION_COMPARISON_PATHS_IGNORE", "")))
    changed = changed_definitions(base, globs, ignores) if base else None
    if changed is None:
        print(f"::warning::Skipping the definition-comparison check for this run (could not diff against '{base_ref}').")
        return 0
    total = sum(map(len, changed.values()))
    print(f"The pull request adds or changes {total} definition(s).")
    if not total:
        return 0
    own_sites = [site.casefold().strip("/") for site in diffscope.split_list(
        os.environ.get("DEFINITION_COMPARISON_OWN_SITES", "") or DEFAULT_OWN_SITES)]
    recorded = compared_lines(prbody.current_body(os.environ.get("DEFINITION_COMPARISON_PR_BODY", "")))
    findings = find(changed, recorded, own_sites)
    fail = diffscope.env_flag("DEFINITION_COMPARISON_FAIL", _DEFAULT_FAIL)
    for found in findings:
        print(f"::{'error' if fail else 'warning'} file={diffscope.escape_property(found.path)},"
              f"line={found.definition.line},title=Definition comparison::{message(found)}")
    return 1 if fail and findings else 0


if __name__ == "__main__":
    sys.exit(main())
