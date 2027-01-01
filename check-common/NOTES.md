# Notes: `check-common`

## Design

- `check-common/` (Python, stdlib only, gha#1856) is not a check: it holds `diffscope.py`, the one copy of the diff-scoping helpers.
  Those are the git calls, the `-U0` diff parser, and the rename and ignore handling.
  `anchor_index.py` beside it fetches a lab site's published `anchor-index.json`,
  for `check-duplicate-definitions`, `check-title-references`, and `check-cross-site-links`.
  `includes.py` beside it finds the file an `include` shortcode names.
  Its docstrings give the search order.
  The command `grep -rlE '^(from|import) includes' --include='*.py' .` lists the scripts that import it.
  A check that loads one of those scripts can use it too:
  `check-function-graphs` does through `check-geometric-figures`, and `check-heading-titles` through `check-heading-levels`.
  `basetree.py` beside it writes the tree at the merge base into a directory,
  for a check that reads whole pages at both ends (`check-forward-crossrefs`, `check-example-placement`).
  `rufflint.py` beside it runs Ruff and picks the added lines, for `check-python-qmd-chunks` and `check-python-files`.
  `synced.py` beside it finds the files that a sync workflow copied in, for `check-pr-size` and `check-python-files`.
  `spelling.py` beside it holds the British spelling list and its American forms (gha#2095):
  `check-avoided-words` flags the list, and `parse_diff` adds each deleted line's American respellings to the deleted set,
  so a line whose only change is a spelling fix reads as moved in every check that uses the moved-line test.
  The deleted set is a `DeletedTexts`, whose `in` also passes a line whose only change is to its inline links (gha#2133).
  A page split repoints `old.qmd#id` links across many lines of old prose,
  and without this every diff-scoped check judged that prose as new (Morrison-Lab/mds#839: 14 findings, 13 of them old prose).
  It passes a line that only lost indentation too (gha#3175):
  turning the items of a list into sections dedents every line of them,
  and that made old prose new again (psw#593: 10 of 138 checks failed on such a split).
  `CarriedOver` compares blocks without the indent that all their lines share, for the same reason.
  A line that gained indentation stays new, since indenting can nest one list or div in another.
  Losing the indent can bring in a fault too, in a check of nesting, section structure, or Python code:
  `check-tree-lists`, `check-stub-sections`, `check-note-sheet-rows`, and `check-rubric-checklists`
  ask `deleted.at_same_indent(text)` instead of `text in deleted`.
  `check-python-qmd-chunks` and `check-python-files` ask `deleted.exactly(text)`,
  because a call such as `table["key"](x)` looks like an inline link.
  A new check of that kind should too, or use `placed_lines`;
  add it to `DEDENT_IS_THE_FAULT` in `test_moved_lines.py`,
  or to its own tests when it needs a tool that this directory's selftest does not install.
  Fix such a moved-line gap here, once, rather than with per-line exemption markers in the consumer.
  `diffscope.new_lines` gives a check of what a line says its added lines, moved ones left out,
  and `diffscope.placed_lines` gives a check of where a line stands (a heading's level, the order of two divs) the moved ones too, without those whose links or spelling alone changed (gha#2469).
  A dedented line is placed, because a heading that leaves a list item takes a place among the page's headings.
  `diffscope.added_blocks` is for a line too plain to identify itself, such as "Yes." or a chunk option: its `moved` asks that the lines around it moved too.
  `check-common/tests/test_moved_lines.py` runs these checks over a moved, a relinked, and a new sample.
  Add a new diff-scoped check to its `SAYS` or `STANDS` table.
  `check-definition-equations` and the four checks that load it (`check-definition-expectation`, `check-results-in-remarks`, `check-result-definition-links`, `check-corollary-sources`) judge a line moved into another div,
  and pass over a faulty div that moved whole, through `diffscope.CarriedOver`.
  It counts each faulty block's text in the changed files at the merge base and now, so a copy, a trimmed block, and a block that was not faulty before are still reported.
  Prefer it to `AddedLines.moved` in a new check of whole blocks: git keeps some lines of a moved block as context, and `moved` then reads the block as new.
  An annotation's `file=` value goes through `diffscope.escape_property`, or `escapeProperty` of `annotations.mjs` beside it in JavaScript,
  because a comma or a colon in a file name otherwise breaks the annotation (gha#1931).
  `check-common/tests/test_annotations.py` fails a script that writes the name unescaped.
  The rest of a check's output may print a name as it is, so `diffscope.refuse_command_names` ends the run
  when a name holds `::` or `##[`, which GitHub can run as a command (gha#2918).
  `git_paths` and `parse_diff` call it for each file that exists.
  A check that prints an unescaped name from a listing of its own calls it,
  or calls its twin in `annotations.mjs`, `command_names.sh`, or `check-ai-tells.R`.
  An outside tool's output can hold a name, or a line of a file, that the check never saw.
  `without_commands` of `command_names.sh` runs a tool and tells GitHub to ignore every command until the tool ends (gha#2930).
  `lint-workflows`, `check-formatting`, `check-secrets`, `check-links`, `purge-session-scratch`, `open-sync-pr`,
  `checkout-submodules`, `report-push-failure`, and `check-paired-file-change` use it,
  and `spellcheck.R` has a twin of it.
  A `run:` block of a reusable workflow has no checkout of this repository to source it from,
  so `claude.yml`, `gemini.yml`, `sync-upstream.yml`, `update-snapshots.yml`, `preview-deploy.yml`,
  `bump-submodule.yml`, and `altdoc-multiversion-docs.yml`
  write its lines out around the git commands that print names or commit subjects (gha#2945, gha#2948).
  `git commit --quiet` prints no names when something is staged,
  but no option quiets every warning and error of `git add`.
  `%q` of bash's `printf` keeps a name on one line, but leaves `##[` whole in a name with a control character.
  A tool that writes annotations itself would lose them, so `lint-yaml` instead keeps each of yamllint's problems on one line,
  and the lintr checks print lintr's output as it is.
  A step cannot wrap another action's output, so `check-links` uses `lychee-action` only to install lychee (gha#2939).
  `check-common/tests/test_command_names.py` runs the checks in its `CHECKS` list on a file with such a name.
  `prbody.py` beside it reads the pull request's current body with the job token the reusable workflows pass as `PR_BODY_TOKEN` (gha#2462);
  a check that reads the body calls `prbody.current_body`, because the event's copy is frozen on a re-run.
  `prbody.current_labels` does the same for the labels.
  `mdmask.py` beside it holds the Markdown masking (code spans, HTML comments, and the fence pattern) that `check-write-idiom`, `check-fform-paren`, `check-macro-expansions`, and `check-local-macros` share.
  Each of those keeps its own fence state.
  Its code-span pattern, `CODE_SPAN_RE`, closes a span only on a backtick run of the same length.
  A check that masks code spans uses it rather than a pattern of its own;
  `grep -rln 'mdmask' --include=*.py .` lists the checks that do.
  `check-term-links` masks comments and code spans with `mask_markdown_line`.
  `PARAGRAPH_CODE_SPAN_RE` is the same pattern over one paragraph or body, where a span may cross a line break;
  `check-extracted-lemmas` and `check-exercise-question-paragraph` use it.
  `replace_comments` removes or replaces each closed HTML comment, and with `bang=True` closes one on `--!>` too.
  It scans with `find`, because CodeQL flags a `<!--.*?-->` regex as bad HTML filtering.
  A check that strips comments uses it rather than a pattern of its own.
  A check puts the directory on `sys.path` and imports it.
  A composite action runs from a checkout of the whole repository, so `../check-common` is always beside it.
  Fix a diff-scoping bug there, and in any copy a check still carries until it moves onto the module.
  List files with `diffscope.git_paths`, which adds `-z` to a listing command such as `ls-files`.
  Without it git quotes a name holding `"`, a backslash, or a tab even under `core.quotepath=false`, and only `-z` avoids it (gha#1923).
  `git status --porcelain` also quotes a name holding a space (git 2.43.0, gha#1930), so decode every status path with `diffscope.unquote_git_path`.
  In a diff, git leaves such a name unquoted and puts a tab after it on the `---` and `+++` lines.
  Read a check's whole-tree switch with `diffscope.env_flag`, so that a run by hand over a whole site ends with the reminder to file what it found (gha#3163).
  A check with no such switch calls `diffscope.remind_to_file_findings` where it knows that the run is not limited to a diff.
  Read the added lines with `parse_diff`,
  or strip the tab before `unquote_git_path` in a check that needs its own parser (gha#2892).
  `check-one-div-per-subfile` re-exports the helpers under their old underscore names for the checks that load it, until each moves onto the module directly.
  Before removing a helper from a check, find the checks that load its script (`grep -rl '<name>.py' --include=*.py .`, because a loader may build the path from `Path` segments) and keep each name they call as an alias, since only their tests notice the removal (gha#1947).
  `check-write-idiom` keeps `parse_diff`, `compile_globs`, and `GIT_DIFF_ARGS` as names for the checks that load it as their engine, and takes the code behind them from the module.
