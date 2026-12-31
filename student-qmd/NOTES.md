# Notes: `student-qmd`

## Design

  `student-qmd/` (Python, gha#922) writes a self-contained student `.qmd`
  per assessment source and checks it against the source.
  The writer (`make_student_qmd.py`) and the checker
  (`check_student_qmd.py`) share `student_qmd_common.py`'s settings,
  include expansion and div-visibility rule, but not the div and comment
  removal:
  the writer removes by scanning lines, while the checker parses both files
  with `quarto pandoc` and compares the ASTs, so a line-scanning bug in the
  writer is not repeated in the check.
  Both take their code-span pattern from `check-common/mdmask.py` (gha#1856),
  so keep `check-common` beside `student-qmd`.
  Include expansion is the shared part the check cannot audit, which is why
  the selftest renders the fixture with Quarto itself and asserts which
  nested include it picked.
  Nested includes resolve against the top-level document's directory, as
  Quarto resolves them, not against the including file;
  an included file's own front matter is dropped with a warning for any key
  other than `filters`, because Quarto merges it rather than dropping it;
  a source whose answer sits in a misnamed div (`.solution`,
  `.answer`, ...) fails, since the assign filter passes such a div through;
  and a source whose answer sits in a raw HTML `<div class="sol">` fails in
  both the writer and the checker, with its file and line.
  Pandoc reads such a tag as the same div as `:::` syntax, so the assign
  filter hides it, while the writer removes only `:::` divs and would copy
  it into the student file.
  That refusal is shared (`raw_answer_divs`) rather than independent,
  because it has to hold with `check: false`;
  the checker's AST comparison still catches the leak independently when it
  runs.
  A `when-profile`/`unless-profile` value naming several profiles is refused
  in both the generator and the checker,
  since Quarto 1.10.18 compares the whole value as one name
  (measured: `when-profile="assign,solution"` shows under no profile)
  and a list-valued attribute can never match.
  A link to another lab site, `[text](@mcs:def-x)`, is resolved in both (Morrison-Lab/csci201g#471):
  the writer replaces it in the text and the checker in the AST.
  They share the lookup, `resolve` in `student_qmd_links.py`,
  which follows qwx's `cross-site-xrefs.lua`, with these differences.
  It fails where the filter would warn and leave a dead link,
  and it fails when a site that might hold a moved label can't be read.
  It reads neither the filter's `cross-site-xrefs:` settings nor the bibliography,
  so a bibliography key shaped like a label on a lab site (`mcs:def-x`) is refused.
  A document with no such link fetches no index.
  The writer puts the address in place,
  except on a line with a `|`, where it makes a same-width reference link, `[text][#mcs:def-x]`,
  and defines the address at the end of the file.
  Pandoc takes a table's column widths from the length of its source lines,
  so an address written in a pipe table's row changed the student's layout.
  A reference link everywhere is no better: it changes a heading's automatic id.
  A link in a simple or multiline table still fails the check, so use a pipe table there.
  Only `[text](@mcs:def-x)` on one line is accepted.
  Do not add other spellings one at a time.
  The writer refuses the ones it sees, and the check catches the rest.
  A link shown literally in an indented code block is rewritten, and the check then fails:
  put it in a fence.
  `resolve-site-links: false` copies the links as written, in both scripts, and fetches no index.
  It is for files that another lab site renders with the filter,
  such as the CSCI 201 lab pages that csci201 publishes (gha#3276):
  a fixed address there breaks when the label moves to another page.

`run_student_qmd.py` runs the write, check, and render in one command,
for `student-copy-render`, whose cluster job runs one command per line (gha#2254).
The action keeps them as separate steps, so its log names the one that failed.
Both render through `render_alone.py`.
Give a new option to `config_args` when both scripts take it, and it passes through.
An option of one script alone also has to be added to `run_student_qmd.py`.

## Tests

`test_run_student_qmd.py` covers which of the three steps run and what each one receives.

`student-qmd/tests/test_student_qmd.py` is a pytest suite driving the writer
and the checker against Quarto projects built in `tmp_path` per case
(gha#922).
Every negative control `Morrison-Lab/mlg#22` ran against its own copy of this
check is one of its cases, and each is a damage to a generated file that the
checker must name: an answer div in three spellings (quoted-brace, bare, and a
`when-profile="solution"` div), a leaked answer (two characters, and a paragraph), a leftover include,
an HTML comment, added metadata, an end-of-line front-matter comment, a
dropped exercise, a `quarto render` chunk, and a missing file.
A source with an answer in a raw HTML `<div class="sol">` must fail the
writer with no student file written, and fail the checker's source-side
check, while a `<div class="note">` control must pass both;
the writer's five `:::` spellings of an answer div are also run through the
checker, so the two cannot disagree about them unnoticed.
The cross-site link cases replace `anchor_index.fetch`, so they need no network.
The cases that need Quarto skip without it unless
`STUDENT_QMD_REQUIRE_QUARTO=1` is set, as the `student-qmd` selftest job sets
it, so a CI runner that lost Quarto fails instead of passing on the pure
Python cases alone.
That job also runs the real composite twice against a fixture generated at
runtime by `student-qmd/tests/make-fixture.sh`: a clean project whose student
file must be written without its answers and must render alone, and the same
project with its answer in a `.solution` div, which must fail the check
rather than the generator.
The clean project places a different marker file at each path a nested
include could resolve to, and the job renders it with Quarto itself to pin
that the generator picks the one Quarto picks --- the one claim the Pandoc
check cannot audit, since both sides of that check share the include
expansion.
