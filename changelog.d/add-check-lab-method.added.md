- `check-lab-method`:
  add a diff-scoped, warn-only check, as a composite action with a reusable workflow, that flags a lab section
  whose exercises never use the method its heading names (Ezra, 2026-11-12).
  A heading's content words, after a list of stop words, name the method,
  and `terms` adds other names for it.
  `<!-- lab-method-ok: reason -->` exempts one section (gha#2687).
