- `merge-sync-prs.yml` stops at once, and stays green, when GitHub's hourly request limit is used up,
  since a later run does the rest.
  It fails only once the limit has stopped every run for three hours
  ([#3304](https://github.com/Morrison-Lab/gha/issues/3304)).
