import assert from 'node:assert';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// markdownlint reads a tracked file whose name git would quote without `-z`
// (gha#2913). Needs `npm ci` in lint-markdown.
const script = join(dirname(fileURLToPath(import.meta.url)), '..', 'run_markdownlint.mjs');
const repoDir = mkdtempSync(join(tmpdir(), 'run-markdownlint-'));
try {
  const names = ['plain.md', 'my notes.md', '\u00e9t\u00e9.md', 'a "quoted".md'];
  for (const name of names) {
    writeFileSync(join(repoDir, name), '# Title\n\n\n\nText.\n'); // breaks MD012 on line 4
  }
  execFileSync('git', ['init', '-q'], { cwd: repoDir });
  execFileSync('git', ['add', '-A'], { cwd: repoDir });

  const result = spawnSync('node', [script], { cwd: repoDir, encoding: 'utf8' });
  const report = result.stdout + result.stderr;
  assert.strictEqual(result.status, 1, report);
  for (const name of names) assert.ok(report.includes(`\n${name}:4 `), `No finding in ${name}:\n${report}`);
} finally {
  rmSync(repoDir, { recursive: true, force: true });
}

console.log('✓ All run_markdownlint file-name tests passed!');
