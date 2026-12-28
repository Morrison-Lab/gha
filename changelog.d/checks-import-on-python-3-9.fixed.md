- `check-avoided-words`, `check-source-overlap`, and `check-outtakes-duplicates` run on Python 3.9 again.
  They used an atomic group, a possessive quantifier, or `set[int] | None`, which need a newer Python,
  so every lds pull request failed on the CSE cluster, which runs 3.9.
  A new selftest, `_selftest-python-3.9.yml`, imports every check script on 3.9.
