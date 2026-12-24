# Notes: `check-legend-position`

## Design

- `check-legend-position/` (Python, stdlib only, gha#2342, from Ezra's legend rule of 2026-12-07 on pdv's "Placing Legends" page) flags a legend placed beside or above its plot.
  In ggplot2 that is a `legend.position` of `"right"`, `"left"`, or `"top"`, and in Observable Plot it is `legend: true`.
  In matplotlib it is a `loc` of `"outside ..."` that is not `"outside lower ..."`, and a `legend()` call whose `bbox_to_anchor` has an x of at least 1.
  In plotly it is a vertical legend, and a legend whose x is over 1.
  An inset legend passes, since the check cannot see whether it covers data.
  `implicit: true` (off by default) also flags a ggplot2 or plotly chunk that draws a legend and gives it no place.
  A theme set for the whole project is not read, so lds and sds leave the input off.
  It reads code chunks in a page, and an `.R` or `.py` file in full, so its scanner sets `wants_path` as well as `wants_scope`.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 26 hits in lds, 6 in mcs, 2 in sds, 2 in rme, 1 in pds, and none in the other six notes repositories, all true, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `check-legend-position: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CLP_` prefix.

## Tests

`check-legend-position/tests/test_check_legend_position.py` is a pytest suite over
the flagged places in each library, the places that pass,
the legends left to a default place, which need `implicit`,
the code read (a chunk, a script, but not a plain fence and not a commented-out line),
the allow comment, whose reason is required, the scope,
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `legend-position` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-legend-position` calls over a staged page.
