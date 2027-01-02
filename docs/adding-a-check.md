# Adding a new check: the details

## Decide whether to build it

Build a check only when all four hold (Ezra, 2027-01-01, gha#1858):

- The rule was broken more than once, with links.
- The check catches the example that prompted it.
- Most findings are right, in 40 read at random from the notes sites.
- No existing check can take the rule as one more case.

Otherwise, write the rule in the guide that reviewers read.
A rule that fails only the last condition goes into the existing check instead, and its issue stays open until then.

Read every finding when there are fewer than 40.
A check on workflows or packages has no findings on the notes sites, so read those on the repositories that would run it.

Before you close a request that fails, write on its issue which condition failed, any counts that you took,
and what would reopen it.

## Design the rule first

These points come from work on this repository's own checks.

- **Count first.**
  Run the draft rule over clones of the notes sites, and read 40 of its findings at random.
  Fetch each site's `main` first, since an old checkout gives old counts (gha#3360).
- **Excuse a word only in a phrase when it has another sense.**
  "Test set" says that a term is computed from data, but "test" alone also appears in "a diagnostic test".
  A count over the sites hides such a miss, so also try made-up sentences from another field (gha#3310).
- **Try every form of a formula.**
  Try each kind of bracket, a doubled bracket, and a bracket after an operator such as `\sum` (gha#3309).
- **Run each suggestion through the other rules.**
  One rule suggested a form that another rule of the same check rejects (gha#3309).
- **Carry the exceptions of the rule that a message sums up.**
  Read the linked section to its end, and limit the advice to the cases that the rule covers (gha#3362).
- **Compare a rule that imitates Pandoc with Pandoc itself.**
  Put a marker paragraph before each heading or block of the site clones, run them all through one `pandoc -t json`,
  and read every difference from the rule's own answer.
  One run over 28,000 headings took 7 seconds (gha#3452).
- **Time each regular expression that repeats a group** on a long input that fails at its end.
  The pattern `(?:[#.][\w.]+)+` took twice as long for each class added to `{.a.a.a!}`:
  0.6 seconds at 24 classes, which means hours at 40 (gha#3452).
- **Record the list of sites and the date beside each count** in `NOTES.md`, so that a reviewer can repeat it (gha#3310).
  Record each site's commit too when a count covers several sites,
  because the sites change every hour and a later run cannot give the same total (gha#2556).

A new rule for a check that exists already also follows [the rules for changing a capability](changing-a-capability.md).

## Create the files and ship the check

Create the files with one command, which takes the check's name and one sentence that says what it flags:

```bash
python3 scripts/new-check/new-check.py swapped-quotes \
  "Flags a sentence that a pull request adds with its quotation marks swapped."
```

The new check passes this repository's audits as created, with a placeholder rule that flags the word `REPLACE-ME`.
The command lists each place marked `TODO(new-check)`, where the rule, its message, and its examples go.
The `new-check` selftest job fails while a mark or the word `REPLACE-ME` is left.
The command writes no `NOTES.md`: add one by hand for design decisions, measurements, and what the tests pin.
When you change what a check's files must hold, change `scripts/new-check/templates/` in the same pull request.

`.github/dependabot.yml` covers every `check-*` directory by glob, so a check named `check-...` needs no line there.
A capability with another name and an external `uses:` still does.

A check with no caller does not run, so the PR that adds a check also files its wiring issue (gha#1606).
The issue lists the `v3` slide (the thread that merged the check slides it) and one caller PR per notes repo, copied from the example stub, opened after the slide.
The thread that adds the check opens the caller PRs for its own project's repositories itself, after the slide,
and leaves only other projects' repositories to the issue (ai-config `skills/post-merge/SKILL.md`).
Until the slide, a caller PR pinned at `@v3` fails `check-caller-permissions` with a 404, because the new workflow does not exist at that tag yet.
A run that failed that way at startup cannot be re-run after the slide:
the rerun endpoint answers 403 "This workflow run cannot be retried"
(measured 2026-11-19 on [pds run 44626577900](https://github.com/Morrison-Lab/pds/actions/runs/44626577900), a gha#2135 caller).
The agent rules forbid an empty commit or a close and reopen to kick CI,
so open the caller PRs after the slide, or plan a real follow-up commit for each.
In lds, a new caller workflow must also be listed under `workflows:` in `annotation-gate.yml`, or `check-orphans` fails.
A psw PR that states the check's rule and links its reference page fails psw's `link-checker` with a 404 until this PR merges and the site publishes the page,
so open it with an alert naming this PR as the one to merge first, and re-run its link check after the merge (psw#736).
sds uses `workflows: ["*"]`.
The pds, mds, and mcs repos have no gate.

Ship a new check in one PR, with every piece that `CLAUDE.md` lists under "Adding a new check".
A stack that splits it to fit the push size cap fails review on each partial part (gha#2182, folded into gha#2184).
Cite an issue in a private repository, such as Morrison-Lab/lds, as text rather than a link:
`links / link-checker` gets a 404 for it.
Run `bash .github/workflows/scripts/check-diff-scoped.sh origin/main` before the first push,
since `serial-comma` reads the new docs too.
A synthetic email address in a test needs a `# phi-allow` comment.
`lint-qmd` fails a prose line with whitespace after column 80 (MD013).
Wrap prose lines at a comma.
Table rows and code fences are exempt, so leave them alone.
Run `LINT_QMD_GLOBS='*.qmd' LINT_QMD_MAX_LINE_LENGTH=80 node lint-qmd/run_lint_qmd.mjs` before the first push (gha#2048).
In a fresh clone it needs `npm install` in `lint-qmd/` first, or it stops on a missing markdownlint package.
Write a math example in the docs as a code span (`` `$x$` ``), never bare `$x$`:
`check-literal-math-letters` reads the reference page and CLAUDE.md, and flags each literal letter (gha#2304 cost a commit).
`check-diff-scoped.sh` also runs the content checks that CI's selftests run on a pull request's own diff (gha#3440),
such as `check-term-links`, `check-definite-antecedents`, and `check-heading-siblings`.
It needs PyYAML for them.
`check-term-links` reads a bold list label on the new reference page, such as a form the check flags, as a term with no definition div,
so write list labels in plain text (gha#2225).
On those pages, write an example chunk as `{{r}}`, not `{r}`, even inside a longer fence:
Quarto takes a line that opens an R chunk as a reason to run knitr, and the site's build has no R.
When a check fails within seconds, read its `##[error]` lines with a log tail of 120 lines or more before calling it an infrastructure failure.
