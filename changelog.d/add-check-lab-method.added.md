- `check-lab-method`:
  add a diff-scoped, warn-only check, as a composite action with a reusable workflow, that flags a lab section
  whose exercises never use the method its heading names.
  A lab section's exercises apply the method in its heading (Ezra, 2026-11-12).
  The heading's content words, after a list of stop words, name the method,
  and a section is flagged when none of them starts a word in its `exr-` divs, code chunks included.
  A lab page is a file the `pages` pathspecs match (default `*-lab.qmd`),
  and includes are expanded in place.
  `terms` adds other names for a heading's method,
  `<!-- lab-method-ok: reason -->` exempts one section,
  and `whole-tree: true` lists the sections that miss their method (gha#2687).
