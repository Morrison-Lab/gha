- `quarto-publish` and `preview`: `fail-on-render-warning` now defaults to `true`,
  and the check finds R's `Warning message:` and Pandoc's `[WARNING]` as well as Quarto's `WARN`.
  The old grep matched neither, so an R package warning passed the gate in Morrison-Lab/mcs
  even where a caller had turned it on.
  Each warning becomes an annotation on the run, an error when the check fails and a warning when it is off,
  and a new `allow-render-warnings` input takes regular expressions for known-benign ones.
  A caller whose render warns today fails after the tag slides, until it fixes the cause,
  allows the warning, or sets `fail-on-render-warning: false`.
