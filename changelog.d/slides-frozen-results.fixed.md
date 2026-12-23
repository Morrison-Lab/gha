- **`preview` and `quarto-publish` keep pages' code when they also render slides**
  ([#2540](https://github.com/Morrison-Lab/gha/issues/2540)).
  Quarto keeps one frozen result for a page's html and its revealjs slides, and slides hide code by default.
  A full render that ran the slides before the html,
  or one file at a time after it (`per-file-formats: revealjs`),
  could leave the html page with no visible code.
  Both now put the page's frozen results back after the slides.
  A render that names no format, where a page lists `revealjs` before `html`, is not covered.
  A repository that rendered this way should clear its freeze cache once
  (the `clear freezer` label in a preview).
