- **The OpenCode review no longer calls a bare cross-page link broken.**
  On a site whose `_quarto*.yml` lists qwx, `cross-page-refs.lua`, or `page-xrefs.lua`,
  `[text](#def-x)` goes to the page that defines the id.
  The prompt now says so, and asks the reviewer to report such a link only when no file defines the id.
