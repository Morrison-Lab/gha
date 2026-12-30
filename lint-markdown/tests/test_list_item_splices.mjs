import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, unlinkSync, mkdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import assert from 'node:assert';

const testDir = join(process.cwd(), 'lint-markdown', 'tests', 'temp_fixture');
const repoDir = mkdtempSync(join(tmpdir(), 'list-item-splices-'));

try {
  mkdirSync(testDir, { recursive: true });

  // 1. Positive control: splice fixture (list item spliced onto paragraph continuation line)
  const spliceFile = join(testDir, 'splice.md');
  const spliceContent = `# Fixture

## Bug fixes

An entry whose text wraps onto a continuation line, ending with a
reference to \`data-raw/precompute-true-effects-chunk.R\` (#429).
* The \`docs\` workflow's "Build site" step no longer times out intermittently.

* A normally separated item, for contrast.
`;
  writeFileSync(spliceFile, spliceContent);

  // Run check_list_item_splices.mjs with base-ref='all'
  const scriptPath = join(process.cwd(), 'lint-markdown', 'check_list_item_splices.mjs');

  let failed = false;
  let stdout = '';
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: spliceFile, LIST_ITEM_SPLICE_BASE_REF: 'all' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }

  assert.strictEqual(failed, true, 'Expected check_list_item_splices.mjs to fail on splice.md');
  assert.match(stdout, /Found 1 list-item merge splice/);
  assert.match(stdout, /splice\.md,line=7/);

  // Positive control 2: single-line paragraph splice
  const singleLineSpliceFile = join(testDir, 'single_line_splice.md');
  const singleLineSpliceContent = `# Single Line Splice

Introductory paragraph line directly preceding a list item.
* Spliced bullet item.
`;
  writeFileSync(singleLineSpliceFile, singleLineSpliceContent);

  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: singleLineSpliceFile, LIST_ITEM_SPLICE_BASE_REF: 'all' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }
  assert.strictEqual(failed, true, 'Expected check_list_item_splices.mjs to fail on single_line_splice.md');
  assert.match(stdout, /Found 1 list-item merge splice/);
  assert.match(stdout, /single_line_splice\.md,line=4/);

  // A list in YAML front matter is no splice; one in the body below it still is,
  // and so is one after a leading `---` that opens no front matter block.
  const runAll = (name, content) => {
    const file = join(testDir, name);
    writeFileSync(file, content);
    try {
      return execFileSync('node', [scriptPath], {
        env: { ...process.env, MARKDOWNLINT_GLOBS: file, LIST_ITEM_SPLICE_BASE_REF: 'all' },
        encoding: 'utf8',
      });
    } catch (err) {
      return err.stdout || '';
    }
  };
  const frontMatter = '---\nname: x\nallowed-tools:\n  - Bash\n---\n\n';
  assert.match(runAll('front_matter.md', `${frontMatter}Prose.\n`), /No list-item merge splices found/);
  assert.match(runAll('front_matter_splice.md', `${frontMatter}Prose.\n- Item.\n`), /splice\.md,line=8/);
  // A front matter list is no list that the body's prose continues.
  assert.match(
    runAll('dots_then_splice.md', '---\ntags:\n  - x\n...\nProse.\n- Item.\n'),
    /splice\.md,line=6/
  );
  assert.match(runAll('two_rules_splice.md', '---\n\nProse.\n- Item.\n\n---\n'), /splice\.md,line=4/);
  assert.match(runAll('unclosed_splice.md', '---\nProse.\n- Item.\n'), /splice\.md,line=3/);
  assert.match(runAll('rule_then_splice.md', '---\n\nProse.\n- Item.\n'), /splice\.md,line=4/);

  // Positive control 3: paragraph following spaced thematic break spliced onto list item
  const spacedHrSpliceFile = join(testDir, 'spaced_hr_splice.md');
  const spacedHrSpliceContent = `# Spaced HR Splice

* * *
Paragraph following spaced thematic break.
* Spliced bullet item.
`;
  writeFileSync(spacedHrSpliceFile, spacedHrSpliceContent);

  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: spacedHrSpliceFile, LIST_ITEM_SPLICE_BASE_REF: 'all' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }
  assert.strictEqual(failed, true, 'Expected check_list_item_splices.mjs to fail on spaced_hr_splice.md');
  assert.match(stdout, /Found 1 list-item merge splice/);
  assert.match(stdout, /spaced_hr_splice\.md,line=5/);

  // Positive control 4: unindented paragraph with mid-line tab after blank line spliced onto list item
  const tabSpliceFile = join(testDir, 'tab_splice.md');
  const tabSpliceContent = `* Item A
  wrapped continuation of A.

Not indented paragraph, containing a tab\tcharacter in the middle of this line.
* Item B
`;
  writeFileSync(tabSpliceFile, tabSpliceContent);

  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: tabSpliceFile, LIST_ITEM_SPLICE_BASE_REF: 'all' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }
  assert.strictEqual(failed, true, 'Expected check_list_item_splices.mjs to fail on tab_splice.md');
  assert.match(stdout, /Found 1 list-item merge splice/);
  assert.match(stdout, /tab_splice\.md,line=5/);

  // Test empty base-ref skip
  stdout = execFileSync('node', [scriptPath], {
    env: { ...process.env, MARKDOWNLINT_GLOBS: spliceFile, LIST_ITEM_SPLICE_BASE_REF: '' },
    encoding: 'utf8',
  });
  assert.match(stdout, /Skipping list-item merge splice check/);
  assert.doesNotMatch(stdout, /^::/m, 'an expected skip emits no annotation (gha#2343)');

  // 2. Negative control: clean fixture (including ordinary wrapped lists per #895)
  const cleanFile = join(testDir, 'clean.md');
  const cleanContent = `# Clean Fixture

## Features
* Item directly after heading
* Tight item 1
* Tight item 2
* Tight item 3

* Item with continuation
  line wrapped cleanly

* Separated item

- **A** -- first item with a
  wrapped continuation line.
- **B** -- second item directly after that continuation.
- **C** -- third.

* An entry whose text wraps onto a continuation line, ending with a
  reference to \`data-raw/precompute-true-effects-chunk.R\` (#429).
* The \`docs\` workflow's "Build site" step no longer times out intermittently.

1. First numbered item with a
   wrapped continuation line.
2. Second numbered item directly after that continuation.

\`\`\`bash
# Code block
* Fake item in code block
\`\`\`

~~~bash
# Tilde code block
* Fake item in tilde code block
~~~

> Blockquote
* Item directly after blockquote

| Table |
| --- |
* Item after table

---
* Item after HR

* * *
* Item after spaced HR

* Item A
  continuation line one

  continuation line two, still part of A per indentation
* Item B
`;
  writeFileSync(cleanFile, cleanContent);

  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: cleanFile, LIST_ITEM_SPLICE_BASE_REF: 'all' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }

  assert.strictEqual(failed, false, 'Expected check_list_item_splices.mjs to pass on clean.md');
  assert.match(stdout, /No list-item merge splices found/);

  // Test non-blocking mode: fail=false emits ::warning rather than ::error
  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      env: { ...process.env, MARKDOWNLINT_GLOBS: spliceFile, LIST_ITEM_SPLICE_BASE_REF: 'all', LIST_ITEM_SPLICE_FAIL: 'false' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }
  assert.strictEqual(failed, false, 'Expected check_list_item_splices.mjs to pass when fail=false');
  assert.match(stdout, /::warning file=.*splice\.md,line=7/);
  assert.doesNotMatch(stdout, /::error file=/);

  // Diff scope: git ends the header of a name with a space in a tab (gha#2892)
  // and by default quotes the other names (gha#2913), and the splice an earlier
  // commit holds stays out of scope.
  const names = ['my notes.md', '\u00e9t\u00e9.md', 'a "quoted"\tb\\c\u00e9\x01\u2028.md'];
  const git = (...args) =>
    execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', ...args], { cwd: repoDir }); // phi-allow
  git('init', '-q');
  for (const name of names) writeFileSync(join(repoDir, name), spliceContent);
  git('add', '-A');
  git('commit', '-qm', 'base');
  for (const name of names) {
    writeFileSync(join(repoDir, name), `${spliceContent}\nA new paragraph.\n* A new spliced item.\n`);
  }
  git('commit', '-qam', 'add a splice');
  failed = false;
  try {
    stdout = execFileSync('node', [scriptPath], {
      cwd: repoDir,
      env: { ...process.env, MARKDOWNLINT_GLOBS: '*.md', LIST_ITEM_SPLICE_BASE_REF: 'HEAD~1' },
      encoding: 'utf8',
    });
  } catch (err) {
    failed = true;
    stdout = err.stdout || '';
  }
  assert.strictEqual(failed, true, 'Expected check_list_item_splices.mjs to fail on the unusual file names');
  assert.match(stdout, /Found 3 list-item merge splice/);
  for (const name of names) {
    assert.ok(stdout.includes(`file=${name},line=12::`), `Expected a finding on line 12 of ${JSON.stringify(name)}`);
  }

  // A pull_request run: HEAD merges the PR into the base branch's tip, and the
  // event still names the older commit the PR was opened on (gha#3037).
  const stale = String(git('rev-parse', 'HEAD')).trim();
  const eventPath = join(repoDir, '.git', 'event.json');
  const runMerged = (prText, base = stale, event = true) => {
    git('checkout', '-q', '-B', 'pr', stale);
    writeFileSync(join(repoDir, 'pr.md'), prText);
    git('add', '-A');
    git('commit', '-qm', 'the PR');
    const head = String(git('rev-parse', 'HEAD')).trim();
    git('checkout', '-q', '-B', 'base', stale);
    writeFileSync(join(repoDir, 'base.md'), spliceContent);
    git('add', '-A');
    git('commit', '-qm', 'the base moves on, with a splice of its own');
    git('merge', '-q', '--no-ff', '-m', 'merge ref', 'pr');
    writeFileSync(eventPath, JSON.stringify({ pull_request: { base: { sha: stale }, head: { sha: head } } }));
    try {
      return execFileSync('node', [scriptPath], {
        cwd: repoDir,
        env: {
          ...process.env,
          MARKDOWNLINT_GLOBS: '*.md',
          LIST_ITEM_SPLICE_BASE_REF: base,
          GITHUB_EVENT_PATH: event ? eventPath : '',
        },
        encoding: 'utf8',
      });
    } catch (err) {
      return err.stdout || '';
    }
  };
  assert.match(runMerged('Clean text.\n'), /No list-item merge splices found/, "the base's own splice is not the PR's");
  const ownSplice = runMerged(spliceContent);
  assert.match(ownSplice, /file=pr\.md/, "the PR's own splice is still found");
  assert.doesNotMatch(ownSplice, /file=base\.md/);
  assert.match(runMerged('Clean text.\n', stale, false), /file=base\.md/, 'control: with no event the ref is used as given');
  assert.match(runMerged('Clean text.\n', `${stale}~1`), /file=base\.md/, 'control: another ref is used as given');

  console.log('✓ All list-item merge splice tests passed!');

} finally {
  rmSync(testDir, { recursive: true, force: true });
  rmSync(repoDir, { recursive: true, force: true });
}
