- `lint-changed-files` and `lint-changed-lines`: install `gh` and `lintr` from the binaries `setup-r` configures,
  not from CRAN's source packages, which need system headers that `ubuntu-26.04` runners lack.
  A repository without a `DESCRIPTION` got no `gh`, and the default `changed-files` scope failed later (#2721).
  The install step now tries a missing package a second time,
  and fails, naming it, when `gh` or `lintr` is still missing.
