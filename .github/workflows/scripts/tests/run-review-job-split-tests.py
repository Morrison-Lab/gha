#!/usr/bin/env python3
"""Pin the gha#580 credential split in claude-code-review.yml.

The model and a writable forge token must not share a job. A prefix deny
list cannot be a security boundary once Bash is granted whole (gha#580,
raised from a review of #578): wrapping a denied command, or writing
through a redirect, both go around it. The close is architectural.

This suite reads the workflow YAML and the attempt composite, and asserts
the facts a future edit could reverse silently:

1. The model job (`claude-review`) grants no forge-write permission
   and no `id-token: write`. Forwarding `github_token` skips the
   App-token exchange; that exchange's DEFAULT_PERMISSIONS are write
   (anthropics/claude-code-action v1.0.196 `src/github/token.ts`,
   measured 2026-08-26), so granting `id-token: write` would let a
   dropped override mint a write token.
2. The posting job (`post-review`) holds `pull-requests: write` and
   `issues: write`, and does not invoke the model.
3. The attempt composite forwards `github_token` to claude-code-action.
4. The inline-comment MCP tool is not in the model job's allowlist,
   because it posts during the model turn.
5. Pack still runs after a failed `resolve-final` (`!cancelled()` plus
   success/failure outcomes) so a no-verdict run still reaches the
   posting job (gha#543).
6. The gha#543 failure notice still posts when the packed artifact is
   missing (`download.outcome != 'success'` on a finished review).
7. Caller grant lists include `actions: read` (a `permissions:` block
   sets unspecified scopes to none; without it `download-artifact` 403s)
   and `checks: read` (the model job's check-run reads 403 without it,
   gha#829), and the model job itself requests exactly
   contents/pull-requests/issues/actions/checks and no more -- reinstated
   as of v3 (gha#833) after v2 dropped it (gha#831) to stop startup-failing
   every caller that had not yet granted it.
8. Every `steps.<id>.outputs.<name>` the workflow reads from a step whose
   `uses:` names one of this repo's composites
   (`Morrison-Lab/gha/.github/actions/<x>@...` or `./.github/actions/<x>`)
   is declared in that action's `outputs:`. A composite's step outputs are
   invisible to its caller unless re-declared, and gha#804's first draft
   read two run-review-guard outputs the guard never exposed: every offline
   suite stayed green while the feature was inert on a live run. gha#806
   widened the check from that one hard-coded step-id prefix to every
   IN-REPO composite the workflow reads (a third-party action has no local
   `action.yml` to check against, so its reads are out of scope), and it
   reports how many step/output pairs it examined so a run that mapped
   nothing cannot pass as a run that checked everything.
9. The reviewed commit the model names (the review-data JSON's
   `commit_sha`) is resolved once, as the model job's `REVIEWED_COMMIT`
   env, from the event-pinned head and then gather-context's stash-head
   -- the same two sources, in the same order, that post-review's stale
   check and its trailing `Reviewed commit:` line use -- and every attempt
   passes that one env through as `reviewed-commit`, which the prompt
   interpolates into both `commit_sha` templates. Nothing hands the prompt
   `github.sha` / `GITHUB_SHA`: on a pull_request event that is the
   ephemeral merge ref, and it is what a reviewer left to find the SHA
   itself wrote (gha#852).

   Separately, a read whose step id NO step in the workflow declares is
   refused. GitHub resolves such a read to the empty string, so whatever
   consumes it is silently inert -- the same defect gha#804 was filed over,
   arriving by a typo rather than by a missing `outputs:` block.

   The reads are collected from the workflow's RAW TEXT (whole-line `#`
   comments stripped), not from parsed expressions, so a trailing comment
   or a `run:` string that names a `steps.<id>.outputs.<name>` the workflow
   does not really read still counts as a read. That is the cheap
   direction: the fix is one line in the workflow, in the open, while the
   opposite error (a parsed walk that misses an `if:` or `env:` read) is
   exactly the silent-inert bug this exists for.
   A step id that maps to two different composites is refused outright,
   since a raw-text read cannot be attributed to one of them -- and for the
   same reason a read cannot be attributed to the JOB it sits in, so an id
   reused across jobs for a composite in one and a `run:` step in another
   would check the second job's read against the first job's composite.
   That error is loud (a named failing pair) and costs one renamed id.

PyYAML is required, same as run-reviewer-allowlist-tests.py.

Usage::

    python3 run-review-job-split-tests.py
    python3 run-review-job-split-tests.py --self-test
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from workflow_discovery import skip_if_restored  # noqa: E402

DEFAULT_WORKFLOW = ".github/workflows/claude-code-review.yml"
# post-review's whole `if:`, whitespace-normalized (lds#2979).
POST_REVIEW_IF = (
    "always() && needs.gather-context.result != 'skipped' && "
    "(needs.gather-context.outputs.stashed == 'true' || "
    "(needs.gather-context.result != 'cancelled' && "
    "needs.claude-review.result != 'cancelled'))"
)
_RESULTS = ("success", "failure", "cancelled", "skipped")


def eval_post_review_if(expr, gather, review, stashed):
    """Evaluate a post-review `if:` for one combination of job results.

    Handles the subset of GitHub expression syntax the condition uses:
    always(), string == and !=, &&, ||, and parentheses. Raises ValueError
    on anything else, so a new construct fails loudly instead of passing.
    """
    values = {
        "needs.gather-context.result": gather,
        "needs.claude-review.result": review,
        "needs.gather-context.outputs.stashed": stashed,
    }
    # No backslash inside a literal: GitHub reads `'a\'` as a whole string,
    # Python would not, so such a literal fails the join check and raises.
    tokens = re.findall(r"always\(\)|'[^'\\]*'|==|!=|&&|\|\||\(|\)|[\w.-]+", expr)
    if "".join(tokens) != expr.replace(" ", ""):
        raise ValueError(f"unsupported syntax in {expr!r}")
    out = []
    for tok in tokens:
        if tok == "always()":
            out.append("True")
        elif tok == "&&":
            out.append("and")
        elif tok == "||":
            out.append("or")
        elif tok in ("==", "!=", "(", ")") or tok.startswith("'"):
            out.append(tok)
        elif tok in values:
            out.append(repr(values[tok]))
        else:
            raise ValueError(f"unknown name {tok!r} in {expr!r}")
    return _eval_node(ast.parse(" ".join(out), mode="eval").body, expr)


def _eval_node(node, expr):
    """Evaluate a parsed condition, allowing only and/or, ==/!= and constants."""
    if isinstance(node, ast.BoolOp):
        values = [_eval_node(v, expr) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
    ):
        left = _eval_node(node.left, expr)
        right = _eval_node(node.comparators[0], expr)
        return (left == right) if isinstance(node.ops[0], ast.Eq) else (left != right)
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bool)):
        return node.value
    raise ValueError(f"unsupported construct {ast.dump(node)} in {expr!r}")


def post_review_matrix_errors(expr):
    """Combinations where `expr` disagrees with the intended post-review gate.

    post-review runs when gather-context was not skipped, unless the run was
    superseded (gather-context or claude-review cancelled) and gather-context
    did not report stashed=true (lds#2979).
    """
    errors = []
    for gather in _RESULTS[:3]:
        for review in _RESULTS:
            for stashed in ("true", "false", ""):
                superseded = "cancelled" in (gather, review)
                want = not (superseded and stashed != "true")
                try:
                    got = eval_post_review_if(expr, gather, review, stashed)
                except ValueError as exc:
                    return [str(exc)]
                if got != want:
                    errors.append(
                        f"gather={gather} review={review} stashed={stashed!r}: "
                        f"runs={got}, want {want}"
                    )
    try:
        if eval_post_review_if(expr, "skipped", "skipped", ""):
            errors.append("runs when gather-context was skipped")
    except ValueError as exc:
        return [str(exc)]
    return errors
DEFAULT_ACTION = ".github/actions/run-claude-review-attempt/action.yml"
DEFAULT_ACTIONS_DIR = ".github/actions"

# A step `uses:` that names one of THIS repo's composites, in either of the
# two spellings the workflows write: the tagged remote form consumers (and
# the reusable workflow itself) use, and the local form _selftest.yml uses
# for a composite not yet at the tag. Anchored at both ends so a fork
# (`someone/gha/.github/actions/x`) is not claimed as ours. Nested segments
# ARE allowed: GitHub resolves `<owner>/<repo>/<path>/<to>/<action>` and
# `./<path>/<to>/<action>` alike, and under-matching one would silently skip
# its reads, which is the direction this check exists to prevent. Every
# segment must start with an alphanumeric or `_`, which is what stops `.`
# and `..` from climbing out of the actions directory. The owner/repo
# prefix alone is case-insensitive, because GitHub resolves owner and
# repository names that way, so a workflow writing `morrison-lab/gha`
# names the same composite we ship. The rest of the pattern is NOT: the
# path is a real path, and the captured segment is used verbatim to build
# `<actions-dir>/<x>/action.yml`, so accepting `Run-Review-Guard` on a
# case-sensitive filesystem would match here and then miss the file,
# reporting a broken `uses:` GitHub could not resolve either as a
# composite this checkout does not carry.
COMPOSITE_USES_RE = re.compile(
    r"^(?:(?i:Morrison-Lab/gha/)|\./)\.github/actions/"
    r"([A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*)"
    r"(?:@\S+)?$"
)
STEP_OUTPUT_READ_RE = re.compile(r"steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)")

# Permissions that would let the model mutate the forge or the checkout.
# `id-token: write` is included: in the pinned action it is exchanged for a
# GitHub App token whose DEFAULT_PERMISSIONS are contents/PRs/issues write.
FORGE_WRITE = {
    "contents": "write",
    "pull-requests": "write",
    "issues": "write",
    "actions": "write",
    "workflows": "write",
    "id-token": "write",
}

INLINE_TOOL = "mcp__github_inline_comment__create_inline_comment"
MODEL_USES = ("run-claude-review-attempt", "anthropics/claude-code-action")


def job_uses_model(job: dict) -> bool:
    return any(any(m in u for m in MODEL_USES) for u in uses_of(job))


def die(message: str) -> None:
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def load_yaml(path: pathlib.Path):
    try:
        import yaml
    except ImportError:  # pragma: no cover - depends on the runner image
        die(
            "PyYAML is required to parse the workflow "
            "(install it with `python3 -m pip install pyyaml`)."
        )
    return yaml.safe_load(path.read_text(encoding="utf-8"))


FAILURES: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"OK   {message}")
    else:
        print(f"::error::{message}", file=sys.stderr)
        FAILURES.append(message)


def job_permissions(job: dict) -> dict:
    perms = job.get("permissions")
    if perms is None:
        return {}
    if perms == "read-all":
        return {"contents": "read"}
    if perms == "write-all":
        # write-all is a writable forge token for every scope, not just
        # contents. Mapping only contents: write would let a model job
        # with permissions: write-all pass the per-key FORGE_WRITE checks.
        return {key: "write" for key in FORGE_WRITE}
    if isinstance(perms, dict):
        return perms
    die(f"unrecognised permissions value: {perms!r}")
    return {}


def uses_of(job: dict) -> list[str]:
    uses = []
    for step in job.get("steps") or []:
        if not isinstance(step, dict):
            continue
        u = step.get("uses")
        if isinstance(u, str):
            uses.append(u)
    return uses


def composite_step_ids(jobs: dict) -> tuple[dict[str, set[str]], set[str]]:
    """Return (composite step ids, every step id in the workflow).

    The first maps each step id whose `uses:` names one of our composites to
    the composite's directory name(s). A set, because the same id may legally
    recur across jobs (`caller-wf` does); it is only ambiguous when the
    recurrences name DIFFERENT composites, which the caller refuses.

    The second is every id any step declares, composite or not, and exists so
    a read naming an id NO step declares can be refused. Such a read is
    already inert on a live run -- GitHub resolves it to the empty string --
    which is the same silent-inertness gha#804 was filed over, so skipping it
    for want of a composite to check it against would let the check pass over
    exactly the defect it exists to find."""
    ids: dict[str, set[str]] = {}
    all_ids: set[str] = set()
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            step_id = step.get("id")
            if not isinstance(step_id, str):
                continue
            all_ids.add(step_id)
            uses = step.get("uses")
            if not isinstance(uses, str):
                continue
            # A quoted scalar keeps its padding where a plain one does not,
            # and an unmatched `uses:` is skipped SILENTLY, so strip first.
            m = COMPOSITE_USES_RE.match(uses.strip())
            if m:
                ids.setdefault(step_id, set()).add(m.group(1))
    return ids, all_ids


def strip_whole_line_comments(text: str) -> str:
    """Drop lines whose first non-blank character is `#`, so a comment
    explaining an output the workflow deliberately does NOT read cannot
    register as a read. Whole lines only: a trailing comment stays, and the
    docstring says so."""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def check_declared_outputs(
    workflow_path: pathlib.Path, jobs: dict, actions_dir: pathlib.Path
) -> None:
    """gha#804/gha#806: a composite's step outputs reach the workflow only if
    action.yml re-declares them. Read the consumed set from the workflow's
    text rather than from a list kept here, so a new read cannot be added
    without also being checked, and resolve each read's composite from the
    parsed step map rather than from a hard-coded id prefix."""
    ids, all_ids = composite_step_ids(jobs)
    text = strip_whole_line_comments(workflow_path.read_text(encoding="utf-8"))
    reads = sorted(set(STEP_OUTPUT_READ_RE.findall(text)))
    examined = 0
    composites: set[str] = set()
    declared_by_action: dict[str, set[str] | None] = {}
    for step_id, name in reads:
        check(
            step_id in all_ids,
            f"steps.{step_id}.outputs.{name}: some step declares id "
            f"{step_id!r} (no step does, so GitHub resolves this read to the "
            "empty string and whatever reads it is silently inert)",
        )
        actions = ids.get(step_id)
        if not actions:
            # A run: step's own output, or a step of an action that is not
            # ours; neither has a local action.yml to check against. The id
            # itself was just confirmed to exist, so this is not a dangling
            # read, only one with nothing local to check the NAME against.
            continue
        if len(actions) > 1:
            die(
                f"{workflow_path}: step id {step_id!r} names more than one "
                f"composite ({sorted(actions)}); a raw-text read of "
                f"steps.{step_id}.outputs.{name} cannot be attributed to one "
                "of them, so give the steps distinct ids"
            )
        (action,) = actions
        composites.add(action)
        examined += 1
        action_yml = actions_dir / action / "action.yml"
        if action not in declared_by_action:
            # Parsed once per composite rather than once per read: `main`
            # reads 38 pairs across 12 composites, so the loop would
            # otherwise re-read and re-parse the same file up to a dozen
            # times. `None` records "no action.yml here", which is a
            # different fact from "declares no outputs".
            declared_by_action[action] = (
                set(((load_yaml(action_yml) or {}).get("outputs") or {}).keys())
                if action_yml.is_file()
                else None
            )
        declared = declared_by_action[action]
        if declared is None:
            check(
                False,
                f"steps.{step_id}.outputs.{name}: {action_yml} exists (the "
                "workflow reads an output of a composite this checkout does "
                "not carry)",
            )
            continue
        check(
            name in declared,
            f"steps.{step_id}.outputs.{name} is declared in "
            f"{action}/action.yml outputs: (a composite's step outputs are "
            "invisible to its caller unless re-declared; gha#804, gha#806)",
        )
    check(
        examined > 0,
        "the declared-vs-consumed check examined at least one step/output "
        "pair (zero means the step map or the read scan matched nothing, "
        "not that every read is declared)",
    )
    print(
        f"Examined {examined} step/output pair(s) across "
        f"{len(composites)} composite(s) for declared outputs."
    )


def check_no_gh_bot_login_compare(workflow_path: pathlib.Path) -> None:
    """gha#2840: `gh` prints a bot's login as `app/<name>`, never `<name>[bot]`.

    The dispatch guards read the author with `gh pr view --json author`, so a
    test of that value against `dependabot[bot]` can never be true. No review
    workflow's script may compare the gh-read login to a `[bot]` name.
    """
    paths = sorted(workflow_path.parent.glob("*-code-review.yml"))
    hits = [
        f"{path.name}:{lineno}"
        for path in paths
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if not line.lstrip().startswith("#") and "AUTHOR_LOGIN" in line and "[bot]" in line
    ]
    check(
        bool(paths) and not hits,
        f"no *-code-review.yml compares gh's author login to a '[bot]' name "
        f"(gh prints 'app/<name>'); examined {len(paths)} file(s), hits: {hits or 'none'}",
    )


def check_attempt_time_limits(review: dict, workflow_path: pathlib.Path) -> None:
    """gha#2873: a review that hangs must end red, not cancelled.

    A job stopped by its own timeout-minutes ends `cancelled`, which
    require-review skips as a superseded run. Each attempt step therefore
    carries a step timeout from its budget step, and a step timeout ends the
    step `failure` instead. The OpenCode workflow's loop counts against the
    job timeout it is given, so that value must equal the job's own.
    """
    steps = review.get("steps") or []
    ids = [s.get("id") for s in steps if isinstance(s, dict)]
    check(
        bool(ids) and ids[0] == "job-start",
        "claude-review's first step records the job start (id job-start)",
    )
    by_id = {s.get("id"): s for s in steps if isinstance(s, dict)}
    for attempt, budget in (
        ("claude-review", "budget-1"),
        ("claude-review-retry", "budget-2"),
    ):
        step = by_id.get(attempt, {})
        check(
            budget in ids and attempt in ids and ids.index(budget) < ids.index(attempt),
            f"step {budget} runs before {attempt}",
        )
        check(
            f"steps.{budget}.outputs.minutes" in str(step.get("timeout-minutes", "")),
            f"{attempt} takes its timeout-minutes from {budget}",
        )
    check(
        "steps.budget-2.outputs.ok == 'true'"
        in str(by_id.get("claude-review-retry", {}).get("if", "")),
        "the retry starts only when budget-2 leaves time for it",
    )

    opencode_path = workflow_path.with_name("opencode-code-review.yml")
    if not opencode_path.exists():
        return
    opencode = (load_yaml(opencode_path).get("jobs") or {}).get("review") or {}
    run_step = next(
        (
            s
            for s in opencode.get("steps") or []
            if isinstance(s, dict) and (s.get("env") or {}).get("JOB_MINUTES")
        ),
        {},
    )
    check(
        str((run_step.get("env") or {}).get("JOB_MINUTES"))
        == str(opencode.get("timeout-minutes")),
        "opencode-code-review.yml's JOB_MINUTES equals the review job's "
        "timeout-minutes",
    )


def check_workflow(
    workflow_path: pathlib.Path,
    action_path: pathlib.Path,
    actions_dir: pathlib.Path = pathlib.Path(DEFAULT_ACTIONS_DIR),
    time_limits: bool = False,
) -> int:
    doc = load_yaml(workflow_path)
    jobs = doc.get("jobs") or {}
    if "claude-review" not in jobs:
        die(f"{workflow_path}: no claude-review job")
    if "post-review" not in jobs:
        die(f"{workflow_path}: no post-review job")

    review = jobs["claude-review"]
    post = jobs["post-review"]
    review_perms = job_permissions(review)
    post_perms = job_permissions(post)

    print(f"Checking {workflow_path} and {action_path}\n")

    for key, val in FORGE_WRITE.items():
        check(
            review_perms.get(key) != val,
            f"claude-review does not grant {key}: {val}",
        )

    check(
        review_perms.get("contents") == "read",
        "claude-review grants contents: read",
    )
    check(
        review_perms.get("id-token") != "write",
        "claude-review does not grant id-token: write "
        "(App-token exchange is skipped; its defaults are write)",
    )
    # An exact set, not a per-key check. A reusable workflow's job cannot
    # request a permission its caller lacks -- the run ends in
    # startup_failure before any job starts -- so ANY addition beyond this
    # v3 baseline is a breaking change for every consumer still on @v2, and
    # belongs in its own major-tag bump rather than a v3 slide, exactly as
    # #830's checks: read addition broke 17 of the 18 @v2 consumers when
    # v2 was slid onto it (gha#831). checks: read itself is back in the set
    # because @v3 (gha#833) is the sanctioned major-tag bump for it, not a
    # slide of an existing tag. Keyed on the whole set so the next addition
    # fails whatever it is called.
    check(
        set(review_perms)
        == {"contents", "pull-requests", "issues", "actions", "checks"},
        "claude-review requests exactly "
        "contents/pull-requests/issues/actions/checks "
        "(the set changed; ADDING one breaks every @v3 caller lacking it "
        "and needs its own major-tag bump, while a removal drops the "
        "gha#833 fix and needs to be deliberate, not accidental)",
    )
    check(
        post_perms.get("pull-requests") == "write",
        "post-review holds pull-requests: write",
    )
    check(
        post_perms.get("issues") == "write",
        "post-review holds issues: write",
    )
    check(
        post_perms.get("id-token") != "write",
        "post-review does not need id-token: write",
    )
    check(
        post_perms.get("actions") == "read",
        "post-review holds actions: read (download-artifact)",
    )

    review_uses = uses_of(review)
    post_uses = uses_of(post)
    check(
        any("run-claude-review-attempt" in u for u in review_uses),
        "claude-review invokes run-claude-review-attempt (the model)",
    )
    check(
        not any("run-claude-review-attempt" in u for u in post_uses),
        "post-review does not invoke run-claude-review-attempt",
    )
    check(
        not any("anthropics/claude-code-action" in u for u in post_uses),
        "post-review does not invoke claude-code-action",
    )
    pack_step = next(
        (
            s
            for s in review.get("steps") or []
            if isinstance(s, dict)
            and "pack-review-payload" in str(s.get("uses", ""))
        ),
        None,
    )
    if pack_step is None:
        die(f"{workflow_path}: claude-review has no pack-review-payload step")
    pack_if = pack_step.get("if") or ""
    if not isinstance(pack_if, str):
        die(
            f"{workflow_path}: pack-review-payload if: is "
            f"{type(pack_if).__name__}, expected a string "
            "(a default success() gate would skip packing after "
            "resolve-final fails)"
        )
    check(
        "!cancelled()" in pack_if,
        "pack runs under !cancelled() so a failed resolve-final still packs",
    )
    check(
        "self_mod" in pack_if,
        "pack still runs on a self-mod skip so the skip notice can post",
    )
    pack_if_norm = " ".join(str(pack_if).split())
    check(
        "steps.resolve-final.outcome == 'failure'" in pack_if_norm
        or 'steps.resolve-final.outcome == "failure"' in pack_if_norm,
        "pack if: includes resolve-final.outcome == 'failure' (equality, not a negated comparison)",
    )
    check(
        "steps.resolve-final.outcome == 'success'" in pack_if_norm
        or 'steps.resolve-final.outcome == "success"' in pack_if_norm,
        "pack if: includes resolve-final.outcome == 'success'",
    )
    check(
        "!= 'failure'" not in pack_if_norm and '!= "failure"' not in pack_if_norm,
        "pack if: does not negate the failure outcome",
    )
    notice_step = next(
        (
            s
            for s in post.get("steps") or []
            if isinstance(s, dict)
            and "report-review-failure" in str(s.get("uses", ""))
        ),
        None,
    )
    if notice_step is None:
        die(f"{workflow_path}: post-review has no report-review-failure step")
    notice_if = notice_step.get("if") or ""
    if not isinstance(notice_if, str):
        die(
            f"{workflow_path}: report-review-failure if: is "
            f"{type(notice_if).__name__}, expected a string"
        )
    notice_if_norm = " ".join(str(notice_if).split())
    check(
        "!cancelled()" in notice_if_norm,
        "failure-notice runs under !cancelled() so Require failing the "
        "job does not skip the notice (implicit success() conjunct)",
    )
    check(
        "resolve_outcome == 'failure' ||" in notice_if_norm
        or 'resolve_outcome == "failure" ||' in notice_if_norm,
        "failure-notice if: ORs the loaded no-verdict path with the "
        "missing-artifact path (AND would skip both)",
    )
    check(
        "steps.download.outcome != 'success'" in notice_if_norm
        or 'steps.download.outcome != "success"' in notice_if_norm,
        "failure-notice if: still posts when the packed artifact is missing "
        "(download.outcome != 'success'; gha#543)",
    )
    check(
        "needs.claude-review.result == 'success'" in notice_if_norm
        or 'needs.claude-review.result == "success"' in notice_if_norm,
        "failure-notice missing-artifact path includes a successful review "
        "(Require would otherwise skip the notice)",
    )
    check(
        "needs.claude-review.result == 'failure'" in notice_if_norm
        or 'needs.claude-review.result == "failure"' in notice_if_norm,
        "failure-notice missing-artifact path requires a finished review "
        "(does not fire on cancelled/skipped)",
    )
    check(
        "steps.target.outputs.stale != 'true'" in notice_if_norm
        or 'steps.target.outputs.stale != "true"' in notice_if_norm,
        "failure-notice skips when target marked stale "
        "(empty stale from a failed lookup must not post)",
    )
    conc_review = (
        "claude-review-${{ (github.event_name == 'workflow_dispatch' && (github.ref_name == github.event.repository.default_branch || github.ref == format('refs/heads/{0}', github.event.repository.default_branch))) && 'default-' || '' }}${{ github.event.pull_request.number || inputs.pr-number }}"
    )
    conc_stash = (
        "claude-review-stash-${{ github.event.pull_request.number || inputs.pr-number }}"
    )

    def concurrency_of(name: str) -> dict | None:
        conc = (jobs.get(name) or {}).get("concurrency")
        return conc if isinstance(conc, dict) else None

    if "preempt-previous" not in jobs:
        check(False, "preempt-previous cancels a superseded model job before stash")
    else:
        check(
            not job_uses_model(jobs["preempt-previous"]),
            "preempt-previous does not invoke the model",
        )
        preempt_conc = concurrency_of("preempt-previous")
        check(
            preempt_conc is not None and str(preempt_conc.get("group") or "") == conc_review,
            "preempt-previous shares the canceling review group",
        )
        check(
            preempt_conc is not None and preempt_conc.get("cancel-in-progress") is True,
            "preempt-previous cancels in-progress model jobs of that group",
        )
    review_conc = concurrency_of("claude-review")
    check(
        review_conc is not None and str(review_conc.get("group") or "") == conc_review,
        "claude-review uses the canceling review group",
    )
    check(
        review_conc is not None and review_conc.get("cancel-in-progress") is True,
        "claude-review cancels in-progress model jobs of that group",
    )
    for name in ("gather-context", "post-review"):
        conc = concurrency_of(name)
        if conc is None:
            check(False, f"{name} uses the non-canceling stash group")
            continue
        check(
            str(conc.get("group") or "") == conc_stash,
            f"{name} uses the non-canceling stash group",
        )
        check(
            conc.get("cancel-in-progress") is False,
            f"{name} queues behind another run's stash/restore "
            "(does not cancel in-progress writes)",
        )
        check(
            conc.get("queue") == "max",
            f"{name} sets `queue: max`, so a waiting stash or restore is not "
            "cancelled by the next one (gha#2179)",
        )
        check(
            str(conc.get("group") or "") != conc_review,
            f"{name} does not share the canceling review group "
            "(a cancelled run's post-review would cancel the new model job)",
        )
    # gha#679: the gate must sit in NEITHER group. In the canceling group a
    # newer run cancels the gate itself; in the stash group it queues behind
    # another run's stash/restore for no reason. It reads results, not shared
    # state.
    check(
        concurrency_of("require-review") is None,
        "require-review sits in neither concurrency group (gha#679)",
    )
    if "require-clean-verdict" in jobs:
        check(
            concurrency_of("require-clean-verdict") is None,
            "require-clean-verdict sits in neither concurrency group",
        )
    # lds#2979: a superseded run that stashed nothing has nothing to post or
    # restore, so it must not enter the stash group and hold up a newer run.
    # Compared whole, so a condition that
    # merely contains the arm (`always() || (...)`) does not pass.
    post_if = " ".join(str(post.get("if") or "").split())
    check(
        post_if == POST_REVIEW_IF,
        "post-review skips a superseded run that stashed nothing "
        "(such a run must not hold up a newer run's stash, lds#2979)",
    )
    # The text match above cannot see a condition wrong in both copies, so
    # evaluate the workflow's own `if:` over every result combination too.
    wrong = post_review_matrix_errors(post_if)
    check(
        not wrong,
        "post-review runs in exactly the intended result combinations "
        f"(lds#2979){': ' + '; '.join(wrong[:3]) if wrong else ''}",
    )
    stash_run = next(
        (
            str(s.get("run") or "")
            for s in (jobs.get("gather-context") or {}).get("steps") or []
            if isinstance(s, dict) and s.get("id") == "stash"
        ),
        "",
    )
    mark = stash_run.find('echo "stashed=true"')
    delete = stash_run.find("-X DELETE")
    check(
        0 <= mark < delete,
        "gather-context writes stashed=true before the reviewer DELETE, "
        "so a run that removed reviewers qualifies for its restore (lds#2979)",
    )
    gather_needs = (jobs.get("gather-context") or {}).get("needs")
    if isinstance(gather_needs, str):
        gather_needs = [gather_needs]
    check(
        isinstance(gather_needs, list) and "preempt-previous" in gather_needs,
        "gather-context waits for preempt-previous so the predecessor "
        "model job is cancelled before this run stashes",
    )
    require_art = next(
        (
            s
            for s in post.get("steps") or []
            if isinstance(s, dict)
            and "Require the payload artifact" in str(s.get("name") or "")
        ),
        None,
    )
    if require_art is None:
        die(f"{workflow_path}: post-review has no Require the payload artifact step")
    req_if_raw = require_art.get("if") or ""
    if not isinstance(req_if_raw, str):
        die(
            f"{workflow_path}: Require the payload artifact if: is "
            f"{type(req_if_raw).__name__}, expected a string"
        )
    req_if = " ".join(req_if_raw.split())
    check(
        "steps.download.outcome == 'failure'" in req_if
        or 'steps.download.outcome == "failure"' in req_if,
        "Require the payload artifact keys on download.outcome == 'failure' "
        "(a skipped download is not a miss)",
    )
    check(
        "!= 'success'" not in req_if and '!= "success"' not in req_if,
        "Require the payload artifact does not treat a skipped download as a miss",
    )
    check(
        "steps.target.outputs.stale" in str((post.get("outputs") or {}).get("stale") or ""),
        "post-review surfaces stale so require-review can skip a withheld review",
    )
    if "require-review" in jobs:
        rif = " ".join(str(jobs["require-review"].get("if") or "").split())
        check(
            "post-review.outputs.stale" in rif,
            "require-review skips when post-review reports stale",
        )
    if "require-clean-verdict" in jobs:
        rcv_if = " ".join(str(jobs["require-clean-verdict"].get("if") or "").split())
        check(
            "post-review.outputs.stale" in rcv_if,
            "require-clean-verdict skips when post-review reports stale",
        )
        rcv_needs = jobs["require-clean-verdict"].get("needs") or []
        if isinstance(rcv_needs, str):
            rcv_needs = [rcv_needs]
        check(
            "claude-review" in rcv_needs and "post-review" in rcv_needs,
            "require-clean-verdict needs claude-review and post-review",
        )
        # gha#1019: a quota or restore-failure skip leaves the head
        # unreviewed, and a skipped required check counts as passing, so
        # this gate must RUN and fail there rather than skip gray.
        check(
            "quota_exhausted" not in rcv_if and "self_mod" not in rcv_if,
            "require-clean-verdict does not skip on quota_exhausted or self_mod (gha#1019)",
        )
        rcv_steps = jobs["require-clean-verdict"].get("steps") or []
        rcv_text = " ".join(
            str(s.get("run") or "") + " " + str(s.get("env") or "")
            for s in rcv_steps
            if isinstance(s, dict)
        )
        check(
            "needs.claude-review.outputs.quota_exhausted" in rcv_text
            and "needs.claude-review.outputs.self_mod" in rcv_text
            and rcv_text.count("exit 1") >= 4,
            "require-clean-verdict fails on quota_exhausted and self_mod (gha#1019)",
        )
    if "require-review" in jobs:
        rr_if = " ".join(str(jobs["require-review"].get("if") or "").split())
        check(
            "quota_exhausted" in rr_if and "self_mod" in rr_if,
            "require-review still skips gray on quota_exhausted and self_mod",
        )
    reviewed_head = str((review.get("outputs") or {}).get("reviewed-head") or "")
    check(
        " ".join(reviewed_head.split()) == "${{ github.event.pull_request.head.sha }}",
        "reviewed-head is exactly github.event.pull_request.head.sha",
    )
    # gha#852: the SHA the reviewer writes into the review-data JSON is
    # resolved once, in the model job, from the same two sources and in the
    # same order as post-review's COMPARE (pinned below), then handed to
    # every attempt as one env. Two declarations of that source would be
    # the shape that produced the bug: the trailing line and the JSON field
    # named different commits because they were resolved in different
    # places.
    reviewed_commit = " ".join(
        str((review.get("env") or {}).get("REVIEWED_COMMIT") or "").split()
    )
    check(
        reviewed_commit
        == "${{ github.event.pull_request.head.sha || needs.gather-context.outputs.stash-head }}",
        "claude-review resolves REVIEWED_COMMIT once, from the event head then "
        "gather-context's stash-head (gha#852)",
    )
    attempt_steps = [
        s
        for s in review.get("steps") or []
        if isinstance(s, dict)
        and (
            "run-claude-review-attempt" in str(s.get("uses", ""))
            or s.get("id") == "claude-review"
        )
    ]
    passed = [
        " ".join(str((s.get("with") or {}).get("reviewed-commit") or "").split())
        for s in attempt_steps
    ]
    check(
        bool(passed) and all(p == "${{ env.REVIEWED_COMMIT }}" for p in passed),
        "every run-claude-review-attempt call passes "
        "reviewed-commit: ${{ env.REVIEWED_COMMIT }} (gha#852); "
        f"got {passed or 'no attempt steps'}",
    )
    sha_inputs = sorted(
        f"{s.get('id') or s.get('uses')}:{key}"
        for s in attempt_steps
        for key, val in (s.get("with") or {}).items()
        if re.search(r"github\.sha|GITHUB_SHA", str(val))
    )
    check(
        not sha_inputs,
        "no run-claude-review-attempt input carries github.sha / GITHUB_SHA "
        f"(gha#852); violations: {sha_inputs or 'none'}",
    )
    check(
        any("pack-review-payload" in u for u in review_uses),
        "claude-review packs a payload artifact for the posting job",
    )
    check_declared_outputs(workflow_path, jobs, actions_dir)
    check(
        any("download-artifact" in u for u in post_uses),
        "post-review downloads the payload artifact",
    )

    needs = post.get("needs")
    if isinstance(needs, str):
        needs = [needs]
    check(
        isinstance(needs, list) and "claude-review" in needs,
        "post-review needs claude-review",
    )

    # gha#812: post-review checks nothing out, and "Classify review verdict"
    # reached its helper as `bash .github/workflows/scripts/<x>.sh`, which
    # cannot resolve -- there is no working tree, and inside a reusable
    # workflow a relative path resolves against the CALLER's checkout even
    # when there is one. Every consumer review died at exit 127 after posting
    # its comment, while the script's own unit tests stayed green because they
    # supply their own path from a job that does check the repo out.
    # gha#813 fixed that one step with a composite action; this assertion is
    # the guard against the shape recurring elsewhere, stated over every
    # checkout-less job rather than over post-review alone, since the trap is
    # the shape of the job and not the identity of it.
    for name, job in jobs.items():
        if any("actions/checkout" in u for u in uses_of(job)):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            run = step.get("run")
            if not isinstance(run, str):
                continue
            check(
                ".github/workflows/scripts/" not in run,
                f"job {name} checks nothing out, so its "
                f"{step.get('name', '<unnamed>')!r} step does not reach a "
                "script by repo-relative path (wrap it in a composite "
                "action, as classify-review-verdict does, or install it "
                "with install-gha-scripts)",
            )

    on = doc.get(True, doc.get("on")) or {}
    check(
        "pull_request_target" not in on,
        "the reusable workflow is pull_request_target-free (gha#235 already refuses forks)",
    )

    for name, job in jobs.items():
        if not job_uses_model(job):
            continue
        perms = job_permissions(job)
        for key, val in FORGE_WRITE.items():
            check(
                perms.get(key) != val,
                f"job {name} invokes the model and does not grant {key}: {val}",
            )

    if "gather-context" in jobs:
        check(
            not job_uses_model(jobs["gather-context"]),
            "gather-context does not invoke the model",
        )

    post_blob = str(post)
    check(
        "payload.outputs.pr_number" not in post_blob
        and not re.search(r"payload\.outputs\.repo(?:\s|}|$)", post_blob),
        "post-review does not take repo/PR identity from the model-job artifact",
    )
    check(
        any("parse-workflow-ref" in u for u in post_uses),
        "post-review re-parses the caller workflow ref (trusted targeting)",
    )
    compare_values = []
    for step in post.get("steps") or []:
        if not isinstance(step, dict):
            continue
        run = step.get("run")
        if not isinstance(run, str):
            continue
        compare_values.extend(re.findall(r'COMPARE="([^"]*)"', run))
    check(
        compare_values == ["${REVIEWED_HEAD:-$STASH_HEAD}"],
        "COMPARE is assigned exactly once to ${REVIEWED_HEAD:-$STASH_HEAD}",
    )
    target = next(
        (
            s
            for s in post.get("steps") or []
            if isinstance(s, dict) and s.get("id") == "target"
        ),
        None,
    )
    if target is not None:
        target_run = str(target.get("run") or "")
        check(
            "not posting an unverifiable review" in target_run,
            "live-head lookup fails closed when gh api cannot read the PR head",
        )
        fail_branch = re.search(
            r'if \[ -z "\$LIVE" \].*?exit 1',
            target_run,
            re.S,
        )
        check(
            fail_branch is not None
            and "stale=true" in fail_branch.group(0)
            and fail_branch.group(0).find("stale=true")
            < fail_branch.group(0).find("exit 1"),
            "unverifiable live-head writes stale=true before exit 1 "
            "(failure notice and collapse key on stale != true)",
        )
        # gha#679: with neither an event-pinned head nor a stash-head there is
        # no SHA to bound the review to, so an empty COMPARE must fail closed
        # rather than fall through to stale=false and a live-head stamp.
        empty_compare = re.search(
            r'if \[ -z "\$COMPARE" \].*?exit 1',
            target_run,
            re.S,
        )
        check(
            empty_compare is not None
            and "stale=true" in empty_compare.group(0)
            and empty_compare.group(0).find("stale=true")
            < empty_compare.group(0).find("exit 1"),
            "empty COMPARE fails closed, writing stale=true before exit 1 (gha#679)",
        )
        check(
            'reviewed_sha=$COMPARE' in target_run,
            "target exports reviewed_sha=$COMPARE for the posting step (gha#679)",
        )

    # gha#679: the comment stamps the SHA the stale test bounded, never a
    # later live-head fetch -- a later fetch can name a commit the model
    # never read.
    post_comment = next(
        (
            s
            for s in post.get("steps") or []
            if isinstance(s, dict) and s.get("id") == "post-comment"
        ),
        None,
    )
    if post_comment is None:
        check(False, "post-review has a post-comment step stamping the reviewed SHA")
    else:
        head_sha_env = " ".join(
            str((post_comment.get("env") or {}).get("HEAD_SHA") or "").split()
        )
        check(
            head_sha_env == "${{ steps.target.outputs.reviewed_sha }}",
            "post-comment stamps steps.target.outputs.reviewed_sha (gha#679)",
        )
        check(
            ".head.sha" not in str(post_comment.get("run") or ""),
            "post-comment has no live-head API fallback (gha#679)",
        )

    review_if = " ".join(str(review.get("if") or "").split())
    check(
        "github.event_name == 'workflow_dispatch' && "
        "needs.gather-context.outputs.dispatch-guard-blocked != 'true' && "
        "needs.gather-context.result != 'failure'" in review_if,
        "claude-review's dispatch arm excludes a failed gather-context (gha#679)",
    )
    # gha#704 review round 1: the exclusion must not ALSO apply to
    # pull_request events -- there reviewed-head comes from the event payload
    # independent of gather-context, so a recoverable stash failure would
    # silently skip a perfectly verifiable review. One occurrence, inside the
    # dispatch arm, is the correct shape; a second (top-level or
    # pull_request-arm) occurrence is the over-reach.
    check(
        review_if.count("needs.gather-context.result != 'failure'") == 1,
        "the failed-gather exclusion appears exactly once, scoped to the "
        "dispatch arm (gha#704)",
    )

    # gha#679: a renamed artifact on either side downloads nothing and lands
    # in the missing-artifact notice, silently. The pack composite's default
    # is claude-review-payload-<run_id>-<run_attempt> (pinned by its own
    # suite). The download takes the name from the review job's output, which a
    # re-run of failed jobs keeps while run_attempt goes up (gha#3155), and
    # falls back to that default. The pack call must not override it.
    download = next(
        (
            s
            for s in post.get("steps") or []
            if isinstance(s, dict) and "download-artifact" in str(s.get("uses") or "")
        ),
        None,
    )
    if download is None:
        check(False, "post-review downloads the payload artifact by name")
    else:
        dl_name = " ".join(str((download.get("with") or {}).get("name") or "").split())
        check(
            dl_name
            == "${{ needs.claude-review.outputs.payload-name || "
            "format('claude-review-payload-{0}-{1}', github.run_id, github.run_attempt) }}",
            "download takes the review job's payload name, or the pack default "
            "(gha#679, gha#3155)",
        )
    pack_step = next(
        (
            s
            for s in review.get("steps") or []
            if isinstance(s, dict) and "pack-review-payload" in str(s.get("uses") or "")
        ),
        None,
    )
    if pack_step is not None:
        check(
            (review.get("outputs") or {}).get("payload-name")
            == "${{ steps.%s.outputs.artifact-name }}" % pack_step.get("id"),
            "the review job outputs the pack step's artifact name (gha#3155)",
        )
        check(
            "artifact-name" not in (pack_step.get("with") or {}),
            "pack keeps the composite's default artifact name, matching the "
            "download (gha#679)",
        )

    # gha#541: denied_tools is agent-authored free text, so it reaches shell
    # only through env:/with: (runner substitution), never through a ${{ }}
    # interpolation inside a run: body, which is arbitrary command execution.
    interpolated = []
    for name, job in jobs.items():
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            run = step.get("run")
            if isinstance(run, str) and re.search(
                r"\$\{\{[^}]*denied_tools[^}]*\}\}", run
            ):
                interpolated.append(f"{name}/{step.get('id') or step.get('name')}")
    check(
        not interpolated,
        "denied_tools is never interpolated into a run: body (gha#541); "
        f"violations: {interpolated or 'none'}",
    )

    action = load_yaml(action_path)
    steps = action.get("runs", {}).get("steps") or []
    claude_step = next(
        (s for s in steps if isinstance(s, dict) and "claude_args" in s.get("with", {})),
        None,
    )
    if claude_step is None:
        die(f"{action_path}: no step with claude_args")
    with_block = claude_step["with"]
    check(
        "github_token" in with_block and str(with_block.get("github_token") or "").strip() != "",
        "run-claude-review-attempt forwards github_token (skips the App-token write exchange)",
    )
    token_val = str(with_block.get("github_token") or "")
    check(
        "github.token" in token_val or "inputs.github-token" in token_val,
        "forwarded github_token is the job token (github.token / inputs.github-token), not empty",
    )
    check(
        with_block.get("classify_inline_comments") == "false",
        "classify_inline_comments is false so the post-session posting "
        "step is skipped (false means post immediately during the "
        "session; that path is closed because neither "
        "mcp__github_inline_comment__ nor mcp__github__ is allowlisted, "
        "so prepareMcpConfig does not start the server; "
        "anthropics/claude-code-action #1048)",
    )
    claude_args = with_block["claude_args"]
    match = re.search(r'--allowedTools\s+"([^"]*)"', claude_args)
    if not match:
        die(" --allowedTools not found in claude_args")
    allowed = [t.strip() for t in match.group(1).split(",") if t.strip()]
    check(
        INLINE_TOOL not in allowed,
        "the inline-comment MCP tool is not allowlisted on the model job",
    )
    check(
        not any(
            t.startswith("mcp__github_inline_comment__") or t.startswith("mcp__github__")
            for t in allowed
        ),
        "neither mcp__github_inline_comment__ nor mcp__github__ is allowlisted "
        "(either prefix starts the inline-comment MCP server)",
    )

    # gha#852: the prompt's two review-data templates (hidden comment and
    # visible fence, required identical) take commit_sha from the ONE
    # reviewed-commit input, and the prompt names that same input as the
    # commit under review. The whole-file scan is the negative half: an
    # expression reading github.sha anywhere in the composite, or a shell
    # read of GITHUB_SHA, is the merge-ref source the input replaces.
    check(
        "reviewed-commit" in (action.get("inputs") or {}),
        "run-claude-review-attempt declares a reviewed-commit input (gha#852)",
    )
    prompt = str(with_block.get("prompt") or "")
    # gha#2394: GitHub refuses a `with:` value holding an expression once it
    # passes 21,000 characters ("Exceeded max expression length 21000"),
    # which fails every review before it starts. Static prompt text belongs
    # in review-guidance.txt, which reaches the prompt as a step output.
    # Ported from gha#2396.
    long_values = {
        key: len(value)
        for key, value in with_block.items()
        if isinstance(value, str) and "${{" in value and len(value) >= 21000
    }
    check(
        not long_values,
        "no with: value of the review step reaches GitHub's 21,000-character "
        f"expression cap (gha#2394); got {long_values}",
    )
    commit_sha_values = re.findall(r'"commit_sha":\s*"([^"\n]*)"', prompt)
    check(
        len(commit_sha_values) == 2
        and len(set(commit_sha_values)) == 1
        and "inputs.reviewed-commit" in commit_sha_values[0],
        "both review-data commit_sha templates interpolate inputs.reviewed-commit, "
        f"identically (gha#852); got {commit_sha_values}",
    )
    check(
        re.search(r"Commit under review:.*inputs\.reviewed-commit", prompt) is not None,
        "the prompt names the commit under review from inputs.reviewed-commit (gha#852)",
    )
    action_text = action_path.read_text(encoding="utf-8")
    check(
        re.search(r"\$\{\{[^}]*\bgithub\.sha\b", action_text) is None
        and re.search(r"\$\{?GITHUB_SHA\b", action_text) is None,
        "run-claude-review-attempt never reads github.sha / $GITHUB_SHA "
        "(the ephemeral merge ref on a pull_request event; gha#852)",
    )

    if workflow_path.name == "claude-code-review.yml":
        root = workflow_path.resolve().parent.parent.parent
        example = root / "examples" / "claude-code-review.yml"
        if example.is_file():
            ex = load_yaml(example)
            review_job = ((ex or {}).get("jobs") or {}).get("review") or {}
            check(
                job_permissions(review_job).get("actions") == "read",
                "examples/claude-code-review.yml grants actions: read "
                "(caller token; unspecified scopes are none)",
            )
            check(
                job_permissions(review_job).get("checks") == "read",
                "examples/claude-code-review.yml grants checks: read "
                "(required by @v2, and by @v3's model job -- gha#833)",
            )
        grant_list_re = (
            r"`claude-code-review`[\s\S]{0,80}?grant[s]? "
            r"(`contents: read`[\s\S]{0,250}?)(?:and either|and add)"
        )
        for rel, pattern, message in (
            (
                "README.md",
                grant_list_re,
                "README.md claude-code-review grant lists actions: read",
            ),
            (
                "website/permissions.qmd",
                grant_list_re,
                "website/permissions.qmd claude-code-review grant lists actions: read",
            ),
            (
                "website/reference/claude-code-review.qmd",
                r"## Permissions\n+Grant (`contents: read`[\s\S]{0,250}?)(?:and either|and add)",
                "website/reference/claude-code-review.qmd Permissions lists actions: read",
            ),
        ):
            path = root / rel
            if not path.is_file():
                # A missing or renamed doc would otherwise skip every
                # assertion about it without recording anything.
                check(False, f"{rel} exists (grant-list parity target)")
                continue
            blob = path.read_text(encoding="utf-8")
            m = re.search(pattern, blob)
            listed = m.group(1) if m else ""
            check("actions: read" in listed, message)
            check(
                "checks: read" in listed,
                message.replace("actions: read", "checks: read"),
            )
        ref = root / "website" / "reference" / "claude-code-review.qmd"
        check(ref.is_file(), "website/reference/claude-code-review.qmd exists")
        if ref.is_file():
            # Only `key: value` lines indented like the block's own entries
            # may sit between `permissions:` and the grant, so a grant that
            # merely appears somewhere later in the file does not count.
            # The trailing-comment tolerance has to cover the INTERMEDIATE
            # lines as well as the target: with it on the target alone the
            # assertion passes only while the annotated grant happens to be
            # last, so a pure reorder that changes no grant turns it red
            # (mutation-confirmed, gha#832 review round 4).
            perm_block = (
                r"permissions:\n"
                r"(?:      (?:[a-z-]+: [a-z-]+(?: +#[^\n]*)?|#[^\n]*)\n)*?      "
            )
            ref_blob = ref.read_text(encoding="utf-8")
            check(
                re.search(perm_block + r"actions: read(?:$| )", ref_blob, re.M)
                is not None,
                "website/reference/claude-code-review.qmd Example grants actions: read",
            )
            check(
                re.search(perm_block + r"checks: read(?:$| )", ref_blob, re.M)
                is not None,
                "website/reference/claude-code-review.qmd Example grants checks: read",
            )
        # All FOUR copies of the model-scope parenthetical, not just this
        # one: anchoring a single file left the natural reversal (appending
        # `/ \`checks: read\`` to the same parenthetical) green in the other
        # three (mutation-confirmed, gha#832 review round 4).
        for rel in (
            "README.md",
            "website/permissions.qmd",
            "website/reference/claude-code-review.qmd",
            "website/workflows.qmd",
        ):
            doc = root / rel
            if not doc.is_file():
                check(False, f"{rel} exists (model-scope parity target)")
                continue
            check(
                re.search(
                    r"`issues`\s*/\s*`actions`\s*/\s*`checks: read`\)",
                    doc.read_text(encoding="utf-8"),
                )
                is not None,
                f"{rel} model-scope list ends at checks: read "
                "(the model job holds checks: read again as of v3 -- gha#833)",
            )

        dogfood = root / ".github" / "workflows" / "claude-review.yml"
        check(dogfood.is_file(), ".github/workflows/claude-review.yml exists")
        if dogfood.is_file():
            df = load_yaml(dogfood)
            df_jobs = (df or {}).get("jobs") or {}
            df_review = next(
                (
                    job for job in df_jobs.values()
                    if isinstance(job, dict)
                    and "claude-code-review.yml" in str(job.get("uses", ""))
                ),
                {},
            )
            check(
                job_permissions(df_review).get("checks") == "read",
                ".github/workflows/claude-review.yml caller grants checks: read",
            )

    # The self-test fixtures are minimal workflows with no attempt steps,
    # so only the real workflow is held to this.
    if time_limits:
        check_attempt_time_limits(review, workflow_path)
        check_no_gh_bot_login_compare(workflow_path)

    if FAILURES:
        print(
            f"::error::{len(FAILURES)} review-job-split assertion(s) failed",
            file=sys.stderr,
        )
        return 1
    print("\nAll review-job-split assertions passed.")
    return 0


def run_self_test() -> int:
    script = pathlib.Path(__file__).resolve()

    actions_default: list[pathlib.Path] = []

    def run(
        workflow: pathlib.Path,
        action: pathlib.Path,
        actions_dir: pathlib.Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(script),
                "--workflow",
                str(workflow),
                "--action",
                str(action),
                "--actions-dir",
                str(actions_dir or actions_default[0]),
            ],
            capture_output=True,
            text=True,
        )

    def expect(label: str, result: subprocess.CompletedProcess[str], should_pass: bool, needle: str | None = None) -> int:
        passed = result.returncode == 0
        if passed != should_pass:
            print(
                f"::error::{label}: expected {'pass' if should_pass else 'failure'}, "
                f"got exit {result.returncode}\n{result.stdout}{result.stderr}",
                file=sys.stderr,
            )
            return 1
        blob = result.stdout + result.stderr
        if needle and needle not in blob:
            print(
                f"::error::{label}: expected output to mention {needle!r}\n{blob}",
                file=sys.stderr,
            )
            return 1
        print(f"OK   {label}")
        return 0

    print("Running run-review-job-split-tests offline unit tests...")
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        good_wf = root / "good.yml"
        pack_if = (
            "!cancelled() && "
            "(steps.selfmod.outputs.self_mod == 'true' || "
            "steps.resolve-final.outcome == 'success' || "
            "steps.resolve-final.outcome == 'failure')"
        )
        notice_if = (
            "!cancelled() && "
            "steps.target.outputs.stale != 'true' && "
            "(steps.payload.outputs.resolve_outcome == 'failure' || "
            "(steps.download.outcome != 'success' && "
            "(needs.claude-review.result == 'success' || "
            "needs.claude-review.result == 'failure')))"
        )
        review_conc = (
            "    concurrency:\n"
            "      group: claude-review-${{ (github.event_name == 'workflow_dispatch' && (github.ref_name == github.event.repository.default_branch || github.ref == format('refs/heads/{0}', github.event.repository.default_branch))) && 'default-' || '' }}${{ github.event.pull_request.number || inputs.pr-number }}\n"
            "      cancel-in-progress: true\n"
        )
        stash_conc = (
            "    concurrency:\n"
            "      group: claude-review-stash-${{ github.event.pull_request.number || inputs.pr-number }}\n"
            "      cancel-in-progress: false\n"
            "      queue: max\n"
        )
        good_wf.write_text(
            f"""
on:
  workflow_call: {{}}
jobs:
  preempt-previous:
{review_conc}    permissions: {{}}
    steps:
      - run: echo cancel predecessor
  gather-context:
    needs: preempt-previous
{stash_conc}    permissions:
      pull-requests: write
      issues: write
    steps:
      - id: stash
        run: |
          echo "stashed=true" >> "$GITHUB_OUTPUT"
          gh api -X DELETE "repos/$REPO/pulls/1/requested_reviewers" || true
  claude-review:
    if: >-
      always() &&
      needs.gather-context.result != 'skipped' &&
      needs.gather-context.result != 'cancelled' &&
      (
        (github.event_name == 'workflow_dispatch' && needs.gather-context.outputs.dispatch-guard-blocked != 'true' && needs.gather-context.result != 'failure') ||
        github.event_name != 'workflow_dispatch'
      )
{review_conc}    outputs:
      reviewed-head: ${{{{ github.event.pull_request.head.sha }}}}
      payload-name: ${{{{ steps.pack.outputs.artifact-name }}}}
    env:
      REVIEWED_COMMIT: ${{{{ github.event.pull_request.head.sha || needs.gather-context.outputs.stash-head }}}}
    permissions:
      contents: read
      pull-requests: read
      issues: read
      actions: read
      checks: read
    steps:
      - uses: Morrison-Lab/gha/.github/actions/run-claude-review-attempt@v2
        with:
          reviewed-commit: ${{{{ env.REVIEWED_COMMIT }}}}
      # `pack_if` reads steps.selfmod.outputs.self_mod, so the id has to
      # exist or the dangling-read check refuses it -- as it would on the
      # real workflow, where a `run:` step declares it.
      - id: selfmod
        run: echo "self_mod=false" >> "$GITHUB_OUTPUT"
      - id: fail-check
        uses: Morrison-Lab/gha/.github/actions/run-review-guard@v2
      - run: echo "$FC_QUOTA_REASON"
        env:
          FC_QUOTA_REASON: ${{{{ steps.fail-check.outputs.quota_reason }}}}
      - id: sum-cost
        uses: ./.github/actions/sum-costs
      - run: echo "$TOTAL"
        env:
          TOTAL: ${{{{ steps.sum-cost.outputs.total }}}}
      - id: pack
        uses: Morrison-Lab/gha/.github/actions/pack-review-payload@v2
        if: "{pack_if}"
  post-review:
    needs: claude-review
    if: "{POST_REVIEW_IF}"
{stash_conc}    outputs:
      stale: ${{{{ steps.target.outputs.stale }}}}
    permissions:
      pull-requests: write
      issues: write
      actions: read
    steps:
      - uses: Morrison-Lab/gha/.github/actions/parse-workflow-ref@v2
      # Likewise for `notice_if`'s steps.payload.outputs.resolve_outcome.
      - id: payload
        run: echo "resolve_outcome=success" >> "$GITHUB_OUTPUT"
      - uses: actions/download-artifact@v4
        with:
          name: ${{{{ needs.claude-review.outputs.payload-name || format('claude-review-payload-{{0}}-{{1}}', github.run_id, github.run_attempt) }}}}
      - name: Require the payload artifact on a finished review
        if: needs.claude-review.result == 'success' && steps.download.outcome == 'failure'
        run: exit 1
      - uses: Morrison-Lab/gha/.github/actions/report-review-failure@v2
        if: "{notice_if}"
      - id: target
        run: |
          if [ -z "$LIVE" ] || [ "$LIVE" = "null" ]; then
            echo "stale=true" >> "$GITHUB_OUTPUT"
            echo "not posting an unverifiable review"
            exit 1
          fi
          COMPARE="${{REVIEWED_HEAD:-$STASH_HEAD}}"
          if [ -z "$COMPARE" ]; then
            echo "stale=true" >> "$GITHUB_OUTPUT"
            echo "no reviewed SHA"
            exit 1
          fi
          echo "reviewed_sha=$COMPARE" >> "$GITHUB_OUTPUT"
      - id: post-comment
        env:
          HEAD_SHA: ${{{{ steps.target.outputs.reviewed_sha }}}}
        run: |
          echo "Reviewed commit: $HEAD_SHA"
  require-review:
    needs: [claude-review, post-review]
    if: always() && !(needs.post-review.result == 'success' && fromJSON(needs.post-review.outputs.stale || 'false')) && !(fromJSON(needs.claude-review.outputs.quota_exhausted || 'false') || fromJSON(needs.claude-review.outputs.self_mod || 'false'))
    steps:
      - run: echo ok
  require-clean-verdict:
    needs: [claude-review, post-review]
    if: always() && !(needs.post-review.result == 'success' && fromJSON(needs.post-review.outputs.stale || 'false'))
    steps:
      - env:
          QUOTA_EXHAUSTED: ${{{{ needs.claude-review.outputs.quota_exhausted }}}}
          SELF_MOD: ${{{{ needs.claude-review.outputs.self_mod }}}}
        run: |
          if a; then exit 1; fi
          if b; then exit 1; fi
          if c; then exit 1; fi
          if d; then exit 1; fi
"""
        )
        good_action = root / "action.yml"
        good_action.write_text(
            """
inputs:
  reviewed-commit:
    required: false
    default: ''
runs:
  using: composite
  steps:
    - uses: anthropics/claude-code-action@main
      with:
        github_token: ${{ inputs.github-token }}
        classify_inline_comments: 'false'
        claude_args: >-
          --allowedTools
          "Bash,Edit(//tmp/**),WebFetch,WebSearch"
        prompt: |
          **Commit under review:** ${{ inputs.reviewed-commit }}
          <!-- review-data:
          "commit_sha": "${{ inputs.reviewed-commit || '<sha>' }}",
          -->
          ```json
          "commit_sha": "${{ inputs.reviewed-commit || '<sha>' }}",
          ```
"""
        )
        # gha#804/gha#806: the template reads one output from each of three
        # composites -- run-review-guard and pack-review-payload through the
        # tagged remote `uses:` form, sum-costs through the local `./` form --
        # and each fixture
        # action declares its output. The mutations below drop one
        # declaration at a time, so each proves its own `uses:` spelling is
        # mapped and that a composite other than the guard is checked.
        def make_actions(dirname: str, outputs: dict[str, list[str]]) -> pathlib.Path:
            base = root / dirname
            for action, names in outputs.items():
                block = "".join(
                    f"  {n}:\n    value: ${{{{ steps.run.outputs.{n} }}}}\n" for n in names
                )
                (base / action).mkdir(parents=True)
                (base / action / "action.yml").write_text(
                    f"outputs:\n{block}runs:\n  using: composite\n  steps: []\n"
                )
            return base

        good_outputs = {
            "run-review-guard": ["quota_exhausted", "quota_reason"],
            "sum-costs": ["total"],
            "pack-review-payload": ["artifact-name"],
        }
        actions_default.append(make_actions("actions", good_outputs))
        failures += expect(
            "good split passes",
            run(good_wf, good_action),
            True,
            "Examined 3 step/output pair(s) across 3 composite(s)",
        )
        guard_undeclared = make_actions(
            "actions-guard-undeclared",
            {**good_outputs, "run-review-guard": ["quota_exhausted"]},
        )
        failures += expect(
            "guard output read by the workflow but not declared fails",
            run(good_wf, good_action, guard_undeclared),
            False,
            "steps.fail-check.outputs.quota_reason is declared in run-review-guard/action.yml",
        )
        sum_undeclared = make_actions(
            "actions-sum-undeclared",
            {**good_outputs, "sum-costs": []},
        )
        failures += expect(
            "a composite other than the guard with an undeclared output fails",
            run(good_wf, good_action, sum_undeclared),
            False,
            "steps.sum-cost.outputs.total is declared in sum-costs/action.yml",
        )
        sum_absent = make_actions(
            "actions-sum-absent",
            {name: names for name, names in good_outputs.items() if name != "sum-costs"},
        )
        failures += expect(
            "a read of a composite with no local action.yml fails",
            run(good_wf, good_action, sum_absent),
            False,
            "steps.sum-cost.outputs.total:",
        )
        # A whole-line comment naming an output nobody declares must not
        # register as a read; a trailing comment would (docstring).
        commented_read = root / "commented-read.yml"
        commented_read.write_text(
            good_wf.read_text().replace(
                "      - id: sum-cost\n",
                "      # steps.sum-cost.outputs.nonexistent is deliberately not read\n"
                "      - id: sum-cost\n",
                1,
            )
        )
        failures += expect(
            "a whole-line comment naming an undeclared output still passes",
            run(commented_read, good_action),
            True,
            "Examined 3 step/output pair(s)",
        )
        ambiguous_id = root / "ambiguous-id.yml"
        ambiguous_id.write_text(
            good_wf.read_text().replace(
                "      - id: sum-cost\n        uses: ./.github/actions/sum-costs\n",
                "      - id: sum-cost\n        uses: ./.github/actions/sum-costs\n"
                "      - id: sum-cost\n"
                "        uses: Morrison-Lab/gha/.github/actions/extract-total-cost@v2\n",
                1,
            )
        )
        failures += expect(
            "one step id naming two composites is refused",
            run(ambiguous_id, good_action),
            False,
            "names more than one composite",
        )
        # Both ids still EXIST here -- they just name third-party actions, so
        # nothing maps to a composite. Deleting the ids instead would trip the
        # dangling-id check first and this case would go red without ever
        # reaching the zero-pairs guard it exists to pin.
        unmapped_reads = root / "unmapped-reads.yml"
        unmapped_reads.write_text(
            good_wf.read_text()
            .replace(
                "        uses: Morrison-Lab/gha/.github/actions/run-review-guard@v2",
                "        uses: actions/checkout@v4",
                1,
            )
            .replace(
                "        uses: ./.github/actions/sum-costs",
                "        uses: actions/checkout@v4",
                1,
            )
            .replace(
                "        uses: Morrison-Lab/gha/.github/actions/pack-review-payload@v2",
                "        uses: elsewhere/pack-review-payload@v2",
                1,
            )
        )
        failures += expect(
            "a scan that maps no read to a composite fails rather than passing vacuously",
            run(unmapped_reads, good_action),
            False,
            "examined at least one step/output pair",
        )
        # A read whose id no step declares is inert on a live run, so it is
        # refused rather than skipped for want of a composite to check.
        dangling_read = root / "dangling-read.yml"
        dangling_read.write_text(
            good_wf.read_text().replace(
                "steps.sum-cost.outputs.total", "steps.sum_cost.outputs.total", 1
            )
        )
        failures += expect(
            "a read naming a step id no step declares is refused",
            run(dangling_read, good_action),
            False,
            "some step declares id 'sum_cost'",
        )
        # A composite in a nested directory is mapped, not silently skipped.
        nested_actions = make_actions(
            "actions-nested",
            {**good_outputs, "nested/sum-costs": []},
        )
        nested_wf = root / "nested-composite.yml"
        nested_wf.write_text(
            good_wf.read_text().replace(
                "        uses: ./.github/actions/sum-costs",
                "        uses: ./.github/actions/nested/sum-costs",
                1,
            )
        )
        failures += expect(
            "a nested composite path is mapped and its undeclared output fails",
            run(nested_wf, good_action, nested_actions),
            False,
            "steps.sum-cost.outputs.total is declared in nested/sum-costs/action.yml",
        )

        bad_write = root / "bad-write.yml"
        bad_write.write_text(
            good_wf.read_text().replace(
                "      pull-requests: read\n",
                "      pull-requests: write\n",
                1,
            )
        )
        failures += expect(
            "write on the model job fails",
            run(bad_write, good_action),
            False,
            "claude-review does not grant pull-requests: write",
        )

        no_token = root / "no-token.yml"
        no_token.write_text(
            good_action.read_text().replace(
                "        github_token: ${{ inputs.github-token }}\n",
                "",
            )
        )
        failures += expect(
            "missing github_token forwarding fails",
            run(good_wf, no_token),
            False,
            "forwards github_token",
        )

        with_inline = root / "inline.yml"
        with_inline.write_text(
            good_action.read_text().replace(
                '"Bash,Edit(//tmp/**),WebFetch,WebSearch"',
                '"mcp__github_inline_comment__create_inline_comment,Bash"',
            )
        )
        failures += expect(
            "inline-comment MCP on the allowlist fails",
            run(good_wf, with_inline),
            False,
            "inline-comment MCP tool is not allowlisted",
        )

        with_github_mcp = root / "github-mcp.yml"
        with_github_mcp.write_text(
            good_action.read_text().replace(
                '"Bash,Edit(//tmp/**),WebFetch,WebSearch"',
                '"mcp__github__create_pull_request,Bash"',
            )
        )
        failures += expect(
            "mcp__github__ prefix on the allowlist fails",
            run(good_wf, with_github_mcp),
            False,
            "mcp__github__",
        )

        classify_true = root / "classify-true.yml"
        classify_true.write_text(
            good_action.read_text().replace(
                "        classify_inline_comments: 'false'\n",
                "        classify_inline_comments: 'true'\n",
            )
        )
        failures += expect(
            "classify_inline_comments true fails (would run the post-session poster)",
            run(good_wf, classify_true),
            False,
            "classify_inline_comments is false",
        )

        classify_omitted = root / "classify-omitted.yml"
        classify_omitted.write_text(
            good_action.read_text().replace(
                "        classify_inline_comments: 'false'\n",
                "",
            )
        )
        failures += expect(
            "omitting classify_inline_comments fails",
            run(good_wf, classify_omitted),
            False,
            "classify_inline_comments is false",
        )

        write_all = root / "write-all.yml"
        write_all.write_text(
            good_wf.read_text().replace(
                "    permissions:\n"
                "      contents: read\n"
                "      pull-requests: read\n"
                "      issues: read\n"
                "      actions: read\n"
                "      checks: read\n",
                "    permissions: write-all\n",
                1,
            )
        )
        failures += expect(
            "permissions: write-all on the model job fails",
            run(write_all, good_action),
            False,
            "claude-review does not grant pull-requests: write",
        )

        # The write-all case above is caught by a DIFFERENT assertion (the
        # pull-requests: write one), so nothing in this suite demonstrated
        # that the exact-set check fires on an ADDED scope -- which is the
        # regression it exists for. gha#831's incident was exactly one added
        # read scope, so the case has to be an addition, not a replacement.
        # checks: read is now part of the v3 baseline (gha#833), so the
        # added scope has to be something else entirely to still exercise
        # an addition rather than restoring what #831 already covers.
        added_scope = root / "added-scope.yml"
        added_scope.write_text(
            good_wf.read_text().replace(
                "      checks: read\n",
                "      checks: read\n      security-events: read\n",
                1,
            )
        )
        failures += expect(
            "an added scope on the model job fails",
            run(added_scope, good_action),
            False,
            "claude-review requests exactly",
        )

        # The mirror of added_scope: DROPPING checks: read from the v3
        # baseline has to fail too, since that's the actual regression this
        # change guards against going forward -- losing gha#833's fix by a
        # careless future edit, the same way #831 lost it once already.
        dropped_checks = root / "dropped-checks.yml"
        dropped_checks.write_text(
            good_wf.read_text().replace(
                "      actions: read\n      checks: read\n",
                "      actions: read\n",
                1,
            )
        )
        failures += expect(
            "dropping checks: read from the model job fails",
            run(dropped_checks, good_action),
            False,
            "claude-review requests exactly",
        )

        empty_token = root / "empty-token.yml"
        empty_token.write_text(
            good_action.read_text().replace(
                "        github_token: ${{ inputs.github-token }}\n",
                "        github_token: ''\n",
            )
        )
        failures += expect(
            "empty github_token forwarding fails",
            run(good_wf, empty_token),
            False,
            "job token",
        )

        model_in_gather = root / "model-in-gather.yml"
        model_in_gather.write_text(
            good_wf.read_text().replace(
                "      - id: stash\n",
                "      - uses: Morrison-Lab/gha/.github/actions/run-claude-review-attempt@v2\n"
                "      - id: stash\n",
                1,
            )
        )
        failures += expect(
            "model in a writable gather-context job fails",
            run(model_in_gather, good_action),
            False,
            "gather-context does not invoke the model",
        )

        with_prt = root / "prt.yml"
        with_prt.write_text(
            good_wf.read_text().replace(
                "  workflow_call: {}",
                "  workflow_call: {}\n  pull_request_target:",
            )
        )
        failures += expect(
            "pull_request_target fails",
            run(with_prt, good_action),
            False,
            "pull_request_target-free",
        )

        with_id_token = root / "id-token.yml"
        with_id_token.write_text(
            good_wf.read_text().replace(
                "      actions: read\n",
                "      actions: read\n      id-token: write\n",
                1,
            )
        )
        failures += expect(
            "id-token: write on the model job fails",
            run(with_id_token, good_action),
            False,
            "claude-review does not grant id-token: write",
        )

        no_pack_if = root / "no-pack-if.yml"
        no_pack_if.write_text(
            good_wf.read_text().replace(
                f'        if: "{pack_if}"\n',
                "",
            )
        )
        failures += expect(
            "omitting pack if: (default success() gate) fails",
            run(no_pack_if, good_action),
            False,
            "pack runs under !cancelled()",
        )

        success_gate = root / "success-gate.yml"
        success_gate.write_text(
            good_wf.read_text().replace(
                f'        if: "{pack_if}"\n',
                "        if: success()\n",
            )
        )
        failures += expect(
            "pack if: success() still fails",
            run(success_gate, good_action),
            False,
            "pack runs under !cancelled()",
        )

        bool_if = root / "bool-if.yml"
        bool_if.write_text(
            good_wf.read_text().replace(
                f'        if: "{pack_if}"\n',
                "        if: true\n",
            )
        )
        failures += expect(
            "boolean pack if: fails",
            run(bool_if, good_action),
            False,
            "expected a string",
        )

        flipped_failure = root / "flipped-failure.yml"
        flipped_failure.write_text(
            good_wf.read_text().replace(
                "steps.resolve-final.outcome == 'failure'",
                "steps.resolve-final.outcome != 'failure'",
                1,
            )
        )
        failures += expect(
            "negated resolve-final failure comparison fails",
            run(flipped_failure, good_action),
            False,
            "resolve-final.outcome == 'failure'",
        )

        late_sha = root / "late-sha.yml"
        late_sha.write_text(
            good_wf.read_text().replace(
                "github.event.pull_request.head.sha",
                "steps.stash.outputs.head_before",
                1,
            )
        )
        failures += expect(
            "reviewed-head from a later API fetch fails",
            run(late_sha, good_action),
            False,
            "exactly github.event.pull_request.head.sha",
        )

        stash_only = root / "stash-only.yml"
        stash_only.write_text(
            good_wf.read_text().replace(
                'COMPARE="${REVIEWED_HEAD:-$STASH_HEAD}"',
                'COMPARE="$STASH_HEAD"',
                1,
            )
        )
        failures += expect(
            "stale check using only gather stash-head fails",
            run(stash_only, good_action),
            False,
            "COMPARE is assigned exactly once",
        )

        extra_fallback = root / "extra-fallback.yml"
        extra_fallback.write_text(
            good_wf.read_text().replace(
                "github.event.pull_request.head.sha",
                "github.event.pull_request.head.sha || steps.stash.outputs.head_before",
                1,
            )
        )
        failures += expect(
            "reviewed-head with a later-SHA fallback fails",
            run(extra_fallback, good_action),
            False,
            "exactly github.event.pull_request.head.sha",
        )

        second_compare = root / "second-compare.yml"
        second_compare.write_text(
            good_wf.read_text().replace(
                'COMPARE="${REVIEWED_HEAD:-$STASH_HEAD}"',
                'COMPARE="${REVIEWED_HEAD:-$STASH_HEAD}"\n          COMPARE="$STASH_HEAD"',
                1,
            )
        )
        failures += expect(
            "a later COMPARE=$STASH_HEAD assignment fails",
            run(second_compare, good_action),
            False,
            "COMPARE is assigned exactly once",
        )

        payload_only_notice = root / "payload-only-notice.yml"
        payload_only_notice.write_text(
            good_wf.read_text().replace(
                f'        if: "{notice_if}"\n',
                "        if: steps.payload.outputs.resolve_outcome == 'failure'\n",
            )
        )
        failures += expect(
            "failure-notice gated only on payload resolve_outcome fails",
            run(payload_only_notice, good_action),
            False,
            "download.outcome != 'success'",
        )

        anded_notice = root / "anded-notice.yml"
        anded_notice.write_text(
            good_wf.read_text().replace(
                "resolve_outcome == 'failure' || ",
                "resolve_outcome == 'failure' && ",
                1,
            )
        )
        failures += expect(
            "AND between resolve_outcome and download.outcome fails",
            run(anded_notice, good_action),
            False,
            "ORs the loaded no-verdict path",
        )

        no_success_arm = root / "no-success-arm.yml"
        no_success_arm.write_text(
            good_wf.read_text().replace(
                "(needs.claude-review.result == 'success' || "
                "needs.claude-review.result == 'failure')",
                "(needs.claude-review.result == 'failure')",
                1,
            )
        )
        failures += expect(
            "dropping the success arm of the missing-artifact path fails",
            run(no_success_arm, good_action),
            False,
            "includes a successful review",
        )

        no_cancelled_guard = root / "no-cancelled-guard.yml"
        no_cancelled_guard.write_text(
            good_wf.read_text().replace(
                f'        if: "{notice_if}"\n',
                '        if: "' + notice_if.replace("!cancelled() && ", "", 1) + '"\n',
            )
        )
        failures += expect(
            "omitting !cancelled() on the failure notice fails",
            run(no_cancelled_guard, good_action),
            False,
            "failure-notice runs under !cancelled()",
        )

        skipped_is_miss = root / "skipped-is-miss.yml"
        skipped_is_miss.write_text(
            good_wf.read_text().replace(
                "steps.download.outcome == 'failure'",
                "steps.download.outcome != 'success'",
                1,
            )
        )
        failures += expect(
            "treating a skipped download as a missing artifact fails",
            run(skipped_is_miss, good_action),
            False,
            "does not treat a skipped download as a miss",
        )

        gather_on_review_group = root / "gather-on-review-group.yml"
        gather_on_review_group.write_text(
            good_wf.read_text().replace(stash_conc, review_conc, 1)
        )
        failures += expect(
            "gather-context on the canceling review group fails",
            run(gather_on_review_group, good_action),
            False,
            "does not share the canceling review group",
        )

        superseded_arm = POST_REVIEW_IF.split(" && ", 2)[2]
        for label, replacement in (
            ("post-review without the superseded-run skip fails",
             "always() && needs.gather-context.result != 'skipped'"),
            ("post-review with the skip OR-ed in, not AND-ed, fails",
             f"always() || {superseded_arm}"),
        ):
            mutant = root / f"post-if-{len(label)}.yml"
            mutant.write_text(
                good_wf.read_text().replace(POST_REVIEW_IF, replacement, 1)
            )
            failures += expect(
                label,
                run(mutant, good_action),
                False,
                "skips a superseded run that stashed nothing",
            )

        # A condition wrong in both the workflow and POST_REVIEW_IF still has
        # to fail: the matrix evaluates the expression, not its text.
        # A backslash-ended literal is valid GitHub syntax that Python would
        # misread, so the evaluator must refuse it rather than answer.
        try:
            eval_post_review_if(
                "'a\\' == 'or(1).__class__.__name__==\"int\"#'",
                "skipped", "skipped", "",
            )
        except ValueError:
            print("OK   the gate evaluator refuses a backslash in a literal")
        else:
            print("::error::the gate evaluator accepted a backslash literal",
                  file=sys.stderr)
            failures += 1
        if post_review_matrix_errors(POST_REVIEW_IF):
            print("::error::POST_REVIEW_IF fails its own matrix", file=sys.stderr)
            failures += 1
        else:
            print("OK   POST_REVIEW_IF passes the result matrix")
        for label, expr in (
            ("matrix catches a gate that ignores a cancelled review job",
             "always() && needs.gather-context.result != 'skipped' && "
             "(needs.gather-context.outputs.stashed == 'true' || "
             "needs.gather-context.result != 'cancelled')"),
            ("matrix catches a gate that skips a stashed run",
             "always() && needs.gather-context.result != 'skipped' && "
             "needs.gather-context.result != 'cancelled' && "
             "needs.claude-review.result != 'cancelled'"),
        ):
            if post_review_matrix_errors(expr):
                print(f"OK   {label}")
            else:
                print(f"::error::{label}: the matrix passed it", file=sys.stderr)
                failures += 1

        late_mark = root / "late-stash-mark.yml"
        late_mark.write_text(
            good_wf.read_text().replace(
                '          echo "stashed=true" >> "$GITHUB_OUTPUT"\n'
                '          gh api -X DELETE "repos/$REPO/pulls/1/requested_reviewers" || true\n',
                '          gh api -X DELETE "repos/$REPO/pulls/1/requested_reviewers" || true\n'
                '          echo "stashed=true" >> "$GITHUB_OUTPUT"\n',
                1,
            )
        )
        failures += expect(
            "writing stashed=true after the reviewer DELETE fails",
            run(late_mark, good_action),
            False,
            "writes stashed=true before the reviewer DELETE",
        )

        stash_cancels = root / "stash-cancels.yml"
        stash_cancels.write_text(
            good_wf.read_text().replace(
                "      cancel-in-progress: false\n",
                "      cancel-in-progress: true\n",
                1,
            )
        )
        failures += expect(
            "cancel-in-progress on the stash group fails",
            run(stash_cancels, good_action),
            False,
            "does not cancel in-progress writes",
        )

        queue_parts = good_wf.read_text().split("      queue: max\n")
        assert len(queue_parts) == 3, "fixture has one queue line per stash job"
        for index, job in enumerate(("gather-context", "post-review")):
            kept = ["      queue: max\n"] * 2
            kept[index] = ""
            single_queue = root / f"single-queue-{job}.yml"
            single_queue.write_text(
                queue_parts[0] + kept[0] + queue_parts[1] + kept[1]
                + queue_parts[2]
            )
            failures += expect(
                f"{job} with one pending slot in the stash group fails",
                run(single_queue, good_action),
                False,
                f"{job} sets `queue: max`",
            )

        no_preempt = root / "no-preempt.yml"
        no_preempt.write_text(
            good_wf.read_text().replace(
                "  preempt-previous:\n"
                + review_conc
                + "    permissions: {}\n"
                + "    steps:\n"
                + "      - run: echo cancel predecessor\n",
                "",
                1,
            ).replace(
                "    needs: preempt-previous\n",
                "",
                1,
            )
        )
        failures += expect(
            "omitting preempt-previous fails",
            run(no_preempt, good_action),
            False,
            "preempt-previous cancels a superseded model job before stash",
        )

        live_head_open = root / "live-head-open.yml"
        live_head_open.write_text(
            good_wf.read_text().replace(
                '            echo "not posting an unverifiable review"\n',
                "",
                1,
            )
        )
        failures += expect(
            "live-head lookup that can fail open fails",
            run(live_head_open, good_action),
            False,
            "fails closed when gh api cannot read the PR head",
        )

        no_stale_before_exit = root / "no-stale-before-exit.yml"
        no_stale_before_exit.write_text(
            good_wf.read_text().replace(
                '            echo "stale=true" >> "$GITHUB_OUTPUT"\n',
                "",
                1,
            )
        )
        failures += expect(
            "unverifiable live-head without stale=true before exit 1 fails",
            run(no_stale_before_exit, good_action),
            False,
            "writes stale=true before exit 1",
        )

        notice_without_stale = root / "notice-without-stale.yml"
        notice_without_stale.write_text(
            good_wf.read_text().replace(
                "steps.target.outputs.stale != 'true' && ",
                "",
                1,
            )
        )
        failures += expect(
            "failure-notice without a stale skip fails",
            run(notice_without_stale, good_action),
            False,
            "failure-notice skips when target marked stale",
        )

        no_stale_skip = root / "no-stale-skip.yml"
        no_stale_skip.write_text(
            good_wf.read_text().replace(
                "always() && !(needs.post-review.result == 'success' && "
                "fromJSON(needs.post-review.outputs.stale || 'false'))",
                "always()",
                1,
            )
        )
        failures += expect(
            "require-review ignoring a stale post fails",
            run(no_stale_skip, good_action),
            False,
            "require-review skips when post-review reports stale",
        )

        # gha#679 pins. Each mutation is a single string replacement of the
        # good template, and each replacement is asserted to have applied by
        # the changed-text check inside expect (a needle the mutated run must
        # mention) -- a replacement whose old string drifts from the template
        # produces an identical file, and an identical file passes, which is
        # the vacuous-mutation shape gha#702 met.
        def mutate(label: str, old: str, new: str, needle: str) -> int:
            mutated = root / (label.replace(" ", "-") + ".yml")
            text = good_wf.read_text()
            if old not in text:
                print(
                    f"::error::self-test mutation {label!r}: replacement "
                    "target not found in the good template (vacuous)",
                    file=sys.stderr,
                )
                return 1
            mutated.write_text(text.replace(old, new, 1))
            return expect(label, run(mutated, good_action), False, needle)

        failures += mutate(
            "dropping the empty-COMPARE fail-closed branch fails",
            '          if [ -z "$COMPARE" ]; then\n'
            '            echo "stale=true" >> "$GITHUB_OUTPUT"\n'
            '            echo "no reviewed SHA"\n'
            "            exit 1\n"
            "          fi\n",
            "",
            "empty COMPARE fails closed",
        )
        failures += mutate(
            "dropping the reviewed_sha export fails",
            '          echo "reviewed_sha=$COMPARE" >> "$GITHUB_OUTPUT"\n',
            "",
            "target exports reviewed_sha=$COMPARE",
        )
        failures += mutate(
            "post-comment stamping stash-head fails",
            "          HEAD_SHA: ${{ steps.target.outputs.reviewed_sha }}",
            "          HEAD_SHA: ${{ needs.gather-context.outputs.stash-head }}",
            "post-comment stamps steps.target.outputs.reviewed_sha",
        )
        failures += mutate(
            "post-comment live-head fallback fails",
            '          echo "Reviewed commit: $HEAD_SHA"',
            '          COMMIT_SHA="${HEAD_SHA:-$(gh api "repos/x/y/pulls/1" --jq .head.sha)}"',
            "post-comment has no live-head API fallback",
        )
        failures += mutate(
            "claude-review admitting a failed gather-context fails",
            " && needs.gather-context.result != 'failure')",
            ")",
            "dispatch arm excludes a failed gather-context",
        )
        failures += mutate(
            "hoisting the failed-gather exclusion to the top level fails",
            "      needs.gather-context.result != 'cancelled' &&\n",
            "      needs.gather-context.result != 'cancelled' &&\n"
            "      needs.gather-context.result != 'failure' &&\n",
            "appears exactly once, scoped to the dispatch arm",
        )
        failures += mutate(
            "download artifact name built from run_attempt alone fails",
            "needs.claude-review.outputs.payload-name || ",
            "",
            "download takes the review job's payload name",
        )
        failures += mutate(
            "review job without the payload name output fails",
            "      payload-name: ${{ steps.pack.outputs.artifact-name }}\n",
            "",
            "the review job outputs the pack step's artifact name",
        )
        failures += mutate(
            "require-review in the canceling group fails",
            "  require-review:\n",
            "  require-review:\n" + review_conc,
            "require-review sits in neither concurrency group",
        )
        failures += mutate(
            "require-clean-verdict in the canceling group fails",
            "  require-clean-verdict:\n",
            "  require-clean-verdict:\n" + review_conc,
            "require-clean-verdict sits in neither concurrency group",
        )
        failures += mutate(
            "require-clean-verdict ignoring a stale post fails",
            "  require-clean-verdict:\n    needs: [claude-review, post-review]\n    if: always() && !(needs.post-review.result == 'success' && fromJSON(needs.post-review.outputs.stale || 'false'))",
            "  require-clean-verdict:\n    needs: [claude-review, post-review]\n    if: always() && !(needs.post-review.result == 'success' && 'false')",
            "require-clean-verdict skips when post-review reports stale",
        )
        failures += mutate(
            "require-clean-verdict missing claude-review needs fails",
            "  require-clean-verdict:\n    needs: [claude-review, post-review]",
            "  require-clean-verdict:\n    needs: [post-review]",
            "require-clean-verdict needs claude-review and post-review",
        )
        failures += mutate(
            "require-clean-verdict skipping gray on a quota skip fails (gha#1019)",
            "  require-clean-verdict:\n    needs: [claude-review, post-review]\n    if: always() && !(needs.post-review.result == 'success' && fromJSON(needs.post-review.outputs.stale || 'false'))",
            "  require-clean-verdict:\n    needs: [claude-review, post-review]\n    if: always() && !(needs.post-review.result == 'success' && fromJSON(needs.post-review.outputs.stale || 'false')) && !fromJSON(needs.claude-review.outputs.quota_exhausted || 'false')",
            "require-clean-verdict does not skip on quota_exhausted or self_mod (gha#1019)",
        )
        failures += mutate(
            "require-clean-verdict not failing on self_mod fails (gha#1019)",
            "          SELF_MOD: ${{ needs.claude-review.outputs.self_mod }}\n",
            "",
            "require-clean-verdict fails on quota_exhausted and self_mod (gha#1019)",
        )
        failures += mutate(
            "denied_tools interpolated into a run body fails",
            '          echo "Reviewed commit: $HEAD_SHA"',
            '          echo "${{ steps.payload.outputs.denied_tools }}"',
            "denied_tools is never interpolated into a run: body",
        )

        # gha#852 pins. The action-side mutations need their own helper
        # because `mutate` only rewrites the workflow template.
        def mutate_action(label: str, old: str, new: str, needle: str) -> int:
            mutated = root / (label.replace(" ", "-") + ".action.yml")
            text = good_action.read_text()
            if old not in text:
                print(
                    f"::error::self-test mutation {label!r}: replacement "
                    "target not found in the good action (vacuous)",
                    file=sys.stderr,
                )
                return 1
            mutated.write_text(text.replace(old, new, 1))
            return expect(label, run(good_wf, mutated), False, needle)

        failures += mutate(
            "REVIEWED_COMMIT resolved from github.sha fails",
            "      REVIEWED_COMMIT: ${{ github.event.pull_request.head.sha || needs.gather-context.outputs.stash-head }}",
            "      REVIEWED_COMMIT: ${{ github.sha }}",
            "resolves REVIEWED_COMMIT once",
        )
        failures += mutate(
            "REVIEWED_COMMIT without the stash-head fallback fails",
            "      REVIEWED_COMMIT: ${{ github.event.pull_request.head.sha || needs.gather-context.outputs.stash-head }}",
            "      REVIEWED_COMMIT: ${{ github.event.pull_request.head.sha }}",
            "resolves REVIEWED_COMMIT once",
        )
        failures += mutate(
            "an attempt resolving reviewed-commit on its own fails",
            "          reviewed-commit: ${{ env.REVIEWED_COMMIT }}",
            "          reviewed-commit: ${{ github.event.pull_request.head.sha }}",
            "passes reviewed-commit: ${{ env.REVIEWED_COMMIT }}",
        )
        failures += mutate(
            "an attempt input carrying github.sha fails",
            "          reviewed-commit: ${{ env.REVIEWED_COMMIT }}",
            "          reviewed-commit: ${{ env.REVIEWED_COMMIT }}\n"
            "          merge-sha: ${{ github.sha }}",
            "no run-claude-review-attempt input carries github.sha",
        )
        failures += mutate_action(
            "review-data templates naming different commit_sha sources fails",
            "          \"commit_sha\": \"${{ inputs.reviewed-commit || '<sha>' }}\",\n"
            "          -->",
            "          \"commit_sha\": \"<sha>\",\n"
            "          -->",
            "both review-data commit_sha templates interpolate inputs.reviewed-commit",
        )
        failures += mutate_action(
            "a prompt naming the commit under review from github.sha fails",
            "          **Commit under review:** ${{ inputs.reviewed-commit }}",
            "          **Commit under review:** ${{ github.sha }}",
            "never reads github.sha",
        )
        failures += mutate_action(
            "a prompt reading $GITHUB_SHA fails",
            "          **Commit under review:** ${{ inputs.reviewed-commit }}",
            "          **Commit under review:** ${{ inputs.reviewed-commit }} (also $GITHUB_SHA)",
            "never reads github.sha",
        )
        failures += mutate_action(
            "dropping the reviewed-commit input declaration fails",
            "inputs:\n  reviewed-commit:\n    required: false\n    default: ''\n",
            "",
            "declares a reviewed-commit input",
        )

    if failures:
        print(f"::error::{failures} self-test case(s) failed", file=sys.stderr)
        return 1
    print("All run-review-job-split-tests self-tests passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    parser.add_argument("--action", default=DEFAULT_ACTION)
    parser.add_argument(
        "--actions-dir",
        default=DEFAULT_ACTIONS_DIR,
        help="directory holding <composite>/action.yml for every composite "
        "the workflow reads outputs from (default: %(default)s)",
    )
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    workflow = pathlib.Path(args.workflow)
    action = pathlib.Path(args.action)
    actions_dir = pathlib.Path(args.actions_dir)
    if not workflow.is_file():
        die(f"{workflow}: no such file")
    if not action.is_file():
        die(f"{action}: no such file")
    if not actions_dir.is_dir():
        die(f"{actions_dir}: no such directory")
    if skip_if_restored(workflow.parent, "review-job-split tests"):
        return 0
    time_limits = workflow.resolve() == pathlib.Path(DEFAULT_WORKFLOW).resolve()
    return check_workflow(workflow, action, actions_dir, time_limits=time_limits)


if __name__ == "__main__":
    sys.exit(main())
