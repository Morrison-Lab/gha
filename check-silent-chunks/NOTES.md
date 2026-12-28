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
  `adjacent-chunks`, on by default, is a second rule, in `adjacent_chunks.py` (gha#1253, psw#365): two shown chunks with only blank lines and comments between them.
  It is an input of this check, not a check of its own, because both rules need the same chunk reader and the same test of what readers see, and the usual fix for both is to merge two chunks.
  Two of the three rules in lds's `tools/check_code_chunks.py` are ported here.
  The third, about matplotlib's printed values, is in `check-code-messages` (gha#3090).
  Three exemptions are new, since measuring the port turned up a false finding for each: a first chunk with options of its own, code that reads the other language's objects, and an empty chunk.
  Two more come from this check's own chunk reader: a chunk with `eval: false`, and options in the chunk header.
  On by default since gha#3102, so that each site that calls `content-checks` gets it with no change of its own.
  `annotation-gate` turns its warning into a failure there, which is why only a pair that a pull request makes or edits is reported.
  A pair is compared with the base through `diffscope.CarriedOver`, not by its added lines.
  Deleting the text between two chunks adds no line, and the fence lines of a new chunk match any chunk that the diff deletes.
  A copy of a pair also reports the original, when the change touches the original's file.
  Not covered: a pair with a hidden chunk between its halves, and two languages where the Python chunk has its own variable named `r`, since `r.x` and `r[0]` then look like reticulate's `r`.
  Measured 2026-12-27 with `whole-tree: true`: 26 pairs in rme, 4 in lds, and none in pds, sds, or psw.
  All 30 were read by hand and were true.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSL_` prefix.

## Tests

`check-silent-chunks/tests/test_check_silent_chunks.py` is a pytest suite over
the R and Python statement forms that show nothing and the near misses that do,
the options that hide a chunk (header, `#|` lines, and front matter),
which fences are read, the allow comment with its required reason,
diff scoping in throwaway git repos, the skip, the whole-tree mode, `paths-ignore`,
`main()`'s exit codes, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
`test_adjacent_chunks.py` covers the second rule: each finding, each exemption, the switch, and the comparison with the base.
CI runs both in the `silent-chunks` job in `_selftest-content-checks-2.yml`,
followed by a whole-tree call over this repository and real
`uses: ./check-silent-chunks` calls over a staged page.
