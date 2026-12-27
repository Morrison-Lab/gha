# Notes: `check-cdf-steps`

## Design

- `check-cdf-steps/` (Python, stdlib only, ai-config#6734, from Ezra's request of 2026-12-14) flags a CDF or quantile function drawn with vertical connectors, on a line a PR adds.
  The issue asked for every `geom_step()`.
  Of 36 step-plot chunks in lds, pds, sds, rme, mds, mcs, and psw on 2026-12-27, only three drew a CDF.
  The rest were mostly survival curves in rme.
  A warning blocks a merge where `annotation-gate` runs, so a general step call counts only when its chunk names a CDF or quantile function.
  It takes its diff model from `check-write-idiom`, as a scanner that asks for the added lines and the path (`wants_scope`, `wants_path`), since a script is read whole and a page chunk by chunk.
  It warns by default; its env vars use the `CDS_` prefix.
  The allow comment needs a reason: `check-cdf-steps: allow: <reason>`, in a code comment or in an HTML comment right before the chunk.

## Tests

`check-cdf-steps/tests/test_check_cdf_steps.py` is a pytest suite over
the pds figure that the check is meant to find,
the calls that always draw a CDF, the step calls beside each distribution word,
the step plots that pass, which fences are read, scripts, the allow comment,
the diff scoping with moved lines, the skip with no base, the whole-tree mode,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `cdf-steps` job in `_selftest-content-checks-2.yml`, followed by real
`uses: ./check-cdf-steps` calls over a staged page.
