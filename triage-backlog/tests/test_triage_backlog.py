#!/usr/bin/env python3
"""Regression tests for triage-backlog.py.

The load-bearing property is coverage: every input issue yields exactly one
plan row, so the summary's examined count equals the input count.  The
per-bucket cases are negative controls in the fail-fast sense -- each bucket
is shown to be reachable on a synthetic fixture, so a zero in that bucket
against the real backlog is a measurement rather than an unrun rule.
"""
import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "tb", Path(__file__).parent.parent / "triage-backlog.py"
)
tb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tb)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


FIXTURE = [
    {"number": 1, "title": "test", "labels": []},
    {"number": 2, "title": "no-foo.py blocks every push after a retraction", "labels": []},
    {"number": 3, "title": "question everything", "labels": []},
    {"number": 4, "title": "review https://example.com/some-repo", "labels": []},
    {"number": 5, "title": "should gia always be a conductor session?", "labels": []},
    {"number": 6, "title": "check-thing.py reports a breach but never an approach", "labels": []},
    {"number": 7, "title": "run oppo", "labels": []},
    {"number": 8, "title": "run oppo", "labels": [{"name": "enhancement"}]},
    {"number": 9, "title": "sync-nlb-checker.py runs the sync on --help", "labels": ["bug"]},
    {"number": 10, "title": "Revisit adding a project .mcp.json", "labels": ["low-priority"]},
    {"number": 11, "title": "already triaged item", "labels": ["P2"]},
    {"number": 12, "title": "Fix bug", "labels": []},
    {"number": 13, "title": "no sacred cows", "labels": []},
    {"number": 14, "title": "ping", "labels": ["P1"]},
    {"number": 15, "title": "Fix bug", "labels": ["P3"]},
]

plan = tb.classify(FIXTURE, {})
by = {r["number"]: r for r in plan}

check("one row per input issue", len(plan) == len(FIXTURE))
check("junk title is not-planned", by[1]["disposition"] == "not-planned")
check("severe phrase is P1", by[2]["disposition"] == "P1")
check("bare aphorism is P3", by[3]["disposition"] == "P3")
check("reading assignment URL is P3", by[4]["disposition"] == "P3")
check("question is P3", by[5]["disposition"] == "P3")
check("ordinary defect defaults to P2", by[6]["disposition"] == "P2")
check("older of two same-title issues keeps its disposition", by[7]["disposition"] == "P3")
check("newer same-title issue is duplicate of the older", by[8]["disposition"] == "duplicate" and by[8]["duplicate_of"] == 7)
check("bug label without severe phrase is P2", by[9]["disposition"] == "P2")
check("low-priority label is P3", by[10]["disposition"] == "P3")
check("existing priority label is kept", by[11]["disposition"] == "P2" and "already" in by[11]["reason"])
check("short title with an action verb is P2", by[12]["disposition"] == "P2")
check("short title with no action verb is P3", by[13]["disposition"] == "P3")
check("junk title with an existing priority label keeps the label", by[14]["disposition"] == "P1")

plan2 = tb.classify(FIXTURE, {3: "P1", 8: "P3"})
by2 = {r["number"]: r for r in plan2}
check("override replaces heuristic", by2[3]["disposition"] == "P1")
check("override clears duplicate marking", by2[8]["disposition"] == "P3" and by2[8]["duplicate_of"] is None)

# --apply --dry-run: every non-skipped row yields exactly one gh call, and a
# row already carrying its label yields none.
import contextlib
import io

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    calls = tb.apply_plan(plan, None, dry_run=True)
fixture_closes = sum(1 for r in plan if r["disposition"] in tb.CLOSE_DISPOSITIONS)
check("dry-run counts one call for a label, two for a close, none for a row already labelled",
      calls == len(plan) - 2 + fixture_closes == buf.getvalue().count("DRY-RUN:"))
check("a labelled issue with an older title twin is still a duplicate",
      by[15]["disposition"] == "duplicate" and by[15]["labels"] == ["P3"])
check("not-planned close carries a reason comment",
      "issues/1/comments' -X POST -f 'body=Closed by the triage pass: junk title.\n\n"
      "_Posted by Claude Code (AI agent) --- not written by a human._'\n"
      "DRY-RUN: gh api 'repos/{owner}/{repo}/issues/1' -X PATCH -f state=closed -f state_reason=not_planned"
      in buf.getvalue())

check("every closing comment, duplicates included, ends with the authorship line",
      buf.getvalue().count(f"\n\n{tb.AUTHORSHIP}'\n") == fixture_closes
      and "body=Duplicate of #7.\n\n_Posted" in buf.getvalue())

# --labels-only: the close rows are skipped, neither closed nor labelled, and
# every label row still runs.
buf_lo = io.StringIO()
with contextlib.redirect_stdout(buf_lo):
    calls_lo = tb.apply_plan(plan, None, dry_run=True, labels_only=True)
closes = sum(1 for r in plan if r["disposition"] in tb.CLOSE_DISPOSITIONS)
check("the fixture holds both kinds of close row", closes == 3)
check("labels-only drops exactly the close rows", calls_lo == calls - 2 * closes)
check("labels-only issues no close command", "state=closed" not in buf_lo.getvalue())
close_numbers = [r["number"] for r in plan if r["disposition"] in tb.CLOSE_DISPOSITIONS]
lo_lines = buf_lo.getvalue().splitlines()
check("labels-only issues no command for a close row, labelled or not",
      not any(f"/issues/{n}/" in line or f"/issues/{n}'" in line
              for n in close_numbers for line in lo_lines))
check("labels-only still labels", "issues/2/labels' -X POST -f 'labels[]=P1'" in buf_lo.getvalue())

# The fetch pages through REST, drops pull requests, and names the repository.
paths = []


def fake_pages(path, *args):
    paths.append(path)
    first = [{"number": i, "title": f"t{i}"} for i in range(99)] + [{"number": 99, "pull_request": {}}]
    return first if path.endswith("page=1") else [{"number": 100, "title": "last"}]


got = tb.fetch_open_issues("o/r", api=fake_pages)
check("the fetch reads each page and drops pull requests",
      len(got) == 100 and got[-1]["number"] == 100 and len(paths) == 2 and paths[0].startswith("repos/o/r/issues?"))
try:
    tb.fetch_open_issues("o/r", limit=100, api=fake_pages)
    check("a fetch past its limit is refused", False)
except tb.TruncatedFetch:
    check("a fetch past its limit is refused", True)

done = []
tb.apply_plan([{"number": 7, "disposition": "P1", "labels": ["P2", "bug"], "reason": "", "duplicate_of": None}],
              "o/r", dry_run=False, api=lambda *a: done.append(a))
check("a relabel adds the new priority and removes the old one",
      done == [("repos/o/r/issues/7/labels", "-X", "POST", "-f", "labels[]=P1"),
               ("repos/o/r/issues/7/labels/P2", "-X", "DELETE")])

check("ceiling report over",
      tb.ceiling_report(889, 600)
      == "open issues at the start of this run: 889, over the ceiling of 600 by 289")
check("ceiling report at the ceiling is within it",
      tb.ceiling_report(600, 600)
      == "open issues at the start of this run: 600, within the ceiling of 600")
check("a ceiling of zero is over as soon as one issue is open",
      "over the ceiling of 0 by 1" in tb.ceiling_report(1, 0))

# A fetch that fills its limit may be truncated, and must not pass as a count.
try:
    tb.check_not_truncated(1000, 1000)
    check("a fetch that fills its limit is refused", False)
except tb.TruncatedFetch:
    check("a fetch that fills its limit is refused", True)
try:
    tb.check_not_truncated(999, 1000)
    check("a fetch under its limit passes", True)
except tb.TruncatedFetch:
    check("a fetch under its limit passes", False)

# The command line: --labels-only without --apply is refused, and --ceiling
# reports on stderr without changing the exit status.
import json
import subprocess
import tempfile

SCRIPT = str(Path(__file__).parent.parent / "triage-backlog.py")
with tempfile.TemporaryDirectory() as tmp:
    fixture_path = str(Path(tmp) / "open.json")
    with open(fixture_path, "w", encoding="utf-8") as fh:
        json.dump(FIXTURE, fh)
    run = subprocess.run(
        [sys.executable, SCRIPT, "--input", fixture_path, "--labels-only"],
        capture_output=True, text=True, timeout=30,
    )
    check("--labels-only without --apply is a usage error", run.returncode == 2)
    run = subprocess.run(
        [sys.executable, SCRIPT, "--input", fixture_path, "--ceiling", "5"],
        capture_output=True, text=True, timeout=30,
    )
    saved = Path(tmp) / "rest.json"
    saved.write_text(json.dumps([{"number": 1, "title": "Fix it", "pull_request": {}}, {"number": 2, "title": "Fix x"}]))
    rest = subprocess.run([sys.executable, str(SCRIPT), "--input", str(saved), "--json"], capture_output=True, text=True)
    check("a saved REST page loses its pull requests", [row["number"] for row in json.loads(rest.stdout)] == [2])
    check("--ceiling over the bound still exits 0", run.returncode == 0)
    check("--ceiling reports the count on stderr",
          f"this run: {len(FIXTURE)}, over the ceiling of 5 by {len(FIXTURE) - 5}" in run.stderr)
    run = subprocess.run(
        [sys.executable, SCRIPT, "--input", fixture_path, "--ceiling", "-1"],
        capture_output=True, text=True, timeout=30,
    )
    check("a negative --ceiling is a usage error", run.returncode == 2)
    run = subprocess.run(
        [sys.executable, SCRIPT, "--input", fixture_path, "--limit", "0"],
        capture_output=True, text=True, timeout=30,
    )
    check("a --limit below 1 is a usage error", run.returncode == 2)
    run = subprocess.run(
        [sys.executable, SCRIPT, "--input", fixture_path,
         "--apply", "--dry-run", "--labels-only"],
        capture_output=True, text=True, timeout=30,
    )
    check("--apply --dry-run --labels-only exits 0", run.returncode == 0)
    check("it says how many closes it held back",
          "left 3 proposed closes for the attended pass" in run.stderr)
    check("and prints no close command", " close " not in run.stdout)

    run = subprocess.run([sys.executable, SCRIPT, "--input", fixture_path, "--dry-run"],
                         capture_output=True, text=True, timeout=30)
    check("--dry-run without --apply is a usage error (ai-config#5385)",
          run.returncode == 2 and "pass --apply" in run.stderr)
    run = subprocess.run([sys.executable, SCRIPT, "--input", fixture_path, "--json", "--apply", "--dry-run",
                          "--override", "3=P1"], capture_output=True, text=True, timeout=30)
    rows = {r["number"]: r for r in json.loads(run.stdout)}
    check("--json --apply --dry-run leaves only JSON on stdout",
          len(rows) == len(FIXTURE) and "DRY-RUN: gh api" in run.stderr)
    check("--override works from the command line", rows[3]["disposition"] == "P1" and rows[3]["reason"] == "override")
    for label, text in (("not JSON", "{"), ("not a list", '{"number": 1}'), ("no title", '[{"number": 1}]')):
        Path(fixture_path).write_text(text, encoding="utf-8")
        run = subprocess.run([sys.executable, SCRIPT, "--input", fixture_path],
                             capture_output=True, text=True, timeout=30)
        check(f"a saved file that is {label} gives a message, not a traceback",
              run.returncode == 2 and "cannot read --input" in run.stderr and "Traceback" not in run.stderr)

real_fetch = tb.fetch_open_issues
tb.fetch_open_issues = lambda *a, **k: tb.check_not_truncated(5, 5)
with contextlib.redirect_stderr(io.StringIO()):
    check("a truncated fetch exits 3, not a usage error's 2", tb.main([]) == tb.EXIT_INCOMPLETE == 3)
tb.fetch_open_issues = real_fetch

# A topic word alone is not a severe phrase; the defect that uses it is.
for title, want in (
    ("Write up the deadlock postmortem", "P3"),
    ("Rotate the runner credentials every year", "P2"),
    ("Document where each secret is kept", "P2"),
    ("Sift the digest without exposing the token", "P2"),
    ("Two merge guards deadlock on a stacked pull request", "P1"),
    ("The runner deadlocked overnight", "P1"),
    ("check-foo.py prints the credential to the log", "P1"),
    ("A secret is leaked by the preview job", "P1"),
):
    check(f"{want}: {title}", tb.classify_one(title, [])[0] == want)

# A label swap that stopped halfway leaves two priority labels (gha#2636).
both = [{"number": 9, "title": "Slow render", "labels": ["P2", "P3"]}]
unsettled = tb.classify(both, {})
sent = []
tb.apply_plan(unsettled, None, dry_run=False, api=lambda *call: sent.append(call))
check("two priority labels are left alone and named", sent == [] and "P2 and P3" in unsettled[0]["reason"])
tb.apply_plan(tb.classify(both, {9: "P3"}), None, dry_run=False, api=lambda *call: sent.append(call))
check("an override removes the other priority label",
      sent == [("repos/{owner}/{repo}/issues/9/labels/P2", "-X", "DELETE")])


def gh_answer(code, stderr, *args):
    """What gh_api does when gh exits with this code and message."""
    real = tb.subprocess.run
    tb.subprocess.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, "", stderr)
    try:
        with contextlib.redirect_stderr(io.StringIO()) as said:
            tb.gh_api("repos/x/y/issues/9/labels/P2", *args)
        return "done"
    except subprocess.CalledProcessError:
        return said.getvalue()
    finally:
        tb.subprocess.run = real


GONE = "gh: Label does not exist (HTTP 404)"
check("deleting a label that is gone is done", gh_answer(1, GONE, "-X", "DELETE") == "done")
check("another failed delete stops the run", gh_answer(1, "gh: (HTTP 403)", "-X", "DELETE") == "gh: (HTTP 403)")
check("a 404 on any other call stops the run", gh_answer(1, GONE, "-X", "POST") == GONE)

# `gh api` itself replaces {owner} and {repo} with the checkout's repository
# (https://cli.github.com/manual/gh_api), so the literal braces are correct.
check("with no -R, gh fills in the checkout's repository",
      tb.repo_path(None) == "repos/{owner}/{repo}" and tb.repo_path("o/r") == "repos/o/r")

check("comment count reads ints", tb.comment_count(3) == 3)
check("comment count reads lists", tb.comment_count([{}, {}]) == 2)
check("comment count reads gh totalCount objects", tb.comment_count({"totalCount": 4}) == 4)

try:
    tb.parse_override("5=P9")
    check("bad override disposition is rejected", False)
except tb.argparse.ArgumentTypeError:
    check("bad override disposition is rejected", True)

check("a valid override is parsed", tb.parse_override("5=P1") == (5, "P1")
      and tb.parse_override("7=not-planned") == (7, "not-planned"))

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
