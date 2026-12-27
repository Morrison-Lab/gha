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
- 2026-12-26 (csci201g#452): it took over csci201g's `tools/check_back_references.py`, which flagged homework and exam items named by position.
  "Problem" and "question" joined the places that "previous", "preceding", and "earlier" name.
  A new pattern flags "the exercise (just, right, or immediately) before this one", "the problem above", and "the question before" at a clause's end.
  "Above all" is left out.
  A whole-tree scan found the same counts before and after this change: 12 in lds, 3 in psw, 1 in acc, and none in mcs, dsc, ifp, csci201, sds, mds, pds, or csci201g.
