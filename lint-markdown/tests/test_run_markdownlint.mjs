// check-one-function-per-file: allow-multiple
import assert from 'node:assert';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// The markdownlint step reads each tracked file, whatever its name (gha#2913,
// gha#2916), and still leaves out what the caller's settings leave out.
// Needs `npm ci` in lint-markdown.
const script = join(dirname(fileURLToPath(import.meta.url)), '..', 'run_markdownlint.mjs');
const BAD = '# Title\n\n\n\nText.\n'; // breaks MD012 on line 4

// Run the step in a new repository that tracks `names`, with `other` files
// beside them; return its exit status, its report, and the names it reports.
function lint(names, { other = {}, untracked = [], env = {} } = {}) {
  const repo = mkdtempSync(join(tmpdir(), 'run-markdownlint-'));
  const write = (name, text) => {
    mkdirSync(dirname(join(repo, name)), { recursive: true });
    writeFileSync(join(repo, name), text);
  };
  try {
    for (const name of names) write(name, BAD);
    for (const [name, text] of Object.entries(other)) write(name, text);
    execFileSync('git', ['init', '-q'], { cwd: repo });
    execFileSync('git', ['add', '-A', '-f'], { cwd: repo });
    for (const name of untracked) write(name, BAD);
    const result = spawnSync('node', [script], { cwd: repo, encoding: 'utf8', env: { ...process.env, ...env } });
    const report = result.stdout + result.stderr;
    const flagged = [...report.matchAll(/^(.*):4 .*MD012/gm)].map((match) => match[1]);
    return { status: result.status, report, flagged: flagged.sort() };
  } finally {
    rmSync(repo, { recursive: true, force: true });
  }
}

const NAMES = [
  'plain.md', 'my notes.md', '\u00e9t\u00e9.md', 'a "quoted".md', // git quotes some of these (gha#2913)
  'notes (1).md', 'brace{a,b}.md', 'range{1..3}.md', 'd[1].md', 'e[!x].md', 'star*.md', 'why?.md', 'plus+(a).md',
  'at@(a).md', 'bang!(a).md', 'pipe|.md', 'cash$^.md', "it's, 100%.md", '-dash.md', '~tilde.md',
  '#hash.md', '!bang.md', ':colon.md', '#h (1).md', '!b{a}.md', 'sub #1/(x)/[y]/{z}.md',
];

// Every name is read, together and one by one.
const all = lint(NAMES);
assert.strictEqual(all.status, 1, all.report);
assert.deepStrictEqual(all.flagged, [...NAMES].sort(), all.report);
for (const name of NAMES) {
  const one = lint([name]);
  assert.deepStrictEqual(one.flagged, [name], one.report);
}

// Each special character, at the start of a name, inside it, and in a directory,
// alone and beside others that make the whole argument a pattern. Each file has
// untracked neighbors, which its glob must not match.
const special = [...'!"#$%&\'()*+,-:;<=>?@[]^_`{|}~'];
const names = special.flatMap((character, index) => [
  `${index}/${character}b.md`, `${index}/a${character}.md`, `${index}/c${character}${character}/d.md`,
  `${index}/${character}e (1){x}.md`, `${index}/f ${character} g(h|i)/j[1].md`,
]);
// Each pair, since one character can change what the one before it means:
// `C[#]+.md` matches `C##.md` and not `C#+.md`.
names.push(...special.flatMap((first, index) => special.map((second) => `pairs${index}/a${first}${second}b.md`)));
// The step refuses a name that GitHub could run as a command (gha#2918).
const tracked = names.filter((name) => !name.includes('::'));
assert.strictEqual(tracked.length, names.length - 2);
const refused = lint(['a.md', '::warning::x.md']);
assert.strictEqual(refused.status, 1, refused.report);
assert.ok(refused.report.includes('::error file=%3A%3Awarning%3A%3Ax.md::Rename this file'), refused.report);
const untracked = tracked.flatMap((name) => [
  name.replace(/[^/]*\.md$/, 'neighbor.md'), name.replace(/[^\w/.]/g, 'x'), name.replace(/[^\w/.]/g, ''),
  name.replace(/([^\w/.])[^\w/.]/g, '$1$1'), name.replace(/([^\w/.])[^\w/.]/g, '$1'),
]);
const exact = lint(tracked, { untracked: untracked.filter((name) => !tracked.includes(name)) });
assert.deepStrictEqual(exact.flagged, [...tracked].sort(), exact.report);

// What a caller's settings leave out stays out, for each kind of name.
const config = (settings) => ({ '.markdownlint-cli2.jsonc': JSON.stringify(settings) });
for (const base of ['x.md', 'x (1).md', 'x{1}.md', '#x.md', '!x.md', ':x.md', 'x[1].md']) {
  const kept = [base, 'a.md'].sort();
  const vendored = [`vendor/${base}`, ...kept];
  for (const [label, names, other, env = {}] of [
    ['ignores', vendored, config({ ignores: ['vendor'] })],
    ['ignores, pattern', vendored, config({ ignores: ['vendor/**'] })],
    [
      'ignores, nested settings', ['docs/vendor/v.md', `docs/vendor/${base}`, ...kept],
      { ...config({ ignores: ['docs/vendor'] }), 'docs/.markdownlint.jsonc': '{ "MD013": false }' },
    ],
    ['negated globs', vendored, config({ globs: ['!vendor'] })],
    ['gitignore', vendored, { ...config({ gitignore: true }), '.gitignore': 'vendor/\n' }],
    ['paths-ignore', vendored, {}, { MARKDOWNLINT_PATHS_IGNORE: 'vendor/**' }],
  ]) {
    const run = lint(names, { other, env });
    assert.deepStrictEqual(run.flagged, kept, `${label}, ${base}:\n${run.report}`);
  }
}

// The settings can also be in the file that `config-file` names, or in a nested one.
for (const [other, env] of [
  [{ 'own.markdownlint-cli2.jsonc': '{ "ignores": ["vendor"] }' }, { MARKDOWNLINT_CONFIG_FILE: 'own.markdownlint-cli2.jsonc' }],
  [{ 'vendor/.markdownlint-cli2.jsonc': '{ "ignores": ["*.md"] }' }, {}],
]) {
  const run = lint(['x (1).md', 'vendor/x (1).md'], { other, env });
  assert.deepStrictEqual(run.flagged, ['x (1).md'], run.report);
}

// Settings can also leave out one file by its name, or files by a pattern.
for (const [name, ignored] of [['x (1).md', 'x \\(1\\).md'], ['#x.md', '#x.md'], [':x.md', ':x.md'], ['!x.md', '*x.md']]) {
  const run = lint([name, 'a.md'], { other: config({ ignores: [ignored] }) });
  assert.deepStrictEqual(run.flagged, ['a.md'], `${name}:\n${run.report}`);
}

// markdownlint-cli2 cannot read a file with a backslash in its name, so the step says so.
// It must not lint the file that the name would match as a glob.
const backslash = lint(['back\\slash.md', 'b\\+c.md', 'a.md'], { untracked: ['back/slash.md', 'b+c.md'] });
assert.deepStrictEqual(backslash.flagged, ['a.md'], backslash.report);
assert.ok(backslash.report.includes('cannot read a name with a backslash: back\\slash.md\n'), backslash.report);
assert.ok(!all.report.includes('Not linted'), all.report);
assert.strictEqual(lint(['back\\slash.md']).status, 0);

console.log('✓ All run_markdownlint file-name tests passed!');
