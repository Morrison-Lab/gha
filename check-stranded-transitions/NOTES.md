# Notes: `check-stranded-transitions`

## Design

- `check-stranded-transitions/` (Python, stdlib only, gha#2929) flags an unchanged line that opens with a word leaning on the passage before it, when the diff replaced that passage.
  It came from an mds example (Ezra, 2026-12-25): an edit put a sentence about G(0) before an unchanged "For example," that illustrated G(x) = 2x.
  Many review rounds missed it, although the shared review prompt asks for the text around each change to be read (gha#2412).
- Every other diff-scoped check reports added lines.
  This one reports lines the diff leaves alone, so it maps each such line to its line at the merge base from the hunk headers.
- The passage before a line is a sentence, a display, a code cell, or a list item.
  It is empty at the start of a section or a div.
  Two passages count as the same when `difflib` finds their tokens at least half alike, with link targets dropped.
- "Then" and "Here" are left out of the opening words, since a theorem's "Then" follows a list of hypotheses that an edit often extends.
- A new or renamed file is not read.
- It has no `whole-tree` input, because there is nothing to compare without a base.
- Measured 2026-12-25, one run per merged commit: 1 line over the last 120 commits of pds, none over 120 of sds, and 1 over 60 of mds.
  To repeat it, run the script in a checkout of each commit with `CST_BASE_REF` set to its first parent.
  On the mds branch it came from, it reported that line and no other.
- Its env vars use the `CST_` prefix.

## Tests

`check-stranded-transitions/tests/test_check_stranded_transitions.py` is a pytest suite over the mds case,
the kinds of passage, the edits that must not be reported, the allow comment with its required reason,
hunk mapping in throwaway git repos, the skip, `main()`'s exit codes,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `stranded-transitions` job in `_selftest-content-checks-2.yml`,
followed by real `uses: ./check-stranded-transitions` calls over a committed page.
