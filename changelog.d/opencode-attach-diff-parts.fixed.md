- `opencode-code-review.yml` now attaches a long diff in parts that each fit
  in one read (gha#2558).
  The OpenCode CLI gives a model at most 2,000 lines or 50 KB of an attached
  file, so the rest of a longer diff was read only if the model asked for it.
  A diff is now shortened, and then cut, over 210,000 bytes, which leaves the
  model room to open files.
  When OpenCode still runs out of room and summarizes the session, a clean
  verdict on a diff attached in parts is refused.
  A review of more than five files is also asked for a line on each file.
