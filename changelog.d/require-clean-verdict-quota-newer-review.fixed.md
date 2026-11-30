- `claude-code-review`: `require-clean-verdict` now passes a quota-skipped
  or self-mod-skipped run when a newer run posted a clean review of the same
  head (#2072).
  The gate tested the quota branch first, which accepted only a recorded
  fallback review and exited before reading the newer-review lookup
  (#1365) that had already found one,
  so re-running a quota-hit run left a red check beside a green one on a head
  that had a clean review.
  The newer-review test now runs before the quota, self-mod, and not-clean
  branches.
