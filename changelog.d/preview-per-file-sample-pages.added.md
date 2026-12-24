- `preview` takes `per-file-sample-pages`, a list of pages:
  with it, the `per-file-formats` pass builds the pages the PR changes and these pages, and no others.
  A page does not need to declare the format,
  so the `preview:pdf` label works on a site that publishes no PDF (Morrison-Lab/lds#4155).
