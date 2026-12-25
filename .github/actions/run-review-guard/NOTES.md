# Notes: `.github/actions/run-review-guard`

## Design

- `.github/actions/run-review-guard/` -- a thin composite-action wrapper around
  `check-review-execution.sh` (below), invoked from `claude-code-review.yml`'s
  "Fail the check if the review did not complete (attempt 1)" step (and again
  from its retry counterpart -- see `run-claude-review-attempt`). #191
  tried to locate that script by resolving Morrison-Lab/gha's own repo/ref from
  `github.job_workflow_ref` and checking it out into a side directory, but
  that context var came back empty at runtime on real consumer runs even
  though the calling step passed it correctly (gha#196) -- the #191 fix was
  only unit-tested via the sed-parsing logic in isolation, never exercised
  end-to-end. `github.action_path` doesn't have that failure mode: a composite
  action's own files are always reachable through it regardless of how the
  calling reusable workflow was invoked, the same reasoning `parse-workflow-ref`
  itself relies on.
- The guard also reads `UNREVIEWED_COMMITS` and `UNREVIEWED_SHAS` from the calling step's env,
  which `claude-code-review.yml` sets from the `increment` step's outputs (gha#2871).
  They are step env, not inputs, because the caller pins this composite at `@v3`,
  so a new input would not reach it until the tag slides (the bootstrapping gap).
  `check-review-execution.sh` passes them to the classifier, so a structured `CLEAN`
  is appended only when the text alone passes the same no-diff gate as the final verdict.
  Unset, they mean no unreviewed commits, the behaviour before gha#2871.

## Tests

`.github/workflows/scripts/check-review-execution.sh` holds
`claude-code-review.yml`'s fail-check guard logic (stub/placeholder-review
detection, quota-exhaustion skip) as a standalone script, so it can run
offline against canned execution-output fixtures instead of requiring a live
Claude API call. `.github/workflows/scripts/tests/run-fixture-tests.sh` feeds
each fixture under `scripts/tests/fixtures/` through the script and asserts
the expected pass/fail/skip/fail-stub outcome (`fail-stub` -- gha#185 -- is a
`fail` fixture that must ALSO write `stub_review=true`, the signature
`claude-code-review.yml` retries on); CI runs it as the `review-fail-check`
job in `_selftest.yml`. These fixtures ARE committed rather than generated at
runtime -- unlike the R-package/PHI-shaped fixtures the `CLAUDE.md` rule warns
about, they're plain JSON execution-output data with no content that would
trip the `bib` or `phi` jobs' repo-wide scans (gha#174).

**Quota exhaustion arrives in two shapes, and the second one has real cost
behind it.**
The original `quota-exhausted.json` is a request rejected at the door --
`total_cost_usd: 0`, `num_turns: 1` with an `error_*` subtype (an `is_error: true`
run with `subtype: "success"` is an execution failure rather than quota exhaustion,
gha#561) -- and the guard keys the graceful skip on that shape.
An account can also run out **mid-review**, which the pair cannot see: gha#520
was observed at 13 turns and $4.10, with `api_error_status: 429` and
`is_error: true` alongside `subtype: "success"`.
Before the fix that fell through to the hard `is_error` exit and reddened
`claude-review` over an account condition the PR's author could not act on,
with no comment on the thread saying so.
Two things constrain any change here.
The detection keys on the structured `api_error_status` field and never on the
`result` message's prose, for the reason `classify-gemini-failure.sh`'s own
header gives (gha#380 finding 1) -- that message is ordinary text, and matching
prose against a transcript is how a genuine failure gets misclassified as a
graceful skip.
And the check sits **after** the gha#391 verdict check rather than beside the
zero-cost one, so a run that stated its verdict and only then hit the limit
still passes; `quota-exhausted-midrun-with-verdict.json` is the fixture that
pins that ordering, and it passes with or without the fix by design -- the
fixture that actually fails when the fix is removed is
`quota-exhausted-midrun.json`, confirmed by mutation rather than assumed.

**A reviewer that redrafts its final message defeats the gha#710 span rule,
and the heading form is what tells the two shapes apart.**
gha#710 widened the posted text to the whole span from the first
verdict-bearing block to the last, because a review split across blocks was
being posted as its tail alone.
gha#805 is that rule's own failure: a reviewer re-ran an instrument between
drafts and produced three complete reviews in a row, each with its own
`### Verdict` heading and structured-review-data block, and the span rule
concatenated all three (Morrison-Lab/ai-config#2966, run 33594599768).
A complete draft carries a verdict *heading*; the gha#710 follow-up tail
writes a line-start `Verdict:` line, never a heading (a mid-sentence "my
verdict stands unchanged" matches neither regex, since both anchor at line
start).
So when more than one block carries an authored heading, the span starts at
the last such block and still runs to the last verdict-bearing block, which
drops the superseded drafts and keeps the tail; one heading leaves gha#710's
behaviour untouched.
**Authored means outside a fence, outside a blockquote, and outside an
indented code block.**
This corpus quotes the literal heading constantly, and a review of this very
script does too, so a later block that only shows the heading shape in a
code fence or blockquotes the previous verdict must not read as a new
draft; with the bare regex it did, and the span then started at the
quotation and dropped the entire real review, which is the failure gha#710
exists to prevent (gha#808 review).
Both the jq detector and the bash invariant skip fenced and blockquoted
lines.
A fence closes only on the same character, at least as long as the opener,
with nothing but whitespace after it (CommonMark, as
`strip-non-invoking-markup.sh` does);
a first draft closed on any fence line, so a backtick fence holding a tilde
line leaked its heading, and a second closed on a run followed by text.
Both accept at most three leading spaces before the `#` or before a fence
run (spaces only: a tab is four columns, so a tab-led backtick line is
indented code rather than a fence), so a line at four columns or a tab is
never a heading, whether indented code or a lazy paragraph continuation;
round 3 of the same review reproduced the drop with indentation, and no
state machine is needed for it.
The awk that counts headings carries no interval expression, per this repo's
mawk rule, spells the jq's word boundary as a trailing class, so a plural
"Verdicts" heading counts in neither, and mirrors the jq's one-to-six hash
limit by run length and its space-after-hashes requirement, so
`####### Verdict` and `###Verdict` count in neither.
An unclosed fence runs to the end of its block, so a redraft whose own code
sample is never closed hides its own heading and falls back to the gha#710
span rule; that is malformed input rendered as GitHub renders it, and
ignoring unclosed fences would re-admit the quoted-heading drop.
`verdict-redrafted-thrice.json` pins the rule with a must-contain on the
third draft, a second must-contain on the tail after it, and a
must-not-contain on the first draft;
`verdict-then-quoted-heading.json` pins that a quoted heading is not a
draft, `verdict-then-mismatched-fence.json` that a tilde line does not
close a backtick fence, and `verdict-then-trailing-text-closer.json` that a
run followed by text does not close one either, and
`verdict-then-indented-heading.json` that an indented heading is not a
draft, `verdict-redraft-after-tab-fence.json` that a tab-led backtick line
opens no fence, and `verdict-then-tab-inside-fence.json` that one inside a
real fence closes none (there a tab-admitting extractor un-fences the quoted
heading and drops the real review, the same silent-drop class as the fence
and blockquote cases, and a tab-admitting awk counts two headings in the
correct span, so the one fixture pins both halves);
and `assert_pass` holds every posted review to at most one authored heading,
so a future concatenation fails on whichever fixture produces it.
Nine mutations turn a named case red: disabling the multi-heading branch,
narrowing the span end to the last heading block, dropping the
fence-and-blockquote exclusion, closing a fence on any delimiter, closing
on a run followed by text, widening the heading indent back to any
whitespace, admitting a tab into the fence indentation, lifting the
six-hash limit, and dropping the awk's trailing word-boundary class.
That count is a shape check on our own extraction, not a verdict parse: it
never reads which verdict was stated.

**A later authored `### Verdict` heading is not always a redraft: a reviewer
that wrote a complete review and then appended a short self-correction
carrying its own heading was read by the gha#805/gha#808 last-heading rule as
a redraft, so the review was dropped and only the correction posted, citing
analysis nobody could see (gha#710's failure reintroduced by its own follow-up
fix).**
Measured on UCD-SERG/serocalculator#685, run 34292812731: a 7150-character
review carrying the structured review-data payload, followed by corrections of
1744 and 1520 characters (0.24 and 0.21 of it) carrying none.
Two signals tell them apart.
First, the payload: a complete review emits the `<!-- review-data:` block and
an appended correction does not, so a later heading block without the payload
never replaces a held draft that has it, whatever its length.
That marker is a string this corpus documents, so it is read from the same
fence- and blockquote-stripped text the heading test uses (one `stripped`
definition feeds both) and anchored at line start, since stripped text still
holds inline code spans; a correction that quotes it in a fence or a span
still reads as payload-free, a real payload behind an unclosed fence reads as
absent and falls back to the length signal, and two residuals are stated: a
bare marker quoted at column 0 outside any fence reads as a payload, and so
does a `<!--` at column 0 whose next line begins `review-data:`, since `\s*`
spans the newline (production emits the marker on one line, so that is not its
shape); `classify-review-verdict.sh` is the sibling detector for the marker,
so a widening belongs in both.
The two already differ on two properties, deliberately, and a maintainer
following "widen both" needs to know which: the sibling's marker regex is
unanchored where this one requires `^ {0,3}`, and the sibling additionally
blanks indented lines where this test reaches them through the same anchor.
Second, for every other pair (both with the payload, both without, or a
payload-bearing block after a payload-free draft), length, which matches no
documented vocabulary: a later heading block replaces the held draft only when
it is at least half the length of the longest draft held so far, which starts
as the first heading block and only ever grows; shorter, it is a correction
and the draft it corrects is kept.
The floor is never the previous heading block, so a chain of shrinking blocks,
each at least half the one before, cannot walk the draft below half the
review, and a stray one-line heading ahead of the review cannot lower it.
When a later block does replace the first, the span runs from that draft
through the last verdict-bearing block, corrections included; when none does,
the transcript takes the gha#710 span rule unchanged, from the first
verdict-bearing block.
An empty set of authored headings (the label-form verdict) must not reach the
floor's `$blocks[$hidx[0]]`: a jq error in the span filter previously was swallowed
downstream and posted an empty review under a green check (fixed in gha#861 / gha#871,
which now fails fast with `failure_kind=hard-error`, and which `assert_pass`
refuses by requiring a non-empty posted file).
The residual band is stated rather than hidden: whenever the payload cannot
discriminate the pair -- both blocks carrying it, neither carrying it, or a
payload-bearing block after a payload-free draft -- a correction at least half
the review's length is still read as a redraft.
Carrying the payload does not put a review outside that band, and the
both-carrying case is the one argued below, where the payload is said not to
decide that pair, to be the expected future state.
The measured run sits outside it because its CORRECTIONS emitted no payload,
not because its review did.
The payload is deliberately not used to decide the both-with-payload pair,
which otherwise looks like the obvious place for it: the review prompt tells
every review to close with a verdict heading and append the payload, so a
correction written to the same template carries one too and the marker stops
discriminating exactly there.
`verdict-redraft-with-payload-under-half.json` pins that cell at 0.26, where
both blocks are posted; the verdict is still right there, because the
classifier reads the last payload marker and nothing heading-shaped follows
it.
Both signals err toward keeping.
`verdict-then-appended-correction.json` pins that both the review's analysis
and the last correction are posted, and declares (via `max_verdict_headings`,
a per-fixture ceiling) that its posted text carries three authored headings,
so the gha#805 one-heading invariant still fails on a fourth;
`verdict-redraft-trimmed.json` pins the other side: a trimmed redraft still at
least half its predecessor's length supersedes it.
`verdict-then-long-correction-no-payload.json` pins the payload asymmetry (a
0.66-length correction kept because the review carries the payload and it does
not) with the marker spelled `<!-- REVIEW-DATA:`;
`verdict-then-correction-quoting-payload-marker.json` and
`verdict-then-correction-inline-span-marker.json` pin that a fenced or
inline-span quotation of the marker is not a payload, the former with the real
marker spelled `<!--review-data:`; `verdict-then-correction-near-half.json`
with `verdict-redraft-just-over-half.json` pin the length boundary from both
sides at 0.48 and 0.53 with no payload on either block;
`verdict-shrinking-chain-no-payload.json` with
`verdict-stray-heading-then-shrinking-chain.json` pin the floor: blocks of
0.68 and 0.59 of the one before post the second and third, never the third
alone, with or without a stray heading ahead of them; and
`verdict-label-format.json` is pinned by content, not only by exit code.
`verdict-label-block-before-kept-draft.json` pins the guard that separates the
two span starts: when no later block replaced the first authored heading, the
span falls back to gha#710's own start, the first verdict-bearing block.
Those two coincide in every other fixture, because each one's first
verdict-bearing block is also its first authored heading, so the guard was
unexercised and removing it turned nothing red -- a label-form verdict block
ahead of the review is what separates them.

**Keeping the corrected draft moved the failure downstream rather than
removing it: the posted text can now carry two verdict statements, and
`classify-review-verdict.sh` reads the payload before any prose,
last-MARKER-wins.**
A retracting correction carries no payload of its own, so it lost to the
`CLEAN` payload of the review it retracted, and `require-clean-verdict` went
green over a verdict the reviewer had explicitly withdrawn (gha#857 review,
finding 1).
Reproduced end to end against both scripts, with one transcript: a full review
carrying a `CLEAN` payload, then a short correction with its own `### Verdict`
and `**Needs more work.**`.
`origin/main` posted the correction alone and classified `needs-more-work`;
`e4d2331`, this branch before the classifier fix, posted both and classified
`ready-for-merge`; the branch as it now stands posts both and classifies
`needs-more-work`.
Naming the commit matters, because "the branch" no longer reproduces the
middle row -- that is what the fix changed.
The fix is in the consumer rather than in the span, because the analysis the
correction refers to is exactly what keeping exists to preserve: the
classifier stands its payload fast path down when an authored verdict heading
follows the last payload marker, and the prose scan -- already last-match-wins
over the whole body -- decides instead.
The signal is a heading and never a label form, since gha#710's follow-up tail
is written that way and means the verdict stands, so reading it as a
retraction would invert it; a label-form tail that genuinely contradicts an
earlier payload reaches the posted text through gha#710's own span rule rather
than through this change, and is tracked separately.
It is matched against the payload scan's own candidate text, so a heading that
is fenced, blockquoted or indented cannot fake a retraction.

The general shape is worth keeping separate from the incident.
**When a change widens what a producer emits, the consumer's tie-break rule is
part of the change even though its file is not in the diff.**
Nothing about the span filter was wrong here in isolation, and nothing about
the classifier was wrong before the span could carry two statements.
The defect lived in the pair, so neither file's own tests could see it: the
fixture suite asserts what gets posted and never classifies it, and the
classifier suite had no two-statement input to classify.
Ask what reads the output, and feed it the new shape.

Two of the classifier cases added for it passed for the wrong reason when
first written, both because a LATER gate produced the same answer under the
mutation they existed to catch -- the prose scan strips fences too, so a
wrongly superseded payload fell through to a scan that agreed with it.
Making the prose and the payload DISAGREE is what turned them into real
assertions.
That is this repo's own vacuous-negative-assertion rule, met in the suite
written to close a finding about it.
It recurred twice more in one case.
A case turning on a non-ASCII character cannot type that character, since this
repo's sources are ASCII, so it must build one -- and two successive attempts
built nothing: an escape inside an ordinary double-quoted string is left
literal by bash, and so, measured on GNU bash 5.1.16 msys, is `$'\u2014'`.
Both passed, on the BACKSLASH not being a word character.
Explicit UTF-8 bytes work on every build, and `od -c` is what settles it.
The general form: when a case turns on one character, print the bytes the
harness actually produced before believing the case tests anything.

The same rule bit once more, one level up.
The cross-script assertion added for the lesson above
(`expected_verdict` in `run-fixture-tests.sh`, which classifies each fixture's
posted text) caught nothing at first: every correction fixture then in the
suite CONFIRMS the review it follows, so payload and prose agree and the
tie-break is never consulted.
`verdict-then-retracting-correction.json` is the shape that actually broke, and
with it disabling the supersession rule reddens the fixture suite.
The payload matrix had the same hole one cell over:
`verdict-payload-free-draft-then-payload.json` covers a payload-free draft
followed by a payload-bearing block, which both this file and the changelog
asserted was decided by length while no fixture stood behind the claim.
A test that feeds the right consumer the wrong input is still a test of
nothing.
Which fixtures that table must cover is a claim about a SET, so the suite
derives it rather than asserting it in a comment: every fixture declaring a
`max_verdict_headings` ceiling must carry an expectation, bar one documented
exemption, and the run reports counts that partition that population.
The ceiling set is a sound PROXY for "posts more than one verdict statement"
rather than that population itself -- a fixture posting one authored heading
beside a label-form statement carries two and needs no ceiling -- so the check
cannot see that shape.
Exactly two fixtures are of it; the first is in the table by hand as the
compensating control, and the second is left out because its tail confirms
rather than retracts, so it would discriminate nothing.
Each expectation is read off the fixture's own stated verdict lines rather than
off what the scripts currently emit, since recording the latter pins whatever
behaviour exists as the contract -- the first draft of the table guessed one
entry instead and the suite caught the guess.

The supersession rule is a verdict heading PROPER -- the word, then a separator
or the end of the line -- rather than any heading beginning with it, and it
took three attempts to land, each attempt wrong in a different direction.
A `\b`-terminated prefix matched `### Verdict rationale` and
`### Verdict summary`, ordinary sections of a single uncorrected review, so
writing one discarded that review's payload and re-scored it from prose: the
gha#811 failure the fast path exists to prevent.
Requiring the word to END the line then let `### Verdict: Needs more work`
through unsuperseded, and that is not a safe way to be wrong -- for a
retraction, the pre-gha#857 behaviour is the false `CLEAN` the rule exists to
stop.
Allowing leading emphasis made it disagree with `authored_heading`, which
rejects `### **Verdict:**`, so a block the span rule reads as a gha#710 tail --
whose meaning is confirmation -- was read here as a fresh complete one and
reddened an approving review.
The anchor is `^ {0,3}` for the same agreement: `_INDENTED_RE` blanks a tab or
four spaces, and two spaces then a tab is column 4 to CommonMark and to the jq
while satisfying neither.
Then the separator that admits `### Verdict: Needs more work` admitted
`### Verdict-bearing span rule` too, because a dash needs whitespace before it
to be a separator rather than part of a hyphenated word -- and "verdict-bearing"
is vocabulary this repo writes constantly, so a review OF this repo was the
likeliest producer.
Requiring that whitespace then excluded `### Verdict (revised)` and
`### Verdict, revised`, each of which leaves the stale payload deciding.
Five rounds, each closing one direction and opening the other, and the exit was
to stop enumerating what MAY follow the word and state what may not: a heading
whose word continues, into a following word or through a hyphen joined to it,
is a section title, and everything else is a verdict heading with or without a
qualifier.
What settles a dash is whether a word follows it immediately, not whether a
space precedes it: keying on the space read `### Verdict -bearing` as a
separator, so one stray space inverted the answer.

The last of those rounds found the other direction of the same rule: standing
the fast path down must not manufacture a red check.
A CONFIRMING tail in heading form -- `### Verdict` over "Unchanged after a
second read" -- states no polarity the prose scan recognises, so discarding the
payload outright returned `unrecognized` and reddened a review nobody had
retracted.
The payload is held as a floor instead: the prose wins whenever it says
anything, and the held payload answers only when the scan recognises nothing.
That floor then had to be given the primary path's own trust criteria rather
than a weaker set.
It captures whatever the JSON decoder returned, before any type check, so a
scalar payload reached `.get` and killed the run with a traceback, and a
mapping carrying no `schema_version` -- which the primary path refuses outright
-- was trusted here, turning a payload neither contract accepts into an
asserted clean verdict.
A floor under a check is still a check, and it needs the same gate.
The suite had pinned only the LABEL spelling of that sentence, which is the one
shape the rule deliberately ignores, so the accepted shape went untested --
a negative case for the shape a rule skips is not a case for the shape it
takes.
The two detectors still differ past the word, deliberately, since the span rule
only decides which blocks are candidates while this one decides whether a
statement supersedes.

One residual was fixed on gha#862: the scan the fast path falls through to
strips code spans before machine payloads, so an unterminated `<!--` inside
an inline code span does not blank following lines.
Another residual was fixed on gha#863: a label-form verdict tail that genuinely
contradicts an earlier payload stands down the payload fast path so the prose scan
decides, while confirming tails continue to classify from the payload.
A sibling residual remains: the text the supersession check itself searches
is fence-blanked over the whole posted body, where the jq resets fence state
per block, so an unclosed fence between the payload and a later retraction blanks
that retraction's heading.

**A fast path inserted before an existing sanitizer inherits none of that
sanitizer's protections, and classify-review-verdict.sh's own
gha#710/gha#805/gha#808 quoted-verdict guard is exactly what the new path
bypassed.**
gha#845 (Lacaedemon/sparta#1547) reported `verdict=unrecognized` on a
review whose `review-data` payload already carried `"verdict": "CLEAN"`,
unrecognized because the prose was the triage-exemption template ("No
action -- automated, trivial PR that does not need code review").
gha#846's first cut read that payload before the prose scan but from the
raw, unstripped body -- before `strip_machine_payloads` had run -- so a
payload quoted inside a blockquote or a fenced example overrode the live
verdict, the identical quoted-verdict bypass the redraft rule above
already exists to prevent, reintroduced one layer up.
The fix shares one fence/blockquote tracker (`_iter_fence_and_quote_state`,
via `_open_fence`/`_fence_closes`) between the payload scan and
`strip_machine_payloads`, so the two cannot disagree about what is fenced
or quoted.

- **Do:** route a new fast path over the same untrusted text through the
  existing sanitizer's own state, not a fresh copy of its logic.

- **Don't:** add a fast path ahead of an existing sanitizer and assume the
  sanitizer still protects it -- it has already returned by the time the
  sanitizer runs.

Two more local adversarial rounds found three further defects in that fast
path: a non-greedy `(.*?)\s*-->` regex truncated on a `-->` inside a JSON
string and fell back silently (fixed with `raw_decode()`, which parses one
JSON value from an offset regardless of string contents); a bare "no
action" on a later line beat an earlier rejection under the scan's
last-match-wins rule (fixed by anchoring the phrase to the first non-empty
verdict line and voiding it when that line still carries open-work or
rejection vocabulary); and a `CLEAN` payload with non-empty `findings` was
trusted outright (fixed by falling through to the prose scan instead;
`NOT_CLEAN` still trusts regardless of findings).

Seven review rounds found these: three local adversarial rounds (round one
authored the fast path with its own tests green; round two found the
blockquote/fence bypass in the payload scan, the regex and findings gaps,
and the first unanchored "no action" keyword; round three tightened that
anchor and found the indented-fence gap), then four Copilot rounds.
Copilot's first round found a real defect the local rounds had missed:
`strip_machine_payloads` itself still kept blockquoted lines, so a quoted
heading or keyword could win the heading and prose scans (fixed in
`5793322`, which is where the shared tracker reached both scans);
its other rounds raised comment and doc accuracy findings.
Tests went 138 -> 160.
Round one's own tests all passed, and it would have shipped the
quoted-payload bypass unreviewed -- the argument for the adversarial round
over a green suite alone.

**A stray fence can hide the verdict and the payload together, and the
recovery re-runs the whole classifier rather than reading the payload
(gha#1021).**
A review that quotes a diff in a three-backtick fence, where one diff context
line is itself a fence (a space, then three backticks), has that fence closed
early.
The diff's own closing line then opens a fence that hides everything up to the
next closer (Morrison-Lab/mds#194).
Both scans blank fenced lines, as GitHub renders them, so the review classified
`no-verdict`.
The fence handling stays CommonMark-correct.
Instead, when neither scan finds a verdict, `unclosed_fence_rerun` finds the
last unquoted review-data marker.
When that marker is fenced, it blanks the bare opener of the fence holding it
and runs the script again over that text.
When the marker is visible, there is nothing to recover and no re-run happens.
A clean answer from the re-run counts only when the last payload names the
40-hex `HEAD_SHA` exactly, which `record()` enforces in the child, a mode the
parent selects with an argv flag rather than the environment.
A non-clean answer stands as it is.

**The first draft read the hidden payload directly, and that reintroduced
the lesson recorded just above.**
The adversarial review found three false-CLEAN paths, each turning a
fail-closed `no-verdict` into `clean=true`: a retraction heading after the
payload (gha#857's shape), a contradicting label tail (gha#863's), and a
no-new-diff claim on unreviewed commits (gha#965's).
Every guard against them lives in the main path, and a bespoke payload reader
inherited none of them.
The re-run inherits all of them by construction, and a test pins each one.
The opener must be bare, since one with an info string is code the reviewer
meant, and the commit match is exact, since a 7-hex prefix of a PR's own head
can be ground out cheaply.
The residual that is left is a bare-fenced example payload naming the head in
full, on a review with no verdict of its own.

**The re-run may only reveal lines, never hide one.**
Blanking one opener re-pairs every fence after it, so a second fence error
after the payload can make the child fence a line GitHub shows.
The second review round built that case: a visible no-new-diff claim was
fenced in the child, so gha#965 never saw it, and the review read clean.
So the script walks the fences of both texts and refuses the re-run when the
child fences any line the parent left visible.

Three mutations survive, and each means another gate still holds.
Dropping the marker's line anchor still leaves a blockquoted payload
untrusted, because the child's own payload scan skips blockquoted lines.
Admitting the re-run's `no-verdict` answer leaves `clean=false`, and changes
the slug only on the `unrecognized` call site.
Letting a fenced marker above a visible last one pick the target is caught by
the reveal-only check: blanking a closed example's opener turns its closer
into an opener, which hides the visible payload below it.
A related latent quirk is recorded rather than fixed: `strip_code_spans` runs
over the whole text before fence tracking, so three-backtick fence lines can
pair as code spans and unfence a region.
That is why a first repro with an even number of fence lines classified clean
on `main`.

**`permission_denials_count` can be absent from the real execution file even
though `claude-code-action` prints it to the job log, because the log line is
a display value the action computes, not a field it always writes to disk.**
gha#531 was observed on a real run: the printed log read
`"permission_denials_count": 5`, but the saved execution file's `result`
object carried no such key at all -- only `permission_denials`, an array of
5 denial-detail objects.
Reading `.permission_denials_count // "MISSING"`
alone therefore read `MISSING` and defaulted to the 999999 sentinel, which
wrongly excluded the run from the gha#185 stub-retry even though the real
count (5) sat right at the threshold.
The fix falls back to
`permission_denials | length` when the scalar is absent/null but the array
is present, tried only after the scalar so every scalar-only fixture is
unaffected; `permission-denials-array-only-low-count.json` and
`permission-denials-array-only-high-count.json` pin both directions (within
and above `max_denials`), confirmed to fail pre-fix by running them against
the pre-#531 script.

**That same array is what the log was throwing away, and the count alone reads
as a different failure than it is.**
gha#540: a `permission_denials_count=24` warning names no tool, so two readers
of one log reached a wrong cause for the same failure
(Morrison-Lab/ai-config#1773), and a 12-denial run on Morrison-Lab/wai#83 left
a hypothesis -- sub-agent spawns, or file reads? -- that one line of log would
have settled.
A red check with only a number on it reads as "the reviewer gave up" rather
than as a permissions gap with a specific fix.
So `check-review-execution.sh` now summarizes `permission_denials` beside the
count (`Denied tools: Taskx6 Bashx3 WebFetchx2`) with one argument sample per
tool, and repeats both in the over-threshold annotation, which is the line a
triager reads without opening the job log.
Four things constrain any change to it.
The summary is emitted **where the count is computed**, not inside the
over-threshold branch the issue proposed: the low-count case is retried and can
stub a second time, so it needs the same diagnostic.
Summary and sample come from **one** jq pass emitting two lines, because they
share the grouping and the ordering -- computing them separately meant two
traversals and two copies of `group_by | sort_by` that could drift into
disagreeing about which tool leads, which is `detect-review-request`'s
two-copies-of-one-pattern problem at expression scale.
The sample takes one entry **per tool group**, ordered like the summary and
capped at the leading three groups, rather than the first three distinct
arguments overall -- a globally-unique list is ordered by the argument text, so
the commonest tool can drop out of its own sample entirely (the first draft
summarized six `Task` denials and then showed none of them).
The summary itself stays uncapped, so a fourth tool is still counted even
though it is not quoted.
Token-shaped literals are redacted from the sample, because Actions masks a
configured `secrets.*` value in a run log but not a credential the agent
constructed itself.
And a result carrying a scalar count with **no** array -- the exact mirror of
the gha#531 case above, and what `stub-gha198-high-denial-count.json` already
was -- reports `names unavailable` rather than an empty list, which would read
as "nothing was denied".

**`denials` is three-valued, and the reporting is the first consumer that has
to care.**
It is a real `0`, a real positive count, or the `999999` sentinel, which means
**unknown** rather than "a great many".
Both pre-existing gates want unknown to read as unsafe, so collapsing it into
the positive case is exactly right for them -- which is what makes the
conflation invisible to a reader of that code, and what the gha#540 reporting
then inherited by writing its own guard as `denials != 0`.
The two gates ask "may this be trusted?", where erring toward no is free.
A log line asserts something *about* the run, and there erring is not free:
an unparsable count says nothing about whether any denial occurred, so
reporting it as the no-array case told a **clean passing run** it had denials
(`is-error-success-with-verdict.json`, whose count is JSON `null`).
So knownness is tracked as its own `denials_known` flag rather than
re-derived from the magic number, the unknown case gets its own wording, and
one `denied_note` feeds both the log line and the annotation so they cannot
describe the same run differently.
Note what the negative test could not see: `must_not_log`'s original entry was
`genuine-finished-review.json`, whose count is a literal `0`, so the branch
never fired for it under either version and the assertion passed while the bug
was live.
A fixture with a **null** count is the one that discriminates, which is the
same lesson as the vacuous `names unavailable` needle below -- a negative
assertion is only worth the fixture that can actually reach the branch.
(gha#544 review, caught by the reviewer rather than by this suite.)

**Its coverage needed a new kind of assertion, and the first draft of one
passed vacuously.**
Everything `run-fixture-tests.sh` asserted before keyed on the exit code, a
`GITHUB_OUTPUT` line, or the posted `review_text_file`; what gha#540 changed is
what the script **logs**, which none of those can see.
`must_log`/`must_not_log` are that assertion -- substrings the combined
stdout/stderr must and must not contain -- and they matter more than their
size suggests, since a dropped tool name regresses into a quiet log rather
than a broken check.
All five mutations were confirmed to turn the suite red (dropping the
redaction, sorting alphabetically instead of by count, making the sample
globally unique, deleting the `names unavailable` line, and emitting the
summary only above the threshold), which is how the fourth one was caught not
being: the assertion had been the bare phrase `names unavailable`, and the
over-threshold annotation carries that phrase too as its own
`${denied_summary:-...}` fallback, so it passed with the log line deleted.
It is anchored on the whole line now.
Read that as the general shape rather than as one fixture's detail: a needle
short enough to appear in a second, unrelated code path tests neither.

**A test for one redaction pattern must be reachable by ONLY that pattern, and
getting this wrong three times in one session is what makes it worth a rule.**
gha#543 moved `denied_tools` from a masked run log to an unmasked PR comment,
so gha#548's review round 2 widened the chain to six patterns.
Each new one was measured leaking before the fix and redacted after.
The hard part was not the patterns; it was the tests.
A credential written into an `Authorization:` header is caught by the generic
header backstop whatever vendor prefix it carries, and one written into URL
userinfo is caught by the userinfo pattern -- so a case built either way passes
with the pattern it exists to test deleted.
That happened to the Anthropic case, then again to the modern-PAT case after
the first fix, then again when the PAT was moved into userinfo.
Only a mutation sweep found it each time, because every version looked
plausible and every version passed.
So carry each credential in a form no other pattern can reach: a bare
assignment or a file write, never a header and never a URL.
A sibling pattern is one way to make such a case vacuous.
The other is a **later stage of the same path** (gha#571, gha#574): a guard that
rejects for a second reason -- a missing file, an empty value, a type check -- fails
the input whether or not the alternative under test exists.
So a negative case must be built so the code **succeeds** when the thing being
tested is removed, not merely fails differently.
Simulate both ways before trusting it.
The same sweep found `github_pat_` had no case at all -- a pre-existing pattern
whose deletion turned nothing red.
And pair the set with a benign command that must survive untouched, since a
redaction that ate the diagnostic would satisfy every leak assertion while
destroying what gha#540 added the names for.

**The redaction mutation is the one whose fixture cannot be committed**, so
`run-fixture-tests.sh` builds that one at run time and assembles the token from
a literal prefix plus a generated body.
The committed-fixture rule in `CLAUDE.md` is the reason, in the form that
has no undo: `check-secrets` scans this repo's own **history**, so a
credential-shaped string in a committed file trips that scan for good, and
deleting the file later does not reach the commit that introduced it.
Generating it is the same move the `test-coverage` R-package fixture makes for
a different scanner, applied to the one input that must never land in a commit
at all.

**A sixth mutation is about the summarizer itself rather than its output, and
it is the one worth reading if only one is.**
Every `jq` lookup in both filters is `?`-suppressed.
That is not defensive habit: a denial entry whose `tool_input` is a **string**
rather than an object makes a bare `.tool_input.command` raise
`Cannot index string with string`, and under this script's `set -e` that aborts
the whole run at exit 5 -- before the verdict check, before `review_text_file`,
before anything.
So the check goes red carrying a jq error in place of whatever the review
actually concluded, which is strictly worse than the missing-names problem
gha#540 set out to fix.
Reproduced directly (exit 5, empty `GITHUB_OUTPUT` past the count) rather than
reasoned about, and pinned by `permission-denials-malformed-entries.json`,
whose expected outcome is the ordinary `fail-stub` -- the assertion is that the
review still gets classified, not that some log line appears.
The general shape is the one `detect-review-request` already records for its
oversized-body E2BIG: an optional diagnostic must not be able to redden the job
it is diagnosing.
One further constraint follows from where those comments live.
Both filters are single-quoted shell strings, so a comment inside them must
carry **no apostrophe** -- one closes the string, and the first draft of that
very comment failed `bash -n` by writing a possessive.

**Fixing the guard alone leaves the check red, which is why gha#520 touched the
workflow too.**
`claude-code-action` exits 1 on any `is_error` result, quota exhaustion
included, and the `Run Claude Code Review` step carried no
`continue-on-error` -- so the job failed on that step regardless of what the
guard concluded afterwards.
gha#350 had already made the guard *run* in this case; what it did not do was
stop the step's own failure from deciding the job.
Read a green `fail-check` step alongside a red `claude-review` job as this
shape rather than as a contradiction: the guard's verdict and the job's
conclusion were reached by different steps.
`Resolve final review outcome` is documented as the only step that genuinely
fails the job, and the retry attempt already carried the flag, so attempt 1
was the odd one out.
Note that `outcome` is read *before* `continue-on-error` applies, which is what
lets the retry keep gating on `steps.claude-review.outcome == 'success'`
unchanged.

**Four fixtures pin the gha#551 background-agent kind, and the fourth is the
one the first three cannot replace.**
A no-verdict run whose transcript carries an EXECUTED background `Agent`/`Task`
spawn -- a `tool_use` block whose input's `run_in_background` is absent or
`true`, with no matching `permission_denials` entry -- classifies
`failure_kind=background-agent` and does NOT write `stub_review`, so the
gha#185 retry never fires for it.
`stub-background-agents-executed.json` (explicit `true`) and
`stub-background-agents-omitted-param.json` (parameter omitted; it defaults to
true, and an omitted parameter is exactly what the gha#550 deny rule cannot
match) pin the `!= false` test's two positive arms.
`stub-sync-agents-only.json` is the over-matching negative: an all-synchronous
fan-out that stubbed for an unrelated reason must stay a retryable `stub`.
`stub-denied-bg-spawns-in-transcript.json` is the subtraction's own
discriminator -- both spawns appear in the transcript AND in
`permission_denials`, which is what a real denied call looks like post-#550,
so none executed and the retry survives.
That fourth fixture exists because a mutation sweep proved the first three
cannot see a dropped subtraction: the gha#550 spawn-denial fixtures carry no
transcript `tool_use` blocks at all, so `executed = uses` and
`executed = uses - denied` agree on every fixture that predates it.
One meta-lesson from the same sweep, recorded because it produced three
vacuously-green mutation results in one sitting: a mutation applied by string
replacement must be CONFIRMED to have changed the file (`git diff --quiet`
before running the suite), and the restore step must restore COMMITTED work
-- a `git checkout` after each mutation, run against a not-yet-committed
implementation, silently reverts the implementation itself, and every later
"mutation" then tests the detector's absence rather than the targeted edit.
Commit first; mutate second.

**Applying a mutation is not aiming it, and per-case branches are where the
two come apart.**
The note above catches a mutation that never reached the file.
A mutation can reach the file, change it, and still tell you nothing --
because the line it changed is not the line the test exercises.
That happens the moment an implementation grows per-case branches: mutating
one arm of a `case` leaves every test whose input takes a different arm
green, which reads exactly like "the suite does not pin this" when the suite
pins it fine.
Measured on gha#742, where two of five mutations "survived" for this reason
alone -- one mutated the `-` arm while the test's candidate took the `*` arm,
and one replaced a guard's `return 1` with an assignment that happened to
stay correct for the input under test.
So state which case each mutation is supposed to break BEFORE running it, and
read a survivor as a question about the mutation first and the test second.

**Two fixtures pin the gha#550 spawn-denial exclusion, and the pair is the
point rather than either one.**
`spawn-denials-only-retryable.json` carries an 8-spawn fan-out whose denials
are all deliberate: the raw count clears the threshold while the
starvation-relevant count is zero, so it must stay a retryable `stub`.
`spawn-denials-plus-starved-calls.json` carries those same 8 beside 6
genuinely-starved `gh api` calls and must still classify `high-denial`.
Without the second, an exclusion that simply zeroed the count would pass.
Confirmed by mutation rather than assumed: reverting the gate to the raw count
turns the first red and leaves the second green.

`review-fail-check` also runs `run-review-guard` (see Design above) itself via
a real `uses: ./.github/actions/run-review-guard` step against the
`genuine-finished-review.json` fixture, asserting it produces a non-empty
`review_text_file` output -- and a second such step against a stub fixture,
asserting the `stub_review` output comes back `true`. Unlike the fixture
tests above (which invoke `check-review-execution.sh` directly), these prove
the composite action's `github.action_path`-relative resolution of that
script, and its output passthrough wiring, actually work -- a gap that let
gha#191's `job_workflow_ref` regression (gha#196) go unnoticed: the
sed-parsing logic was unit-tested, but nothing exercised the real `uses:`
call end-to-end.
`run-claude-review-attempt` (see its own notes) has no
equivalent selftest coverage -- it wraps a live `anthropics/claude-code-action`
call, which isn't something a selftest job can exercise offline; it's
validated the same way the inline step it replaced always was, by real PR
reviews once merged and released.
