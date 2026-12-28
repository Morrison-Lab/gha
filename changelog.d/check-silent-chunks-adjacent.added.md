- **`check-silent-chunks` can flag neighboring chunks that belong together.**
  Set `adjacent-chunks: true` to flag two chunks of one language that split one step,
  and two chunks in different languages (R, Python, or Julia) outside a language tabset.
  It is off by default (gha#1253).
