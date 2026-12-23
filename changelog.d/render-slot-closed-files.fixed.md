- `with-render-slot.sh`, which queues heavy renders on a self-hosted host, no longer waits forever when it cannot open a slot file ([#2066](https://github.com/Morrison-Lab/gha/issues/2066)).
  A file it may only read, such as another user's, still counts as a slot.
  It passes over a file it cannot open at all, with a warning, and renders without a slot when none can be opened.
  A cancelled wait now also ends its pending `sleep`.
