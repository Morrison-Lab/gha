- `preview` takes `per-file-formats`, as `quarto-publish` does:
  those formats render one file at a time, each in its own Quarto process,
  after the whole-project render,
  so a `preview:pdf` preview of a large site no longer runs out of heap
  in one long process (gha#2241).
  pdf and revealjs render only when the PR carries their `preview:` label,
  and docx only with `preview:docx` or `skip-docx: false`.
