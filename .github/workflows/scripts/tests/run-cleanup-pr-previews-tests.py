#!/usr/bin/env python3
"""Assert load-bearing contracts of cleanup-pr-previews reusable workflow and its publish checks.

Usage:
    python3 run-cleanup-pr-previews-tests.py
    python3 run-cleanup-pr-previews-tests.py --self-test
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

try:
    import yaml
except ImportError:
    print(
        "::error::PyYAML is required to run cleanup-pr-previews workflow tests.",
        file=sys.stderr,
    )
    sys.exit(1)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "cleanup-pr-previews.yml"
DEFAULT_EXAMPLE = REPO_ROOT / "examples" / "cleanup-pr-previews.yml"
DEFAULT_REFERENCE = REPO_ROOT / "website" / "reference" / "cleanup-pr-previews.qmd"

EXPECTED_WORKFLOW_INPUTS = {
    "preview-dir": "string",
    "compact-history": "boolean",
    "publish-workflow": "string",
    "wait-for-publish": "boolean",
}


def load_yaml(path: pathlib.Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def extract_jq_filter(workflow_path: pathlib.Path) -> str:
    content = workflow_path.read_text(encoding="utf-8")
    m = re.search(r"local jq_filter='(.*?)'", content, re.DOTALL)
    if not m:
        raise ValueError("Could not find jq_filter in cleanup-pr-previews.yml")
    return m.group(1).strip()


JQ_FILTER = extract_jq_filter(DEFAULT_WORKFLOW)


def matches_publish_workflow(name: str, wf_name: str, target_wf: str = "") -> bool:
    """Execute the exact jq filter from cleanup-pr-previews.yml via jq subprocess."""
    script = f"""
    {JQ_FILTER}
    def check($n; $w; $p):
      {{"name": $n, "workflowName": $w}} as $run
      | if ($run | is_preview) then false
        else (matches($n // ""; $p) or matches($w // ""; $p))
        end;
    check($name; $wf_name; $target)
    """
    proc = subprocess.run(
        [
            "jq",
            "-n",
            "--arg",
            "name",
            name or "",
            "--arg",
            "wf_name",
            wf_name or "",
            "--arg",
            "target",
            target_wf or "",
            script,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip() == "true"


class TestCleanupPrPreviewsContract(unittest.TestCase):
    def test_workflow_inputs(self):
        wf = load_yaml(DEFAULT_WORKFLOW)
        on = wf.get(True, wf.get("on", {}))
        wf_call = on.get("workflow_call", {})
        inputs = wf_call.get("inputs", {})

        for name, expected_type in EXPECTED_WORKFLOW_INPUTS.items():
            self.assertIn(name, inputs, f"Missing input: {name}")
            self.assertEqual(
                inputs[name].get("type"),
                expected_type,
                f"Input {name} has incorrect type",
            )

        self.assertEqual(inputs["wait-for-publish"].get("default"), True)
        self.assertEqual(inputs["publish-workflow"].get("default"), "")

    def test_cleanup_job_permissions(self):
        """Verify permissions block includes actions:read for gh run list (gha#994, gha#995)."""
        wf = load_yaml(DEFAULT_WORKFLOW)
        cleanup_job = wf.get("jobs", {}).get("cleanup", {})
        perms = cleanup_job.get("permissions", {})
        self.assertEqual(
            perms,
            {"contents": "write", "pull-requests": "read", "actions": "read"},
            "cleanup-pr-previews job permissions must include contents:write, pull-requests:read, actions:read",
        )

    def test_example_and_reference_consistency(self):
        example_text = DEFAULT_EXAMPLE.read_text(encoding="utf-8")
        ref_text = DEFAULT_REFERENCE.read_text(encoding="utf-8")

        self.assertIn("publish-workflow", example_text)
        self.assertIn("wait-for-publish", example_text)
        self.assertIn("actions: read", example_text)
        self.assertIn("`publish-workflow`", ref_text)
        self.assertIn("`wait-for-publish`", ref_text)
        self.assertIn("`actions: read`", ref_text)


class TestPublishWorkflowMatcher(unittest.TestCase):
    def test_auto_detect_matches_publish_and_deploy(self):
        self.assertTrue(matches_publish_workflow("Quarto Publish (website)", "Quarto Publish (website)"))
        self.assertTrue(matches_publish_workflow("Deploy Website", "Deploy Website"))
        self.assertTrue(matches_publish_workflow("pages build and deployment", "pages-build-deployment"))

    def test_auto_detect_excludes_preview(self):
        self.assertFalse(matches_publish_workflow("Website Preview Deploy", "Website Preview Deploy"))
        self.assertFalse(matches_publish_workflow("Deploy preview for PR", "Deploy preview for PR"))
        self.assertFalse(matches_publish_workflow("PR Preview Publish", "PR Preview Publish"))

    def test_custom_target_workflow_pattern(self):
        self.assertTrue(matches_publish_workflow("Quarto Publish Docs", "Quarto Publish Docs", "quarto publish*"))
        self.assertTrue(matches_publish_workflow("Quarto Publish", "Quarto Publish", "quarto publish"))
        self.assertTrue(matches_publish_workflow("Quarto Publish", "Quarto Publish", "quarto publish*"))
        self.assertFalse(matches_publish_workflow("Other Build", "Other Build", "quarto publish*"))
        self.assertTrue(matches_publish_workflow("Custom Site Deploy", "Custom Site Deploy", "custom site deploy"))

    def test_unanchored_glob_substring_not_matched(self):
        """A glob like 'quarto-publish*' must NOT match 'not-quarto-publish-workflow' (Finding 3)."""
        self.assertFalse(
            matches_publish_workflow(
                "Not Quarto Publish Workflow",
                "Not Quarto Publish Workflow",
                "quarto publish*",
            )
        )

    def test_unescaped_parentheses_and_brackets_do_not_crash_jq(self):
        """Names with parentheses or brackets must not crash jq (Finding 5)."""
        self.assertTrue(
            matches_publish_workflow(
                "Quarto Publish (website)",
                "Quarto Publish (website)",
                "Quarto Publish (website)",
            )
        )
        self.assertTrue(
            matches_publish_workflow(
                "Quarto Publish [website]",
                "Quarto Publish [website]",
                "Quarto Publish [website]",
            )
        )


class TestPruneStaleJqLogic(unittest.TestCase):
    def test_non_publish_commit_runs_do_not_match(self):
        """Non-publish workflows on commit must not count as matching publish workflows (Finding 1)."""
        runs = [
            {"workflowName": "selftest", "name": "selftest", "status": "completed", "conclusion": "success"},
            {"workflowName": "CodeQL", "name": "CodeQL", "status": "completed", "conclusion": "success"},
            {"workflowName": "Claude Code Review", "name": "Claude Code Review", "status": "completed", "conclusion": "skipped"},
        ]
        matching = [
            r for r in runs
            if matches_publish_workflow(r.get("name", ""), r.get("workflowName", ""))
        ]
        self.assertEqual(matching, [])

    def test_publish_commit_runs_matched(self):
        runs = [
            {"workflowName": "selftest", "name": "selftest", "status": "completed", "conclusion": "success"},
            {"workflowName": "Quarto Publish (website)", "name": "Quarto Publish (website)", "status": "completed", "conclusion": "success"},
        ]
        matching = [
            r for r in runs
            if matches_publish_workflow(r.get("name", ""), r.get("workflowName", ""))
        ]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["workflowName"], "Quarto Publish (website)")

    def test_literal_pattern_does_not_substring_match(self):
        """A literal pattern without wildcards must not match unrelated names containing the substring (Finding 1)."""
        self.assertFalse(
            matches_publish_workflow(
                "Unpublished Draft Check",
                "Unpublished Draft Check",
                "publish",
            )
        )
        self.assertFalse(
            matches_publish_workflow(
                "Auto-undeploy Check",
                "Auto-undeploy Check",
                "Deploy",
            )
        )
        self.assertTrue(
            matches_publish_workflow(
                "Publish",
                "Publish",
                "publish",
            )
        )
        self.assertTrue(
            matches_publish_workflow(
                "Deploy",
                "Deploy",
                "deploy",
            )
        )
        self.assertTrue(
            matches_publish_workflow(
                "Deploy Website",
                "Deploy Website",
                "*deploy*",
            )
        )


def extract_stage_function(workflow_path: pathlib.Path) -> str:
    content = workflow_path.read_text(encoding="utf-8")
    m = re.search(
        r"^( *)stage_published_tree\(\) \{\n.*?^\1\}$", content, re.DOTALL | re.MULTILINE
    )
    if not m:
        raise ValueError("Could not find stage_published_tree in cleanup-pr-previews.yml")
    return m.group(0)


class TestStagePublishedTree(unittest.TestCase):
    """The published tree is gh-pages minus pruned previews, and nothing else."""

    def git(self, cwd, *args):
        return subprocess.run(
            ["git", "-c", "protocol.file.allow=always", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def test_leftover_repo_and_stray_gitlink_are_not_published(self):
        func = extract_stage_function(DEFAULT_WORKFLOW)
        with tempfile.TemporaryDirectory() as tmp:
            repo = pathlib.Path(tmp) / "pages"
            repo.mkdir()
            env_args = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]  # phi-allow
            self.git(repo, "init", "-q")
            (repo / "index.html").write_text("site\n")
            (repo / "pr-preview" / "pr-1").mkdir(parents=True)
            (repo / "pr-preview" / "pr-1" / "index.html").write_text("old\n")
            # A gitlink already committed to gh-pages, as lds had (2026-11-15).
            sub = pathlib.Path(tmp) / "sub"
            sub.mkdir()
            self.git(sub, "init", "-q")
            (sub / "m.tex").write_text("x\n")
            self.git(sub, "add", "m.tex")
            self.git(sub, *env_args, "commit", "-qm", "m")
            sha = self.git(sub, "rev-parse", "HEAD").strip()
            self.git(repo, "add", "index.html", "pr-preview")
            self.git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},latex-macros")
            # Names that git puts in quotation marks in a plain listing (gha#2921).
            # A checkout makes an empty folder for each one; without the folder,
            # `git add -u` would already drop the entry.
            # "zz" comes right after a name that ends in a partial UTF-8 character.
            for name in ("été", 'say "hi"', "a\tb", "two words", os.fsdecode(b"y\xe9"), "zz"):
                (repo / name).mkdir()
                self.git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},{name}")
            self.git(repo, *env_args, "commit", "-qm", "pages")
            # An untracked nested repository left by an earlier job in the workdir.
            leftover = repo / "latex-macros"
            leftover.mkdir()
            self.git(leftover, "init", "-q")
            (leftover / "macros.qmd").write_text("x\n")
            self.git(leftover, "add", "macros.qmd")
            self.git(leftover, *env_args, "commit", "-qm", "m")
            (repo / "stray.txt").write_text("untracked\n")
            # Prune one preview, as prune_stale does.
            subprocess.run(["rm", "-rf", "pr-preview/pr-1"], cwd=repo, check=True)

            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", func + "\nstage_published_tree\n"],
                cwd=repo,
                env={**os.environ, "LC_ALL": "C.UTF-8"},
                capture_output=True,
                text=True,
                errors="surrogateescape",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            staged = self.git(repo, "ls-files", "--stage")
            self.assertIn("index.html", staged)
            self.assertNotIn("pr-preview/pr-1", staged)
            self.assertNotIn("latex-macros", staged)
            self.assertNotIn("stray.txt", staged)
            self.assertNotIn("160000", staged)


def extract_cleanup_script(workflow_path: pathlib.Path) -> str:
    steps = load_yaml(workflow_path)["jobs"]["cleanup"]["steps"]
    return next(step["run"] for step in steps if step.get("id") == "cleanup")


# Answers the one call the script makes with the publish check off:
# PR 1 was closed unmerged, and every other PR is open.
GH_STUB = """#!/bin/sh
if [ "$1 $2" != "pr view" ]; then
  echo "unexpected gh call: $*" >&2
  exit 1
fi
state=OPEN
if [ "$3" = 1 ]; then state=CLOSED; fi
printf '{"state":"%s","mergedAt":null,"mergeCommit":null,"baseRefName":"main","updatedAt":null}\\n' "$state"
"""


# PRs 1 and 2 are merged, and their own publish runs were cancelled.
# A later push published PR 1's commit (m1) but not PR 2's (m2).
# An unfiltered run list holds only other workflows, as in a busy repository.
GH_PUBLISH_STUB = """#!/bin/sh
case "$*" in
  "pr view "*)
    printf '{"state":"MERGED","mergedAt":"2026-12-24","mergeCommit":{"oid":"m%s"},"baseRefName":"main","updatedAt":null}\\n' "$3" ;;
  "api --paginate "*)
    if [ -n "$FAIL_LIST" ]; then echo "HTTP 503" >&2; exit 1; fi
    printf '{"id":7,"name":"Quarto Publish"}\\n{"id":8,"name":"Lint"}\\n{"id":9,"name":"Quarto Preview Deploy"}\\n' ;;
  "run list "*" --workflow 7 "*)
    echo x >> "$HOME/listed"
    echo '[{"headSha":"later","conclusion":"success","status":"completed","name":"Quarto Publish","workflowName":"Quarto Publish"}]' ;;
  "run list "*" --commit "*)
    echo '[{"headSha":"m","conclusion":"cancelled","status":"completed","name":"Quarto Publish","workflowName":"Quarto Publish"}]' ;;
  "run list "*)
    echo '[{"headSha":"later","conclusion":"success","status":"completed","name":"Lint","workflowName":"Lint"}]' ;;
  "api repos/o/r/compare/m1...later "*) echo ahead ;;
  "api repos/o/r/compare/m2...later "*) echo behind ;;
  *) echo "unexpected gh call: $*" >&2; exit 1 ;;
esac
"""


class TestCleanupEndToEnd(unittest.TestCase):
    """Run the whole cleanup step in a workdir an earlier job left dirty (gha#2029).

    On a self-hosted runner, a checkout of main with its submodule comes first,
    and gh-pages is then checked out in the same directory, which leaves the
    submodule's repository there, untracked.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.env = {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",  # phi-allow
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",  # phi-allow
        }
        (self.tmp / "bin").mkdir()
        stub = self.tmp / "bin" / "gh"
        stub.write_text(GH_STUB)
        stub.chmod(0o755)

        macros = self.tmp / "macros"
        self.git(self.tmp, "init", "-q", str(macros))
        (macros / "macros.qmd").write_text("x\n")
        self.git(macros, "add", "macros.qmd")
        self.git(macros, "commit", "-qm", "macros")

        self.origin = self.tmp / "origin.git"
        self.git(self.tmp, "init", "-q", "--bare", str(self.origin))
        self.work = self.tmp / "work"
        self.git(self.tmp, "init", "-q", "-b", "main", str(self.work))
        self.git(self.work, "remote", "add", "origin", str(self.origin))
        self.git(self.work, "submodule", "--quiet", "add", str(macros), "latex-macros")
        self.git(self.work, "commit", "-qm", "main with a submodule")

        self.git(self.work, "checkout", "-q", "--orphan", "gh-pages")
        self.git(self.work, "rm", "-rq", "--cached", ".")
        (self.work / ".gitmodules").unlink()
        for path in ("index.html", "pr-preview/pr-1/index.html", "pr-preview/pr-2/index.html"):
            (self.work / path).parent.mkdir(parents=True, exist_ok=True)
            (self.work / path).write_text("page\n")
        self.git(self.work, "add", "index.html", "pr-preview")
        self.git(self.work, "commit", "-qm", "first deploy")
        self.git(self.work, "push", "-q", "-u", "origin", "gh-pages")
        (self.work / "leftover.txt").write_text("not a page\n")
        # The fixture is only worth running when the leftover is really there.
        self.assertIn("?? latex-macros/", self.git(self.work, "status", "--porcelain"))

    def git(self, cwd, *args):
        return subprocess.run(
            ["git", "-c", "protocol.file.allow=always", *args],
            cwd=cwd, env=self.env, check=True, capture_output=True, text=True,
        ).stdout

    def run_cleanup(self, compact, wait="false", **extra_env):
        output = self.tmp / "output"
        output.write_text("")
        env = {
            **self.env,
            "GITHUB_OUTPUT": str(output),
            "GITHUB_REPOSITORY": "o/r",
            "PREVIEW_DIR": "pr-preview",
            "COMPACT": compact,
            "PUBLISH_WORKFLOW": "",
            "WAIT_FOR_PUBLISH": wait,
            "IDLE_DAYS": "0",
            **extra_env,
        }
        proc = subprocess.run(
            ["bash", "-e", "-c", extract_cleanup_script(DEFAULT_WORKFLOW)],
            cwd=self.work, env=env, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return output.read_text(), proc.stdout

    def published(self):
        return self.git(self.origin, "ls-tree", "-r", "--name-only", "gh-pages").split()

    def commits(self):
        return int(self.git(self.origin, "rev-list", "--count", "gh-pages"))

    def test_later_publish_is_found_among_many_other_runs(self):
        (self.tmp / "bin" / "gh").write_text(GH_PUBLISH_STUB)
        output, log = self.run_cleanup("false", wait="true")
        self.assertEqual(output, "removed=1\n", log)
        self.assertEqual(self.published(), ["index.html", "pr-preview/pr-2/index.html"])
        self.assertIn("PR #2 merged at m2 (publish workflow on main has not succeeded yet)", log)
        # The list is fetched once for the base branch, not once per PR.
        self.assertEqual((self.tmp / "listed").read_text(), "x\n")

    def test_failed_run_list_keeps_the_previews(self):
        (self.tmp / "bin" / "gh").write_text(GH_PUBLISH_STUB)
        output, log = self.run_cleanup("false", wait="true", FAIL_LIST="1")
        self.assertEqual(output, "removed=0\n")
        self.assertIn("::warning::Could not list the publish runs on main", log)

    def test_prune_publishes_only_the_pages(self):
        output, _ = self.run_cleanup("false")
        self.assertEqual(output, "removed=1\n")
        self.assertEqual(self.published(), ["index.html", "pr-preview/pr-2/index.html"])
        self.assertEqual(self.commits(), 2)

    def deploy_during_cleanup(self, *changes, gh=GH_STUB):
        """Run the cleanup while another clone pushes `changes`, and return its output and log.

        Each change is a git command, or a preview folder to write a page in.
        """
        other = self.tmp / "other"
        self.git(self.tmp, "clone", "-q", "-b", "gh-pages", str(self.origin), str(other))
        for change in changes:
            if isinstance(change, tuple):
                self.git(other, *change)
                continue
            page = other / "pr-preview" / change / "index.html"
            page.parent.mkdir(exist_ok=True)
            page.write_text("page\nnew\n" if change == "pr-1" else "page\n")
            self.git(other, "add", str(page))
        self.git(other, "commit", "-qm", "a deploy")
        stub = self.tmp / "bin" / "gh"
        # The stub pushes while the script reads the PR states.
        stub.write_text(gh.replace("state=OPEN\n", f"state=OPEN\ngit -C '{other}' push -q >&2\n"))
        return self.run_cleanup("false")

    def test_prune_keeps_a_deploy_that_lands_while_it_runs(self):
        output, log = self.deploy_during_cleanup("pr-3")
        self.assertEqual(output, "removed=1\n")
        self.assertIn("Push rejected (attempt 1/5)", log)
        self.assertEqual(
            self.published(),
            ["index.html", "pr-preview/pr-2/index.html", "pr-preview/pr-3/index.html"],
        )
        self.assertEqual(self.commits(), 3)

    def test_prune_survives_a_swap_that_git_reads_as_a_rename(self):
        output, _ = self.deploy_during_cleanup(("rm", "-rq", "pr-preview/pr-1"), "pr-3")
        self.assertEqual(output, "removed=0\n")
        self.assertEqual(
            self.published(),
            ["index.html", "pr-preview/pr-2/index.html", "pr-preview/pr-3/index.html"],
        )

    def test_prune_removes_a_stale_preview_that_was_deployed_again(self):
        output, _ = self.deploy_during_cleanup("pr-1")
        self.assertEqual(output, "removed=1\n")
        self.assertEqual(self.published(), ["index.html", "pr-preview/pr-2/index.html"])

    def test_prune_with_nothing_to_remove_does_not_push(self):
        output, log = self.deploy_during_cleanup("pr-3", gh=GH_STUB.replace("CLOSED", "OPEN"))
        self.assertEqual(output, "removed=0\n")
        self.assertNotIn("Push rejected", log)

    def test_prune_fails_when_every_push_is_rejected(self):
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaisesRegex(AssertionError, "after 5 attempts"):
            self.run_cleanup("false")

    def test_compact_publishes_only_the_pages(self):
        output, _ = self.run_cleanup("true")
        self.assertEqual(output, "removed=1\n")
        self.assertEqual(self.published(), ["index.html", "pr-preview/pr-2/index.html"])
        self.assertEqual(self.commits(), 1)

    def test_compact_twice_pushes_once(self):
        self.run_cleanup("true")
        tip = self.git(self.origin, "rev-parse", "gh-pages")
        # The next scheduled job checks gh-pages out again.
        self.git(self.work, "checkout", "-q", "gh-pages")
        self.git(self.work, "branch", "-qD", "work", "compacted")
        output, log = self.run_cleanup("true")
        self.assertEqual(output, "removed=0\n")
        self.assertIn("already compact", log)
        self.assertEqual(self.git(self.origin, "rev-parse", "gh-pages"), tip)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run self-tests")
    args = parser.parse_args()

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestCleanupPrPreviewsContract)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestPublishWorkflowMatcher))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestPruneStaleJqLogic))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestStagePublishedTree))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(TestCleanupEndToEnd))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
