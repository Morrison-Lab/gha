- `spellcheck` with `preinstalled-toolchain` now finds `{spelling}` when the runner names its R library in `~/.Renviron`,
  which the default `--vanilla` skips (gha#1247).
  A caller that sets `additional-options` to an empty string on a self-hosted runner only for this can drop it.
