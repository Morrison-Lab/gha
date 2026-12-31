- `check-term-links` reads itds, the information theory site, for its phrases in mlg and dds,
  so that in mlg a use of "mutual information" now needs a link (gha#3259).
  The reusable workflow does the same for lds, but lds runs the script itself, with its own list of sites,
  so it needs its own change.
  The defaults for `Morrison-Lab/ids` now apply to its new name, `Morrison-Lab/itds`.
- `check-term-links` no longer learns "on average" or "entropy given" from a site that it reads for phrases only,
  since a phrase that opens or ends with a function word is ordinary English or a cut-off title (gha#3259).
