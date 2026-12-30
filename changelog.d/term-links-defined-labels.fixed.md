- `check-term-links` now learns a block-label word ("proof", "definition", "example", "solution", "exercise", "case") as a term when a definition div's title or bold term names it, so an unlinked "is a proof that" is reported (gha#3241).
  The word still counts as a label, not a use, where it opens a line and ends in "." or ":" or the line, as "*Proof.*" and "**Source**:" do.
