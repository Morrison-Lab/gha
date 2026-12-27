#!/usr/bin/env node
// Posts or updates one comment on the pull request with the report that
// check_pdf_margins.py wrote: its body, and whether there is nothing to say.
//
// Usage: node post_comment.mjs <report.json> <pr-number>
// Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL.
import { readFile } from 'node:fs/promises';
import { upsertStickyComment } from '../check-common/sticky_comment.mjs';

const [reportPath, prNumber] = process.argv.slice(2);

readFile(reportPath, 'utf8')
  .then((text) => {
    const { marker, quiet, body } = JSON.parse(text);
    return upsertStickyComment({
      prNumber, marker, quiet, render: () => body, label: 'check-pdf-margins',
    });
  })
  .catch((err) => {
    console.log(`::error::check-pdf-margins could not comment: ${err.message}`);
    process.exitCode = 1;
  });
