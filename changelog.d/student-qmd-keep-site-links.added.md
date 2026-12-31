- `student-qmd` gains a `resolve-site-links` input (default `true`).
  Set it to `false` when another lab site renders the student files with qwx's filter,
  so that `[text](@site:id)` links are copied as written
  and still follow a label that moves to another page (gha#3276).
