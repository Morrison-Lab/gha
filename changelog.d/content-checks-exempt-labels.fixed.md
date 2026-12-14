- **`content-checks`: the `mixed-ok` and `size-exempt` labels now lift `check-pr-concerns` and `check-pr-size` inside the bundle (gha#2456).**
  The bundle forwarded only `pr-body`, so a PR carrying `mixed-ok` still failed `check-pr-concerns` there.
  The reusable workflow passes the PR's labels from the event payload as the new `pr-labels` input, a JSON array,
  and `run-content-checks.py` sets `exempt=true` for a check whose label is among them.
  The workflow needs no new permission, since widening permissions breaks callers.
  The payload freezes the labels, so a reopen or a push refreshes them, and a label added afterwards waits for one of those.
  A top-level `exempt-labels:` mapping in `.github/content-checks.yml` renames a check's label.
