- **`check-callout-setup`** (new): fails when a pull request adds a lab callout, such as a Read box (`.reading`), that the site's configuration does not set up, so it would render as plain text with no error (gha#3248).
  The content-checks bundle runs it, so a site that calls the bundle gets it with no change.
