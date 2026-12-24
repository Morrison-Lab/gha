# Notes: `check-generated-files`

## Design

- `check-generated-files/` (Python, stdlib only, Morrison-Lab/ai-config#6610) runs a caller's generator command and fails when the run changed, deleted, or created a file under `paths`,
  so a committed generated file cannot drift from the data file it is written from.
  It is whole-tree, because a stale file is on no line a diff adds.
  It exits 2, whatever `fail` says, when no command is given, when the tree already differs from `HEAD` before the run (a changed tracked file, or a new file `.gitignore` does not cover), or when the generator exits non-zero.
  `fail` is fail-closed: only an explicit `false` makes it advisory.
  It takes its file listing from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CGF_` prefix.

## Tests

`check-generated-files/tests/test_check_generated_files.py` is a pytest suite over throwaway git repos:
a fresh tree, a data edit with no rerun, a hand-edited output, a new untracked output, a deleted output,
ignored output, `paths`, the warn mode, the fail-closed flag, the three exit-2 cases,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `generated-files` job in `_selftest.yml`, followed by real
`uses: ./check-generated-files` calls over a staged generator.
