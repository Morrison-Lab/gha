# `add-preview-redirect`

`quarto-publish.yml` runs this on the rendered main site before it pushes to `gh-pages`.

- **It runs at deploy time,**
  so every calling site gets the redirect and none keeps its own copy of the page.
- **GitHub Pages serves only the site root's `404.html`,**
  so the redirect belongs to the main site and not to the previews.
- **It uses `location.replace()`,**
  so the browser's Back button does not return to the missing page.
- **It leaves a page that mentions `pr-preview` alone.**
  lds and dds had their own redirect first, and `prune-unchanged-pages` relies on lds's.

## Tests

`python3 .github/actions/add-preview-redirect/tests/test_add_preview_redirect.py`
