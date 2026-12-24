# Notes: `check-typos`

## Design

  `check-typos/` (Python wrapping the crate-ci/typos CLI) uses that same
  skip-not-fallback for misspellings: a whole-tree first run would reflag
  every known misspelling the corpus already carries, and unknown jargon
  is not an error, so there is no `inst/WORDLIST` to grow into the way
  `spellcheck.yml` does.

- `check-typos/` (Python) takes its path-ignore helpers and diff-header path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git helpers, because they run in the target directory and one raises with git's error text.

## Tests

`check-typos/tests/test_check_typos.py` is a pytest suite driving
`check-typos.py` against throwaway git repos and a stub `typos` binary that
writes canned JSONL -- no download, the same remedy check-secrets records
for its scan script.
The cases to keep if the suite is ever trimmed are the negative ones:
empty / unresolvable `base-ref` skips rather than scanning the whole tree
(a whole-tree fallback would reflag every known misspelling the corpus
already carries), a pre-existing typo on an untouched line is not
flagged, a filename typo on a content-only edit of an already-named
file is not flagged (the finding is produced and then dropped, not
skipped), a rename into a misspelled name is flagged, `fail: yes`
still blocks, a named-but-missing config is an error rather than a
silent fall back to defaults, a stub
exit other than 0 or 2 is a tool error even when `fail` is false, an
added line starting `++` plus a space is not parsed as a diff file
header, and a checksum mismatch refuses to install the binary.
CI runs it as the `typos-tests` job in `_selftest.yml`, alongside a
`typos` job that exercises the real composite (real installer, real
`typos` 1.52.2): a no-`base-ref` call against this repo's own tree (which
carried a handful of pre-existing hits as of 2026-08-26, so a broken skip
would fail it), a fixture whose only typo is pre-existing (diff-scoped
pass, `base-ref: all` fail), and a newly-added `.qmd` typo that
`spellcheck.yml` cannot see, plus that file exempted through
`paths-ignore`.
The fixture checkout is generated at runtime
(`check-typos/tests/make-fixture.sh`).
The misspelling is also used as fixture payload in the pytest sources, so
a later whole-tree dogfood of this repo should `paths-ignore`
`check-typos/tests/`.
