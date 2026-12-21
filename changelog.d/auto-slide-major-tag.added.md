- `slide-major-tag.yml` now slides the major tag by itself when a selftest workflow finishes on `main`, and on a half-hourly schedule (#2292).
  It slides only a `main` tip whose check runs are all green or skipped and that descends from the tag.
  A merged PR labeled `hold-slide` holds the slide.
  Manual dispatch with `expected_sha` works as before.
