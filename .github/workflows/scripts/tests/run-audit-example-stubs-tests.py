#!/usr/bin/env python3
"""Offline unit tests for audit_example_stubs.py (gha#839).

Verifies that:
1. Clean stubs with populated with: blocks pass.
2. Clean stubs with commented # with: blocks pass when uncommented.
3. Stubs carrying an active with: and a commented # with: in the same job fail.
4. Direct duplicate keys in YAML mappings are detected and rejected.
5. Multi-job workflows with with: in one job and # with: in another pass cleanly.
6. A caller job with no permissions: block fails, in a stub and in a reference page (gha#2005).
"""

from __future__ import annotations

import pathlib
import sys
import tempfile

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR))

import audit_example_stubs as audit  # noqa: E402


def permissions_failures() -> int:
    """Count the failed cases of missing_permissions and of the files it reads."""
    head = "on: workflow_dispatch\n"
    call = "    uses: Morrison-Lab/gha/.github/workflows/check-extra.yml@v3\n"
    grant = "    permissions:\n      contents: read\n"
    cases = [
        ("no block", head + "jobs:\n  check:\n" + call, ["check"]),
        ("job block", head + "jobs:\n  check:\n" + grant + call, []),
        ("workflow block", head + "permissions:\n  contents: read\njobs:\n  check:\n" + call, []),
        ("empty workflow block", head + "permissions: {}\njobs:\n  check:\n" + call, []),
        ("key with no value", head + "jobs:\n  check:\n    permissions:\n" + call, ["check"]),
        ("workflow key with no value", head + "permissions:\njobs:\n  check:\n" + call, ["check"]),
        ("one of two jobs", head + "jobs:\n  a:\n" + grant + call + "  b:\n" + call, ["b"]),
        ("commented block", head + "jobs:\n  check:\n    # permissions:\n    #   contents: read\n" + call, ["check"]),
        ("a step, not a workflow", "- uses: Morrison-Lab/gha/landing-page@v3\n", []),
        ("a config file", "own-works:\n  urls: []\n", []),
    ]
    failures = 0
    for name, text, jobs in cases:
        errors = audit.missing_permissions(pathlib.Path("stub.yml"), text)
        if len(errors) != len(jobs) or any(repr(j) not in e for j, e in zip(jobs, errors)):
            print(f"FAIL permissions, {name}: expected jobs {jobs}, got {errors}", file=sys.stderr)
            failures += 1
        else:
            print(f"OK   permissions, {name}")

    with tempfile.TemporaryDirectory() as tmpdir:
        root = pathlib.Path(tmpdir)
        bare = head + "jobs:\n  check:\n" + call
        for folder in ("examples", "workflows", "docs"):
            (root / folder).mkdir()
        stub = root / "examples" / "stub.yml"
        own = root / "workflows" / "own.yml"
        page = root / "docs" / "page.qmd"
        stub.write_text(bare, encoding="utf-8")
        own.write_text(bare, encoding="utf-8")
        page.write_text(f"Text.\n\n```yaml\n{bare}```\n", encoding="utf-8")
        errors = audit.audit_files([stub, own, page], root / "workflows")
        where = [e.split(": job")[0] for e in errors]
        if where != [str(stub), f"{page}:3"]:
            print(f"FAIL permissions, files read: got {errors}", file=sys.stderr)
            failures += 1
        else:
            print("OK   permissions, files read")
    return failures


def trigger_failures() -> int:
    """Count the failed cases of idle_triggers."""
    base = "          base-ref: ${{ github.event_name == 'pull_request' && 'HEAD^1' || '' }}\n"
    called = "on:\n  workflow_call:\n    inputs:\n      fail:\n        default: true\n"
    option = "      whole-tree:\n        default: %s\n"
    step = "jobs:\n  check:\n    steps:\n      - with:\n"
    workflows = {
        "check-diff": called + option % "false" + step + base,
        # Whole-tree by default, so a push has something to scan.
        "check-tree": called + option % "true" + step + base,
        # No whole-tree input, and an empty base means the whole tree, as in check-phi.
        "check-all": called + step + base,
        # A push gives this one the commit before it, as in check-merge-drops.
        "check-merges": called + option % "false" + step
        + base.replace("|| ''", "|| github.event.before || ''"),
        # No whole-tree input, and an empty base skips.
        "check-typos": called + step + base.replace("${{ ", "${{ inputs.base-ref || (").replace(" }}", ") }}"),
    }
    manual = "    with:\n      whole-tree: ${{ github.event_name == 'workflow_dispatch' }}\n"
    manual_base = "    with:\n      base-ref: ${{ github.event_name == 'workflow_dispatch' && 'all' || '' }}\n"
    cases = [
        ("push and pull request", "[push, pull_request]", "check-diff", "", ["push"]),
        ("push with a branch", "{push: {branches: [main]}, pull_request: }", "check-diff", "", ["push"]),
        ("push alone", "push", "check-diff", "", ["push"]),
        ("a manual run that skips", "[pull_request, workflow_dispatch]", "check-diff", "", ["manual"]),
        ("both", "[push, workflow_dispatch]", "check-diff", "", ["push", "manual"]),
        ("a manual run that scans", "[pull_request, workflow_dispatch]", "check-diff", manual, []),
        ("whole-tree always", "[workflow_dispatch]", "check-diff", "    with:\n      whole-tree: true\n", []),
        ("whole-tree off", "[workflow_dispatch]", "check-diff", "    with:\n      whole-tree: false\n", ["manual"]),
        ("another input", "[workflow_dispatch]", "check-diff", "    with:\n      fail: false\n", ["manual"]),
        ("whole-tree commented out", "[workflow_dispatch]", "check-diff",
         "    # with:\n    #   whole-tree: true\n", ["manual"]),
        ("push stays when whole-tree covers the manual run", "[push, workflow_dispatch]", "check-diff", manual, ["push"]),
        ("pull request only", "pull_request", "check-diff", "", []),
        ("a whole-tree check", "[push, workflow_dispatch]", "check-tree", "", []),
        ("a check that reads all without a base", "[push, workflow_dispatch]", "check-all", "", []),
        ("a check with a base on a push", "[push]", "check-merges", "", []),
        ("a manual run of that check", "[push, workflow_dispatch]", "check-merges", "", ["manual"]),
        ("a schedule of that check", "[push, schedule]", "check-merges", "", ["schedule"]),
        ("a schedule", "[schedule]", "check-diff", "", ["schedule"]),
        ("a merge queue", "[merge_group]", "check-diff", "", ["merge_group"]),
        ("pull_request_target", "[pull_request_target]", "check-diff", "", ["pull_request_target"]),
        ("a schedule that scans", "[push, schedule]", "check-diff", "    with:\n      whole-tree: true\n", []),
        ("no whole-tree input", "[push, workflow_dispatch]", "check-typos", "", ["push", "manual"]),
        ("the base-ref form", "[workflow_dispatch]", "check-typos", manual_base, []),
        ("a workflow not here", "[push]", "check-gone", "", []),
    ]
    failures = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        root = pathlib.Path(tmpdir)
        folder = root / "workflows"
        folder.mkdir()
        for name, text in workflows.items():
            (folder / f"{name}.yml").write_text(text, encoding="utf-8")
        call = "jobs:\n  check:\n    permissions: {}\n    uses: Morrison-Lab/gha/.github/workflows/%s.yml@v3\n"
        for name, events, check, given, expected in cases:
            text = f"on: {events}\n" + call % check + given
            errors = audit.idle_triggers(pathlib.Path("stub.yml"), text, folder)
            kinds = [
                "manual" if "manual run" in e else e.split("drop the ")[1].split(" trigger")[0] for e in errors
            ]
            if kinds != expected:
                print(f"FAIL triggers, {name}: expected {expected}, got {errors}", file=sys.stderr)
                failures += 1
            else:
                print(f"OK   triggers, {name}")

        # A stub and a page are read for it; this repository's own workflow is not.
        bad = "on: push\n" + call % "check-diff"
        stub, page, own = root / "stub.yml", root / "page.qmd", folder / "own.yml"
        stub.write_text(bad, encoding="utf-8")
        own.write_text(bad, encoding="utf-8")
        page.write_text(f"Text.\n\n```yaml\n{bad}```\n", encoding="utf-8")
        where = [e.split(": check-diff")[0] for e in audit.audit_files([stub, page, own], folder)]
        if where != [str(stub), f"{page}:3"]:
            print(f"FAIL triggers, files read: got {where}", file=sys.stderr)
            failures += 1
        else:
            print("OK   triggers, files read")
    return failures


def run_tests() -> None:
    cases = [
        (
            "clean_with_and_commented_inputs",
            """
name: Clean With
on: workflow_dispatch
jobs:
  review:
    uses: Morrison-Lab/gha/.github/workflows/cursor-code-review.yml@v2
    with:
      pr-number: 123
      # dry-run: true
""",
            True,
            [],
        ),
        (
            "clean_commented_with_only",
            """
name: Clean Commented
on: workflow_dispatch
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-extra.yml@v2
    # with:
    #   path: '.'
""",
            True,
            [],
        ),
        (
            "duplicate_with_in_same_job",
            """
name: Bad Duplicate With
on: workflow_dispatch
jobs:
  review:
    uses: Morrison-Lab/gha/.github/workflows/cursor-code-review.yml@v2
    with:
      pr-number: 123
    # with:
    #   dry-run: true
""",
            False,
            ["creates duplicate key", "duplicate key 'with'"],
        ),
        (
            "direct_duplicate_mapping_key",
            """
name: Direct Duplicate Key
name: Duplicate Name
on: workflow_dispatch
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-extra.yml@v2
""",
            False,
            ["strict YAML parse error", "duplicate key 'name'"],
        ),
        (
            "multi_job_isolated_with",
            """
name: Multi Job
on: workflow_dispatch
jobs:
  job1:
    uses: Morrison-Lab/gha/.github/workflows/r-cmd-check.yml@v2
    # with:
    #   path: '.'
  job2:
    uses: Morrison-Lab/gha/.github/workflows/r-cmd-check.yml@v2
    with:
      hard: true
""",
            True,
            [],
        ),
    ]

    failures = permissions_failures() + trigger_failures()
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)
        for name, text, should_pass, expected_substrs in cases:
            file_path = tmp_path / f"{name}.yml"
            file_path.write_text(text.strip() + "\n", encoding="utf-8")
            errors = audit.audit_file_content(file_path, text)

            if should_pass and errors:
                print(f"FAIL {name}: expected clean pass, got errors: {errors}", file=sys.stderr)
                failures += 1
            elif not should_pass and not errors:
                print(f"FAIL {name}: expected failure, passed cleanly", file=sys.stderr)
                failures += 1
            elif not should_pass:
                joined = " ".join(errors)
                missing = [s for s in expected_substrs if s not in joined]
                if missing:
                    print(
                        f"FAIL {name}: errors missing expected substrings {missing}. Got: {errors}",
                        file=sys.stderr,
                    )
                    failures += 1
                else:
                    print(f"OK   {name}")
            else:
                print(f"OK   {name}")

    if failures:
        print(f"::error::{failures} test cases failed.", file=sys.stderr)
        sys.exit(1)

    # Test QMD file extraction and include resolution via audit_files
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        examples_dir = tmp_path / "examples"
        examples_dir.mkdir()

        # Clean external example to be included
        included_stub = examples_dir / "clean-stub.yml"
        included_stub.write_text(
            """name: Included Stub
on: workflow_dispatch
permissions:
  contents: read
jobs:
  check:
    uses: Morrison-Lab/gha/.github/workflows/check-extra.yml@v2
    with:
      path: '.'
""",
            encoding="utf-8",
        )

        # 1. Clean QMD document with direct yaml block
        clean_qmd = docs_dir / "clean.qmd"
        clean_qmd.write_text(
            """---
title: "Clean Doc"
---

Some introductory text.

```yaml
name: Doc Example
on: workflow_dispatch
permissions:
  contents: read
jobs:
  test:
    uses: Morrison-Lab/gha/.github/workflows/test.yml@v2
    with:
      pr-number: 42
```
""",
            encoding="utf-8",
        )

        # 2. QMD document with {{< include >}}
        include_qmd = docs_dir / "include.qmd"
        include_qmd.write_text(
            """---
title: "Include Doc"
---

```yaml
{{< include ../examples/clean-stub.yml >}}
```
""",
            encoding="utf-8",
        )

        # 3. Bad QMD document with duplicate # with: in yaml fence
        bad_qmd = docs_dir / "bad.qmd"
        bad_qmd.write_text(
            """---
title: "Bad Doc"
---

```yaml
name: Bad Doc Example
on: workflow_dispatch
permissions:
  contents: read
jobs:
  test:
    uses: Morrison-Lab/gha/.github/workflows/test.yml@v2
    with:
      pr-number: 42
    # with:
    #   debug: true
```
""",
            encoding="utf-8",
        )

        qmd_errors = audit.audit_files([clean_qmd, include_qmd, bad_qmd])
        if len(qmd_errors) != 1:
            print(f"FAIL qmd_audit: expected 1 error, got {len(qmd_errors)}: {qmd_errors}", file=sys.stderr)
            failures += 1
        elif "bad.qmd" not in qmd_errors[0] or "duplicate key 'with'" not in qmd_errors[0]:
            print(f"FAIL qmd_audit: unexpected error message: {qmd_errors[0]}", file=sys.stderr)
            failures += 1
        else:
            print("OK   qmd_audit")

        # 4. Test main() CLI with --examples-dir and --docs-dir
        try:
            audit.main(["--examples-dir", str(examples_dir), "--workflows-dir", str(tmp_path / "nonexistent"), "--docs-dir", str(docs_dir)])
            print("FAIL cli_discovery: expected bad.qmd to fail main()", file=sys.stderr)
            failures += 1
        except SystemExit as exc:
            if exc.code == 1:
                print("OK   cli_discovery (caught expected error)")
            else:
                print(f"FAIL cli_discovery: unexpected exit code {exc.code}", file=sys.stderr)
                failures += 1

    if failures:
        print(f"::error::{failures} test cases failed.", file=sys.stderr)
        sys.exit(1)

    print("All run-audit-example-stubs tests passed cleanly.")


if __name__ == "__main__":
    run_tests()
