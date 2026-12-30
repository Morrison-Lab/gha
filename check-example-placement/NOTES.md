# Notes: `check-example-placement`

## Design

- `check-example-placement/` (Python, stdlib only, gha#2500, partly moved from Morrison-Lab/lds, lds#279) keeps definitions, results, and examples together with six rules.
  `missing-example` flags a definition or result div with no `#exm-` or `#exr-` after it.
  `exercise-only-definition` flags a definition that an `#exr-` follows but no `#exm-` (lds#3446).
  A definition that had neither at the merge base is not reported when a change adds only the exercise.
  `misplaced-example` flags an example after a run of definitions that links only to an earlier one (lds#3972).
  `joint-example` flags an example whose title joins the names of two definitions on the page, when it follows one of them and either has no example of its own (ai-config#7774).
  It reads titles only, so an example that covers two definitions under another title is left to the reviewer.
  `orphan-example` flags an example whose definition or result moved away (gha#2411).
  `stray-example` flags a new example with no link whose section has no definition or result before it, or an exercise after the last one (gha#2153).
  It warns even with `fail: true`, because what an example illustrates needs judgment.
  A run of adjacent definitions shares the example after the run.
  Between a div and its example it skips supporting content, such as a proof, a remark, a figure, a callout, or a comment.
  It reads the pages at HEAD and at the merge base.
  It reports a finding when the base has none with the same rule and id.
  It works this way because removing an include strands an example that no diff line touches.
  It expands includes with `build-dependency-graph`'s `expand_traced` and reads the merge base with `check-common/basetree.py`, so keep both directories beside it.
  An orphan is an example whose nearest definition or result at the base, under the same heading, no longer comes before it, unless the change links a new one, the lost one's link still resolves, or a new id took its place.
  So a whole-tree run, which has no base, reports none.
  Measured 2026-12-22 with `whole-tree: true`: no missing example in lds, 23 to 169 in each of acc, dsc, lads, mcs, mds, pds, rme, and sds, and 6 misplaced examples over all sites, so it is warn-only by default (`fail: false`).
  Measured 2026-12-28 with `whole-tree: true` for `exercise-only-definition`: 18 in lds, 21 in sds, 11 in mds, 6 in mcs, 3 in pds, and 1 in psw.
  The allow comment needs a reason: `<!-- check-example-placement: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CEP_` prefix.

## Tests

`check-example-placement/tests/test_check_example_placement.py` is a pytest suite over
each rule (each kind of div, a run of definitions, an exercise in place of an example, and each way to link a definition),
the supporting content that may sit between a definition and its example and the content that may not,
nested divs, code blocks, the line reported in an included subfile,
the allow comment, whose reason is required,
and throwaway git repositories for the scope:
a new example that follows an exercise, a commented-out include that strands an example, the changes that do not strand one, a removed example, a renamed page, and the skip with no base.
CI runs it in the `example-placement` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-example-placement` calls over a staged page.
