"""Tests for check_opencode_support.py (gha#2558)."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_opencode_support as cos  # noqa: E402

DETAILED = "Traced the retry loop in run.sh and its empty-file failure mode."
HOLISTIC = "The new input is optional, so existing callers keep their behavior."
NAMES = ["scripts/run.sh", "docs/usage.md"]


def review(verdict="APPROVE", raw=None, **fields):
    """Return review text stating `verdict`, with a review-data block."""
    payload = {
        "schema_version": "1.1",
        "verdict": "CLEAN",
        "findings": [],
        "detailed_assessment": DETAILED,
        "holistic_assessment": HOLISTIC,
        **fields,
    }
    block = json.dumps(payload, indent=2) if raw is None else raw
    return f"## Findings\n\nNone.\n\n### Verdict\n\n{verdict}\n\n<!-- review-data:\n{block}\n-->\n"


def test_supported_clean_review_passes():
    assert cos.refusal(review(), NAMES, False) == ""


@pytest.mark.parametrize("text", ["", "I'll review this PR by examining the diff."])
def test_text_with_no_verdict_is_refused(text):
    assert cos.refusal(text, NAMES, False) == "it states no verdict"


@pytest.mark.parametrize("text", ["VERDICT: CLEAN", "### Verdict\n\nAPPROVE\n"])
def test_bare_clean_is_refused(text):
    assert cos.refusal(text, NAMES, False)


def test_unreadable_payload_is_refused_when_clean():
    reason = cos.refusal(review(raw='{"verdict": "CLEAN",'), NAMES, False)
    assert "no readable review-data block" in reason


@pytest.mark.parametrize(
    "extra",
    [
        "<!-- review-data:\n{oops\n-->\n",
        '<!-- review-data:\n{"verdict": "CLEAN"}\n',
        "<!-- review-data:\n" + "[" * 100000 + "\n",
        '<!-- review-data:\n{"note": "no verdict here"}\n-->\n',
    ],
)
def test_every_payload_must_be_readable(extra):
    for text in (review() + extra, extra + review()):
        assert "no readable review-data block" in cos.refusal(text, NAMES, False)


@pytest.mark.parametrize("marker", ["<!-- review-data :", "\u00a0<!--review-data:"])
def test_a_marker_the_gate_reads_is_a_payload(marker):
    text = review(detailed_assessment="").replace("<!-- review-data:", marker)
    text = text.replace("APPROVE", "Request changes: none")
    assert "is empty" in cos.refusal(text, NAMES, False)


def test_every_payload_must_be_supported():
    empty = review(detailed_assessment="")
    for text in (empty + review(), empty + "```text\n" + review() + "```\n"):
        assert "is empty" in cos.refusal(text, NAMES, False)


def test_a_marker_quoted_mid_line_is_not_a_payload():
    text = review() + "\nThe parser reads `<!-- review-data:` markers.\n"
    assert cos.refusal(text, NAMES, False) == ""


@pytest.mark.parametrize("verdict", ["APPROVE", "READY_FOR_MERGE", "LGTM", "Clean."])
def test_any_verdict_that_is_not_a_change_request_needs_support(verdict):
    text = review(verdict=verdict, detailed_assessment="")
    text = text.replace('"verdict": "CLEAN"', f'"verdict": "{verdict}"')
    assert "is empty" in cos.refusal(text, NAMES, False)


def test_no_changes_requested_is_not_a_change_request():
    text = "### Verdict\n\nNo changes requested.\n"
    assert "no readable review-data block" in cos.refusal(text, NAMES, False)


@pytest.mark.parametrize(
    "fields, reason",
    [
        ({"detailed_assessment": ""}, "detailed_assessment is empty"),
        ({"holistic_assessment": None}, "holistic_assessment is empty"),
        ({"holistic_assessment": 7}, "holistic_assessment is empty"),
        ({"detailed_assessment": "run.sh ok ok ok ok ok ok"}, "fewer than 6"),
        ({"detailed_assessment": cos.EXAMPLE_ASSESSMENTS[0]}, "repeats the prompt's"),
        ({"holistic_assessment": cos.EXAMPLE_ASSESSMENTS[1].upper()}, "repeats the"),
        ({"holistic_assessment": DETAILED}, "the same text"),
    ],
)
def test_unsupported_assessments_are_refused(fields, reason):
    assert reason in cos.refusal(review(**fields), NAMES, False)


def test_clean_on_a_truncated_diff_is_refused():
    assert "diff was cut" in cos.refusal(review(), NAMES, True)


def test_clean_that_names_no_changed_file_is_refused():
    assert "names none" in cos.refusal(review(), ["src/other.py"], False)


@pytest.mark.parametrize("longer", ["rerun.sh", "my-run.sh", "run.sh-old"])
def test_a_longer_file_name_does_not_name_a_changed_file(longer):
    assert cos.named_files(f"Traced {longer} here.", ["scripts/run.sh"]) == []
    assert cos.named_files(f"Traced {longer} and (run.sh).", ["scripts/run.sh"])


def test_the_last_stated_verdict_counts():
    first, last = "### Verdict\n\nREQUEST_CHANGES\n", "### Verdict\n\nAPPROVE\n"
    assert cos.refusal(first + last, NAMES, False)
    assert cos.refusal(last + first, NAMES, False) == ""


def test_no_names_file_skips_the_naming_test():
    assert cos.refusal(review(), [], False) == ""


@pytest.mark.parametrize(
    "text",
    [
        review("REQUEST_CHANGES", detailed_assessment=""),
        "### Verdict: REQUEST_CHANGES\n",
        "### Verdict\n\n**REQUEST_CHANGES**\n",
        "**Verdict:** REQUEST_CHANGES\n",
        "VERDICT: Changes requested\n",
        "### Final verdict\n\nNeeds more work\n",
        "## 3. Verdict\n\n[REQUEST_CHANGES]\n",
        "### Verdict\n\n\u274c Changes required\n",
        "### Verdict\n\nBlocked\n",
        "### Verdict\n\nREQUEST_CHANGES\n\n<!-- review-data:\n{oops\n-->\n",
    ],
)
def test_requested_changes_are_never_refused(text):
    text = text.replace('"verdict": "CLEAN"', '"verdict": "NOT_CLEAN"')
    assert cos.refusal(text, ["unnamed.py"], True) == ""


def test_an_arrow_inside_a_json_string_does_not_cut_the_payload():
    text = review(detailed_assessment=DETAILED + " It keeps the --> marker.")
    assert cos.refusal(text, NAMES, False) == ""


def test_main_prints_the_two_lines_the_action_reads(tmp_path):
    (tmp_path / "review.md").write_text(review(), encoding="utf-8")
    (tmp_path / "names.txt").write_text("\n".join(NAMES) + "\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, SCRIPTS / "check_opencode_support.py",
         tmp_path / "review.md", tmp_path / "names.txt", "0"],
        capture_output=True, text=True, check=True,
    )
    assert done.stdout == "refusal=\ncoverage=1 of 2\n"


def test_examples_match_the_prompt():
    """A reworded prompt example must be reworded here too."""
    workflow = SCRIPTS.parent / "opencode-code-review.yml"
    if (SCRIPTS.parent / ".restored-from-default-branch").exists():
        pytest.skip("workflows restored from the default branch")
    text = workflow.read_text(encoding="utf-8")
    shown = set(re.findall(r'"(?:detailed|holistic)_assessment": "([^"]*)"', text))
    assert shown == set(cos.EXAMPLE_ASSESSMENTS)
