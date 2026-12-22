#!/usr/bin/env python3
"""Put a lab cross-reference written as plain text into a code span (gha#2656).

GitHub reads the start of `@mcs:thm-append-length`, or of `@thm-append-length`,
as a username and notifies that person. It notifies nobody from a code span.

Reads a comment body on stdin and writes it to stdout. Code spans, fenced
blocks and HTML comments are left as they are. So is any other mention, such
as a request to a review bot.

claude-code-review.yml runs in the caller's checkout, where this file does not
exist, so it carries a copy between its `crossref-quoting` markers;
run-quote-crossrefs-tests.sh fails when the two differ.
"""
# crossref-quoting begin
import re
import sys

CODE = r"^ {0,3}(?P<f>```+|~~~+).*?(?:^ {0,3}(?P=f)[`~]*[ \t]*$|\Z)|<!--.*?-->|(?P<t>`+)(?!`).*?(?<!`)(?P=t)(?!`)"
SITE = r"(?:afl|csci201|data571|dsa|dsc|fp|ids|ifp|lads|lds|mcs|mds|pds|pdv|psc|psw|rme|sds|vcods|wai|win)"
KIND = r"(?:cnj|cor|def|eq|exm|exr|fig|lem|lst|prp|rem|sec|sol|tbl|thm)"
REF = rf"(?<![\w/@`.])@(?:{SITE}(?::[\w-]+)?|{KIND}-[\w-]+)(?![\w-])"
body = sys.stdin.read()
sys.stdout.write(re.sub(
    rf"(?P<code>{CODE})|(?P<ref>{REF})",
    lambda m: m["code"] or f"`{m['ref']}`",
    body, flags=re.S | re.M))
# crossref-quoting end
