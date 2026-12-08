- `preview`: `fail-on-render-warning` now defaults to `true`, so a PR preview whose render warns goes red.
  `quarto-publish` keeps the default of `false`, so a warning never stops a site from deploying,
  but it now lists each warning as an annotation on the run.
- Both find R's `Warning message:` and Pandoc's `[WARNING]` as well as Quarto's `WARN`.
  The old grep matched neither, so an R package warning passed the gate in Morrison-Lab/mcs
  even where a caller had turned it on.
  Each warning becomes an annotation, an error when the check fails and a warning when it is off,
  and a new `allow-render-warnings` input takes regular expressions for known-benign ones.
- A caller whose preview render warns today fails after the tag slides, until it fixes the cause,
  allows the warning, or sets `fail-on-render-warning: false`.
