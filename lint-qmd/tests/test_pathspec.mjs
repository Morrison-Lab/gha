import assert from 'node:assert';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { compileIgnores, trackedFiles } from '../_pathspec.mjs';

// trackedFiles returns each name as it is on disk, also one that git would
// quote without `-z` (gha#2913), and still applies the ignore patterns.
const repoDir = mkdtempSync(join(tmpdir(), 'lint-qmd-pathspec-'));
const startDir = process.cwd();
try {
  const names = ['plain.qmd', 'my notes.qmd', '\u00e9t\u00e9.qmd', 'a "quoted"\tb\\c.qmd'];
  for (const name of [...names, 'skipped.qmd', 'other.md']) writeFileSync(join(repoDir, name), 'Text.\n');
  execFileSync('git', ['init', '-q'], { cwd: repoDir });
  execFileSync('git', ['add', '-A'], { cwd: repoDir });
  process.chdir(repoDir);
  assert.deepStrictEqual(
    trackedFiles(['*.qmd'], compileIgnores(['skipped.qmd'])).sort(),
    [...names].sort()
  );
} finally {
  process.chdir(startDir);
  rmSync(repoDir, { recursive: true, force: true });
}

console.log('✓ All lint-qmd _pathspec tests passed!');
