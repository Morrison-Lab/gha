# Workflows that run a pull request's code

Rendering a site, installing a package, and running `/document` all run code that the pull request wrote.
These rules come from [gha#3375](https://github.com/Morrison-Lab/gha/issues/3375)
and [gha#3379](https://github.com/Morrison-Lab/gha/issues/3379), 2026-12-31 to 2027-01-01.
Copilot and a separate reviewing agent found most of the gaps after the first version looked done.

## Split the work into two jobs

- The first job runs the code with a token that can only read, and uploads what it made.
  Give it no other secret and no `id-token: write`.
- The second job has the token that can write, and runs none of that code.
  It restores no cache that the first job can write.
- Refuse a fork first when the second job has to push to the pull request's branch.
  `GITHUB_TOKEN` can't push to a fork, so the run could never finish.
- On a self-hosted runner that both jobs share, the split is weaker:
  a process that the first job leaves running can reach the second.

## Distrust everything that crosses between the jobs

- **Unpack an artifact into a folder of its own.**
  An artifact can hold a `.git/config`, and git runs commands that its config names.
  `runner.temp` itself is no better, because it holds the event file.
  `run-artifact-path-tests.py` fails a workflow in this repository whose download names no path,
  or names `.`, `./`, or `${{ github.workspace }}`.
  It can't judge a path that is built in another way.
- **Treat each output of the first job as text that the pull request chose.**
  Work a value out again from the event, or compare it with a short list of allowed values.
  The folder name `../.git`, passed to a deploy action, would have replaced git's own files.
- **Pass such text to a shell through `env:`**, never as `${{ }}` inside `run:`.
- **Don't print a refused value**, because it can hold a workflow command.

## Check a patch by the paths that it changes

- Apply the whole patch with `git apply --index`, then compare each changed path in a `case`.
  Without `--index`, the list of staged paths is empty, and the check passes anything.
  `git apply --include` leaves out the other files without a word, and reads only the new name of a renamed file.
- List the paths with `git diff --cached --no-renames --ignore-submodules=none --name-only -z`.
  Without `--ignore-submodules=none`, the branch's own `.gitmodules` can hide a submodule that moved.
- Read the list with `while LC_ALL=C IFS= read -r -d '' path`.
  In a UTF-8 locale, `read` skips the entry after a name that ends in part of a character (gha#2928).
- Don't use an exclude pathspec for the check.
  `:(exclude)NAMESPACE` also matches everything in a folder of that name.
- Know what a pattern in `case` lets through.
  Its `*` also matches `/`, so `man/*.Rd` accepts `man/a/b.Rd`.
  A name says nothing about the kind of file: a symbolic link named `NAMESPACE` passes.
  `git diff --cached --raw` shows a link as mode 120000.

## Push only to the commit that you checked

- Record the branch's commit before any of the pull request's code runs.
- Push with `--force-with-lease=<full ref>:<that commit>`.
  A check before an ordinary push is not enough:
  when someone resets the branch in between, the push brings the removed commits back.
  `r-lib/actions/pr-push` takes the option in `args`.
- A lease still allows a push that replaces the history.
  So commit the patch in the second job, directly on the checked commit.

## Test the steps, not a copy of them

Read each step's script out of the workflow file, and run it on a scratch repository.
Include the attacks: a renamed file, a stray file beside an allowed one, a moved submodule, and a branch that was reset.
Run the old version too, to see that it fails.
When several repositories share the change, wait for the review in each one before you merge the first.
