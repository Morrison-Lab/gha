import unittest
from unittest.mock import patch, MagicMock
import sys
import json
import os

# Add parent directory to path so run_antigravity can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import run_antigravity


class TestRunAntigravity(unittest.TestCase):
    def test_the_verdict_label_makes_no_claim_about_merging(self):
        """gha#2388: a review reads a diff, not a pull request's checks or its base."""
        guidance = run_antigravity.STRUCTURED_REVIEW_GUIDANCE
        self.assertIn("**No blocking issues** or **Needs more work**", guidance)
        self.assertNotIn("Ready for merge", guidance)

    def test_parse_args_defaults(self):
        args = run_antigravity.parse_args([])
        self.assertEqual(args.mode, "code-review")
        self.assertEqual(args.model, "")
        self.assertEqual(args.prompt_addendum, "")
        self.assertEqual(args.trigger_policy, "any")
        self.assertFalse(args.post_comment)
        self.assertFalse(args.dry_run)

    def test_parse_args_trigger_policy(self):
        args_on_push = run_antigravity.parse_args(["--trigger-policy", "on-push"])
        self.assertEqual(args_on_push.trigger_policy, "on-push")

        args_on_request = run_antigravity.parse_args(["--trigger-policy", "on-request"])
        self.assertEqual(args_on_request.trigger_policy, "on-request")

    def test_parse_args_custom(self):
        args = run_antigravity.parse_args([
            "--mode", "security-audit",
            "--pr-number", "42",
            "--model", "gemini-2.5-pro",
            "--prompt-addendum", "Focus on SQL injection",
            "--post-comment",
            "--dry-run"
        ])
        self.assertEqual(args.mode, "security-audit")
        self.assertEqual(args.pr_number, 42)
        self.assertEqual(args.model, "gemini-2.5-pro")
        self.assertEqual(args.prompt_addendum, "Focus on SQL injection")
        self.assertTrue(args.post_comment)
        self.assertTrue(args.dry_run)

    def test_build_full_prompt(self):
        pr_meta = {
            "number": 10,
            "title": "Add feature X",
            "body": "This PR adds feature X for better throughput."
        }
        diff = "--- a/file.py\n+++ b/file.py\n@@ -1 +1 @@\n-old\n+new"
        addendum = "Pay close attention to concurrency."

        prompt = run_antigravity.build_full_prompt("code-review", pr_meta, diff, addendum)
        self.assertIn("Task Mode: CODE-REVIEW", prompt)
        self.assertIn("Pull Request: #10 - Add feature X", prompt)
        self.assertIn("This PR adds feature X", prompt)
        self.assertIn("Pay close attention to concurrency.", prompt)
        self.assertIn("+++ b/file.py", prompt)

    def test_build_full_prompt_security_audit(self):
        pr_meta = {"number": 15, "title": "Update auth logic", "body": "Refactor tokens"}
        diff = "+ token = 'secret'"
        prompt = run_antigravity.build_full_prompt("security-audit", pr_meta, diff, "")
        self.assertIn("Task Mode: SECURITY-AUDIT", prompt)
        self.assertIn("OWASP Top 10 vulnerabilities", prompt)

    @patch("subprocess.run")
    def test_get_pr_diff_error(self, mock_run):
        mock_run.side_effect = Exception("gh command failed")
        with self.assertRaises(RuntimeError):
            run_antigravity.get_pr_diff(10)

    @patch("subprocess.run")
    def test_get_pr_metadata_error(self, mock_run):
        mock_run.side_effect = Exception("gh command failed")
        with self.assertRaises(RuntimeError):
            run_antigravity.get_pr_metadata(10)

    @patch("asyncio.sleep")
    def test_run_antigravity_agent_retry_on_429(self, mock_sleep):
        class MockAgent:
            def __init__(self, config):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

            async def chat(self, prompt):
                raise Exception("Quota exceeded for quota metric (429)")

        with patch.object(run_antigravity, "Agent", MockAgent), \
             patch.object(run_antigravity, "CapabilitiesConfig", MagicMock()), \
             patch.object(run_antigravity, "LocalAgentConfig", MagicMock()):
            with self.assertRaises(Exception) as ctx:
                import asyncio
                asyncio.run(run_antigravity.run_antigravity_agent("prompt", "sys"))
            self.assertIn("Quota exceeded", str(ctx.exception))
            self.assertEqual(mock_sleep.call_count, 2)

    @patch("asyncio.sleep")
    def test_run_antigravity_agent_retry_success_on_second_attempt(self, mock_sleep):
        attempt_counter = 0

        class MockAgent:
            def __init__(self, config):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

            async def chat(self, prompt):
                nonlocal attempt_counter
                attempt_counter += 1
                if attempt_counter == 1:
                    raise Exception("RESOURCE_EXHAUSTED: Rate limit exceeded (429)")

                async def mock_gen():
                    yield "Success response"

                return mock_gen()

        with patch.object(run_antigravity, "Agent", MockAgent), \
             patch.object(run_antigravity, "CapabilitiesConfig", MagicMock()), \
             patch.object(run_antigravity, "LocalAgentConfig", MagicMock()):
            import asyncio
            result = asyncio.run(run_antigravity.run_antigravity_agent("prompt", "sys"))
            self.assertEqual(result, "Success response")
            self.assertEqual(mock_sleep.call_count, 1)

    @patch("asyncio.sleep")
    def test_run_antigravity_agent_non_retryable_error_fails_immediately(self, mock_sleep):
        class MockAgent:
            def __init__(self, config):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

            async def chat(self, prompt):
                raise ValueError("Invalid configuration or unauthorized (401)")

        with patch.object(run_antigravity, "Agent", MockAgent), \
             patch.object(run_antigravity, "CapabilitiesConfig", MagicMock()), \
             patch.object(run_antigravity, "LocalAgentConfig", MagicMock()):
            import asyncio
            with self.assertRaises(ValueError):
                asyncio.run(run_antigravity.run_antigravity_agent("prompt", "sys"))
            self.assertEqual(mock_sleep.call_count, 0)

    def test_extract_inline_comments(self):
        sample_report = (
            "### Overview\nGreat changes.\n\n"
            "#### 1. 🚨 Critical Issue\n"
            "**Location:** [src/main.py:L42-L45]\n\n"
            "This logic contains a bug.\n\n"
            "#### 2. ⚠️ Minor Readability\n"
            "**Location:** [utils/helper.py:L10]\n\n"
            "Consider simplifying this helper."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 2)
        self.assertEqual(comments[0]["path"], "src/main.py")
        self.assertEqual(comments[0]["start_line"], 42)
        self.assertEqual(comments[0]["line"], 45)
        self.assertEqual(comments[0]["start_side"], "RIGHT")
        self.assertEqual(comments[1]["path"], "utils/helper.py")
        self.assertEqual(comments[1]["line"], 10)
        self.assertNotIn("start_line", comments[1])

    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "owner/repo"})
    @patch("subprocess.run")
    def test_post_github_comment_inline_review_success(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout=json.dumps({"number": 10, "headRefOid": "abc1234"})),
            MagicMock(returncode=0, stdout="{}"),
        ]
        report = "#### 1. Bug\n**Location:** [main.py:L10]\nFix this."
        sample_diff = "--- a/main.py\n+++ b/main.py\n@@ -10 +10 @@\n+Fix this."
        run_antigravity.post_github_comment(10, report, "code-review", diff=sample_diff)
        self.assertEqual(mock_run.call_count, 2)

    @patch("run_antigravity.subprocess.run")
    def test_post_github_comment_quotes_names_outside_code(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout=json.dumps({"number": 10, "headRefOid": "abc123"})),
            MagicMock(returncode=0, stdout=""),
        ]
        finding = [{"path": "a.py", "start_line": 1, "title": "Cite", "body": "Use @mcs:thm-a, not `@mcs:thm-b`."}]
        report = "See @mcs:thm-a.\n\n```json\n" + json.dumps(finding) + "\n```\n"
        diff = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -0,0 +1 @@\n+x = 1\n"
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "Morrison-Lab/gha"}):
            run_antigravity.post_github_comment(10, report, "code-review", diff=diff)
        payload = json.loads(mock_run.call_args.kwargs["input"])
        self.assertIn("See <code>@mcs:thm-a</code>.", payload["body"])
        self.assertIn("Use <code>@mcs:thm-a</code>, not `@mcs:thm-b`.", payload["comments"][0]["body"])

    @patch("run_antigravity.subprocess.run", return_value=MagicMock(returncode=0))
    def test_post_github_comment_quotes_names_in_plain_comment(self, mock_run):
        run_antigravity.post_github_comment(10, "See @mcs:thm-a.", "code-review")
        self.assertIn("See <code>@mcs:thm-a</code>.", mock_run.call_args.args[0][-1])

    def test_quote_mentions_failure_keeps_the_review(self):
        with patch("quote_mentions.QUOTE_MENTIONS", "/nonexistent/quote-mentions.py"):
            self.assertEqual(run_antigravity.quote_mentions("See @mcs:thm-a."), "See @mcs:thm-a.")

    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "owner/repo"})
    @patch("subprocess.run")
    def test_post_github_comment_inline_review_fallback_on_api_error(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout=json.dumps({"number": 10, "headRefOid": "abc1234"})),
            MagicMock(returncode=1, stderr="HTTP 422: Line number must be part of the diff"),
            MagicMock(returncode=0, stdout="{}"),
        ]
        report = "#### 1. Bug\n**Location:** [main.py:L10]\nFix this."
        sample_diff = "--- a/main.py\n+++ b/main.py\n@@ -10 +10 @@\n+Fix this."
        run_antigravity.post_github_comment(10, report, "code-review", diff=sample_diff)
        self.assertEqual(mock_run.call_count, 3)

    def test_extract_inline_comments_with_bullet_list_and_inverted_range(self):
        sample_report = (
            "#### 1. Bug\n"
            "**Location:** [src/main.py:L50-L40]\n"
            "This logic fails because:\n"
            "- First reason\n"
            "- Second reason\n"
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["start_line"], 40)
        self.assertEqual(comments[0]["line"], 50)
        self.assertIn("- First reason", comments[0]["body"])
        self.assertIn("- Second reason", comments[0]["body"])

    def test_extract_inline_comments_with_code_block_comments(self):
        sample_report = (
            "#### 1. Bug Fix\n"
            "**Location:** [src/main.py:L10]\n"
            "Consider updating the code:\n"
            "```python\n"
            "# Fix bug here\n"
            "return True\n"
            "```\n\n"
            "#### 2. Readability\n"
            "**Location**: [src/utils.py:L20]\n"
            "Simplify this function."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 2)
        self.assertIn("# Fix bug here", comments[0]["body"])
        self.assertEqual(comments[1]["path"], "src/utils.py")

    def test_extract_inline_comments_dot_directory_and_trailing_summary(self):
        sample_report = (
            "#### 1. Security Risk\n"
            "**Location:** [./.github/workflows/review.yml:L12]\n"
            "Missing permission restrictions.\n\n"
            "### Summary Recommendations\n"
            "Ensure all workflows adhere to least-privilege principles."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], ".github/workflows/review.yml")
        self.assertNotIn("Summary Recommendations", comments[0]["body"])

    def test_extract_inline_comments_with_code_block_before_trailing_summary(self):
        sample_report = (
            "#### 1. Security Risk\n"
            "**Location:** [./.github/workflows/review.yml:L12]\n"
            "Missing permissions:\n"
            "```yaml\n"
            "permissions: read-all\n"
            "```\n"
            "Fix this permission setting.\n\n"
            "### Summary Recommendations\n"
            "Ensure all workflows adhere to least privilege."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], ".github/workflows/review.yml")
        self.assertIn("permissions: read-all", comments[0]["body"])
        self.assertNotIn("Summary Recommendations", comments[0]["body"])

    def test_extract_inline_comments_preserves_pre_location_intro_text(self):
        sample_report = (
            "#### 1. Null Pointer Risk\n"
            "In `process_data()`, the response object can be None.\n"
            "**Location:** [src/utils.py:L45]\n"
            "Calling `res.group()` directly raises AttributeError."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertIn("In `process_data()`, the response object can be None.", comments[0]["body"])
        self.assertIn("Calling `res.group()` directly raises AttributeError.", comments[0]["body"])

    def test_extract_inline_comments_handles_nested_code_fences_and_path_normalization(self):
        sample_report = (
            "#### 1. Four Backtick Fence\n"
            "````markdown\n"
            "```python\n"
            "code inside nested fence\n"
            "```\n"
            "````\n"
            "**Location:** [a\\src\\./main.py:L15]\n"
            "Fix nested fence logic."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], "src/main.py")
        self.assertIn("Fix nested fence logic.", comments[0]["body"])

    def test_extract_inline_comments_structured_json(self):
        sample_report = (
            "### 🤖 Antigravity Agent Report\n\n"
            "Overall review summary here.\n\n"
            "```json\n"
            "[\n"
            "  {\n"
            '    "path": "a/src/./utils\\\\helper.py",\n'
            '    "start_line": 10,\n'
            '    "end_line": 20,\n'
            '    "title": "Null Pointer Risk",\n'
            '    "body": "In `helper()`, `res` can be None.\\n```python\\nreturn None\\n```"\n'
            "  }\n"
            "]\n"
            "```"
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], "src/utils/helper.py")
        self.assertEqual(comments[0]["start_line"], 10)
        self.assertEqual(comments[0]["line"], 20)
        self.assertIn("#### Null Pointer Risk", comments[0]["body"])
        self.assertIn("In `helper()`, `res` can be None.", comments[0]["body"])

    def test_extract_inline_comments_ignores_location_in_fenced_code_block(self):
        sample_report = (
            "#### 1. Real Finding\n"
            "**Location:** [src/main.py:L15]\n"
            "Check out this sample format:\n"
            "```markdown\n"
            "**Location:** [example.py:L999]\n"
            "```\n"
            "End of report."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], "src/main.py")
        self.assertIn("example.py:L999", comments[0]["body"])

    def test_extract_inline_comments_backtick_path_and_empty_body(self):
        sample_report = (
            "#### 1. Backtick Path\n"
            "**Location:** [`src/utils.py`:L20]\n"
            "Fix this function.\n\n"
            "#### 2. Empty Body\n"
            "**Location:** [src/empty.py:L10]\n"
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["path"], "src/utils.py")

    def test_extract_inline_comments_recommendation_subheader_kept(self):
        """Bare '### Recommendation' inside a finding should NOT truncate the body."""
        sample_report = (
            "#### 1. Performance Issue\n"
            "**Location:** [src/main.py:L30]\n"
            "This function is slow.\n\n"
            "### Recommendation\n"
            "Use caching to speed it up.\n"
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertIn("### Recommendation", comments[0]["body"])
        self.assertIn("Use caching to speed it up.", comments[0]["body"])

    def test_extract_inline_comments_single_newline_summary_truncated(self):
        """Single-newline before '### Summary' should still be truncated."""
        sample_report = (
            "#### 1. Bug\n"
            "**Location:** [src/main.py:L10]\n"
            "Fix this bug.\n"
            "### Summary\n"
            "Overall this PR looks good."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertNotIn("Overall this PR looks good.", comments[0]["body"])

    def test_extract_inline_comments_decoupled_header_and_leading_slash(self):
        """Verify header extraction works when introductory lines exist between heading and Location, and leading slashes are stripped."""
        sample_report = (
            "#### 1. Critical Bug\n"
            "Introductory details about the problem.\n"
            "**Location:** [/src/main.py:L10]\n"
            "Body of finding 1.\n\n"
            "#### 2. Minor Edge Case\n"
            "**Location:** [utils/helper.py:L20]\n"
            "Body of finding 2."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 2)
        self.assertEqual(comments[0]["path"], "src/main.py")
        self.assertIn("#### 1. Critical Bug", comments[0]["body"])
        self.assertIn("Body of finding 1.", comments[0]["body"])
        self.assertNotIn("#### 2. Minor Edge Case", comments[0]["body"])
        self.assertEqual(comments[1]["path"], "utils/helper.py")
        self.assertIn("#### 2. Minor Edge Case", comments[1]["body"])

    def test_extract_inline_comments_summary_directly_after_location(self):
        """Verify summary section is truncated even when '### Summary' directly follows Location: tag with 0 body lines."""
        sample_report = (
            "#### 1. Empty Body Finding\n"
            "**Location:** [src/main.py:L10]\n"
            "### Summary\n"
            "Overall PR looks good."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        # Empty body finding should be skipped or truncated cleanly without leaking summary text
        for comment in comments:
            self.assertNotIn("Overall PR looks good.", comment["body"])

    def test_extract_inline_comments_ignores_top_level_document_heading(self):
        """Verify single '#' top-level report title is ignored when extracting finding section headers."""
        sample_report = (
            "# Antigravity Code Review Report\n\n"
            "#### 1. Real Finding\n"
            "**Location:** [src/main.py:L10]\n"
            "Fix this bug."
        )
        comments = run_antigravity.extract_inline_comments(sample_report)
        self.assertEqual(len(comments), 1)
        self.assertNotIn("# Antigravity Code Review Report", comments[0]["body"])
        self.assertIn("#### 1. Real Finding", comments[0]["body"])

    @patch("os.path.isfile")
    @patch("builtins.open", new_callable=MagicMock)
    def test_get_repo_instructions_and_build_full_prompt(self, mock_open, mock_isfile):
        mock_isfile.side_effect = lambda path: any(path.endswith(f) for f in ("CLAUDE.md", "GEMINI.md"))
        mock_file_handle = MagicMock()
        mock_file_handle.__enter__.return_value.read.return_value = "Always use strict typing."
        mock_open.return_value = mock_file_handle

        prompt = run_antigravity.build_full_prompt(
            mode="code-review",
            pr_meta={"title": "Fix bug", "number": 412},
            diff="diff --git a/a.py b/a.py",
            addendum="Extra advice",
        )
        self.assertIn("Repository Guidelines & Standards:", prompt)
        self.assertIn("--- From `CLAUDE.md` ---", prompt)
        self.assertIn("--- From `GEMINI.md` ---", prompt)
        self.assertIn("Always use strict typing.", prompt)
        self.assertIn("Extra advice", prompt)


    @patch("sys.exit")
    @patch("run_antigravity.get_pr_diff")
    @patch("run_antigravity.get_pr_metadata")
    @patch("sys.stderr", new_callable=MagicMock)
    def test_diff_limits(self, mock_stderr, mock_get_meta, mock_get_diff, mock_exit):
        mock_exit.side_effect = SystemExit
        """Verify max-diff-lines and max-diff-files triggers exit 0 and warning."""
        mock_get_meta.return_value = {"number": 1, "title": "A PR"}
        # Exceeds max-diff-lines
        mock_get_diff.return_value = "diff --git a/file.txt b/file.txt\n" + "+line\n" * 2001
        
        args = ["--pr-number", "1", "--max-diff-lines", "2000"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(0)
        warning_msg = "".join(call[0][0] for call in mock_stderr.write.call_args_list)
        self.assertIn("exceeds max-diff-lines", warning_msg)

        # Exceeds max-diff-files
        mock_stderr.reset_mock()
        mock_exit.reset_mock()
        mock_get_diff.return_value = "".join(f"diff --git a/file{i}.txt b/file{i}.txt\n" for i in range(51))
        args = ["--pr-number", "1", "--max-diff-files", "50"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(0)
        warning_msg2 = "".join(call[0][0] for call in mock_stderr.write.call_args_list)
        self.assertIn("exceeds max-diff-files", warning_msg2)

    @patch("sys.exit")
    @patch("run_antigravity.get_pr_diff")
    @patch("run_antigravity.get_pr_metadata")
    def test_fail_on_error_false(self, mock_get_meta, mock_get_diff, mock_exit):
        mock_exit.side_effect = SystemExit
        """Verify fail-on-error=false exits with 0 on metadata/diff failure."""
        mock_get_meta.side_effect = Exception("Meta failed")
        args = ["--pr-number", "1"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(0)

        mock_get_meta.side_effect = None
        mock_get_meta.return_value = {"number": 1, "title": "A PR"}
        mock_get_diff.side_effect = Exception("Diff failed")
        args = ["--pr-number", "1"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(0)
        
        mock_get_diff.side_effect = None
        mock_get_diff.return_value = ""
        args = ["--pr-number", "1"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(0)

    @patch("sys.exit")
    @patch("run_antigravity.get_pr_diff")
    @patch("run_antigravity.get_pr_metadata")
    def test_fail_on_error_true(self, mock_get_meta, mock_get_diff, mock_exit):
        mock_exit.side_effect = SystemExit
        """Verify fail-on-error=true exits with 1 on metadata/diff failure."""
        mock_get_meta.side_effect = Exception("Meta failed")
        args = ["--pr-number", "1", "--fail-on-error"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(1)

        mock_get_meta.side_effect = None
        mock_get_meta.return_value = {"number": 1, "title": "A PR"}
        mock_get_diff.side_effect = Exception("Diff failed")
        args = ["--pr-number", "1", "--fail-on-error"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(1)
        
        mock_get_diff.side_effect = None
        mock_get_diff.return_value = ""
        args = ["--pr-number", "1", "--fail-on-error"]
        with patch('sys.argv', ['run_antigravity.py'] + args):
            try:
                run_antigravity.main()
            except SystemExit:
                pass
        mock_exit.assert_called_with(1)

    def test_parse_diff_valid_lines(self):
        sample_diff = (
            "diff --git a/src/main.py b/src/main.py\n"
            "--- a/src/main.py\n"
            "+++ b/src/main.py\n"
            "@@ -10,3 +12,4 @@\n"
            " context\n"
            "+added line 1\n"
            "+added line 2\n"
            " context\n"
            "diff --git a/utils/helper.py b/utils/helper.py\n"
            "--- a/utils/helper.py\n"
            "+++ b/utils/helper.py\n"
            "@@ -5 +5 @@\n"
            "+changed line\n"
        )
        valid_lines = run_antigravity.parse_diff_valid_lines(sample_diff)
        self.assertIn("src/main.py", valid_lines)
        self.assertEqual(valid_lines["src/main.py"], {12, 13, 14, 15})
        self.assertIn("utils/helper.py", valid_lines)
        self.assertEqual(valid_lines["utils/helper.py"], {5})

    def test_validate_inline_comments(self):
        valid_lines = {
            "src/main.py": {12, 13, 14, 15},
            "utils/helper.py": {5},
        }
        comments = [
            {"path": "src/main.py", "line": 13, "body": "In-diff finding 1"},
            {"path": "src/main.py", "start_line": 12, "line": 14, "body": "In-diff range finding"},
            {"path": "src/main.py", "line": 99, "body": "Off-diff line 99"},
            {"path": "other/file.py", "line": 5, "body": "Off-diff file"},
        ]
        valid_comments, invalid_comments = run_antigravity.validate_inline_comments(comments, valid_lines)
        self.assertEqual(len(valid_comments), 2)
        self.assertEqual(valid_comments[0]["path"], "src/main.py")
        self.assertEqual(valid_comments[0]["line"], 13)
        self.assertEqual(valid_comments[1]["start_line"], 12)
        self.assertEqual(len(invalid_comments), 2)
        self.assertEqual(invalid_comments[0]["line"], 99)
        self.assertEqual(invalid_comments[1]["path"], "other/file.py")

        # Empty valid_lines (e.g. unparseable diff or binary-only diff) treats all comments as off-diff
        empty_valid, empty_invalid = run_antigravity.validate_inline_comments(comments, {})
        self.assertEqual(len(empty_valid), 0)
        self.assertEqual(len(empty_invalid), 4)

    def test_normalize_diff_path(self):
        self.assertEqual(run_antigravity.normalize_diff_path("a/src/main.py"), "src/main.py")
        self.assertEqual(run_antigravity.normalize_diff_path('"b/src/my file.py"'), "src/my file.py")
        self.assertEqual(run_antigravity.normalize_diff_path("./path\\to\\file.py"), "path/to/file.py")

    def test_parse_diff_valid_lines_quoted_and_reset(self):
        quoted_diff = (
            'diff --git "a/path/with space.py" "b/path/with space.py"\n'
            '--- "a/path/with space.py"\n'
            '+++ "b/path/with space.py"\n'
            '@@ -1,2 +1,3 @@\n'
            '+new line\n'
            'diff --git a/other.py b/other.py\n'
            '--- a/other.py\n'
            '+++ b/other.py\n'
            '@@ -10 +10 @@\n'
            '+changed\n'
        )
        valid_lines = run_antigravity.parse_diff_valid_lines(quoted_diff)
        self.assertIn("path/with space.py", valid_lines)
        self.assertEqual(valid_lines["path/with space.py"], {1, 2, 3})
        self.assertIn("other.py", valid_lines)
        self.assertEqual(valid_lines["other.py"], {10})


if __name__ == "__main__":
    unittest.main()
