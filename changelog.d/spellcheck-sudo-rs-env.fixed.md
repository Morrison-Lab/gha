- **`spellcheck` works on Ubuntu 26.04 runners**
  ([#2357](https://github.com/Morrison-Lab/gha/issues/2357)).
  The 26.04 image ships sudo-rs, which ignores `sudo -E`, so
  `setup-r-dependencies` ran its pak install with an empty `R_LIB_FOR_PAK` and
  stopped with `zero-length 'path' argument` before the spell check ran.
  The action now puts a small `sudo` shim first on `PATH` that re-passes the
  environment when the installed sudo is sudo-rs, and leaves every other call alone.
  Other capabilities that call `setup-r-dependencies` (`r-cmd-check`,
  `test-coverage`, `check-extra`) have the same exposure and are not covered here.
