- **`checkout-submodules` now works in a container job.**
  It trusts the checkout before updating submodules, so git no longer stops
  with "detected dubious ownership" when the workspace belongs to the runner's
  user and git runs as root.
  This unblocks `r-cmd-check.yml` with both `linux-container` and
  `checkout-submodules`, the pair its docs suggest for rpt
  ([gha#2345](https://github.com/Morrison-Lab/gha/issues/2345)).
