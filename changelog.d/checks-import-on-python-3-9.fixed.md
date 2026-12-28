- `check-avoided-words` and `check-source-overlap` run on Python 3.9 again.
  The first used an atomic group and the second `set[int] | None`, which both need a newer Python,
  so every lds pull request failed on the CSE cluster, which runs 3.9.
  `check-outtakes-duplicates` imports the second script, so it works there again too.
  A new selftest, `_selftest-python-3.9.yml`, imports every check script on 3.9.
