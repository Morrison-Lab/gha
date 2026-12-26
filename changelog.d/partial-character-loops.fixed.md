- A file or folder name that ends in part of a UTF-8 character no longer hides the next one (gha#2928).
  This fixes the clean-up before an automatic commit, `open-sync-pr`, and the clean-up scripts for self-hosted runners.
  The `sudo -E` shim no longer drops the variable after a value that ends that way.
