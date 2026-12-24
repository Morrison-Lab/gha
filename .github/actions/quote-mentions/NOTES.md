# Notes: `.github/actions/quote-mentions`

## Design

- `.github/actions/quote-mentions/` -- wraps
  `scripts/quote-mentions.py`, which puts each `@name` outside code in a comment's text into a `<code>` element (gha#2656).
  GitHub reads a cross-reference such as `@mcs:thm-append-length` as a mention of the user `mcs`, and that person asked the lab to stop.
  `claude-code-review.yml` calls it between reading the verdict and posting, and `report-opencode-run` runs the script on the body it composed.
  `antigravity-review/run_antigravity.py` imports the script for its review body and inline comments.
  Gemini posts its own comments, so only the prompt of `gemini-code-review.yml` guards them (gha#2666).
  All four review prompts ask for code spans.
  The script covers the reviews that miss one.
  It writes `<code>` rather than backticks, because a stray backtick in the text can pair with a new one and set the name free again,
  and a line of raw HTML shows backticks as they are.
  When it is unclear whether a line is code, it wraps the name: a needless `<code>` is only ugly, and a missed name reaches a stranger.
  The names in `KEEP` (`claude`, `codex`, `copilot`) are left alone, since a review may address a bot.
  A new step that posts text a model wrote needs the same call.
