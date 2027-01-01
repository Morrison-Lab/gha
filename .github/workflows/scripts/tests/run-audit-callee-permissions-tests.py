#!/usr/bin/env python3
"""Offline unit tests for audit_callee_permissions.py (gha#836).

Verifies that audit_callee_permissions correctly detects and reports:
- Permission key additions on jobs in reusable workflows
- Permission value widening (read -> write, dict -> write-all)
- Jobs gaining a permissions block (where none was declared before)
- Jobs dropping a permissions block (falling back to caller/workflow inheritance)
- Workflow-level permission key additions and value widening
- Unchanged permissions with comments or reordering (no false positives)
- Permission narrowing (write -> read, read -> none, dropping keys) (permitted)
- Exemption of brand-new reusable workflows (no existing callers to break)
- Notice emitted when reusable workflow is removed or renamed
- id-token: write addition detected when base was write-all / read-all (id-token not in shorthand)
- Negative controls: malformed YAML, invalid permission values
- Extension support: both .yml and .yaml workflows evaluated
- Non-reusable workflows (no on: workflow_call) ignored
- Skip when workflows restored marker is present
- A change in the verified list passes, and only that change (gha#3381)

Usage::

    python3 run-audit-callee-permissions-tests.py
"""

from __future__ import annotations

import contextlib
import datetime
import io
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_callee_permissions as audit  # noqa: E402

failures = 0
cases = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global failures, cases
    cases += 1
    if condition:
        print(f"OK   {label}")
    else:
        print(f"::error::{label}{': ' + detail if detail else ''}", file=sys.stderr)
        failures += 1


def run_git(args: list[str], cwd: pathlib.Path) -> str:
    res = subprocess.run(
        ["git"] + args,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def init_repo(path: pathlib.Path) -> None:
    run_git(["init", "-q"], cwd=path)
    run_git(["config", "user.name", "Test Runner"], cwd=path)
    run_git(["config", "user.email", "t@example.invalid"], cwd=path)  # phi-allow
    run_git(["config", "commit.gpgsign", "false"], cwd=path)


def commit_all(path: pathlib.Path, message: str) -> str:
    run_git(["add", "."], cwd=path)
    run_git(["commit", "-q", "-m", message, "--allow-empty"], cwd=path)
    return run_git(["rev-parse", "HEAD"], cwd=path).strip()


def run_audit(
    base_ref: str,
    head_ref: str | None,
    cwd: pathlib.Path,
    workflows_dir: str = ".github/workflows",
    extra_args: list[str] | None = None,
) -> tuple[int, str]:
    args = ["--base-ref", base_ref, "--workflows-dir", workflows_dir]
    if head_ref is not None:
        args.extend(["--head-ref", head_ref])
    if extra_args:
        args.extend(extra_args)

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        orig_cwd = pathlib.Path.cwd()
        try:
            os.chdir(cwd)
            code = audit.main(args)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
        finally:
            os.chdir(orig_cwd)

    return code, out.getvalue()


LISTED = {
    "workflow": "reusable1.yml",
    "job": "job-a",
    "permission": "issues",
    "from": "read",
    "to": "write",
    "pull_request": 1,
    "checked": None,  # today, unless a case sets it
    "callers": ["owner/repo"],
}


def entry_yaml(**changes: object) -> str:
    """One list entry as YAML, with the named fields changed."""
    entry = {**LISTED, "checked": datetime.date.today().isoformat(), **changes}
    return "- " + "\n  ".join(f"{key}: {value}" for key, value in entry.items()) + "\n"


def check_verified_widenings() -> None:
    """A listed change passes, and nothing wider than the entry does."""

    def workflow(permissions: str, second: str = "job-b", second_grant: str = "{}") -> str:
        return f"""name: Reusable 1
on:
  workflow_call:
jobs:
  job-a:
    runs-on: ubuntu-latest
{permissions}
    steps:
      - run: echo a
  {second}:
    runs-on: ubuntu-latest
    permissions: {second_grant}
    steps:
      - run: echo b
"""

    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp)
        init_repo(repo)
        wf_dir = repo / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        wf = wf_dir / "reusable1.yml"
        listed = repo / "listed.yml"
        flag = ["--verified-widenings", "listed.yml"]
        wf.write_text(workflow("    permissions: {contents: read, issues: read}"), encoding="utf-8")
        commit_all(repo, "base")
        run_git(["tag", "v1"], cwd=repo)
        widened = workflow("    permissions: {contents: read, issues: write}")
        wf.write_text(widened, encoding="utf-8")

        def audit_with(entry: str) -> tuple[int, str]:
            listed.write_text(entry, encoding="utf-8")
            return run_audit("v1", None, cwd=repo, extra_args=flag)

        code, out = audit_with(entry_yaml())
        check("a listed widening passes", code == 0, out)
        check(
            "the log names the change that the list passed",
            "reusable1.yml: 'job-a' goes from 'issues: read' to 'write'" in out,
            out,
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("the list does nothing without its flag", code == 1, out)
        code, out = audit_with("# no entries\n")
        check("an empty list passes nothing", code == 1, out)

        for field, value in [
            ("workflow", "other.yml"),
            ("job", "job-b"),
            ("permission", "checks"),
            ("from", "none"),
        ]:
            code, out = audit_with(entry_yaml(**{field: value}))
            check(f"an entry with another '{field}' does not match", code == 1, out)

        today = datetime.datetime.now(datetime.timezone.utc).date()
        code, out = audit_with(entry_yaml(checked=today - datetime.timedelta(days=30)))
        check("a check 30 days old still counts", code == 0, out)
        code, out = audit_with(entry_yaml(checked=today - datetime.timedelta(days=31)))
        check("a check 31 days old is ignored", code == 1 and "is ignored" in out, out)

        for label, entry in [
            ("no callers", entry_yaml(callers="[]")),
            ("a caller that is not owner/repository", entry_yaml(callers="[repo]")),
            ("a caller with a path after it", entry_yaml(callers="[owner/repo/x]")),
            ("no date", entry_yaml(checked="yes")),
            ("a date in the future", entry_yaml(checked=today + datetime.timedelta(days=3))),
            ("a level that does not exist", entry_yaml(to="admin")),
            ("a change that is not wider", entry_yaml(to="read")),
            ("a pull request that is not a number", entry_yaml(pull_request="x")),
            ("an unknown field", entry_yaml(note="x")),
            ("two entries run together", entry_yaml() + entry_yaml().replace("- ", "  ", 1)),
            ("a mapping instead of a list", "workflow: reusable1.yml\n"),
        ]:
            code, out = audit_with(entry)
            check(f"a list with {label} stops the audit", code == 2, out)
        listed.unlink()
        code, out = run_audit("v1", None, cwd=repo, extra_args=flag)
        check("a missing list stops the audit", code == 2, out)

        # A second widening beside the listed one still fails.
        wf.write_text(workflow("    permissions: {contents: write, issues: write}"), encoding="utf-8")
        code, out = audit_with(entry_yaml())
        check("an unlisted widening beside a listed one fails", code == 1, out)
        check("only the unlisted one is reported", "'contents'" in out and "'issues'" not in out, out)

        # A new key is a change from `none`.
        wf.write_text(
            workflow("    permissions: {contents: read, issues: read, checks: read}"), encoding="utf-8"
        )
        added = {"permission": "checks", "from": "none"}
        code, out = audit_with(entry_yaml(**added, to="read"))
        check("a listed new key passes", code == 0, out)
        code, out = audit_with(entry_yaml(**added, to="write"))
        check("a new key at another level than listed fails", code == 1, out)

        # A workflow-level change needs an entry for `(workflow)`.
        wf.write_text(
            workflow("    permissions: {contents: read, issues: read}")
            + "permissions: {issues: write}\n",
            encoding="utf-8",
        )
        commit_all(repo, "workflow level")
        run_git(["tag", "v2"], cwd=repo)
        wf.write_text(
            workflow("    permissions: {contents: read, issues: read}")
            + "permissions: {issues: write, checks: read}\n",
            encoding="utf-8",
        )
        for job, expected in [("job-a", 1), ("(workflow)", 0)]:
            listed.write_text(entry_yaml(job=job, **added, to="read"), encoding="utf-8")
            code, out = run_audit("v2", None, cwd=repo, extra_args=flag)
            check(f"an entry for {job} against a workflow-level change", code == expected, out)

        # A new job, and a job whose own level is below another base job's.
        narrow = "    permissions: {contents: read}"
        wf.write_text(workflow(narrow, "job-c", "{issues: write}"), encoding="utf-8")
        for job, expected in [("job-a", 1), ("job-c", 0)]:
            code, out = audit_with(entry_yaml(job=job))
            check(f"an entry for {job} against the new job-c", code == expected, out)
        code, out = audit_with(entry_yaml(job="job-c", permission="checks"))
        check("a new job passes only the permission that is listed", code == 1, out)
        wf.write_text(workflow(narrow, "job-b", "{issues: write}"), encoding="utf-8")
        for old, expected in [("none", 1), ("read", 0)]:
            code, out = audit_with(entry_yaml(job="job-b", **{"from": old}))
            check(f"'from: {old}' against a union that holds read", code == expected, out)
        wf.write_text(workflow(narrow), encoding="utf-8")
        code, out = audit_with(entry_yaml())
        check("the log does not name an unused entry", code == 0 and "Passed, because" not in out, out)

        # Gaining or dropping a whole block is never covered.
        wf.write_text(workflow("    timeout-minutes: 5"), encoding="utf-8")
        commit_all(repo, "no block")
        run_git(["tag", "v3"], cwd=repo)
        wf.write_text(workflow("    permissions: {checks: read}"), encoding="utf-8")
        listed.write_text(entry_yaml(**added, to="read"), encoding="utf-8")
        code, out = run_audit("v3", None, cwd=repo, extra_args=flag)
        check("a gained permissions block fails despite the list", code == 1, out)
        wf.write_text(workflow("    timeout-minutes: 5"), encoding="utf-8")
        code, out = audit_with(entry_yaml())
        check("a dropped permissions block fails despite the list", code == 1, out)

        # With a head ref, the list is read at that commit, not from disk.
        wf.write_text(widened, encoding="utf-8")
        listed.write_text("# no entries\n", encoding="utf-8")
        unlisted = commit_all(repo, "widened, not listed")
        listed.write_text(entry_yaml(), encoding="utf-8")
        code, out = run_audit("v1", unlisted, cwd=repo, extra_args=flag)
        check("the list is read at the head ref", code == 1, out)
        code, out = run_audit("v1", commit_all(repo, "listed"), cwd=repo, extra_args=flag)
        check("a list committed at the head ref counts", code == 0, out)

    # The repository's own list must parse, or the next slide fails.
    real = pathlib.Path(__file__).resolve().parents[3] / "verified-permission-widenings.yml"
    try:
        audit.read_verified(real.read_text(encoding="utf-8"), real.name, datetime.date.today())
        problem = ""
    except Exception as exc:  # noqa: BLE001 - any failure here is the finding
        problem = str(exc)
    check("the repository's own list is valid", not problem, problem)


def main() -> int:
    check_verified_widenings()
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        repo = root / "repo"
        repo.mkdir()
        init_repo(repo)

        wf_dir = repo / ".github" / "workflows"
        wf_dir.mkdir(parents=True)

        # 1. Base commit: clean reusable workflows (both .yml and .yaml) and non-reusable
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: read
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )

        (wf_dir / "reusable2.yaml").write_text(
            """name: Reusable 2
on:
  workflow_call:

permissions:
  contents: read

jobs:
  worker:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - run: echo worker
  shorthand-job:
    runs-on: ubuntu-latest
    permissions: write-all
    steps:
      - run: echo write-all
""",
            encoding="utf-8",
        )

        # Non-reusable workflow: permission additions here must be ignored by audit
        (wf_dir / "caller.yml").write_text(
            """name: Caller
on:
  push:

jobs:
  call:
    uses: ./.github/workflows/reusable1.yml
""",
            encoding="utf-8",
        )

        base_sha = commit_all(repo, "Initial base commit")
        run_git(["tag", "v1"], cwd=repo)

        # -------------------------------------------------------------
        # Test 1: Unchanged state vs base_ref
        code, out = run_audit("v1", None, cwd=repo)
        check("identical working tree reports clean (exit 0)", code == 0, f"output: {out}")
        check("identical working tree output summary", "examined 5 jobs across 2 reusable workflows" in out, out)

        # -------------------------------------------------------------
        # Test 2: Added comments and key reordering (no structural permission change)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    # Reordered keys and added trailing comments
    permissions:
      issues: read # comments here
      contents: read
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("comments and key reordering do not trigger violations", code == 0, out)

        # -------------------------------------------------------------
        # Test 3: Permission narrowing (permitted)
        # job-b: write -> read; job-a: issues: read -> issues: none; contents: read -> dropped
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      issues: none
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("permission narrowing (write->read, read->none, dropped keys) is allowed", code == 0, out)

        # -------------------------------------------------------------
        # Test 4: Added permission key to existing job (VIOLATION)
        # Reset to base first
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: read
      checks: read  # NEW KEY
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("adding a permission key to a job is rejected", code == 1, out)
        check(
            "violation message specifies file, job, and added key",
            "job 'job-a' added permission 'checks: read'" in out,
            out,
        )

        # -------------------------------------------------------------
        # Test 5: Widened permission value (read -> write) (VIOLATION)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: write  # WIDENED FROM READ
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("widening permission from read to write is rejected", code == 1, out)
        check("violation message reports widening", "widened permission 'issues': 'read' -> 'write'" in out, out)

        # -------------------------------------------------------------
        # Test 6: Job gaining permissions block (VIOLATION)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: read
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    permissions:
      pull-requests: read # GAINED BLOCK
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("job gaining permissions block is rejected", code == 1, out)
        check(
            "violation message reports gained permissions block",
            "job 'job-unconstrained' gained permissions block requesting: pull-requests: read" in out,
            out,
        )

        # -------------------------------------------------------------
        # Test 7: Job dropping permissions block (VIOLATION)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    # DROPPED PERMISSIONS BLOCK
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("job dropping permissions block is rejected", code == 1, out)
        check(
            "violation message reports dropped block",
            "job 'job-a' dropped its permissions block (reverts to unconstrained inheritance)" in out,
            out,
        )

        # -------------------------------------------------------------
        # Test 8: Workflow-level widening and write-all shorthand
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable2.yaml").write_text(
            """name: Reusable 2
on:
  workflow_call:

permissions: write-all # WIDENED TO WRITE-ALL

jobs:
  worker:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - run: echo worker
  shorthand-job:
    runs-on: ubuntu-latest
    permissions: write-all
    steps:
      - run: echo write-all
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("workflow-level write-all expansion flags widenings", code == 1, out)
        check("workflow level violation reported", "workflow level widened permission" in out, out)

        # -------------------------------------------------------------
        # Test 9: id-token explicitly added to job whose base had write-all (VIOLATION)
        # write-all does NOT include id-token, so adding id-token: write is a widening!
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable2.yaml").write_text(
            """name: Reusable 2
on:
  workflow_call:

permissions:
  contents: read

jobs:
  worker:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - run: echo worker
  shorthand-job:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      id-token: write # ADDED EXPLICIT ID-TOKEN (not granted by write-all)
    steps:
      - run: echo write-all
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("adding id-token: write after write-all is flagged as widening", code == 1, out)
        check("id-token added key violation reported", "added permission 'id-token: write'" in out, out)

        # -------------------------------------------------------------
        # Test 10: Brand-new reusable workflow added (exempt: no callers pinned to base)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable3.yml").write_text(
            """name: Brand New Reusable
on:
  workflow_call:

jobs:
  new-job:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
    steps:
      - run: echo brand new
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("brand-new reusable workflow added since base is exempt", code == 0, out)
        check("notice emitted for added workflow", "reusable workflow '.github/workflows/reusable3.yml' was added or renamed" in out, out)

        # -------------------------------------------------------------
        # Test 11: Reusable workflow removed/renamed since base (notice emitted)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").unlink()
        code, out = run_audit("v1", None, cwd=repo)
        check("removed/renamed workflow reports notice for hand-check", "reusable workflow '.github/workflows/reusable1.yml' was removed or renamed" in out, out)

        # -------------------------------------------------------------
        # Test 12: Non-reusable workflow permission changes (ignored)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "caller.yml").write_text(
            """name: Caller
on:
  push:

permissions: write-all

jobs:
  call:
    runs-on: ubuntu-latest
    permissions: write-all
    steps:
      - run: echo caller changed
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("non-reusable workflows are ignored by callee audit", code == 0, out)

        # -------------------------------------------------------------
        # Test 13: Comparing two committed git refs directly (--head-ref)
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: read
      actions: read # ADDED IN COMMIT
    steps:
      - run: echo a
  job-b:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo b
  job-unconstrained:
    runs-on: ubuntu-latest
    steps:
      - run: echo unconstrained
""",
            encoding="utf-8",
        )
        head_sha = commit_all(repo, "Add actions: read")
        code, out = run_audit("v1", head_sha, cwd=repo)
        check("comparing two git refs detects violation", code == 1, out)
        check("violation identifies added action permission", "added permission 'actions: read'" in out, out)

        # -------------------------------------------------------------
        # Test 14: Negative control: malformed YAML in head
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text("name: broken:\n  - [", encoding="utf-8")
        code, out = run_audit("v1", None, cwd=repo)
        check("malformed YAML in head exits with code 2", code == 2, out)
        check("error message names YAML parse error", "mapping values are not allowed here" in out or "YAML parse error" in out, out)

        # -------------------------------------------------------------
        # Test 15: Negative control: invalid permission value (e.g. 'admin')
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: admin
    steps:
      - run: echo a
""",
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("invalid permission value exits with code 2", code == 2, out)
        check("error message names unexpected permission value", "unknown permission value 'admin'" in out, out)

        # -------------------------------------------------------------
        # Test 16: Restored workflows directory marker skips audit cleanly
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / ".restored-from-default-branch").write_text("", encoding="utf-8")
        code, out = run_audit("v1", None, cwd=repo)
        check("restored marker causes audit to skip cleanly (exit 0)", code == 0, out)
        check("restored notice emitted", "Skipping callee permissions audit" in out, out)

        # -------------------------------------------------------------
        # Test 17: Exempt workflow bypasses widening check with notice
        run_git(["checkout", "."], cwd=repo)
        (wf_dir / ".restored-from-default-branch").unlink(missing_ok=True)
        # Add a widening permission to reusable1.yml
        (wf_dir / "reusable1.yml").write_text(
            """name: Reusable 1
on:
  workflow_call:

jobs:
  job-a:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      issues: write  # Widened from read
    steps:
      - run: echo a
""",
            encoding="utf-8",
        )
        # Without exemption: fails with code 1
        code, out = run_audit("v1", None, cwd=repo)
        check("widening without exemption fails", code == 1, out)
        # With exemption by relative path: succeeds with code 0 and notice
        code, out = run_audit(
            "v1",
            None,
            cwd=repo,
            extra_args=["--exempt-workflow", ".github/workflows/reusable1.yml"],
        )
        check("exempt workflow passes with code 0", code == 0, out)
        check("exempt workflow notice emitted", "Notice: reusable workflow '.github/workflows/reusable1.yml' is exempt" in out, out)
        # With exemption by filename: succeeds with code 0 and notice
        code, out = run_audit(
            "v1",
            None,
            cwd=repo,
            extra_args=["--exempt-workflow", "reusable1.yml"],
        )
        check("exempt workflow by basename passes with code 0", code == 0, out)

    # -------------------------------------------------------------
    # New jobs are compared against the union of the base jobs' grants.
    with tempfile.TemporaryDirectory() as tmp:
        repo = pathlib.Path(tmp) / "repo"
        repo.mkdir()
        init_repo(repo)
        wf_dir = repo / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        base = """name: Split
on:
  workflow_call:

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - run: echo build
"""
        (wf_dir / "split.yml").write_text(base, encoding="utf-8")
        commit_all(repo, "base")
        run_git(["tag", "v1"], cwd=repo)

        def new_job(build_perms: str, push_perms: str) -> str:
            return f"""name: Split
on:
  workflow_call:

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
{build_perms}
    steps:
      - run: echo build
  push:
    runs-on: ubuntu-latest
    permissions:
{push_perms}
    steps:
      - run: echo push
"""

        (wf_dir / "split.yml").write_text(
            new_job("      contents: read", "      contents: write"), encoding="utf-8"
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("new job within the base jobs' union passes", code == 0, out)

        (wf_dir / "split.yml").write_text(
            new_job("      contents: read", "      contents: write\n      pull-requests: write"),
            encoding="utf-8",
        )
        code, out = run_audit("v1", None, cwd=repo)
        check("new job adding a key outside the union is rejected", code == 1, out)
        check(
            "violation names the added key on the new job",
            "new job 'push' (against the union of base jobs) added permission 'pull-requests: write'" in out,
            out,
        )

        # An existing job taking a key another base job requests (gha#1365).
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read", "      pull-requests: read"), encoding="utf-8"
        )
        commit_all(repo, "two jobs")
        run_git(["tag", "v1b"], cwd=repo)
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read\n      pull-requests: read", "      pull-requests: read"),
            encoding="utf-8",
        )
        code, out = run_audit("v1b", None, cwd=repo)
        check("existing job taking a key within the union passes", code == 0, out)
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read\n      pull-requests: write", "      pull-requests: read"),
            encoding="utf-8",
        )
        code, out = run_audit("v1b", None, cwd=repo)
        check("existing job widening beyond the union is rejected", code == 1, out)
        check(
            "violation names the existing job against the union",
            "job 'build' (against the union of base jobs) widened permission 'pull-requests': 'read' -> 'write'" in out,
            out,
        )
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read\n      issues: read", "      pull-requests: read"),
            encoding="utf-8",
        )
        code, out = run_audit("v1b", None, cwd=repo)
        check("existing job adding a key outside the union is rejected", code == 1, out)

        (wf_dir / "split.yml").write_text(
            base.replace("contents: write", "contents: read"), encoding="utf-8"
        )
        commit_all(repo, "read-only base")
        run_git(["tag", "v2"], cwd=repo)
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read", "      contents: write"), encoding="utf-8"
        )
        code, out = run_audit("v2", None, cwd=repo)
        check("new job widening beyond the union is rejected", code == 1, out)
        check(
            "violation names the widened key on the new job",
            "widened permission 'contents': 'read' -> 'write'" in out,
            out,
        )

        (wf_dir / "split.yml").write_text(
            base.replace("    permissions:\n      contents: write\n", ""), encoding="utf-8"
        )
        commit_all(repo, "unconstrained base")
        run_git(["tag", "v3"], cwd=repo)
        (wf_dir / "split.yml").write_text(
            new_job("      contents: read", "      contents: read"), encoding="utf-8"
        )
        code, out = run_audit("v3", None, cwd=repo)
        check("new job is still rejected when a base job inherits the caller grant", code == 1, out)
        check(
            "unknown-union violation uses the new-job message",
            "new job 'push' added with permissions: contents: read" in out,
            out,
        )

    if failures == 0:
        print(f"\nAll {cases} test cases passed.")
        return 0
    print(f"\n{failures} of {cases} test cases failed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
