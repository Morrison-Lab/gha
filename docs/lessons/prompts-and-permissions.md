# Lessons: prompts and permissions

## A prompt instruction is a request; a permission rule is a constraint

`run-claude-review-attempt` denies `Agent` and `Task` in `--disallowedTools` and
its `--append-system-prompt` instructs the reviewer to complete the review
directly inline, because a background spawn in a headless CI run ends the turn
waiting for completion notifications that no later turn will deliver (gha#392).
That prompt instruction was originally added after gha#392, but was live,
verbatim, when the same failure recurred on `Morrison-Lab/ai-config#1744`
(run 32347489886): four background agents spawned, turn ended, no verdict,
$4.21 (gha#532).

The general point is worth keeping separate from the incident.
**A prompt tells the model what to do, and the model may not.**
When a constraint matters, look for a mechanical form of it before concluding
that a better-worded prompt is the ceiling.

Claude Code has one here, and it is easy to miss because it is newer than the
tool-name and command-prefix rules everyone knows.
Per
[code.claude.com/docs/en/permissions](https://code.claude.com/docs/en/permissions),
"Match by input parameter":

> Deny and ask rules can match a top-level input parameter on any tool with
> `Tool(param:value)`.

In gha#532, `Agent(run_in_background:true)` was deployed as a parameter-scoped
deny rule.
However, in gha#756, when the model omitted `run_in_background` in tool calls,
it defaulted to true (backgrounding) while bypassing the parameter-scoped rule
(measured on `Morrison-Lab/ai-config#2808`, runs 33526978807 [\$3.20] and
33527218652 [\$5.75] on 2026-09-01: all 4 `Agent` spawns omitted
`run_in_background` and stalled without a verdict).
Therefore, `Agent` and `Task` are denied outright in `--disallowedTools`.
In a headless non-interactive review run, the model must complete the entire
review inline in its primary context.

Five things constrain any change here.

**It is a DENY on `Agent,Task` outright.**
allow rules continue to use each tool's own specifier syntax;
an allow on `Agent(run_in_background:false)` does not work.
Denying `Agent,Task` outright mechanistically blocks both explicit-true and
omitted-parameter spawns.

**The prompt instruction reinforces the constraint.**
The prompt instruction explicitly tells the model that subagents are disallowed
and to complete the review inline, preventing stalled delegations.

**A parameter rule cannot reach a tool's primary content field.**
The same section lists them (`command` for Bash, `file_path` for Read, `url`
for WebFetch, and so on) and says Claude Code ignores such a rule and warns at
startup, because `Bash(command:rm *)` would be bypassable by a compound
command.
Use the tool's own specifier for those.

**The CLI flag parses `--disallowedTools` tool names directly.**
On Claude Code 2.1.238, `Agent` and `Task` in `--disallowedTools` are accepted
with no startup warnings and prevent subagent invocations.
(The negative control on the same version answered `Bash(command:rm *)` with
`Permission deny rule "Bash(command:rm *)" targets command as a raw string and
will not match`.)

**The denials these rules produce are excluded from the stub-retry gate, and
that exclusion is part of the fix rather than a refinement of it.**
`check-review-execution.sh`'s threshold treats a high denial count as evidence
the reviewer was **starved** of tools it needed -- its own comment says
gha#198's pattern "has repeatedly NOT recovered", which is why crossing the
threshold withholds the retry.
A denial produced by a rule this repo added on purpose is not evidence for
that, and it is not a small distortion at the sizes actually observed: the two
incidents motivating these rules were a 4-spawn and an 8-spawn fan-out, so the
second alone clears the default threshold of 5 before any genuinely-starved
call is counted.
Shipping the deny without the exclusion would therefore flip a retryable
gha#185 stub into a hard-failed gha#198 classification in precisely the
scenario the deny exists to serve.
So the gate reads a count with the intended denials removed, while every
reporting path keeps the true total -- a PR comment saying the reviewer was
denied nothing when it was denied eight times would be false, and the
denied-tools summary is what a triager acts on.
The subtraction needs the `permission_denials` array, since that is what names
tools; where only the scalar count survives (the gha#531 shape) no subtraction
is possible and the gate falls back to the raw count, classifying such a run
exactly as it is classified today.
That direction is deliberate, since assuming unnamed denials were ours would
weaken the gha#198 gate on evidence we do not have.
