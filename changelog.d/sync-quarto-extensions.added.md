- **`sync-shared-fragments.yml` keeps a site's Quarto extensions current**.
  A site that names any bundle now also gets updates to the lab extensions it already has,
  starting with `qwx`, `code-language-labels`, `equation-anchors`, `rainbow-parens`, and `racket-doc-links`,
  so nobody has to run `quarto update` in each site.
  An extension the site does not have is not installed,
  and `skip-files` leaves one out
  ([gha#3009](https://github.com/Morrison-Lab/gha/issues/3009)).
