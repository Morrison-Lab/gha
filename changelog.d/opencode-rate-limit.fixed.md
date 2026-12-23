- **An OpenCode review that is rate-limited now moves to the next model after a minute** ([#2804](https://github.com/Morrison-Lab/gha/issues/2804)).
  The CLI reports a rate limit only in its own log and keeps retrying in silence, so `opencode-code-review.yml` waited out the 300-second stall window and called it a hang.
  The retry is a notice that names the rate limit.
  A run that ends on one still fails, because a rate limit clears.
