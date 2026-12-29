# Lessons: release-host outages

## A sustained release-host outage needs a cache, not a retry

A retry step only helps when the outage is shorter than the retry window.
On 2026-11-08 the `github.com` release downloads returned 504 for hours (gha#1667),
and the Quarto action's own 20 retries, a 90-second second attempt (gha#1669) and the curl retries (gha#1668) all gave up inside the outage.
A retry PR also cannot merge during such an outage,
because the review job downloads from the same host and fails, so the PR never gets a Clean review.
Fix a download that fails for hours by serving it from `GHA_RELEASE_CACHE_DIR` through `cached_download` with a pinned sha256 (gha#1678), not by lengthening the retries.
No hook or check can detect this: whether an outage outlasts a retry window is known only after the outage.

## A lookup service is a host that can go down too

On 2026-12-28, `api.r-hub.io` did not answer for 11 to 43 minutes, and every job that installs R stopped (gha#3169).
The R packages themselves were on another host, which publishes its own list of versions.

- **Do:** when an action asks a service only for a version or an address, find a second source for that answer.
- **Do:** ask the service before the action runs, and choose the route from the reply.
- **Don't:** run the action with `continue-on-error` and recover afterwards.
  Its error annotation stays on the job and fails the caller's annotation gate.
