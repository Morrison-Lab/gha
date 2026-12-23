"""Tests for drop_opencode_summary.py (gha#2689)."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_opencode_support as cos  # noqa: E402
import drop_opencode_summary as dos  # noqa: E402

REVIEW = """## Findings

- `run.sh`: none.

### Verdict

APPROVE

<details>
<summary>Structured Review Data (JSON)</summary>

<!-- review-data:
{
  "verdict": "CLEAN",
  "findings": [],
  "detailed_assessment": "Traced the retry loop in run.sh and its empty-file failure mode.",
  "holistic_assessment": "The new input is optional, so existing callers keep their behavior."
}
-->

</details>
"""
CLOSING = "No further steps needed; the requested review is complete.\n"


def summary(active="(none)", blocked="(none)", details="End with APPROVE or REQUEST_CHANGES."):
    """Return a summary in the form OpenCode 1.18.21 asks the model for."""
    return f"""## Objective
- Review pull request #4242.

## Important Details
- {details}

## Work State
### Completed
- Read run.sh.

### Active
- {active}

### Blocked
- {blocked}

## Next Move
1. (none)

## Relevant Files
- scripts/run.sh: the retry loop
"""


def test_text_without_a_summary_is_unchanged():
    text = REVIEW + "\nA note after the review.\n"
    assert dos.split_review(text) == (text, "", False)


def test_a_summary_after_the_review_goes_with_the_closing_words():
    review, dropped, unfinished = dos.split_review(REVIEW + summary() + "\n" + CLOSING)
    assert review == REVIEW
    assert "REQUEST_CHANGES" in dropped and CLOSING in dropped
    assert not unfinished


@pytest.mark.parametrize(
    "fields",
    [
        {"active": "Review in progress; no verdict/findings drafted"},
        {"blocked": "Full diff not fully inspected"},
        {"details": "Full diff not fully inspected."},
        {"active": "(none)\n- Reading docs/usage.md"},
    ],
)
def test_a_later_summary_that_names_work_left_is_unfinished(fields):
    review, _, unfinished = dos.split_review(REVIEW + summary(**fields) + CLOSING)
    assert review == REVIEW
    assert unfinished
    assert "work was left" in cos.refusal(review, ["scripts/run.sh"], False, unfinished)


def test_a_missing_list_counts_as_work_left():
    text = summary().replace("### Blocked\n- (none)\n", "")
    assert dos.split_review(REVIEW + text)[2]


def test_a_summary_before_the_review_does_not_affect_the_verdict():
    text = "I'll read the diff.\n" + summary(active="Reading run.sh") + "\n" + REVIEW
    review, _, unfinished = dos.split_review(text)
    assert review == "I'll read the diff.\n" + REVIEW
    assert not unfinished


def test_a_review_written_again_after_the_summary_is_kept():
    text = REVIEW + summary(active="Reading run.sh") + "\n" + REVIEW
    assert dos.split_review(text)[::2] == (REVIEW + REVIEW, False)


def test_a_second_verdict_after_the_summary_is_kept():
    late = "### Verdict\n\nREQUEST_CHANGES\n"
    review, _, _ = dos.split_review(REVIEW + summary() + "\n" + late)
    assert review == REVIEW + late


def test_two_summaries_are_both_left_out():
    review, dropped, unfinished = dos.split_review(REVIEW + summary() + summary("Reading"))
    assert review == REVIEW
    assert dropped.count("## Objective") == 2
    assert unfinished


def test_a_summary_cut_before_its_last_section_is_left_out():
    text = summary().partition("## Relevant Files")[0]
    assert dos.split_review(REVIEW + text + CLOSING)[0] == REVIEW


def test_a_verdict_without_a_data_block_still_counts_as_the_review():
    text = "### Verdict\n\nREQUEST_CHANGES\n"
    assert dos.split_review(text + summary() + CLOSING)[0] == text


@pytest.mark.parametrize("fence", ["```", "~~~~"])
def test_a_quoted_summary_is_part_of_the_review(fence):
    text = f"The template is:\n\n{fence}md\n{summary()}{fence}\n\n{REVIEW}"
    assert dos.split_review(text) == (text, "", False)


def test_other_headings_with_the_same_words_are_not_a_summary():
    text = "## Objective\n\nA.\n\n## Findings\n\n## Work State\n\n## Next Move\n\n" + REVIEW
    assert dos.split_review(text)[0] == text


def test_windows_line_ends():
    text = (REVIEW + summary()).replace("\n", "\r\n")
    assert dos.split_review(text)[0] == REVIEW.replace("\n", "\r\n")


def test_command_line(tmp_path):
    source, target = tmp_path / "in.md", tmp_path / "out.md"
    source.write_text(REVIEW + summary("Reading"), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, str(SCRIPTS / "drop_opencode_summary.py"), str(source), str(target)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout == "unfinished=1\n"
    assert "## Objective" in run.stderr
    assert target.read_text(encoding="utf-8") == REVIEW
    names = tmp_path / "names.txt"
    names.write_text("scripts/run.sh\n", encoding="utf-8")
    for flag, want in (("1", "work was left"), ("0", "refusal=\n")):
        support = subprocess.run(
            [sys.executable, str(SCRIPTS / "check_opencode_support.py"),
             str(target), str(names), "0", flag],
            capture_output=True,
            text=True,
            check=True,
        )
        assert want in support.stdout
