#!/usr/bin/env node
// Posts or updates one comment on the pull request with the slides
// check_slide_overflow.mjs reported. Decks that could not be measured, or had
// no baseline to compare against, are listed too, so a run that checked less
// never reads as an all-clear.
//
// Usage: node post_comment.mjs <report.json> <pr-number>
// Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL, PREVIEW_URL (optional:
// the deployed preview's root, so each slide links to itself).
import { readFile } from 'node:fs/promises';
import { upsertStickyComment } from '../check-common/sticky_comment.mjs';
import { MARKER, renderComment } from './render_comment.mjs';

const [reportPath, prNumber] = process.argv.slice(2);

readFile(reportPath, 'utf8')
  .then((text) => {
    const report = JSON.parse(text);
    const quiet = (report.findings ?? []).length === 0 && (report.errors ?? []).length === 0
      && (report.partial ?? []).length === 0 && (report.skipped ?? []).length === 0;
    return upsertStickyComment({
      prNumber,
      marker: MARKER,
      quiet,
      render: () => renderComment(report, process.env.PREVIEW_URL || ''),
      label: 'check-slide-overflow',
    });
  })
  .catch((err) => {
    console.log(`::error::check-slide-overflow could not comment: ${err.message}`);
    process.exitCode = 1;
  });
