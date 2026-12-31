"""The student-copy step that renders each question to its own page: the first alone, the rest in parallel batches."""

import re

from fail import fail
from list_path import list_path
from read_names import read_names

# The glob goes into the line unquoted, because the shell has to expand it. Only this list of characters
# makes that safe: a space, a quote, $, a backtick, ; & | < > ( ) or { } here would let the input run a command
# or name a second path. Don't add one.
GLOB_RE = re.compile(r"^[A-Za-z0-9_./*?\[\]!-]+$")

# A crashed chunk can leave forked workers that hold Quarto's output pipe open, so the render never ends (mlg#492).
# `timeout` runs the render as its own process group and signals all of it when the time is up;
# the kill after it stops workers that outlive a render that ended by itself.
RENDER_ONE = (
    'render_one() {{ local rc=0 group; timeout -k 30 {minutes}m quarto render "$1" --to html & group=$!; '
    'wait "$group" || rc=$?; kill -KILL -- "-$group" 2>/dev/null || true; '
    'if [ "$rc" = 124 ]; then echo "::error::$1 was stopped after {minutes} minutes."; '
    'elif [ "$rc" != 0 ]; then echo "::error::$1 failed to render (exit $rc)."; fi; '
    '[ "$rc" = 0 ]; }}; export -f render_one; '
)

# Starting Quarto costs about 3 s of processor time against about 0.5 s to render one question (gha#2826),
# so `batch-size` above 1 gives each `quarto render` several questions.
# Quarto stops at the first bad file, so a batch that fails renders its questions again one at a time,
# and render_one names one that fails alone too. A batch has the time limit of one question, not one limit per question:
# with 10 questions at 20 minutes each, a stuck one would go unnamed for more than 200 minutes.
RENDER_BATCH = (
    'render_batch() {{ if [ "$#" = 1 ]; then render_one "$1"; return; fi; local rc=0 group f bad=0; '
    'timeout -k 30 {minutes}m quarto render "$@" --to html & group=$!; '
    'wait "$group" || rc=$?; kill -KILL -- "-$group" 2>/dev/null || true; '
    '[ "$rc" = 0 ] && return 0; '
    'echo "A batch of $# questions failed or ran out of time (exit $rc), so each renders alone."; '
    'for f in "$@"; do render_one "$f" || bad=1; done; [ "$bad" = 0 ]; }}; export -f render_batch; '
)


def fragment_line(fragments: str, glob: str, parallel: int, minutes: int, batch: int) -> str:
    if fragments == "all":
        if not GLOB_RE.fullmatch(glob) or glob.startswith(("/", "-")) or any(c.startswith(".") for c in glob.split("/")):
            fail(f"fragment-glob must be a relative path inside the checkout of letters, digits and _ . / * ? [ ] ! -, not {glob!r}")
        listing = f"ls -1d -- {glob}"
    else:
        listing = f"cat -- {list_path('fragments', fragments)}"
    helpers = RENDER_ONE.format(minutes=minutes)
    if batch == 1:
        rest = f'xargs -r -d "\\n" -P {parallel} -I{{}} bash -c \'render_one "$1"\' _ {{}}'
    else:
        helpers += RENDER_BATCH.format(minutes=minutes)
        # A short list is split evenly over the parallel renders, so that one batch does not take all of it.
        helpers += (
            f'left=$(printf "%s" "$files" | tail -n +2 | grep -c .) || true; size=$(( (left + {parallel} - 1) / {parallel} )); '
            f'[ "$size" -ge 1 ] || size=1; [ "$size" -le {batch} ] || size={batch}; '
        )
        rest = f'xargs -r -d "\\n" -n "$size" -P {parallel} bash -c \'render_batch "$@"\' _'
    return (
        read_names(listing, "question")
        + 'if [ -z "$files" ]; then echo "No questions to render on their own."; else '
        + helpers
        + "first=${files%%$'\\n'*}; render_one \"$first\"; "
        + f'printf "%s" "$files" | tail -n +2 | {rest}; fi'
    )
