- **`check-prose-math-relations`**
  (psw's "Make the prose say what the formula says"):
  add a diff-scoped composite action and reusable workflow
  that warns when a sentence names a relation
  its display does not show,
  such as "proportional to" before a display with no `\propto`,
  or "approximately" before one with no `\approx`,
  and when a result div's title does the same.
  Only lines a PR adds count, so existing pages never warn.
