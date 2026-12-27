- `condor-batch/image/lds-ci.def` installs the `microtype` LaTeX package, and its `%test` checks for it.
  Pandoc's LaTeX template loads microtype only when it is installed,
  so PDFs rendered on the cluster wrapped some lines a word earlier than elsewhere, with no warning
  (gha#2825).
  The images take the change once `lds-ci.sif` and the images built on it are rebuilt.
