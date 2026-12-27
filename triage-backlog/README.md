# triage-backlog

`triage-backlog.py` gives each open issue a priority, or proposes closing it.
This is its only home ([gha#3029](https://github.com/Morrison-Lab/gha/issues/3029)).
[`Morrison-Lab/ai-config`](https://github.com/Morrison-Lab/ai-config)'s `triage` skill fetches the script from here at the `v3` tag,
and its [weekly workflow](https://github.com/Morrison-Lab/ai-config/blob/main/.github/workflows/triage-backlog.yml)
calls the reusable workflow [`triage-backlog.yml`](../.github/workflows/triage-backlog.yml),
so a change to the script reaches both when the tag moves.

The rules that the script applies are described in ai-config's
[`shared/workflow/triage-backlog.md`](https://github.com/Morrison-Lab/ai-config/blob/main/shared/workflow/triage-backlog.md),
and the pass that a person reads in its
[`triage` skill](https://github.com/Morrison-Lab/ai-config/blob/main/skills/triage/SKILL.md).

Run the tests with `python3 triage-backlog/tests/test_triage_backlog.py`.

## The composite action

`action.yml` runs the script with `--apply --labels-only`.
It adds a priority label to each open issue the script's plan gives one, and closes nothing.
An issue the plan would close is left as it is, for a pass that a person reads.

| Input | Default | Meaning |
| --- | --- | --- |
| `repo` | the calling repository | The repository to triage, as `owner/name`. |
| `dry-run` | `true` | Print each label command without running it. Only an explicit `false` changes labels. |
| `ceiling` | empty | The open-issue count to report against. A run over it passes with a warning. |
| `limit` | empty (the script's 1000) | The most open issues to fetch. The run fails when the repository has this many or more. |
| `github-token` | `github.token` | The token `gh` uses. |

The job needs `issues: write`, or `issues: read` for a dry run.
The repository must already have the labels `P1`, `P2`, and `P3`: a run that is not a dry run checks for them before it changes anything.
The `triage-backlog-tests` job in `.github/workflows/_selftest.yml` calls the action four times, each as a dry run.
