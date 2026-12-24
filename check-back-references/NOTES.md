# Notes: `check-back-references`

## Design

- `check-back-references/` (Python, stdlib only, gha#2586, from psw#617) flags a sentence that says the notes already did something ("we showed earlier", "these notes have already fit", "the previous exercises", "as before") and holds no link, citation, or cross-reference.
  "Already" and "earlier" alone are not flagged, since nearly all of their uses in lds say nothing about the notes.
  It loads `check-joined-clauses` for its paragraphs, masking, and `run_check`, which takes a `check` function for this, so keep that directory and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 13 hits in lds, 6 in rme, 3 in psw, and none in mds, pds, mcs, or dsc.
  8 of the 13 in lds were real, so it is warn-only by default (`fail: false`).
  It sees that a link is missing, not that the linked place did the work, and its reference page gives the reviewer that half.
  The allow comment needs a reason, in the paragraph: `<!-- back-reference-ok: <reason> -->`.
  Its env vars use the `CBKR_` prefix.
