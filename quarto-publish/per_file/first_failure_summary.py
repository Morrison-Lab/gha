"""Say in the job summary why a page did not render in its project copy."""
import os

TAIL_LINES = 40


def first_failure_summary(page, results):
    """Append the end of each failed format's log for PAGE to $GITHUB_STEP_SUMMARY, if set.

    RESULTS is what `render_page` returned. The lines are indented, so Markdown
    shows them as they are, whatever backticks they hold.
    """
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as summary:
        for fmt, _, code, log in results:
            if code == 0:
                continue
            tail = "\n".join(f"    {line}" for line in log.splitlines()[-TAIL_LINES:])
            summary.write(f"\n{page} --to {fmt} failed (exit {code}) beside other pages "
                          f"and rendered again alone:\n\n{tail}\n")
