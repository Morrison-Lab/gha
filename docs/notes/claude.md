# Notes: `claude.yml`

## Tests

`.github/workflows/scripts/tests/run-mention-filter-tests.py` pins the gha#554
job split that moved that decision out of the agent job.
`_selftest.yml` cannot invoke `claude.yml` (that would be a live agent run),
so the suite reads the workflow YAML and executes the `proceed` step's own
script against a table: a real mention dispatches, a `match=false` quoted /
code-span / fence mention does not start the agent job, and an allowlisted
assignment still dispatches with no mention.
It also asserts the wiring that would silently undo the split --
`claude` needing `mention-filter`, the agent `if:` requiring `proceed ==
'true'` rather than `!= 'false'` (`!= 'false'` fail-opens an empty
output from a successful filter job, and is the second half of
`always() && != 'false'`), `outputs.proceed`
reading the proceed step rather than `match` (which would kill
assignment-without-mention), the detect step's `if:` omitting
`workflow_dispatch`/`schedule` (four empty bodies print `false`), the
proceed step having no `if:` (a match-nonempty gate would skip it on
dispatch/schedule and fail-close unattended runs), those two
events still admitted at the job `if:` (gha#245), the trusted-author
association gate living on `mention-filter` now that the agent job's only
`if:` is `proceed`, `ubuntu-latest` rather than `inputs.runs-on`, no caller
checkout, no concurrency group on the filter, and detect-bot-mention living
only in the filter job.
CI runs it as a step in the same `review-fail-check` job.
The composite already exists at `@v2`; this suite pins the *workflow* job
split by reading `claude.yml`, not by invoking it.
`claude.yml@v2` itself picks the split up only when the major tag slides,
the usual reusable-workflow lag, not a new-composite bootstrapping gap.

`.github/workflows/scripts/tests/run-strip-non-invoking-markup-tests.sh`
covers the stripper that matcher now pipes its bodies through, as a table of
`(input, expected output)` pairs rather than of verdicts.
CI runs it as a step in the same `review-fail-check` job in `_selftest.yml`.
It is a separate suite because the stripper already has two consumers
(`detect-review-request` and `detect-bot-mention` / `mention-filter`) and
because its failure modes run in both directions: under-stripping
dispatches on quoted text, over-stripping swallows a real request.
So the table pins both, and the cases that matter most are the ones a
verdict-level test cannot distinguish -- an unclosed backtick run left alone,
a shorter run failing to close a longer fence, a dropped block *not* joining
its neighbouring lines.
Three of its cases exist because gha#345's first review round found the
corresponding gaps by hand-tracing the awk against CommonMark: a span whose
delimiters sit on different lines, a 4-space-indented delimiter that must not
close a fence, and an indented code block, which the first draft did not
handle at all.
Each was reproduced end to end through `detect-review-request.sh` before the
fix and again after, since all three were under-stripping -- the direction
that dispatches a review off quoted text.
Their counterweight is the pair of cases asserting that an indented list
continuation and an indented line with no blank line before it are *kept*:
that is the over-stripping direction, which drops a genuine request.
Two of the new cases in the matcher's own table were checked against
`main`'s pre-fix script to confirm they fail there, per the regression-test
rule in
[`Morrison-Lab/ai-config`'s `shared/workflow/ardi.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/ardi.md);
the first draft of the double-backtick case passed pre-fix for an unrelated
reason (trailing prose after the keyword already blocked the match), so it
was rewritten to end the line and re-checked.
