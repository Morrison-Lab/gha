- **`check-silent-chunks` flags neighboring chunks that belong together.**
  It flags two chunks of one language that split one step,
  and two chunks in different languages (R, Python, or Julia) outside a language tabset.
  Set `adjacent-chunks: false` to turn this off (gha#1253, gha#3102).
