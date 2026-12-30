# Notes: `check-list-markers`

## Design

- `check-list-markers/` (Python, stdlib only, gha#2499, moved from Morrison-Lab/lds, lds#370) flags a wrapped line of a list item that opens with a lettered or roman marker (`(C)`, `b.`, `iv)`), which Pandoc's `fancy_lists` reads as the start of a new list and renumbers.
  lds writes no lettered lists and flagged every such line.
  Here a deliberate list passes.
  A line is flagged when it follows text in the same run of lines, no earlier line of the run opens with a marker, the run is part of a list item, and either the marker is not `a`, `A`, `i`, or `I` or the line before it stops mid-sentence.
  Pandoc reads a marker in an ordinary paragraph as text (checked with `quarto pandoc -t native`).
  It reads `.qmd` files only by default, since GitHub's Markdown has no lettered lists.
  Measured 2026-12-22 with `whole-tree: true`: no hits in 13 notes repositories, csci201's 64 lettered choices among the lines it passes.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect shows only in the render.
  The allow comment needs a reason: `<!-- check-list-markers: allow: <reason> -->`.
  Since gha#3236 it also flags a cross-reference that opens a line as `(@sec-foo)`, `@sec-foo.`, or `@sec-foo)`, which Pandoc reads as a numbered example's marker.
  Pandoc does so in a list item and at the start of a block, not inside a paragraph, so `scan_crossrefs` follows the blocks and the text column of each open item.
  The two older rules keep their simpler tracking.
  Only Quarto's prefixes count, because nothing tells a citation key such as `(@smith2020)` from a real example label.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CLM_` prefix.

## Tests

`check-list-markers/tests/test_check_list_markers.py` is a pytest suite over
the misread lines (the lds#370 poll, and each marker form in a bullet, a numbered item, an item's second paragraph, and a definition list),
the lines that pass (a lettered list after a blank line, a nested list after a finished sentence, a marker in an ordinary paragraph, and forms Pandoc reads as text),
the cross-references that open a line (each form, prefix, and place Pandoc misreads, and the places and forms it reads as references),
the skips (fences, comments, front matter, and the allow comment, whose reason is required),
`main()`'s exit code with `fail` on (the default) or off, the diff scoping, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `list-markers` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-list-markers` calls over a staged page.
