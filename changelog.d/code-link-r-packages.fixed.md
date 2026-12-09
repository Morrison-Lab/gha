- **`preview` and `quarto-publish` install downlit and xml2 when a site sets
  `code-link: true`** (#2372).
  Since renders fail on warnings (#2352), every knitr render of such a site
  failed on "The downlit and xml2 packages are required for code linking".
  `code-link: true` comes from the qwt template, so psw and pdv previews both
  broke.
  A non-empty `r-packages` list now gets `any::downlit` and `any::xml2`
  added unless it names them already; an empty list and renv are left alone.
