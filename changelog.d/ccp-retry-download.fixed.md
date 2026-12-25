- **`check-caller-permissions` retries a failed download** (#2858).
  A 429, a 5xx, or a connection error while fetching a callee is tried up to
  three more times before the check fails.
  A 404 still fails at once.
