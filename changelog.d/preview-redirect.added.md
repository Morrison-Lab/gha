- **`quarto-publish.yml` now sends links to a removed PR preview to the main site**
  (#3122).
  The deploy gives the site a `404.html` that sends a missing page
  under `pr-preview/pr-N/` to the same page on the main site.
  A site's own `404.html` keeps its content and gains the script.
  `preview-redirect: false` turns it off.
