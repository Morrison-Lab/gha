#!/usr/bin/env node
// Posts or updates one comment on the pull request with the slides
// check_slide_overflow.mjs reported. A workflow_run job's annotations land
// on the default branch, not the pull request, so the comment is how the
// author sees them. Decks that could not be measured, or had no baseline to
// compare against, are listed too, so a run that checked less never reads as
// an all-clear. With nothing to report, an earlier comment is edited to say
// so, and no new comment is posted.
//
// Usage: node post_comment.mjs <report.json> <pr-number>
// Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL, PREVIEW_URL (optional:
// the deployed preview's root, so each slide links to itself).
import { readFile } from 'node:fs/promises';
import { MARKER, renderComment } from './render_comment.mjs';

const [reportPath, prNumber] = process.argv.slice(2);
const api = process.env.GITHUB_API_URL || 'https://api.github.com';
const repo = process.env.GITHUB_REPOSITORY;
const headers = {
  Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
  Accept: 'application/vnd.github+json',
  'X-GitHub-Api-Version': '2022-11-28',
};

async function request(method, path, body) {
  const res = await fetch(`${api}${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) throw new Error(`${method} ${path}: HTTP ${res.status} ${await res.text()}`);
  return res.status === 204 ? null : res.json();
}

async function findComment() {
  for (let page = 1; ; page++) {
    const batch = await request('GET', `/repos/${repo}/issues/${prNumber}/comments?per_page=100&page=${page}`);
    const hit = batch.find((c) => c.body?.includes(MARKER));
    if (hit) return hit;
    if (batch.length < 100) return null;
  }
}

async function main() {
  if (!/^\d+$/.test(prNumber ?? '')) throw new Error(`PR number must be digits, got '${prNumber}'`);
  const report = JSON.parse(await readFile(reportPath, 'utf8'));
  const quiet = (report.findings ?? []).length === 0 && (report.errors ?? []).length === 0
    && (report.skipped ?? []).length === 0;
  const existing = await findComment();
  if (quiet && !existing) {
    console.log('check-slide-overflow: nothing to report and no earlier comment.');
    return;
  }
  const body = renderComment(report, process.env.PREVIEW_URL || '');
  if (existing) {
    await request('PATCH', `/repos/${repo}/issues/comments/${existing.id}`, { body });
    console.log(`check-slide-overflow: updated comment ${existing.html_url}`);
  } else {
    const made = await request('POST', `/repos/${repo}/issues/${prNumber}/comments`, { body });
    console.log(`check-slide-overflow: posted comment ${made.html_url}`);
  }
}

main().catch((err) => {
  console.log(`::error::check-slide-overflow could not comment: ${err.message}`);
  process.exitCode = 1;
});
