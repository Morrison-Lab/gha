# Notes: `check-notes-name-links`

## Design

- `check-notes-name-links/` (Python, stdlib only, gha#2714, from Morrison-Lab/psw#906) flags a course's notes named with no link, such as "the CSCI 481 notes".
  It reads a paragraph at a time, so a name may run over a line break, and one link to the same course's notes there is enough.
  Skipped, because each was a wrong hit in the first scan: a possessive ("your CSCI 145 notes"), a quoted name, and a name that a citation follows.
  Measured 2026-12-26 with `whole-tree: true`: 36 hits (22 in dds, 11 in lds, 2 in psw, 1 in csci201), and 35 were missing a link.
  The wrong one is a table cell that names the reader's own notes.
  None in lads, vcods, mds, mcs, or csci481.
  It loads `check-write-idiom`'s engine like `check-ojs-blocks`, with `wants_scope` and `judges_links` set, so keep `check-write-idiom` and `check-common` beside it.
  It warns by default (`fail: false`), as the issue asks.
  A malformed line in `sites` exits 2 whatever `fail` says.
  The allow comment needs a reason: `<!-- check-notes-name-links: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CNL_` prefix.

## Tests

`check-notes-name-links/tests/test_check_notes_name_links.py` is a pytest suite.
It covers the sentence that prompted the rule, the forms of the name, and each skip.
It covers the scope, a line that only lost its link included.
It runs `main()` with `fail` on and off and with `sites`, and compares the defaults of the script, `action.yml`, and the reusable workflow.
CI runs it in the `notes-name-links` job in `_selftest-content-checks-2.yml`, followed by real
`uses: ./check-notes-name-links` calls over a staged page.
