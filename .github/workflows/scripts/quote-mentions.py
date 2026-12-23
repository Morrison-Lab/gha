#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Stop a review comment from notifying the GitHub user whose name it happens to hold (gha#2656).

GitHub reads ``@name`` in a comment as that user, so a cross-reference such as
``@mcs:thm-append-length``, a citation key, or an npm scope notifies a stranger.
Inside a code element GitHub leaves the text alone, so this puts each ``@name``
that is outside code into one, and rewrites the file in place.

It writes ``<code>`` rather than backticks.
A backtick in the text can pair with a new one and set the name free again,
and a line of raw HTML, such as ``<summary>``, shows backticks as they are.

Where it is unclear whether a line is code, the name is wrapped:
a stray ``<code>`` in a code block is ugly, and a missed name reaches a person.

Usage: quote-mentions.py FILE
"""

import re
import sys

# Handles that belong to a review bot, which a review may name on purpose.
KEEP = {"claude", "codex", "copilot"}

QUOTE_RE = re.compile(r"^(?:[ ]{0,3}>[ ]?)*")
FENCE_RE = re.compile(r"^(`{3,}(?=[^`]*$)|~{3,})")
# A rule, a heading's underline, or the row under a table's header.
RULE_RE = re.compile(r"^[ \t]*[-*_=:|][-*_=:| \t]*$")
BREAK_RE = re.compile(r"^[ ]{0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
LIST_RE = re.compile(r"^(?P<marker>[ \t]*(?:[-+*]|\d{1,9}[.)]))(?:[ \t]+|$)")
BLOCK_TAG_RE = re.compile(
    r"^[ ]{0,3}</?(?:blockquote|center|details|div|dd|dl|dt|h[1-6]|hr|li|ol|p|pre|summary"
    r"|table|tbody|td|tfoot|th|thead|tr|ul)(?:[\s/>]|$)",
    re.I,
)

# Any other tag starts raw HTML only alone on its line, and not inside a paragraph.
LONE_TAG_RE = re.compile(r"^[ ]{0,3}</?[a-z][a-z0-9-]*(?:\s[^<>]*)?/?>[ \t]*$", re.I)
# The cells of a table row. A code span can't run past the bar between two.
CELL_RE = re.compile(r"(?<!\\)\|")

# After a letter or a digit it is no name but part of an email or of ``checkout@v4``.
# ``slashes`` holds escaped backslashes, which stay; a single one before the
# ``@`` would escape the tag, so it goes.
NAME = r"@(?P<name>[A-Za-z0-9][A-Za-z0-9-]*)(?P<rest>(?:(?:[\w:./@-]|\\@)*\w)?)"
MENTION = r"(?:(?<!\\)(?P<slashes>(?:\\\\)+)|(?<![A-Za-z0-9\\]))\\?" + NAME
URL = r"https?://[^\s<>()`]*"
# A link whose target is a path that holds an ``@``: a tag in there would break it.
LINK = r"(?<!\\)\[(?P<label>[^\[\]`\\@\n]*)\]\([\w./-]+/@[\w./@-]*\)"
# A code span may run across a line break. A run of backticks that opens no
# span is taken whole, and a backslash takes the character after it along.
PROSE_RE = re.compile(
    r"(?P<span>(?P<run>`+)(?!`).+?(?<!`)(?P=run)(?!`))|`+|<code>[^<`\\]*</code>|"
    + LINK + "|" + MENTION + r"|\\[^@\s\w]|" + URL,
    re.S,
)
# In a block of raw HTML a backtick or a backslash is only a character.
HTML_RE = re.compile(r"<code\b[^<]*</code>|" + URL + r"|(?<![A-Za-z0-9])(?P<slashes>)" + NAME, re.S | re.I)


def _wrap(match):
    """The match with its name in a code element, or unchanged when it holds none to hide."""
    name = match.group("name")
    if name is None:
        return match.group(0)
    # A bot's own name, not a longer name or a path that starts with it.
    if name.lower() in KEEP and not match.group("rest").startswith(("/", ":", "_", "@")):
        return match.group(0)
    slashes = match.group("slashes") or ""
    return slashes + "<code>" + match.group(0).lstrip("\\") + "</code>"


def body_at_depth(line, depth):
    """The line without its first ``depth`` quote marks."""
    return re.sub(r"^(?:[ ]{0,3}>[ ]?){%d}" % depth, "", line).rstrip("\r\n")


def after_comment(line, out):
    """Put the comment part of ``line`` in ``out``; return the rest, and whether the comment goes on."""
    head, end, tail = line.partition("-->")
    out.append(head + end)
    return tail, not end


def quote_mentions(text):
    """Return ``text`` with every ``@name`` outside code in a code element."""
    out, chunk = [], []
    fence = None  # (character, length, quote depth, list indent) while in a fence
    html = None  # (quote depth, list indent) while in a block of raw HTML
    comment = False
    list_indent = last_depth = 0
    paragraph = table = empty_item = False
    listed = False  # a list or a footnote may still be open, so four spaces may not mean code

    def flush():
        pattern = HTML_RE if html else PROSE_RE
        text = "".join(chunk)
        parts = CELL_RE.split(text) if table else [text]
        out.append("|".join(pattern.sub(_wrap, part) for part in parts))
        chunk.clear()

    for line in text.splitlines(keepends=True):
        depth = QUOTE_RE.match(line).group(0).count(">")
        body = body_at_depth(line, depth)
        blank = not body.strip()
        indent = len(body) - len(body.lstrip(" "))

        if comment:
            line, comment = after_comment(line, out)
            out.append(HTML_RE.sub(_wrap, line))
            continue

        if fence:
            char, length, fence_depth, fence_indent = fence
            if depth > fence_depth:
                # A deeper quote mark is the code's own text.
                body = body_at_depth(line, fence_depth)
                blank = False
                indent = len(body) - len(body.lstrip(" "))
            # The end of the quote or list item around a fence ends the fence.
            inside = depth >= fence_depth and (blank or indent >= fence_indent)
            if inside:
                out.append(line)
                bare = body.strip()
                if set(bare) == {char} and len(bare) >= length and indent <= fence_indent + 3:
                    fence = None
                continue
            fence = None

        if html:
            html_depth, html_indent = html
            if depth >= html_depth and body_at_depth(line, html_depth).strip() and indent >= html_indent:
                chunk.append(line)
                continue
            flush()
            html = None
        if depth > last_depth:
            flush()
        left_quote = depth < last_depth
        last_depth = depth

        if blank:
            flush()
            out.append(line)
            paragraph = table = False
            if empty_item:
                # An item that starts with a blank line holds nothing after it.
                list_indent = 0
                empty_item = False
            continue
        empty_item = False

        if not paragraph and indent < list_indent:
            list_indent = 0
        if not paragraph and not body[:1].isspace():
            # A footnote holds indented text, as a list item does.
            listed = body.startswith("[^")
        if not (paragraph or table or listed or depth) and body.expandtabs(4).startswith("    "):
            # An indented code block: nothing is open that could hold the line as text.
            flush()
            out.append(line)
            continue

        rest = body
        base = 0
        item = LIST_RE.match(rest)
        # An item with no text can't start inside a paragraph.
        no_text = item and not rest[item.end():].strip()
        if item and indent <= list_indent + 3 and not (paragraph and no_text):
            flush()
            paragraph = table = False
            listed = True
            empty_item = no_text
            base = list_indent = len(item["marker"]) + 1 if no_text else item.end()
            rest = rest[base:]
        lead = base + len(rest) - len(rest.lstrip(" "))
        opener = FENCE_RE.match(rest.lstrip(" "))
        holder = list_indent if lead >= list_indent else 0
        if opener and lead <= holder + 3:
            flush()
            paragraph = table = False
            list_indent = holder
            out.append(line)
            run = opener.group(1)
            fence = (run[0], len(run), depth, holder)
            continue
        if rest.lstrip(" ").startswith("<!--") and lead <= holder + 3:
            flush()
            paragraph = table = False
            list_indent = holder
            line, comment = after_comment(line, out)
            out.append(HTML_RE.sub(_wrap, line))
            continue
        # A tag outside the quote or list item above it ends that, so it is not in the paragraph there.
        in_paragraph = paragraph and lead >= list_indent and not left_quote
        lone_tag = LONE_TAG_RE.match(rest.rstrip("\r\n")) and not in_paragraph
        if BLOCK_TAG_RE.match(rest) or lone_tag:
            flush()
            paragraph = table = False
            html = (depth, holder)
            list_indent = holder
            chunk.append(line)
            continue
        rule = RULE_RE.match(rest)
        if rule and chunk and ("|" in rest or "|" in chunk[-1]):
            header = chunk.pop()
            flush()
            chunk.append(header)
            table = True
        if rule or table or rest.lstrip(" ").startswith("#"):
            # No code span runs into or out of a heading, a table row, or a rule.
            flush()
            chunk.append(line)
            flush()
            # A row of signs with nothing to divide or underline is a paragraph.
            listed = listed or bool(rule and (paragraph or not BREAK_RE.match(rest.rstrip("\r\n"))))
            paragraph = False
            list_indent = holder
            continue
        # Four spaces deeper is code, unless it goes on with a paragraph.
        paragraph = bool(rest.strip()) and (paragraph or lead <= holder + 3)
        chunk.append(line)
    flush()
    return "".join(out)


def main(argv):
    if len(argv) != 2:
        print("usage: quote-mentions.py FILE", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    quoted = quote_mentions(text)
    if quoted != text:
        with open(argv[1], "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
            handle.write(quoted)
        print("Put the @names outside code into code elements (gha#2656).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
