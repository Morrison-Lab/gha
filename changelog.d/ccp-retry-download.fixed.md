- **`check-caller-permissions` retries a failed download** (#2858).
  A download that fails with a 429, a 5xx, or a connection error is tried up
  to three more times before the check fails.
  A 404 still fails at once.
