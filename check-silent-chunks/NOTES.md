# Notes: `check-silent-chunks`

## Design

- `check-silent-chunks/` (Python, stdlib only, Morrison-Lab/ai-config#4280) flags an executable `{r}` or `{python}` chunk whose code readers see but that shows no figure, table, or output.
  A chunk is flagged only when every top-level statement is on a list of forms known to print nothing.
  A statement the check cannot place counts as showing a result, so the lists can only miss a chunk, never flag one for an unfamiliar call.
  A chunk is hidden, and passes, when `include`, `echo`, or `eval` is false in its header, its `#|` lines, or the front matter, and an option set by an expression counts as hidden.
  It splits R into statements with `check-r-head`'s parser, loaded by path, and reads Python with `ast`, so keep `check-r-head` and `check-common` beside it.
  Not covered: Julia, `output: false`, options in `_quarto.yml`, a user's own function that returns invisibly, and statements in braces inside `suppressMessages()`.
  Measured 2026-12-25 with `whole-tree: true`: 200 findings in lds (164 R, 36 Python), 4 in win, 2 in pdv, 1 in vcods, and none in acc, psc, lads, data571, or wai.
  All 35 read by hand were true: assignments, function definitions, and setup chunks.
  Whether readers should see such a chunk anyway is the writer's judgment, so it is warn-only by default (`fail: false`).
  It takes the diff model of `check-figure-keys`: a chunk is reported when a PR adds any of its lines, moved lines are exempt, and a missing base skips rather than falling back.
  The allow comment needs a reason, on the last non-blank line before the fence: `<!-- check-silent-chunks: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSL_` prefix.

## Tests

`check-silent-chunks/tests/test_check_silent_chunks.py` is a pytest suite over
the R and Python statement forms that show nothing and the near misses that do,
the options that hide a chunk (header, `#|` lines, and front matter),
which fences are read, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `silent-chunks` job in `_selftest-content-checks-2.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-silent-chunks` calls over a staged page.
