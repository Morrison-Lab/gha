- **`check-definition-comparison`** (new, #3372).
  Fails a pull request that adds or changes a definition div
  when its description does not compare that definition with two published ones,
  in a `Definition compared:` line that links and quotes them.
  The content-checks bundle does not run it, so a site adds its own caller.
