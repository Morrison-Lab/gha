- **`preview-deploy.yml` now fails when the preview link cannot be posted**
  (#2855).
  The "Comment with preview link" step kept `continue-on-error: true`,
  so a deployed preview whose link never reached the PR left the job green.
  A last step now fails the job with an error naming the PR and the preview
  address.
  Removing stale copies of the comment and posting the removal notice on a
  closed PR stay best-effort.
