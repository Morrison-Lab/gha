- `check-nested-resource-callouts`:
  add a composite action and a reusable workflow (gha#2470).
  The check is diff-scoped and blocks by default.
  It fails a Watch (`.videos`) or Read (`.reading`) callout
  nested inside a labeled div,
  such as a definition, example, or remark,
  where the callout renders as part of that div
  (Ezra, 2026-12-15, after Morrison-Lab/ifp#40 moved 14 of them out by hand).
  `<!-- check-nested-resource-callouts: allow: reason -->` exempts a callout,
  and the reference page gives the writer and reviewer instructions.
