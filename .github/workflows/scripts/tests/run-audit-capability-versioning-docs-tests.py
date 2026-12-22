#!/usr/bin/env python3
"""Offline tests for audit_capability_versioning_docs.py (gha#730).

Builds a small fixture repo tree per case rather than reusing this repo's own
--- the real tree is what the live self-check in `_selftest.yml` exercises,
and a fixture lets each case isolate one behaviour (a missing region, an
ambiguous self-reference, a substring trap) without depending on this repo's
current documentation state staying exactly as it is today.

Region fixtures are built from the module's own ``REGIONS`` registry, not a
second hard-coded copy of it --- a second copy is exactly the kind of
duplicated-list drift this whole capability exists to catch, applied to its
own test.

Usage::

    python3 run-audit-capability-versioning-docs-tests.py
"""

from __future__ import annotations

import contextlib
import io
import pathlib
import subprocess
import sys
import tempfile
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import audit_capability_versioning_docs as audit  # noqa: E402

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


def write(root: pathlib.Path, rel_path: str, body: str) -> pathlib.Path:
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def build_fixture(root: pathlib.Path, capabilities: dict[str, tuple[str, set[int]]]) -> None:
    """Write a minimal repo tree.

    ``capabilities`` maps a capability name to ``(tag, region_indices)``,
    where ``region_indices`` are positions into ``audit.REGIONS`` the
    capability's own ``.yml`` token should appear inside. Every named
    capability gets a matching ``.github/workflows/<name>.yml`` and
    ``examples/<name>.yml`` self-reference at the given tag.
    """
    for name, (tag, _regions) in capabilities.items():
        write(root, f".github/workflows/{name}.yml", "name: fixture\njobs: {}\n")
        write(
            root,
            f"examples/{name}.yml",
            f"uses: Morrison-Lab/gha/.github/workflows/{name}.yml@{tag}\n",
        )

    by_file: dict[str, list[tuple[int, str | None, str]]] = defaultdict(list)
    for idx, (rel_path, start, end) in enumerate(audit.REGIONS):
        by_file[rel_path].append((idx, start, end))

    for rel_path, regions_in_file in by_file.items():
        lines: list[str] = []
        for idx, start, end in regions_in_file:
            if start is not None:
                lines.append(start)
            for name, (_tag, region_indices) in capabilities.items():
                if idx in region_indices:
                    lines.append(f"`{name}.yml` is mentioned here.")
            lines.append(end)
        write(root, rel_path, "\n".join(lines) + "\n")


def run(root: pathlib.Path) -> tuple[list[str], int]:
    """Run the audit, muting its own printed output, return (findings, exit code)."""
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        try:
            findings, _population, _regions = audit.run_audit(root)
            return findings, (1 if findings else 0)
        except audit.AuditError as exc:
            return [str(exc)], 2


def run_case(capabilities: dict[str, tuple[str, set[int]]]) -> tuple[list[str], int]:
    """Build a fresh fixture tree for one case's capabilities and run the audit.

    A fresh `TemporaryDirectory` per case, not a shared one reused across
    several `build_fixture` calls -- a shared tree leaks the previous case's
    capability files forward (`discover_population` scans everything under
    it), so a later "nothing should be flagged" case would still see an
    earlier case's leftover, unrelated finding.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        build_fixture(root, capabilities)
        return run(root)


def main() -> int:
    all_region_indices = set(range(len(audit.REGIONS)))

    # -------------------------------------------------- clean, v2 listed everywhere
    findings, code = run_case({"foo": ("v2", all_region_indices)})
    check("v2 capability listed in every region -> no findings", code == 0 and not findings, str(findings))

    # -------------------------------------------------- v2 missing from one region
    missing_one = all_region_indices - {2}
    findings, code = run_case({"foo": ("v2", missing_one)})
    check("v2 capability missing from one region -> exactly one finding", code == 1 and len(findings) == 1, str(findings))
    check(
        "the finding names the region it's missing from",
        findings and audit.REGIONS[2][0] in findings[0],
        str(findings),
    )

    # -------------------------------------------------- v2 missing from every region
    findings, code = run_case({"foo": ("v2", set())})
    check(
        "v2 capability listed nowhere -> one finding per region",
        code == 1 and len(findings) == len(audit.REGIONS),
        str(findings),
    )

    # -------------------------------------------------- v1 never needs listing
    findings, code = run_case({"bar": ("v1", set())})
    check("v1 capability listed nowhere -> no findings (v1 is the baseline)", code == 0 and not findings, str(findings))

    # v1 being listed anyway (a stale-but-harmless mention) is not flagged
    # either -- this script only ever checks the missing direction (see
    # its own module docstring for why the reverse produced false
    # positives against real prose).
    findings, code = run_case({"bar": ("v1", all_region_indices)})
    check("v1 capability listed everywhere anyway -> still no findings", code == 0 and not findings, str(findings))

    # -------------------------------------------------- two capabilities, independent
    findings, code = run_case(
        {
            "foo": ("v2", all_region_indices),
            "baz": ("v2", all_region_indices - {0}),
        }
    )
    check(
        "one clean + one with a gap -> exactly one finding, for the right capability",
        code == 1 and len(findings) == 1 and "'baz'" in findings[0] and "'foo'" not in findings[0],
        str(findings),
    )

    # ------------------------------------------------------------ is_listed: substring trap
    # `\bgemini\b` would match inside "gemini-code-review" too, since a word
    # boundary sits on both sides of the substring there -- exactly the trap
    # an exact backtick-token match exists to avoid (gha#730's own module
    # docstring).
    region_with_only_the_longer_name = "See `gemini-code-review.yml` for details."
    check(
        "is_listed does not mistake a longer name for the shorter one it contains",
        audit.is_listed(region_with_only_the_longer_name, "gemini") is False,
    )
    check(
        "is_listed still finds the longer name itself",
        audit.is_listed(region_with_only_the_longer_name, "gemini-code-review") is True,
    )
    check(
        "is_listed accepts the bare backtick form too (CLAUDE.md's own spelling)",
        audit.is_listed("Pin `gemini` to `@v2`.", "gemini") is True,
    )

    # ------------------------------------------------------------ generated include
    # A region that includes the generated list for a tag names every
    # capability at that tag (gen_capability_lists.py writes it from the same
    # stubs), and only that tag.
    include_v3 = "Pin these capabilities to `@v3`:\n\n{{< capability-list v3 >}}\n"
    check(
        "is_listed counts the generated include for the capability's own tag",
        audit.is_listed(include_v3, "check-foo", "v3") is True,
    )
    check(
        "is_listed does not count the generated include for a different tag",
        audit.is_listed(include_v3, "check-foo", "v2") is False,
    )
    check(
        "is_listed ignores the include when no tag is given",
        audit.is_listed(include_v3, "check-foo") is False,
    )
    check(
        "a mention of tag-v3.md that is not the shortcode does not count",
        audit.is_listed("See `_generated/tag-v3.md`.", "check-foo", "v3") is False,
    )

    # ------------------------------------------------------------ extract_pin
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)

        # A stub with more than one self-reference must pick the line naming
        # THIS capability, not the first Morrison-Lab/gha/... line in the
        # file (claude-code-review.yml and report-failure.yml both do this
        # for real, referencing an internal composite / a different
        # capability's workflow ahead of their own).
        multi = write(
            root,
            "multi.yml",
            "uses: Morrison-Lab/gha/.github/actions/parse-workflow-ref@v2\n"
            "uses: Morrison-Lab/gha/.github/workflows/quarto-publish.yml@v2\n"
            "uses: Morrison-Lab/gha/.github/workflows/multi.yml@v2\n",
        )
        check("extract_pin picks the line naming this capability, not the first self-reference", audit.extract_pin(multi, "multi") == "v2")

        # A composite-path self-reference (no .github/workflows/ prefix, no
        # .yml suffix) must resolve too -- check-code-similarity's example
        # references its composite directly rather than its reusable-workflow
        # wrapper.
        composite = write(root, "composite.yml", "uses: Morrison-Lab/gha/composite@v2\n")
        check("extract_pin resolves a bare root-composite self-reference", audit.extract_pin(composite, "composite") == "v2")

        none_found = write(root, "none.yml", "uses: Morrison-Lab/gha/.github/workflows/other.yml@v1\n")
        try:
            audit.extract_pin(none_found, "none")
            check("extract_pin raises when no self-reference names this capability", False)
        except audit.AuditError:
            check("extract_pin raises when no self-reference names this capability", True)

        ambiguous = write(
            root,
            "ambiguous.yml",
            "uses: Morrison-Lab/gha/.github/workflows/ambiguous.yml@v1\n"
            "uses: Morrison-Lab/gha/.github/workflows/ambiguous.yml@v2\n",
        )
        try:
            audit.extract_pin(ambiguous, "ambiguous")
            check("extract_pin raises on two conflicting pins for the same capability", False)
        except audit.AuditError:
            check("extract_pin raises on two conflicting pins for the same capability", True)

    # ------------------------------------------------------------ discover_population
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        write(root, ".github/workflows/has-both.yml", "x\n")
        write(root, "examples/has-both.yml", "x\n")
        write(root, ".github/workflows/workflow-only.yml", "x\n")  # no matching example
        write(root, "examples/example-only.yml", "x\n")  # no matching workflow (assemble-news's own shape)
        population = audit.discover_population(root)
        check("a capability with both a workflow file and an example is in the population", "has-both" in population)
        check(
            "a workflow file with no matching example is excluded",
            "workflow-only" not in population,
        )
        check(
            "an example with no matching .github/workflows/*.yml is excluded (the assemble-news shape)",
            "example-only" not in population,
        )

        empty = pathlib.Path(tmp) / "empty-tree"
        (empty / ".github" / "workflows").mkdir(parents=True)
        (empty / "examples").mkdir(parents=True)
        try:
            audit.discover_population(empty)
            check("an empty overlap raises rather than returning an empty population", False)
        except audit.AuditError:
            check("an empty overlap raises rather than returning an empty population", True)

    # ------------------------------------------------------------ extract_region
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        write(root, "doc.md", "## Start\ncontent\n## End\ntrailer\n")
        text = audit.extract_region(root, "doc.md", "## Start", "## End")
        check("extract_region returns exactly the text between the two markers", text.strip() == "content")

        try:
            audit.extract_region(root, "doc.md", "## Nope", "## End")
            check("extract_region raises when the start heading is not found", False)
        except audit.AuditError:
            check("extract_region raises when the start heading is not found", True)

        try:
            audit.extract_region(root, "doc.md", "## Start", "## Nope")
            check("extract_region raises when the end heading is not found", False)
        except audit.AuditError:
            check("extract_region raises when the end heading is not found", True)

        write(root, "no-start-marker.md", "front matter\n## End\n")
        text = audit.extract_region(root, "no-start-marker.md", None, "## End")
        check("extract_region with start=None runs from the top of the file", "front matter" in text)

    # -------------------------------------------------- skip_if_restored
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        wf_dir = root / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        write(wf_dir, ".restored-from-default-branch", "")
        check(
            "audit.main skips with exit 0 when workflows are restored",
            audit.main(["--repo-root", str(root)]) == 0,
        )

    # -------------------------------- shown_inputs
    shown = audit.shown_inputs(
        "jobs:\n"
        "  check:\n"
        "    timeout-minutes: 5\n"
        "    uses: x\n"
        "    # with:\n"
        "    #   first: a   # a comment\n"
        "    #   block: |\n"
        "    #     nested: b\n"
        "    #   second: c\n"
        "    permissions:\n"
        "      contents: read\n"
    )
    check(
        "shown_inputs reads only the keys directly under with:",
        shown == {"first", "block", "second"},
        str(shown),
    )

    # -------------------------------- candidate_paths_for_raw_path
    check(
        "candidate_paths_for_raw_path keeps .yml as-is",
        audit.candidate_paths_for_raw_path(".github/workflows/foo.yml")
        == [".github/workflows/foo.yml"],
    )
    check(
        "candidate_paths_for_raw_path adds action.yml and action.yaml for composite dir",
        audit.candidate_paths_for_raw_path("composite")
        == ["composite/action.yml", "composite/action.yaml"],
    )

    # -------------------------------- is_git_repo
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        check("is_git_repo on plain temp directory is False", audit.is_git_repo(root) is False)
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        check("is_git_repo on git init repo is True", audit.is_git_repo(root) is True)

    # -------------------------------- git tag existence checks
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        email = "audit-test@example.invalid"  # phi-allow
        subprocess.run(["git", "config", "user.email", email], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Audit Test"], cwd=root, check=True)
        build_fixture(root, {"cap": ("v2", all_region_indices)})
        dummy = root / "dummy.txt"
        dummy.write_text("dummy\n", encoding="utf-8")
        subprocess.run(["git", "add", "dummy.txt"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "v2"], cwd=root, check=True)

        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit treats a capability at no tag, pinning the newest major, as pending",
            not any("ABSENT" in f for f in findings),
            str(findings),
        )
        check(
            "audit.main exits 0 when the only gap is an unreleased capability",
            audit.main(["--repo-root", str(root)]) == 0,
        )

        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "add cap"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "v3"], cwd=root, check=True)

        # Update example to pin v3
        write(
            root,
            "examples/cap.yml",
            "uses: Morrison-Lab/gha/.github/workflows/cap.yml@v3\n",
        )
        # Update docs fixture for cap at v3
        build_fixture(root, {"cap": ("v3", all_region_indices)})
        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit with check_git_tags=True passes when capability exists at pinned git tag",
            len(findings) == 0,
            str(findings),
        )

        # gha#928's shape: pinned to an older major the capability never
        # existed at, while it does exist at a newer one.
        write(
            root,
            "examples/cap.yml",
            "uses: Morrison-Lab/gha/.github/workflows/cap.yml@v2\n",
        )
        build_fixture(root, {"cap": ("v2", all_region_indices)})
        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit with check_git_tags=True flags capability absent from an older pinned tag",
            any("ABSENT: 'cap' pins v2" in f for f in findings),
            str(findings),
        )

        # An unreleased capability pinning an OLDER major is not pending:
        # only the newest major slides past a new merge.
        build_fixture(root, {"cap": ("v3", all_region_indices), "cap2": ("v2", all_region_indices)})
        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit flags an unreleased capability pinning an older major",
            any("ABSENT: 'cap2' pins v2" in f for f in findings),
            str(findings),
        )
        for stale in (".github/workflows/cap2.yml", "examples/cap2.yml"):
            (root / stale).unlink()

        # gha#2367: a stub shows an input its frozen tag lacks.
        workflow = "on:\n  workflow_call:\n    inputs:\n      old:\n        type: string\n"
        write(root, ".github/workflows/cap3.yml", workflow)
        subprocess.run(["git", "add", ".github/workflows/cap3.yml"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "add cap3"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "-f", "v2"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "-f", "v3"], cwd=root, check=True, capture_output=True)
        for tag, shown, expected in (
            ("v2", "new-input", True),
            ("v2", "old", False),
            ("v3", "new-input", False),
        ):
            build_fixture(root, {"cap": ("v3", all_region_indices), "cap3": (tag, all_region_indices)})
            write(root, ".github/workflows/cap3.yml", workflow + "      new-input:\n        type: string\n")
            uses = f"uses: Morrison-Lab/gha/.github/workflows/cap3.yml@{tag}\n"
            write(root, "examples/cap3.yml", uses + f"# with:\n#   {shown}: x\n")
            findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
            flagged = any("INPUT: 'cap3' pins v2" in f and "'new-input'" in f for f in findings)
            check(
                f"a stub at {tag} showing '{shown}' is {'flagged' if expected else 'not flagged'}",
                flagged is expected and (expected or not findings),
                str(findings),
            )
        # A reference page shows the input although the stub does not.
        block = "```yaml\njobs:\n  c:\n    with:\n      old: x\n"
        for tag, page, expected in (
            ("v2", block + "      new-input: x\n```\n", True),
            ("v2", block + "      # new-input: x\n```\n", True),
            ("v2", block + "      # Note: see new-input below\n```\n", False),
            ("v2", "## Inputs\n\n| `new-input` | string | `''` | What it does. |\n", True),
            ("v2", "## Inputs\n\n| `old` | string | `''` | Unlike `new-input`. |\n", False),
            ("v2", "## Inputs\n\n## Outputs\n\n| `new-input` | What it holds. |\n", False),
            ("v3", block + "      new-input: x\n```\n", False),
        ):
            build_fixture(root, {"cap": ("v3", all_region_indices), "cap3": (tag, all_region_indices)})
            write(root, ".github/workflows/cap3.yml", workflow + "      new-input:\n        type: string\n")
            write(root, "examples/cap3.yml", f"uses: Morrison-Lab/gha/.github/workflows/cap3.yml@{tag}\n")
            write(root, "website/reference/cap3.qmd", page)
            findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
            flagged = any("website/reference/cap3.qmd shows the input 'new-input'" in f for f in findings)
            check(
                f"a reference page of a {tag} capability is {'flagged' if expected else 'not flagged'}: {page!r}",
                flagged is expected,
                str(findings),
            )
        for stale in (".github/workflows/cap3.yml", "examples/cap3.yml", "website/reference/cap3.qmd"):
            (root / stale).unlink()

        # Tag does not exist at all (e.g. pinned to v99 while v2/v3 exist)
        write(
            root,
            "examples/cap.yml",
            "uses: Morrison-Lab/gha/.github/workflows/cap.yml@v99\n",
        )
        build_fixture(root, {"cap": ("v99", all_region_indices)})
        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit with check_git_tags=True flags non-existent tag explicitly",
            any("tag v99 does not exist in git" in f for f in findings),
            str(findings),
        )

    # -------------------------------- a capability dropped from the newest tag
    # It exists at an older tag but not at the newest one its stub pins, so it
    # is not unreleased -- something removed it -- and stays ABSENT.
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        email = "audit-test@example.invalid"  # phi-allow
        subprocess.run(["git", "config", "user.email", email], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Audit Test"], cwd=root, check=True)
        build_fixture(root, {"cap": ("v3", all_region_indices)})
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "add cap"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "v2"], cwd=root, check=True)
        subprocess.run(["git", "rm", "-q", ".github/workflows/cap.yml"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "drop cap"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "tag", "v3"], cwd=root, check=True)
        build_fixture(root, {"cap": ("v3", all_region_indices)})
        findings, _population, _regions = audit.run_audit(root, check_git_tags=True)
        check(
            "run_audit flags a capability present at an older tag but absent from the newest it pins",
            any("ABSENT: 'cap' pins v3" in f for f in findings),
            str(findings),
        )

    # -------------------------------- repo_has_tags & tagless git repo
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        check("repo_has_tags is False when git repo has no tags", audit.repo_has_tags(root) is False)
        check("git_tag_exists is False for non-existent tag", audit.git_tag_exists(root, "v1") is False)
        build_fixture(root, {"cap": ("v2", all_region_indices)})
        try:
            audit.run_audit(root, check_git_tags=True)
            check("run_audit with check_git_tags=True on tagless git repo raises AuditError", False)
        except audit.AuditError as exc:
            check(
                "run_audit with check_git_tags=True on tagless git repo raises AuditError",
                "No git tags found in repository" in str(exc),
                str(exc),
            )

    print(f"\n{cases - failures}/{cases} checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
