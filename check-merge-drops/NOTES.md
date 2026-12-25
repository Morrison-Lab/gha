# Notes: `check-merge-drops`

## Design

  `check-merge-drops/` (Python) is scoped to the **merge commits** in a
  range rather than to a diff: for each merge it compares what either
  parent added since the merge base against the merge's whole tree, so it
  finds content a conflict resolution dropped, which no check reading only
  the current tree can see (gha#958).
  Warn-only by default, since a merge may legitimately drop a line the other
  side superseded.

- `check-merge-drops/` (Python) takes its path-ignore helpers and its decoding of quoted file names from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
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

**When both sides rewrote one line, the check merges the two versions itself.**
On Morrison-Lab/rme#1631 a branch computed typed numbers in inline R while `main` added a link to the same line,
and the merge was reported as a drop (gha#2844).
The rewording test cannot pass such a line, because the inline code makes the two versions too different.
`combine_edits` runs `git merge-file` with one word per line,
and the line passes only when the merge's version of the same base line equals that result.
Two looser drafts hid real drops, so keep the comparison exact and by line number:

- Searching the merge's line for the added words passed merges that kept one side whole,
  because those words also stood somewhere else in the kept line
  (`test_keeping_one_side_whole_is_reported`).
- Pairing each new line with the most similar old line picked a neighboring row of a list
  (`test_similar_neighboring_rows_are_not_paired`).
  It also passed a line whose edit survived in one place and was lost in another
  (`test_line_lost_in_one_of_two_places_is_reported`).

Position is still a guess when a side rewrote several lines in one hunk and also changed their order.
An independent review of gha#2844 built such a case by hand:
the merge gave one row the values of its neighbor, and the check passed it.
Accept that rare miss rather than adding another pairing rule.
In the other direction, the check may still report a combined line
when a side also added or removed a line directly next to it, when a side renamed the file,
or when no unchanged word stands between the two edits.

The words of the merged line in that pull request are not known, because its branch was rebuilt before the issue was filed.
The test's lines are modeled on one that the pull request changed (the likelihood ratio statistic).

**Someone can opt a merge out, by naming it in a commit message.**
`merge-drop-ok:` is read from commit messages rather than from the pull request's description,
so it also works on a push, on a local run, and in a private repository whose job token cannot read the description.
A marker covers one merge, never the whole range,
which `test_marker_covers_only_the_merge_it_names` pins.
