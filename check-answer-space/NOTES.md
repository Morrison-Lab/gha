# Notes: `check-answer-space`

## Design

- `check-answer-space/` (Python, stdlib plus poppler, gha#2266) fails an exam whose rendered student PDF leaves too little room after a question: less than `min-space`, or less than `ratio` times that question's answer length in the key PDF.
  It is whole-render, its env vars use the `CAS_` prefix, and the selftest sets `CAS_REQUIRE_POPPLER` so a runner without poppler fails rather than skips.
