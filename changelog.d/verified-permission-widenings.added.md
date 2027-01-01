- **The tag slide can deliver a wider permission once every caller grants it** (gha#3381).
  `.github/verified-permission-widenings.yml` lists each such change with the callers that were checked,
  and the slide's permission audit passes a widening only when the file lists it.
  The first entry is `pull-requests: write` in `pr-ci-watchdog` (gha#3363).
