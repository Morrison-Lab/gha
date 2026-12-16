#!/usr/bin/env node
// Posts or updates one comment on the pull request with the slides
// check_slide_overflow.mjs reported. A workflow_run job's annotations land
// on the default branch, not the pull request, so the comment is how the
// author sees them. With no findings, an earlier comment is edited to say so,
// and no new comment is posted.
//
// Usage: node post_comment.mjs <report.json> <pr-number>
// Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL, PREVIEW_URL (optional:
// the deployed preview's root, so each slide links to itself).
import { readFile } from 'node:fs/promises';
import { escapeCell } from './escape_cell.mjs';

const MARKER = '<!-- check-slide-overflow -->';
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

function render(findings) {
  const base = (process.env.PREVIEW_URL || '').replace(/\/$/, '');
  if (findings.length === 0) {
    return `${MARKER}\n**Slide overflow:** every slide this pull request changed fits on one screen now.\n`;
  }
  const lines = [
    MARKER,
    `**Slide overflow:** ${findings.length} slide(s) run past the bottom of the screen ` +
      'that did not before, or got taller ' +
      '([psw: fit each slide on one screen](https://morrison-lab.github.io/psw/chapters/teaching.html#structure-slides-for-the-reader)).',
    'Put a `{{< slidebreak >}}` between two blocks of each slide, or split its tallest box.',
    '',
    '| Slide | Height | Was | Tallest block |',
    '| --- | --- | --- | --- |',
  ];
  for (const f of findings) {
    const anchor = `#/${f.h}${f.v ? `/${f.v}` : ''}`;
    const label = `${f.deck}${anchor}${f.title ? ` (${escapeCell(f.title)})` : ''}`;
    const cell = base ? `[${label}](${base}/${f.deck}${anchor})` : `\`${label}\``;
    const was = f.previousHeight === null ? 'new' : `${f.previousHeight}px`;
    lines.push(`| ${cell} | ${f.height}px of ${f.limit}px | ${was} | \`${f.tallestBlock}\` (${f.tallest}px) |`);
  }
  lines.push('', '---', '_Posted by the `check-slide-overflow` workflow ([Morrison-Lab/gha](https://github.com/Morrison-Lab/gha))._');
  return `${lines.join('\n')}\n`;
}

async function main() {
  if (!/^\d+$/.test(prNumber ?? '')) throw new Error(`PR number must be digits, got '${prNumber}'`);
  const { findings } = JSON.parse(await readFile(reportPath, 'utf8'));
  const existing = await findComment();
  if (findings.length === 0 && !existing) {
    console.log('check-slide-overflow: nothing to report and no earlier comment.');
    return;
  }
  const body = render(findings);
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
