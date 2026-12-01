- `preview`: a render with several formats keeps every format's `site_libs`.
  Each `quarto render --to <fmt>` deletes the libraries its own format does not use,
  so a preview rendering html and then revealjs served its pages with no CSS or JavaScript
  (Morrison-Lab/mds#942).
  The render now collects each render's `site_libs` and puts the union back at the end,
  as `quarto-publish` already does.
