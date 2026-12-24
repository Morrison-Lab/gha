# Notes: `check-merge-drops`

## Design

  `check-merge-drops/` (Python) is scoped to the **merge commits** in a
  range rather than to a diff: for each merge it compares what either
  parent added since the merge base against the merge's whole tree, so it
  finds content a conflict resolution dropped, which no check reading only
  the current tree can see (gha#958).
  Warn-only by default, since a merge may legitimately drop a line the other
  side superseded.

- `check-merge-drops/` (Python) takes its path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own git helper, because that runs in the `-C` directory, and its own boolean flag reader, because that warns on a value other than `true` or `false`.

## Tests

`check-merge-drops/tests/test_check_merge_drops.py` is a pytest suite that
builds one conflicting merge per case in `tmp_path` and resolves it a
different way (gha#958): keeping one side of the whole file is reported, a
hunk-by-hunk resolution is not, and neither is the dropped paragraph moved to
another file, rewrapped, or reworded (unless `similarity` is `1`).
It also pins the `++`-prefixed-content diff-header case, the skip on an empty,
all-zero or unknown base, `fail` through both the flag and
`MERGE_DROPS_FAIL`, and that `action.yml` and the reusable workflow declare
the script's defaults.
Run it with `python3 -m pytest check-merge-drops/tests/ -q`; CI runs it as the
`merge-drops-tests` job in `_selftest.yml`, beside a `merge-drops` job that
runs the real composite over the PR's own merges and then over a one-sided
merge fixture it commits on top of the checkout, asserting `fail: 'true'`
blocks it and `paths-ignore` exempts it.
Five mutations turn a named case red: dropping the whole-tree search,
disabling the rewording test, reporting nothing, treating every `+++` line as
a header, and ignoring `fail`.
Checking the same file by line set instead of by flattened text survives, and
that is the whole-tree search (which also flattens) still holding, not a gap.

**A line the kept side removed in its own history is not a drop.**
A stacked branch merging main after the PR below it was squash-merged already
held that PR's lines, so a rewrite of one on the upper branch reads as main's
line being dropped (Morrison-Lab/lds#3828).
The check exempts a line that some commit in `base..<other parent>` held at
that path and the other parent's tip no longer does.
It does not exempt a near-twin from the other parent: two branches appending
different paragraphs at one place are near-twins too, and
`test_near_twin_does_not_mask_dropped_line_from_other_branch` pins that.
`test_line_the_kept_side_never_had_is_still_reported` is the control.

**The whole-tree search makes this check's fixtures self-implicating.**
A dropped line whose text is quoted anywhere in the merge's tree counts as
moved there, and a selftest fixture's text is quoted in `_selftest.yml`
itself, so the first draft of the `merge-drops` job reported nothing.
The fixture now puts a commit SHA into the dropped line, so its text exists
only in the fixture.
The same holds for a consumer: a changelog or review note that quotes a
dropped line hides that drop.

**A heading that changes level is not a drop, in either direction.**
A section moved to a page of its own goes up a level.
`## T` is part of `### T`, so a heading that moved down always passed,
while one that moved up was reported as lost (Morrison-Lab/rme#1632).
`heading_as_level_one` makes both directions pass.
`test_heading_text_in_a_sentence_does_not_hide_a_dropped_heading` pins that prose with the same words does not stand in for the heading.
