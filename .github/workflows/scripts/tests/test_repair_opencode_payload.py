"""Tests for repair_opencode_payload.py (gha#3349)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_opencode_support as cos  # noqa: E402
import repair_opencode_payload as rop  # noqa: E402

GOOD = json.dumps(
    {
        "verdict": "CLEAN",
        "findings": [],
        "detailed_assessment": "Traced the retry loop in run.sh and its failure mode.",
        "holistic_assessment": "The new input is optional, so callers keep working.",
    },
    indent=2,
)
# The slip seen on dds#234: a comma before the closing brace.
BAD = GOOD[:-2] + ",\n}"


def review(hidden=BAD, visible=GOOD, between="\n"):
    return (
        "### Verdict\n\nAPPROVE\n\n"
        f"<!-- review-data:\n{hidden}\n-->\n{between}```json\n{visible}\n```\n"
    )


def test_a_stray_comma_is_repaired_and_the_review_passes():
    assert cos.refusal(review(), ["run.sh"], False)
    repaired = rop.repair(review())
    assert repaired == review(hidden=GOOD)
    assert cos.refusal(repaired, ["run.sh"], False) == ""


def test_every_unreadable_pair_is_repaired():
    assert rop.repair(review() + review()) == review(hidden=GOOD) * 2


@pytest.mark.parametrize(
    "text",
    [
        # Readable, so it stays as written although only its spacing differs.
        review(hidden=json.dumps(json.loads(GOOD))),
        review(between="Some words.\n\n"),
        review(between="Some words.\n-->\n\n"),
        review(visible=BAD),
        review(visible='["CLEAN"]'),
        review(visible='{"findings": []}'),
        review(visible=GOOD.replace('"CLEAN"', '"NOT_CLEAN"')),
        review(hidden="{oops,"),
        review(hidden=BAD.replace("[]", '[{"verdict": "NOT_CLEAN"}]')),
        review(
            hidden=BAD.replace('"CLEAN"', '["CLEAN"]'),
            visible=GOOD.replace('"CLEAN"', '["CLEAN"]'),
        ),
        review(hidden=BAD.replace("[]", '["run.sh deletes files"]')),
        review(hidden=BAD.replace('"verdict"', "'verdict': 'NOT_CLEAN', \"verdict\"")),
        # A mid-line close, so the closing line found later belongs to a diagram.
        f"<!-- review-data: {BAD} -->\n\nCritical: run.sh deletes files.\nA\n-->\n\n```json\n{GOOD}\n```\n",
        "<!-- review-data:\n{oops\n" + review(hidden=GOOD),
        f"<!-- review-data:\n{BAD}\n-->\n",
    ],
    ids=[
        "readable-hidden-copy",
        "words-between",
        "a-second-closing-line-before-the-fence",
        "unreadable-visible-copy",
        "visible-copy-not-an-object",
        "visible-copy-without-verdict",
        "verdicts-differ",
        "hidden-copy-states-no-verdict",
        "hidden-copy-states-two-verdicts",
        "visible-verdict-not-a-string",
        "finding-only-in-the-hidden-copy",
        "second-verdict-in-single-quotes",
        "text-after-a-mid-line-close",
        "unclosed-comment-before-a-good-one",
        "no-visible-copy",
    ],
)
def test_otherwise_nothing_changes(text):
    assert rop.repair(text) == text


def with_verdict(words):
    """A repairable review whose text gives `words` as its verdict."""
    return review().replace("APPROVE", words, 1)


@pytest.mark.parametrize("words", ["APPROVE", "**Approved.**", "COMMENT", "Clean"])
def test_an_approving_text_is_repaired(words):
    assert rop.repair(with_verdict(words)) == with_verdict(words).replace(BAD, GOOD)


@pytest.mark.parametrize(
    "words",
    [
        "Rejected",
        "Not ready",
        "Do not merge",
        "REQUEST CHANGES",
        "Needs more work",
        "APPROVE after the loop is fixed",
        "",
    ],
)
def test_a_text_that_does_not_approve_is_left_alone(words):
    text = with_verdict(words)
    assert rop.use_visible_copies(text) != text  # only the verdict stops it
    assert rop.repair(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "### Verdict\n\nRejected\n\n" + review(),
        review() + "\n### Verdict\n\nRejected\n",
        review().replace("### Verdict\n\nAPPROVE\n\n", ""),
        review(hidden=GOOD.replace('"CLEAN"', '"NOT_CLEAN"')) + review(),
        review(hidden="{oops,") + review(),
        review(
            hidden=BAD.replace('"CLEAN"', '"NOT_CLEAN"'),
            visible=GOOD.replace('"CLEAN"', '"NOT_CLEAN"'),
        ),
    ],
    ids=[
        "refusal-first",
        "refusal-last",
        "no-verdict-in-the-text",
        "another-block-asks-for-changes",
        "another-block-stays-unreadable",
        "the-block-asks-for-changes",
    ],
)
def test_one_verdict_that_does_not_approve_stops_every_repair(text):
    assert rop.use_visible_copies(text) != text
    assert rop.repair(text) == text


def test_main_rewrites_the_file(tmp_path):
    path = tmp_path / "review.md"
    path.write_text(review(), encoding="utf-8")
    subprocess.run(
        [sys.executable, str(SCRIPTS / "repair_opencode_payload.py"), str(path)],
        check=True,
    )
    assert path.read_text(encoding="utf-8") == review(hidden=GOOD)
