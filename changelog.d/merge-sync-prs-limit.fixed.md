- `merge-sync-prs.yml` stops at once when GitHub's hourly request limit is used up,
  since a later run does the rest.
  The limit alone fails no run until it has stopped at least three in a row over at least three hours.
  An error met before the limit still fails the run
  ([#3304](https://github.com/Morrison-Lab/gha/issues/3304)).
