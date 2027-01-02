import datetime
import http.client
import io
import json
import os
import re
import sys
import urllib.error

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import annotation_gate as g  # noqa: E402

DEFAULT = [
    r"The ubuntu-latest label will migrate to",
    r"Node\.js \d+ is deprecated\. The following actions target Node",
    r"^Canceling since a higher priority waiting request for",
    r"^The operation was canceled\.$",
    r"^The run was canceled by @[A-Za-z0-9-]+(\[bot\])?\.$",
    r"not posting a stale review",
    r"^PR edits workflow files; restored",
    r"^Claude review verdict is not clean \(verdict: .+\)\.$",
    r"^Skipping element-level diff highlighting: \d+ old / \d+ new candidate elements exceed the \d+-element cap",
    r"^Attempt 1 produced a stub review or short-circuited; the retry recovered cleanly\.$",
    r"^Claude review produced no execution output \(action exited non-zero or short-circuited",
    r"^Action failed with error: Failed to install Claude Code after \d+ attempts",
    r"^No files were found with the provided path: .*claude-execution-output\.json",
    r"^execution_file output not set; falling back to",
    r"^https?://\S+: Network error: SSL certificate not trusted\b.*the link is unverified, not known dead",
    r"^(\[\d{3}\] )?https?://\S+: .* \((host did not answer,|host is down, its home page is a 404 too,|the host sent a wrong or expired certificate,|server error) on a (line|link) this change does not add; not failing the check\)$",
    r"^wait-runner-capacity: still short after \d+ minutes",
    r"^prune-runner-workdir: measured .+ GB free, under \d+ GB",
    r"^fetch-pack: (invalid index-pack output|unexpected disconnect while reading sideband packet)",
    r"^early EOF$",
    r"^\d+ bytes of body are still expected$",
    r"^RPC failed; curl \d+\b",
    r"^the remote end hung up unexpectedly$",
    r"^running the steps on the runner: the cluster job did not run normally$",
    r"^Failed to restore: Aborting cache download as the download time exceeded the timeout\.$",
    r"^Timed out waiting for analysis to finish processing\. Continuing\.$",
    r"^equation-render crawl skipped on a self-hosted runner \(gha#2108\)$",
    r'^CCR setting for "[A-Za-z0-9_]+" does not exist and will be ignored\.',
    r"^Cache save failed\.$",
    r"^SUBMODULES_TOKEN is empty; cloning submodules anonymously \(works for public submodules; a private one will fail at checkout\)\.$",
    r"^(accessibility|slide-overflow) check skipped on a self-hosted runner \(gha#2108\)$",
    r"^PR #\d+ (is closed or merged|edits workflow files|targets base .+); skipping review dispatch\b",
    r"^PR #\d+ is from a fork \(.+\); dispatching\b",
    r"^Due to capacity constraints, jobs targeting macOS \S+ runners may experience longer queue times\.$",
]


def ann(level, message):
    return ("job", {"annotation_level": level, "message": message})


def test_unallowed_warning_is_a_violation():
    bad = g.find_violations([ann("warning", "'bias' is a defined term")], set(g.LEVELS_ALL), DEFAULT)
    assert len(bad) == 1


def test_unallowed_notice_is_a_violation():
    assert g.find_violations([ann("notice", "Running dry-run mode")], set(g.LEVELS_ALL), DEFAULT)


def test_runner_migration_notice_is_allowed():
    msg = "The ubuntu-latest label will migrate to Ubuntu 26 beginning October 19, 2026."
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_node_deprecation_is_allowed():
    msg = "Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced"
    assert not g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_superseded_review_cancellation_is_allowed():
    msg = "Canceling since a higher priority waiting request for claude-review-348 exists"
    assert not g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_stale_review_skip_is_allowed():
    msg = "PR head moved (aaa -> bbb); not posting a stale review."
    assert not g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_workflow_edit_restore_notice_is_allowed():
    msg = (
        "PR edits workflow files; restored .github/workflows/ from the default branch and passing "
        "github_token so the review can run without executing PR-head workflow YAML (gha#598)."
    )
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_workflow_edit_restore_pattern_is_anchored_to_the_message_start():
    msg = "Warning: PR edits workflow files; restored something else"
    assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_diff_highlight_cap_notice_is_allowed():
    msg = "Skipping element-level diff highlighting: 581 old / 603 new candidate elements exceed the 500-element cap"
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_cancellation_pattern_is_anchored_to_the_message_start():
    msg = "Warning: Canceling since a higher priority waiting request for x was ignored"
    assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_allow_match_is_case_insensitive_search():
    assert not g.find_violations([ann("warning", "Skipping the X check")], set(g.LEVELS_ALL), ["skipping the"])


def test_level_not_enforced_is_ignored():
    assert not g.find_violations([ann("notice", "anything")], {"warning", "failure"}, [])


def test_failure_level_counts():
    assert g.find_violations([ann("failure", "Process completed with exit code 1.")], set(g.LEVELS_ALL), DEFAULT)


def test_parse_levels_rejects_unknown():
    with pytest.raises(ValueError):
        g.parse_levels("warning,error")


def test_parse_levels_rejects_empty():
    with pytest.raises(ValueError):
        g.parse_levels("")


def test_split_lines_drops_blanks():
    assert g.split_lines("a\n\n  b \n") == ["a", "b"]


def test_gate_job_found_through_reusable_workflow_name():
    assert g.is_gate_job("anything / annotation-gate", "annotation-gate", "")


def test_other_job_is_not_the_gate():
    assert not g.is_gate_job("check / check-term-links", "annotation-gate", "")


def test_prefix_still_skips_extra_job():
    assert g.is_gate_job("deploy / build", "", "deploy")


def test_exit_code_annotation_allowed_by_default():
    default = [r"^Process completed with exit code \d+"]
    assert not g.find_violations([ann("failure", "Process completed with exit code 1.")], set(g.LEVELS_ALL), default)


def run_main(monkeypatch, env, annotations):
    posted = []
    for key in ("GATE_RUN_ID", "GATE_RUN_ATTEMPT", "GATE_HEAD_SHA", "GITHUB_JOB", "GATE_ALLOW", "GATE_DEFAULT_ALLOW", "GITHUB_EVENT_NAME"):
        monkeypatch.delenv(key, raising=False)
    for key, value in {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", **env}.items():
        monkeypatch.setenv(key, value)

    def fake_paged(url, token, key=None):
        if key == "jobs":
            return iter([{"id": 7, "name": "annotation-gate"}, {"id": 8, "name": "build"}])
        return iter(annotations)

    monkeypatch.setattr(g, "paged", fake_paged)
    monkeypatch.setattr(g, "post_check_run", lambda *args: posted.append(args))
    return g.main(), posted


def test_run_mode_gates_the_named_run_and_posts_a_check_run(monkeypatch):
    code, posted = run_main(
        monkeypatch,
        {"GATE_RUN_ID": "99", "GATE_HEAD_SHA": "abc", "GITHUB_JOB": "annotation-gate"},
        [ann("warning", "something odd")[1]],
    )
    assert code == 1
    assert len(posted) == 1 and posted[0][3] == "abc" and posted[0][4] is False


def test_run_mode_does_not_skip_a_job_named_like_the_gate(monkeypatch, capsys):
    code, posted = run_main(
        monkeypatch,
        {"GATE_RUN_ID": "99", "GATE_HEAD_SHA": "abc", "GITHUB_JOB": "annotation-gate"},
        [ann("warning", "something odd")[1]],
    )
    assert code == 1
    assert "2 job" in capsys.readouterr().out


def test_run_mode_clean_run_posts_success(monkeypatch):
    code, posted = run_main(monkeypatch, {"GATE_RUN_ID": "99", "GATE_HEAD_SHA": "abc"}, [])
    assert code == 0 and posted[0][4] is True


def test_current_run_mode_posts_nothing(monkeypatch):
    code, posted = run_main(monkeypatch, {"GITHUB_JOB": "annotation-gate"}, [])
    assert code == 0 and posted == []


def test_superseded_job_cancellation_is_allowed():
    assert not g.find_violations([ann("failure", "The operation was canceled.")], set(g.LEVELS_ALL), DEFAULT)


def test_manual_run_cancellation_is_allowed():
    # Seen on lds run 39475711425, after `gh run cancel` (gha#1144).
    for user in ("d-morrison", "github-actions[bot]"):
        msg = f"The run was canceled by @{user}."
        assert not g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_manual_cancellation_pattern_is_anchored_and_in_action_yml():
    for msg in (
        "Error: The run was canceled by @d-morrison.",
        "The run was canceled by @d-morrison. Then the build failed.",
        "The run was canceled by @two words.",
    ):
        assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)
    text = open(os.path.join(os.path.dirname(__file__), "..", "action.yml")).read()
    assert r"^The run was canceled by @[A-Za-z0-9-]+(\[bot\])?\.$" in text


def test_non_clean_review_verdict_is_allowed():
    for verdict in ("needs-more-work", "not-ready", "unknown"):
        msg = f"Claude review verdict is not clean (verdict: {verdict})."
        assert not g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_non_clean_review_verdict_pattern_is_anchored():
    for msg in (
        "Error: Claude review verdict is not clean (verdict: needs-more-work).",
        "Claude review verdict is not clean (verdict: needs-more-work). Extra text",
    ):
        assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_recovered_review_attempt_annotations_are_allowed():
    for level, msg in (
        ("notice", "Attempt 1 produced a stub review or short-circuited; the retry recovered cleanly."),
        ("failure", "Claude review produced no execution output (action exited non-zero or short-circuited; gha#368, gha#906) - check the log."),
        ("failure", "Action failed with error: Failed to install Claude Code after 3 attempts: Error: Install failed with exit code 127"),
        ("warning", "No files were found with the provided path: /tmp/gha-work/x/_temp/claude-execution-output.json. No artifacts will be uploaded."),
        ("warning", "execution_file output not set; falling back to /tmp/gha-work/x/_temp/claude-execution-output.json"),
    ):
        assert not g.find_violations([ann(level, msg)], set(g.LEVELS_ALL), DEFAULT)


def test_recovered_review_patterns_are_anchored():
    msg = "Error: Action failed with error: Failed to install Claude Code after 3 attempts"
    assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


RUNNER_HOOK_NOTICES = (
    "wait-runner-capacity: still short after 4 minutes (5 GB available, load 5.24 on 16 cores, 0 blocked on I/O, "
    "3 running jobs with limit 3); running the job anyway.",
    "prune-runner-workdir: measured /tmp/gha-work/r1 on /dev/sda2 mounted on /var: 3 GB free, under 10 GB, after "
    "removing every other checkout; the next jobs will re-clone them. Work folder: 1 GB; this job's checkout: 1 GB.",
)


def test_runner_hook_notices_are_allowed_without_a_caller_pattern():
    for msg in RUNNER_HOOK_NOTICES:
        assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_runner_hook_patterns_are_anchored_and_leave_other_text_gated():
    for msg in (
        "Error: wait-runner-capacity: still short after 4 minutes",
        "wait-runner-capacity: --max-workers is not a number; ignoring the limit",
        "see prune-runner-workdir: measured /x: 3 GB free, under 10 GB",
    ):
        assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_action_default_allow_lists_the_runner_hook_and_git_transport_patterns():
    text = open(os.path.join(os.path.dirname(__file__), "..", "action.yml")).read()
    for pattern in DEFAULT[-8:]:
        assert pattern in text


def test_condor_batch_cluster_fallback_notice_is_allowed():
    # condor-batch reran the steps on the runner; a failing step fails the job.
    msg = "running the steps on the runner: the cluster job did not run normally"
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_condor_batch_runner_notices_stay_gated():
    for msg in (
        "running the steps on the runner: no cluster key on this runner",
        "running the steps on the runner: the cluster job did not run normally; extra",
        "Error: running the steps on the runner: the cluster job did not run normally",
    ):
        assert g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_action_default_allow_matches_the_test_mirror():
    # Every pattern this file mirrors must be in the action's default list.
    text = open(os.path.join(os.path.dirname(__file__), "..", "action.yml")).read()
    for pattern in DEFAULT:
        assert "\n      " + pattern + "\n" in text, pattern


def test_macos_runner_capacity_notice_is_allowed():
    # GitHub adds it to every job on a hosted macOS runner (gha#2695).
    msg = "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_macos_runner_capacity_pattern_leaves_other_text_gated():
    for msg in (
        "Error: Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times.",
        "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times. The job failed.",
    ):
        assert g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_codeql_cache_download_timeout_is_allowed():
    # CodeQL's default setup warns when its cache download times out, then
    # analyzes without the cache; its run cannot be re-run (gha#2167).
    msg = "Failed to restore: Aborting cache download as the download time exceeded the timeout."
    assert not g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_cache_save_failure_is_allowed():
    # Two jobs of one preview build saved the same R package cache at once, and
    # actions/cache warned in the slower one (gha#3406, seen on
    # Morrison-Lab/itds#367). The save is the job's last use of the cache.
    msg = "Cache save failed."
    assert not g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_cache_messages_stay_gated():
    for msg in (
        "Cache save failed. The render used stale results",
        "Error: Cache save failed.",
        "Cache restore failed.",
    ):
        assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_codeql_processing_timeout_is_allowed():
    # CodeQL's default setup warns when GitHub has not finished processing an
    # uploaded analysis; the upload succeeded and the CodeQL check reports any
    # alert on its own (gha#2284, seen on Morrison-Lab/psw#740).
    msg = "Timed out waiting for analysis to finish processing. Continuing."
    assert not g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_codeql_processing_messages_stay_gated():
    for msg in (
        "Timed out waiting for analysis to finish processing.",
        "Error: Timed out waiting for analysis to finish processing. Continuing.",
        "Timed out waiting for analysis to finish processing. Continuing. Upload failed",
    ):
        assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_equation_render_crawl_skip_notice_is_allowed():
    # check-equation-renders skips its crawl on a self-hosted runner, where CI
    # rendering is banned (gha#2108); the skip is policy, not a defect.
    # Since gha#2108 part 2 the @v3 action checks with its static engine there
    # instead, but callers pinned at @v2 still emit this exact notice, so the
    # allowance stays until no caller pins @v2. The string is frozen on
    # purpose: it is the one the @v2 action emits, and @v2 no longer changes.
    msg = "equation-render crawl skipped on a self-hosted runner (gha#2108)"
    assert not g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_equation_render_notices_stay_gated():
    for msg in (
        "equation-render crawl skipped on a self-hosted runner (gha#2108); 3 errors",
        "Error: equation-render crawl skipped on a self-hosted runner (gha#2108)",
    ):
        assert g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_copilot_unknown_ccr_setting_warning_is_allowed():
    # GitHub's copilot-pull-request-reviewer check warns about review settings
    # its service does not know; no repository file sets them (gha#2258,
    # seen on Morrison-Lab/mcs#217).
    for key in ("ProgressiveRecencySuppression", "EnableRestrictedResultPublication", "ClassifyAllSeveritiesForRecency"):
        msg = (
            f'CCR setting for "{key}" does not exist and will be ignored. '
            "Valid keys are: maxPromptTokens, splitLinesMaxGap, contextLines"
        )
        assert not g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_ccr_messages_stay_gated():
    for msg in (
        'CCR setting for "maxPromptTokens" is invalid',
        'Error: CCR setting for "X" does not exist and will be ignored.',
        'CCR setting for "a b" does not exist and will be ignored.',
    ):
        assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_other_cache_restore_failures_stay_gated():
    for msg in (
        "Failed to restore: Cache service responded with 503",
        "Failed to restore: Aborting cache download as the download time exceeded the timeout. Extra",
        "Error: Failed to restore: Aborting cache download as the download time exceeded the timeout.",
    ):
        assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_condor_batch_fallback_notice_matches_the_action_text():
    action = os.path.join(os.path.dirname(__file__), "..", "..", ".github", "actions", "condor-batch", "action.yml")
    text = open(action).read()
    assert 'echo "::notice::running the steps on the runner: $1"' in text
    assert 'run_local "the cluster job did not run normally"' in text


# The failure annotations of a checkout fetch that actions/checkout retried
# (lds#2131, gha#1731); the job passed, so they are not about the commit.
GIT_TRANSPORT_ERRORS = (
    "fetch-pack: invalid index-pack output",
    "early EOF",
    "10 bytes of body are still expected",
    "RPC failed; curl 55 Send failure: Broken pipe",
    "fetch-pack: unexpected disconnect while reading sideband packet",
    "the remote end hung up unexpectedly",
)


def test_git_transport_errors_of_a_retried_fetch_are_allowed():
    for msg in GIT_TRANSPORT_ERRORS:
        assert not g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_git_transport_patterns_are_anchored_and_leave_other_text_gated():
    for msg in (
        "Error: early EOF while parsing the lockfile",
        "fatal: repository 'https://github.com/x/y/' not found",
        "RPC failed; HTTP 403 curl 22 The requested URL returned error: 403",
        "see: the remote end hung up unexpectedly",
    ):
        assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def run(wid, event, number, status="completed", name=None, rid=None):
    return {
        "id": rid or number,
        "workflow_id": wid,
        "event": event,
        "run_number": number,
        "run_attempt": 1,
        "status": status,
        "name": name or f"wf{wid}",
    }


def test_latest_runs_keeps_the_newest_completed_run_per_workflow_and_event():
    runs = [run(1, "push", 4), run(1, "push", 5), run(1, "pull_request", 2), run(2, "push", 1)]
    picked = g.latest_runs(runs, "Annotation gate")
    assert sorted((r["workflow_id"], r["event"], r["run_number"]) for r in picked) == [
        (1, "pull_request", 2),
        (1, "push", 5),
        (2, "push", 1),
    ]


def test_latest_runs_leaves_out_unfinished_runs_and_the_callers_own_workflow():
    runs = [run(1, "push", 3, status="in_progress"), run(2, "push", 1, name="Annotation gate"), run(3, "push", 1)]
    assert [r["workflow_id"] for r in g.latest_runs(runs, "Annotation gate")] == [3]


def test_a_newer_unfinished_run_does_not_hide_an_older_finished_one():
    runs = [run(1, "push", 4), run(1, "push", 5, status="in_progress")]
    assert [r["run_number"] for r in g.latest_runs(runs, "")] == [4]


def test_unfinished_runs_lists_queued_and_in_progress_runs_but_not_the_gates_own():
    runs = [run(1, "push", 1, status="queued"), run(2, "push", 1, status="in_progress"), run(3, "push", 1), run(4, "push", 1, status="in_progress", name="Annotation gate")]
    assert sorted(r["workflow_id"] for r in g.unfinished_runs(runs, "Annotation gate")) == [1, 2]


def check_run(job, count, names):
    """A check run as the commit listing returns it; names maps job id -> (run id, name[, start])."""
    c = {"id": job, "output": {"annotations_count": count}}
    if job in names:
        run_id, name, *start = names[job]
        c.update(name=name, started_at=start[0] if start else None, details_url=f"https://github.com/o/r/actions/runs/{run_id}/job/{job}")
    return c


def commit_mode(monkeypatch, runs, jobs_by_run, annotations_by_job, counts, extra_env=None, names=None, attempts=None):
    names = names or {}
    attempts = attempts or {}
    monkeypatch.setattr(g, "api", lambda url, token: {"run_attempt": attempts.get(int(url.rsplit("/", 1)[1]))})
    posted, fetched = [], []
    commit_mode.seen_attempts = []
    for key in ("GATE_RUN_ID", "GATE_RUN_ATTEMPT", "GITHUB_JOB", "GATE_ALLOW", "GATE_DEFAULT_ALLOW", "GITHUB_EVENT_NAME"):
        monkeypatch.delenv(key, raising=False)
    env = {
        "GITHUB_TOKEN": "t",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "1",
        "GITHUB_WORKFLOW": "Annotation gate",
        "GATE_ALL_RUNS": "true",
        "GATE_HEAD_SHA": "abc",
    }
    for key, value in {**env, **(extra_env or {})}.items():
        monkeypatch.setenv(key, value)

    def fake_paged(url, token, key=None):
        if key == "workflow_runs":
            return iter(runs)
        if key == "check_runs":
            return iter([check_run(job, n, names) for job, n in counts.items()])
        if key == "jobs":
            run_id = int(url.split("/runs/")[1].split("/")[0])
            commit_mode.seen_attempts.append((run_id, int(url.split("/attempts/")[1].split("/")[0])))
            return iter(jobs_by_run[run_id])
        job = int(url.split("/check-runs/")[1].split("/")[0])
        fetched.append(job)
        return iter(annotations_by_job[job])

    monkeypatch.setattr(g, "paged", fake_paged)
    monkeypatch.setattr(g, "post_check_run", lambda *args: posted.append(args))
    return g.main(), posted, fetched


def test_commit_mode_gates_every_workflow_and_posts_one_check_run(monkeypatch):
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, rid=20)]
    jobs = {10: [{"id": 100, "name": "a"}], 20: [{"id": 200, "name": "b"}]}
    bad = {"annotation_level": "warning", "message": "odd"}
    code, posted, fetched = commit_mode(monkeypatch, runs, jobs, {100: [], 200: [bad]}, {100: 0, 200: 1})
    assert code == 1
    assert len(posted) == 1 and posted[0][3] == "abc" and posted[0][4] is False
    assert fetched == [200]


def test_commit_mode_clean_commit_posts_success_and_skips_zero_annotation_jobs(monkeypatch):
    runs = [run(1, "push", 1, rid=10)]
    code, posted, fetched = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and posted[0][4] is True and fetched == []


def test_commit_mode_fetches_a_job_the_commit_listing_does_not_cover(monkeypatch):
    runs = [run(1, "push", 1, rid=10)]
    ann_ok = {"annotation_level": "notice", "message": "x"}
    code, posted, fetched = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {100: [ann_ok]}, {})
    assert code == 1 and fetched == [100]


def test_commit_mode_skips_a_job_of_an_earlier_attempt_that_a_re_run_superseded(monkeypatch):
    # Attempt 1 failed with an annotation; its re-run (a higher job id, same name) passed.
    runs = [run(1, "pull_request", 2, rid=10)]
    old, new = {"id": 100, "name": "check / x"}, {"id": 300, "name": "check / x"}
    stale = {"annotation_level": "failure", "message": "--local can only be used inside a git repository"}
    names = {100: (10, "check / x"), 300: (10, "check / x")}
    code, posted, fetched = commit_mode(monkeypatch, runs, {10: [old, new]}, {100: [stale]}, {100: 1, 300: 0}, names=names)
    assert code == 0 and posted[0][4] is True and fetched == []


def test_commit_mode_reads_a_copied_jobs_annotations_from_the_job_it_copies(monkeypatch):
    # "b" failed and was re-run; GitHub copied "a", which passed with a warning, without it.
    runs = [run(1, "pull_request", 3, rid=10)]
    names = {100: (10, "a", "T1"), 101: (10, "b", "T1"), 200: (10, "a", "T1"), 201: (10, "b", "T2"), 300: (10, "a", "T1")}
    jobs = {10: [{"id": 300, "name": "a"}, {"id": 201, "name": "b"}]}
    odd, failed = {"annotation_level": "warning", "message": "odd"}, {"annotation_level": "failure", "message": "x"}
    counts = {100: 1, 101: 1, 200: 0, 201: 0, 300: 0}
    code, posted, fetched = commit_mode(monkeypatch, runs, jobs, {100: [odd], 101: [failed]}, counts, names=names)
    assert code == 1 and posted[0][4] is False and fetched == [100]


def test_commit_mode_keeps_a_same_named_job_of_another_workflow_run(monkeypatch):
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, rid=20)]
    bad = {"annotation_level": "warning", "message": "odd"}
    names = {100: (10, "build"), 200: (20, "build")}
    jobs = {10: [{"id": 100, "name": "build"}], 20: [{"id": 200, "name": "build"}]}
    code, posted, fetched = commit_mode(monkeypatch, runs, jobs, {100: [bad]}, {100: 1, 200: 0}, names=names)
    assert code == 1 and fetched == [100]


def test_commit_mode_without_a_head_sha_fails_fast(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "1")
    monkeypatch.setenv("GATE_ALL_RUNS", "true")
    monkeypatch.delenv("GATE_HEAD_SHA", raising=False)
    monkeypatch.delenv("GATE_RUN_ID", raising=False)
    assert g.main() == 2


def test_gate_targets_raise_the_triggering_run_to_the_attempt_the_event_reports():
    stale = dict(run(1, "pull_request", 1, rid=10), run_attempt=2)
    other = dict(run(2, "push", 1, rid=20), run_attempt=1)
    assert sorted(g.gate_targets([stale, other], "", "10", "3")) == [(10, 3), (20, 1)]


def test_gate_targets_never_lower_an_attempt_and_ignore_a_missing_trigger():
    newer = dict(run(1, "push", 1, rid=10), run_attempt=4)
    assert g.gate_targets([newer], "", "10", "3") == [(10, 4)]
    assert g.gate_targets([newer], "", "", "") == [(10, 4)]
    assert g.gate_targets([newer], "", "99", "7") == [(10, 4)]


def test_commit_mode_reads_the_events_attempt_when_the_listing_lags(monkeypatch):
    urls = []
    real = g.gate_jobs

    def spy(base, repo, token, run_id, attempt, *rest):
        urls.append((run_id, attempt))
        return real(base, repo, token, run_id, attempt, *rest)

    monkeypatch.setattr(g, "gate_jobs", spy)
    runs = [dict(run(1, "pull_request", 1, rid=10), run_attempt=2)]
    events = {"GATE_RUN_ID": "10", "GATE_RUN_ATTEMPT": "3"}
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0}, events)
    assert code == 0 and urls == [(10, 3)] and posted[0][4] is True


def test_defer_while_running_posts_nothing_when_another_run_is_unfinished(monkeypatch):
    monkeypatch.setenv("GATE_DEFER_WHILE_RUNNING", "true")
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, status="in_progress", rid=20)]
    code, posted, fetched = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and posted == [] and fetched == []


def test_a_deferred_gate_names_the_runs_it_waits_on_in_the_summary(monkeypatch, tmp_path, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GATE_DEFER_WHILE_RUNNING", "true")
    queued = dict(run(2, "pull_request", 1, status="queued", name="Quarto Preview Build", rid=20))
    queued["created_at"] = "2026-11-20T07:38:00Z"
    queued["html_url"] = "https://github.com/o/r/actions/runs/20"
    runs = [run(1, "push", 1, rid=10), queued]
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and posted == []
    text = summary.read_text()
    assert "Quarto Preview Build: queued for " in text and "actions/runs/20" in text
    notice = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("::notice")]
    assert len(notice) == 1 and "Quarto Preview Build: queued for " in notice[0]


def test_a_deferral_notice_escapes_run_names(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    g.report_deferral("abcdef0123", [{"name": "50% done\n::error::x", "status": "queued"}])
    notice = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("::notice")]
    assert notice == ["::notice title=Annotation gate deferred::abcdef0 waits on: 50%25 done ::error::x: queued"]


def test_command_data_escapes_percent_and_line_breaks():
    assert g.command_data("a%b\r\nc") == "a%25b%0D%0Ac"


def test_waiting_lines_keep_a_run_name_on_one_line():
    now = g.datetime.datetime(2026, 11, 20, tzinfo=g.datetime.timezone.utc)
    r = {"name": "build\n## injected\r\nx", "status": "queued", "html_url": "https://e/1\n- y"}
    assert g.waiting_lines([r], now) == ["build ## injected x: queued (https://e/1 - y)"]


def test_waiting_lines_count_minutes_since_creation():
    now = g.datetime.datetime(2026, 11, 20, 8, 22, tzinfo=g.datetime.timezone.utc)
    r = {"name": "build", "status": "queued", "created_at": "2026-11-20T07:38:00Z"}
    assert g.waiting_lines([r], now) == ["build: queued for 44 min"]
    assert g.waiting_lines([{"name": "x", "status": "in_progress"}], now) == ["x: in_progress"]


def test_defer_while_running_still_gates_when_every_run_has_finished(monkeypatch):
    monkeypatch.setenv("GATE_DEFER_WHILE_RUNNING", "true")
    runs = [run(1, "push", 1, rid=10)]
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and posted[0][4] is True


def test_a_manual_dispatch_never_defers_and_posts_the_check_run(monkeypatch):
    monkeypatch.setenv("GATE_DEFER_WHILE_RUNNING", "true")
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, status="in_progress", rid=20)]
    env = {"GITHUB_EVENT_NAME": "workflow_dispatch"}
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0}, env)
    assert code == 0 and len(posted) == 1


def test_without_defer_an_unfinished_run_does_not_stop_the_gate(monkeypatch):
    monkeypatch.delenv("GATE_DEFER_WHILE_RUNNING", raising=False)
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, status="in_progress", rid=20)]
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and len(posted) == 1


DEMOTED = (
    "https://web.stanford.edu/class/stats300a/: Network error: SSL certificate not trusted."
    " Use --insecure if site is trusted (the host's certificate is not trusted,"
    " so the link is unverified, not known dead; not failing the check)"
)


def test_demoted_untrusted_certificate_warning_is_allowed():
    assert not g.find_violations([ann("warning", DEMOTED)], set(g.LEVELS_ALL), DEFAULT)


def test_undemoted_certificate_error_is_still_a_violation():
    msg = DEMOTED.split(" (the host")[0]
    assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


HOST_DOWN = (
    "https://web.stanford.edu/class/cs109/: Network error: Connection failed. Check network"
    " connectivity and firewall settings (error sending request for url"
    " (https://web.stanford.edu/class/cs109/)) (host did not answer, on a line this change"
    " does not add; not failing the check)"
)
SERVER_ERROR = (
    "[503] https://example.org/a: Service Unavailable"
    " (server error on a link this change does not add; not failing the check)"
)


def test_demoted_unreachable_host_warning_is_allowed():
    """gha#2121 demotes it to a warning; the gate must not fail on it again."""
    assert not g.find_violations([ann("warning", HOST_DOWN)], set(g.LEVELS_ALL), DEFAULT)


def test_demoted_server_error_warning_is_allowed():
    assert not g.find_violations([ann("warning", SERVER_ERROR)], set(g.LEVELS_ALL), DEFAULT)


def test_demoted_404_from_a_site_that_is_down_is_allowed():
    """gha#3201 demotes it to a warning when the host's home page is a 404 too."""
    dead = "[404] https://example.org/a: Rejected status code: 404 Not Found"
    demoted = (dead + " (host is down, its home page is a 404 too, on a link this change"
               " does not add; not failing the check)")
    assert not g.find_violations([ann("warning", demoted)], set(g.LEVELS_ALL), DEFAULT)
    assert g.find_violations([ann("failure", dead)], set(g.LEVELS_ALL), DEFAULT)


def test_demoted_bad_certificate_warning_is_allowed():
    """gha#3460 demotes it off the diff; on an added link it stays a failure."""
    bad = ("https://example.org/a: Network error: SSL certificate error. Check certificate"
           " validity (error sending request for url (https://example.org/a))")
    demoted = (bad + " (the host sent a wrong or expired certificate, on a link this change"
               " does not add; not failing the check)")
    assert not g.find_violations([ann("warning", demoted)], set(g.LEVELS_ALL), DEFAULT)
    assert g.find_violations([ann("failure", bad)], set(g.LEVELS_ALL), DEFAULT)


def test_unreachable_host_on_an_added_line_is_still_a_violation():
    msg = HOST_DOWN.split(" (host did not answer")[0]
    assert g.find_violations([ann("failure", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_a_suffix_quoted_mid_message_is_not_allowed():
    msg = "some step quoted (host did not answer, on a line this change does not add; not failing the check) and more"
    assert g.find_violations([ann("warning", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_commit_mode_gates_the_attempt_a_run_reports_now_not_the_listing(monkeypatch):
    """gha#1742: a listing that shows attempt 1 for a run already at attempt 2."""
    stale = dict(run(1, "pull_request", 1, rid=10), run_attempt=1)
    code, _, _ = commit_mode(monkeypatch, [stale], {10: []}, {}, {}, attempts={10: 2})
    assert code == 0 and commit_mode.seen_attempts == [(10, 2)]


def test_current_attempts_never_lowers_and_ignores_a_missing_attempt(monkeypatch):
    monkeypatch.setattr(g, "api", lambda url, token: {"run_attempt": 1} if url.endswith("/10") else {})
    assert g.current_attempts("b", "o/r", "t", [(10, 3), (20, 2)]) == [(10, 3), (20, 2)]


def backfill_mode(monkeypatch, heads, gated, runs_by_head=None, found=()):
    """Run backfill mode with open PR `heads`.

    `gated` maps each head that already has a check run to when it finished
    (a set means 2026-01-01T00:00:00Z).
    """
    gated = gated if isinstance(gated, dict) else dict.fromkeys(gated, "2026-01-01T00:00:00Z")
    runs_by_head = runs_by_head or {}
    for key in ("GATE_RUN_ID", "GATE_RUN_ATTEMPT", "GATE_HEAD_SHA", "GITHUB_JOB", "GATE_ALLOW", "GATE_DEFAULT_ALLOW", "GITHUB_EVENT_NAME"):
        monkeypatch.delenv(key, raising=False)
    for key, value in {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", "GITHUB_WORKFLOW": "Annotation gate", "GATE_BACKFILL": "true"}.items():
        monkeypatch.setenv(key, value)
    posted = []

    def fake_api(url, token):
        sha = url.split("/commits/")[1].split("/")[0]
        return {"check_runs": [{"completed_at": gated[sha]}] if sha in gated else []}

    def fake_paged(url, token, key=None):
        if "event=pull_request" in url:
            return iter([{"head_sha": sha} for sha in heads] + [{"head_sha": heads[0]}])
        if key == "workflow_runs":
            return iter(runs_by_head.get(url.split("head_sha=")[1], []))
        if key == "check_runs":
            return iter([])
        raise AssertionError(url)

    monkeypatch.setattr(g, "api", fake_api)
    monkeypatch.setattr(g, "paged", fake_paged)
    monkeypatch.setattr(g, "current_attempts", lambda base, repo, token, targets: targets)
    monkeypatch.setattr(g, "gate_jobs", lambda *args: (list(found), 1))
    monkeypatch.setattr(g, "post_check_run", lambda *args: posted.append(args))
    return g.main(), posted


def test_backfill_gates_only_the_open_heads_with_no_check_run(monkeypatch):
    runs = {"a1": [run(1, "pull_request", 1, rid=10)], "b2": [run(1, "pull_request", 1, rid=20)]}
    code, posted = backfill_mode(monkeypatch, ["a1", "b2"], {"b2"}, runs)
    assert code == 0 and [p[3] for p in posted] == ["a1"] and posted[0][4] is True


def test_backfill_posts_nothing_when_every_open_head_has_a_check_run(monkeypatch):
    code, posted = backfill_mode(monkeypatch, ["a1", "b2"], {"a1", "b2"})
    assert code == 0 and posted == []


def test_backfill_gates_again_a_head_whose_check_predates_a_finished_run(monkeypatch):
    """gha#1752: the last run finished after a gate posted a failure and its event never started a gate."""
    later = dict(run(1, "pull_request", 1, rid=10), updated_at="2026-01-01T00:05:00Z")
    code, posted = backfill_mode(monkeypatch, ["a1"], {"a1": "2026-01-01T00:01:00Z"}, {"a1": [later]})
    assert code == 0 and [p[3] for p in posted] == ["a1"] and posted[0][4] is True


def test_backfill_keeps_a_check_that_finished_after_every_run(monkeypatch):
    earlier = dict(run(1, "pull_request", 1, rid=10), updated_at="2026-01-01T00:00:30Z")
    code, posted = backfill_mode(monkeypatch, ["a1"], {"a1": "2026-01-01T00:01:00Z"}, {"a1": [earlier]})
    assert code == 0 and posted == []


def posted_body(monkeypatch, ok=False, summary="- warning in `checks`: odd"):
    """The JSON body post_check_run sends."""
    sent = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b""

    monkeypatch.setattr(g.urllib.request, "urlopen", lambda req, timeout: sent.append(req) or Response())
    g.post_check_run("https://api.example.org", "o/r", "t", "a1", ok, summary)
    return json.loads(sent[0].data)


def test_a_copy_of_a_check_run_keeps_the_time_its_gate_wrote_it(monkeypatch):
    """gha#2216: a re-run copies the red check run and dates it when the re-run finished."""
    output = posted_body(monkeypatch)["output"]
    assert output["summary"].endswith("- warning in `checks`: odd")
    written = g.gated_at({"completed_at": "2999-01-01T00:00:00Z", "output": output})
    now = datetime.datetime.now(datetime.timezone.utc)
    age = now - datetime.datetime.strptime(written, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    assert datetime.timedelta(0) <= age < datetime.timedelta(minutes=1)


def test_a_check_run_without_a_written_time_falls_back_to_completed_at():
    for output in (None, {}, {"summary": None}, {"summary": "x\nGated at 2026-01-01T00:00:00Z."}):
        assert g.gated_at({"completed_at": "2026-02-01T00:00:00Z", "output": output}) == "2026-02-01T00:00:00Z"
    assert g.gated_at({"completed_at": None, "output": {"summary": "Gated at 2026-01-01T00:00:00Z."}}) == ""


def test_a_slow_runner_clock_does_not_make_a_fresh_gate_stale(monkeypatch):
    """The gate posted 20 s after the run finished, by a clock that is 30 s slow."""
    finished = dict(run(1, "pull_request", 1, rid=10), updated_at="2026-11-28T10:00:00Z")
    gate = {"completed_at": "2026-11-28T10:00:20Z", "output": {"summary": "Gated at 2026-11-28T09:59:50Z. note"}}
    monkeypatch.setattr(g, "paged", lambda *args: iter([finished]))
    monkeypatch.setattr(g, "api", lambda url, token: {"check_runs": [gate]})
    assert g.gate_is_stale("b", "o/r", "t", "a1", "Annotation gate") is False


def test_only_a_check_run_well_past_its_written_time_is_a_copy():
    output = {"summary": "Gated at 2026-01-01T00:00:00Z. note"}
    for completed, expected in (("2026-01-01T00:05:00Z", "2026-01-01T00:05:00Z"),
                                ("2026-01-01T00:05:01Z", "2026-01-01T00:00:00Z"),
                                ("2025-12-31T23:59:00Z", "2025-12-31T23:59:00Z")):
        assert g.gated_at({"completed_at": completed, "output": output}) == expected
    bad = {"summary": "Gated at 2026-99-01T00:00:00Z. note"}
    assert g.gated_at({"completed_at": "2026-02-01T00:00:00Z", "output": bad}) == "2026-02-01T00:00:00Z"


def test_a_copied_check_run_is_stale(monkeypatch):
    """The copy carries the re-run's own finish time, so completed_at hid that no gate followed it."""
    rerun = dict(run(1, "pull_request", 1, rid=10), updated_at="2026-11-28T10:07:57Z")
    copy = {"completed_at": "2026-11-28T10:07:57Z", "output": {"summary": "Gated at 2026-11-28T04:53:11Z. note"}}
    monkeypatch.setattr(g, "paged", lambda *args: iter([rerun]))
    monkeypatch.setattr(g, "api", lambda url, token: {"check_runs": [copy]})
    assert g.gate_is_stale("b", "o/r", "t", "a1", "Annotation gate") is True
    fresh = {"completed_at": "2026-11-28T10:10:15Z", "output": {"summary": "Gated at 2026-11-28T10:10:14Z. note"}}
    monkeypatch.setattr(g, "api", lambda url, token: {"check_runs": [copy, fresh]})
    assert g.gate_is_stale("b", "o/r", "t", "a1", "Annotation gate") is False


def test_backfill_ignores_the_gates_own_runs_when_judging_a_check_stale(monkeypatch):
    own = dict(run(9, "workflow_run", 1, name="Annotation gate", rid=30), updated_at="2026-01-01T00:09:00Z")
    code, posted = backfill_mode(monkeypatch, ["a1"], {"a1": "2026-01-01T00:01:00Z"}, {"a1": [own]})
    assert code == 0 and posted == []


def test_backfill_leaves_a_head_with_an_unfinished_run_to_that_runs_own_gate(monkeypatch):
    runs = {"a1": [run(1, "pull_request", 1, rid=10), run(2, "pull_request", 1, status="in_progress", rid=20)]}
    code, posted = backfill_mode(monkeypatch, ["a1"], set(), runs)
    assert code == 0 and posted == []


def test_backfill_fails_and_posts_a_failure_when_a_head_has_an_unallowed_annotation(monkeypatch):
    runs = {"a1": [run(1, "pull_request", 1, rid=10)]}
    bad = ("job", {"annotation_level": "warning", "message": "odd"})
    code, posted = backfill_mode(monkeypatch, ["a1"], set(), runs, found=[bad])
    assert code == 1 and posted[0][4] is False


def repair_mode(monkeypatch, review_runs, gated, deferred=False, other_runs=()):
    """Run commit mode with GATE_REPAIR_WORKFLOWS set; return (code, posted shas)."""
    for key in ("GATE_RUN_ID", "GATE_RUN_ATTEMPT", "GITHUB_JOB", "GATE_ALLOW", "GATE_DEFAULT_ALLOW", "GITHUB_EVENT_NAME"):
        monkeypatch.delenv(key, raising=False)
    env = {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", "GITHUB_WORKFLOW": "Annotation gate",
           "GATE_ALL_RUNS": "true", "GATE_HEAD_SHA": "main1", "GATE_REPAIR_WORKFLOWS": "Claude Code Review",
           "GATE_DEFER_WHILE_RUNNING": "true"}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    posted = []

    def fake_api(url, token):
        if "/commits/" in url:
            sha = url.split("/commits/")[1].split("/")[0]
            return {"check_runs": [{"completed_at": gated[sha]}] if sha in gated else []}
        return {"run_attempt": 1}

    def fake_paged(url, token, key=None):
        if key == "workflows":
            return iter([{"id": 7, "name": "Claude Code Review"}, {"id": 8, "name": "Other"}])
        if key == "workflow_runs" and "/workflows/7/runs" in url:
            return iter(review_runs)
        if key == "workflow_runs" and "head_sha=main1" in url:
            return iter(list(other_runs))
        if key == "workflow_runs":
            sha = url.split("head_sha=")[1]
            return iter([r for r in review_runs if r["head_sha"] == sha])
        if key == "check_runs":
            return iter([])
        raise AssertionError(url)

    monkeypatch.setattr(g, "api", fake_api)
    monkeypatch.setattr(g, "paged", fake_paged)
    monkeypatch.setattr(g, "current_attempts", lambda base, repo, token, targets: targets)
    monkeypatch.setattr(g, "gate_jobs", lambda *args: ([], 1))
    monkeypatch.setattr(g, "post_check_run", lambda *args: posted.append(args[3]))
    return g.main(), posted


def finished_review(sha, updated):
    return {"id": 1, "workflow_id": 7, "event": "pull_request", "run_number": 1, "run_attempt": 2, "name": "Claude Code Review",
            "status": "completed", "head_sha": sha, "updated_at": updated}


def test_repair_gates_again_a_head_whose_review_rerun_finished_after_its_gate(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = lambda minutes: (now - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    code, posted = repair_mode(monkeypatch, [finished_review("pr1", stamp(5))], {"pr1": stamp(60)})
    assert code == 0 and posted == ["main1", "pr1"]


def test_repair_keeps_a_head_whose_gate_finished_after_the_review(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = lambda minutes: (now - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    code, posted = repair_mode(monkeypatch, [finished_review("pr1", stamp(30))], {"pr1": stamp(5)})
    assert posted == ["main1"]


def test_repair_ignores_a_review_that_finished_before_the_window(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    old = (now - datetime.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    code, posted = repair_mode(monkeypatch, [finished_review("pr1", old)], {})
    assert posted == ["main1"]


def test_repair_skips_a_first_attempt(monkeypatch):
    # A first attempt's completion already started a gate, so the repair
    # spends no API calls on its commit.
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = lambda minutes: (now - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    first = dict(finished_review("pr1", stamp(5)), run_attempt=1)
    code, posted = repair_mode(monkeypatch, [first], {"pr1": stamp(60)})
    assert code == 0 and posted == ["main1"]


def test_repair_is_off_without_workflow_names(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    recent = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    code, posted = repair_mode(monkeypatch, [finished_review("pr1", recent)], {})
    monkeypatch.setenv("GATE_REPAIR_WORKFLOWS", "")
    posted.clear()
    assert g.repair({"base": "b", "repo": "r", "token": "t", "workflow": "Annotation gate"}, "main1") == 0 and posted == []


def test_repair_does_not_run_when_the_gate_deferred(monkeypatch):
    now = datetime.datetime.now(datetime.timezone.utc)
    recent = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    still = {"id": 9, "name": "Check", "status": "in_progress", "workflow_id": 9, "event": "push", "run_number": 1, "run_attempt": 1}
    code, posted = repair_mode(monkeypatch, [finished_review("pr1", recent)], {}, other_runs=[still])
    assert code == 0 and posted == []


def test_submodules_token_notice_is_allowed():
    # checkout-submodules notes an anonymous clone when SUBMODULES_TOKEN is
    # empty; a public submodule clones, and a private one fails the checkout
    # step itself, so the notice hides no failure (gha#2347, qwt#228).
    # The message is read from the script itself, so rewording the notice
    # fails here instead of reddening every gated commit.
    path = os.path.join(
        os.path.dirname(__file__), "..", "..", ".github", "actions",
        "checkout-submodules", "checkout-submodules.sh",
    )
    text = open(path).read()
    match = re.search(r'echo "::notice::(SUBMODULES_TOKEN is empty;[^"]*)"', text)
    assert match, "checkout-submodules no longer emits the notice"
    assert not g.find_violations([ann("notice", match.group(1))], set(g.LEVELS_ALL), DEFAULT)


def test_other_submodules_token_messages_stay_gated():
    for msg in (
        "SUBMODULES_TOKEN is empty; cloning submodules anonymously",
        "Error: SUBMODULES_TOKEN is empty; cloning submodules anonymously (works for public submodules; a private one will fail at checkout).",
        "SUBMODULES_TOKEN is empty; cloning submodules anonymously (works for public submodules; a private one will fail at checkout). fatal: clone failed",
    ):
        assert g.find_violations([ann("notice", msg)], set(g.LEVELS_ALL), DEFAULT)


def test_commit_mode_lists_every_annotation_in_the_check_run_text(monkeypatch, tmp_path):
    summary_file = tmp_path / "summary.md"
    runs = [run(1, "push", 1, rid=10), run(2, "push", 1, rid=20)]
    jobs = {10: [{"id": 100, "name": "a"}], 20: [{"id": 200, "name": "b"}]}
    allowed = {"annotation_level": "notice", "message": "The ubuntu-latest label will migrate to x", "path": ".github", "start_line": 3}
    bad = {"annotation_level": "warning", "message": "odd | pipe"}
    code, posted, _ = commit_mode(
        monkeypatch, runs, jobs, {100: [allowed], 200: [bad]}, {100: 1, 200: 1},
        extra_env={"GATE_DEFAULT_ALLOW": DEFAULT[0], "GITHUB_STEP_SUMMARY": str(summary_file)},
    )
    assert code == 1
    text = posted[0][6]
    assert text.startswith(g.LIST_MARKER + " head=abc")
    assert "| 100 | notice | a | .github:3 |" in text and "| allowed |" in text
    assert "| 200 | warning | b |  | odd \\| pipe | not allowed |" in text
    assert text.endswith("Check-run ids: 100,200")
    assert g.LIST_MARKER in summary_file.read_text()


def test_commit_mode_with_no_annotations_posts_no_list(monkeypatch):
    runs = [run(1, "push", 1, rid=10)]
    code, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert code == 0 and posted[0][6] == ""


def test_long_list_drops_whole_rows_and_keeps_the_ids_line():
    rows = [g.LIST_MARKER, "", "| h |", "| --- |"] + [f"| row {i} {'x' * 50} |" for i in range(10)]
    text = g.fit_rows(rows, ["", "Check-run ids: 1,2"], 10, limit=400)
    assert len(text) <= 400
    assert text.endswith("Check-run ids: 1,2")
    assert "more row(s) omitted" in text
    assert all(line.endswith("|") for line in text.splitlines() if line.startswith("| row"))


def answer_in_turn(monkeypatch, answers):
    """Make urlopen raise or return each answer in turn; return the recorded calls and waits."""
    calls, waits = [], []

    def urlopen(req, timeout):
        calls.append(req)
        answer = answers[len(calls) - 1]
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    monkeypatch.setattr(g.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(g.time, "sleep", waits.append)
    return calls, waits


def http_error(code):
    return urllib.error.HTTPError("https://api.example", code, "reason", {}, None)


@pytest.mark.parametrize("dropped", [
    http.client.RemoteDisconnected("Remote end closed connection without response"),
    urllib.error.URLError("timed out"),
    http.client.IncompleteRead(b"{"),
    http_error(500),
    http_error(502),
])
def test_a_dropped_read_is_tried_again(monkeypatch, dropped):
    calls, waits = answer_in_turn(monkeypatch, [dropped, b'{"jobs": []}'])
    assert g.api("https://api.example", "t") == {"jobs": []}
    assert len(calls) == 2
    assert waits == [g.RETRY_WAITS[0]]


@pytest.mark.parametrize("code", [403, 404])
def test_a_refused_read_is_not_tried_again(monkeypatch, code):
    calls, waits = answer_in_turn(monkeypatch, [http_error(code), b"{}"])
    with pytest.raises(urllib.error.HTTPError):
        g.api("https://api.example", "t")
    assert len(calls) == 1
    assert waits == []


def test_a_read_that_keeps_failing_raises_after_the_last_try(monkeypatch):
    tries = len(g.RETRY_WAITS) + 1
    calls, waits = answer_in_turn(monkeypatch, [http_error(503)] * tries)
    with pytest.raises(urllib.error.HTTPError):
        g.api("https://api.example", "t")
    assert len(calls) == tries
    assert waits == list(g.RETRY_WAITS)


def test_a_dropped_post_is_not_sent_again(monkeypatch):
    calls, waits = answer_in_turn(monkeypatch, [http.client.RemoteDisconnected("dropped"), b"{}"])
    with pytest.raises(http.client.RemoteDisconnected):
        g.post_check_run("https://api.example", "o/r", "t", "abc", True, "summary")
    assert len(calls) == 1
    assert waits == []


def test_repair_skips_when_a_read_keeps_failing(monkeypatch, capsys):
    monkeypatch.setenv("GATE_REPAIR_WORKFLOWS", "CI")
    calls, _ = answer_in_turn(monkeypatch, [http.client.IncompleteRead(b"{")] * (len(g.RETRY_WAITS) + 1))
    assert g.repair({"base": "https://api.example", "repo": "o/r", "token": "t", "workflow": "gate"}) == 0
    assert len(calls) == len(g.RETRY_WAITS) + 1
    assert "repair skipped" in capsys.readouterr().out


def suite_run(suite, number, event="pull_request", workflow=1, name="Quarto Preview Build"):
    return {"check_suite_id": suite, "run_number": number, "event": event, "workflow_id": workflow, "name": name}


@pytest.mark.parametrize("runs,suite,expected", [
    ([suite_run(50, 7), suite_run(60, 9), suite_run(55, 8)], 50, 9),
    ([suite_run(50, 7), suite_run(60, 9)], 60, None),
    # A push run's suite counts although a pull request run of its workflow is newer (mds#1050).
    ([suite_run(50, 7, event="push"), suite_run(60, 9)], 50, None),
    ([suite_run(50, 7), suite_run(60, 9, workflow=2)], 50, None),
    # The suite belongs to no run in the listing, or GitHub's answer named none.
    ([suite_run(50, 7), suite_run(60, 9)], 99, None),
    ([{**suite_run(50, 7), "check_suite_id": None}, suite_run(60, 9)], None, None),
    ([], 50, None),
])
def test_superseding_run_is_the_newest_of_the_same_workflow_and_event(runs, suite, expected):
    newer = g.superseding_run(runs, suite)
    assert (newer and newer["run_number"]) == expected


def sent_check_runs(monkeypatch, runs, answers):
    """(method, url, body) of each request post_check_run sends."""
    calls, _ = answer_in_turn(monkeypatch, answers)
    g.post_check_run("https://api.example", "o/r", "t", "abc", True, "all allowed", "the table", runs)
    return [(req.get_method(), req.full_url, json.loads(req.data)) for req in calls]


CREATED = b'{"id": 5, "check_suite": {"id": 50}}'


def test_a_check_run_in_a_superseded_suite_says_github_does_not_count_it(monkeypatch, capsys):
    """gha#3425: the gate passed on mds#1122, and GitHub still waited for it."""
    sent = sent_check_runs(monkeypatch, [suite_run(50, 7), suite_run(60, 9)], [CREATED, b"{}"])
    assert [s[:2] for s in sent] == [
        ("POST", "https://api.example/repos/o/r/check-runs"),
        ("PATCH", "https://api.example/repos/o/r/check-runs/5"),
    ]
    output = sent[1][2]["output"]
    assert sent[1][2] == {"output": output}
    assert output["text"] == "the table" and output["title"] == "Annotation gate"
    assert output["summary"].endswith("all allowed")
    assert "does not count this check run" in output["summary"] and "Quarto Preview Build" in output["summary"]
    assert g.GATED_AT_RE.match(output["summary"])
    assert "does not count this check run" in capsys.readouterr().out


def test_a_check_run_in_the_newest_suite_is_posted_once_without_a_note(monkeypatch):
    sent = sent_check_runs(monkeypatch, [suite_run(50, 9), suite_run(40, 7)], [CREATED])
    assert len(sent) == 1 and "does not count" not in sent[0][2]["output"]["summary"]


def test_a_refused_note_leaves_the_posted_result(monkeypatch, capsys):
    sent = sent_check_runs(monkeypatch, [suite_run(50, 7), suite_run(60, 9)], [CREATED, http_error(403)])
    assert len(sent) == 2
    assert "could not add that note" in capsys.readouterr().out


def test_an_unreadable_answer_to_an_accepted_post_does_not_fail_the_gate(monkeypatch, capsys):
    sent = sent_check_runs(monkeypatch, [suite_run(50, 7), suite_run(60, 9)], [b"<html>"])
    assert len(sent) == 1
    assert "its answer is not JSON" in capsys.readouterr().out


def test_commit_mode_passes_the_commits_runs_to_the_check_run(monkeypatch):
    runs = [run(1, "push", 1, rid=10)]
    _, posted, _ = commit_mode(monkeypatch, runs, {10: [{"id": 100, "name": "a"}]}, {}, {100: 0})
    assert posted[0][-1] == runs
