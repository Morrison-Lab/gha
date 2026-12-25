- `preview` and `quarto-publish` take `per-file-jobs`:
  the `per-file-formats` pass renders that many pages at once, each in its own copy of the project
  ([#2869](https://github.com/Morrison-Lab/gha/issues/2869)).
  `preview` also takes `per-file-without-label`, which renders that pass in every preview,
  with no `preview:pdf` label.
