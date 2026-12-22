- `opencode-code-review.yml` no longer loses the whole review when the agent
tries to read a folder outside the checkout (gha#2673).
OpenCode's default for such a read is to ask,
and a run with nobody to answer rejected the question and stopped with no review.
The workflow now denies those reads outright,
so the agent gets an error for that one read and carries on.
The prompt also names the diff file's path.
