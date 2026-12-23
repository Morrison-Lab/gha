- `quarto-publish` with no `formats`, and `preview` with `formats: default`, warn about a page that lists
  `revealjs` before `html` in a project with `freeze` on, since its html page is then published without its
  code (gha#2621).
  List `html` first, or set `echo: true` for the slides.
