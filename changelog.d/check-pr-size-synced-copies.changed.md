- `check-pr-size` does not count a file that `sync-shared-fragments.yml` copied
  in, while its hash matches the sync's manifest, so a site's first refresh is
  not refused for its size (#3032).
