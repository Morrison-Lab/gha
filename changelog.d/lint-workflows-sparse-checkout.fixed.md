- `lint-workflows` checks out only workflow files, composite actions, and their config,
  with a blob-less sparse checkout,
  so a repository full of large binaries no longer times out in the checkout step (gha#2317).
