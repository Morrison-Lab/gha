// Tests of how dependency-graph.js arranges a graph, with no browser (gha#2355): the rows of the
// layered layout (layers), the rings (ringTiers), the groups (hierarchy), and the order of the
// sites (prerequisitesFirst), and the divs that the Show menu keeps (focusKeys).
//
// Run: node --test build-dependency-graph/tests/test_layouts.mjs
//
// The script is one closure that shows nothing to the page.  The test adds a line at its end that
// hands the functions out, so the published script stays as it is.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const NAMES = ['layers', 'ringTiers', 'hierarchy', 'prerequisitesFirst', 'namedGroups', 'focusKeys'];
const SCRIPT = readFileSync(new URL('../dependency-graph.js', import.meta.url), 'utf8');
const END = /\}\)\(\);\s*$/;
assert.match(SCRIPT, END, 'dependency-graph.js no longer ends its closure as this test expects');

const context = vm.createContext({
  document: { currentScript: null, getElementById: () => null },
  URL,
  location: { pathname: '/chapters/index.html', href: 'https://example.org/chapters/index.html' },
  fetch: () => new Promise(() => {}),
});
vm.runInContext(SCRIPT.replace(END, `globalThis.layouts = { ${NAMES.join(', ')} };\n})();`), context);

// Values made in the context have its own Array and Object, which deepEqual tells apart.
const run = (name, ...args) => JSON.parse(JSON.stringify(context.layouts[name](...args)));

// Nodes from ids such as 'fx/one#a'.
const nodesOf = (ids) => Object.fromEntries(ids.map((id) => {
  const [site, page, div] = id.split(/[/#]/);
  return [id, { id, site, page, div }];
}));
const rows = (keys, uses) => run('layers', keys, nodesOf(keys), uses).map((row) => row.map((n) => n.id));

const [A, B, C, D] = ['fx/one#a', 'fx/one#b', 'fx/two#c', 'fx/two#d'];

test('layers: a div sits one row below the lowest div it uses', () => {
  // D uses A directly and through B and C.
  assert.deepEqual(rows([D, C, B, A], { [B]: [A], [C]: [B], [D]: [A, C] }), [[A], [B], [C], [D]]);
});

test('layers: divs of one row are sorted, and a div with no links is on the first row', () => {
  assert.deepEqual(rows([D, C, B, A], { [C]: [A] }), [[A, B, D], [C]]);
});

test('layers: a div outside the drawn set does not push its user down', () => {
  assert.deepEqual(rows([B, C, D], { [B]: [A], [C]: [B] }), [[B, D], [C]]);
});

test('layers: a cycle is cut where it is first entered, and keeps every div', () => {
  assert.deepEqual(rows([A, B, C], { [A]: [B], [B]: [A], [C]: [B] }), [[B], [A, C]]);
});

const group = (title, ...keys) => ({ title, leaves: [{ id: title, title, keys }] });
// An edge is [used, user].
const rings = (groups, edges) => run('ringTiers', groups, edges).map((ring) => ring.map((g) => g.title));

test('ringTiers: a group sits outside every group it uses', () => {
  const groups = [group('late', 'c'), group('mid', 'b'), group('early', 'a')];
  assert.deepEqual(rings(groups, [['a', 'b'], ['b', 'c'], ['a', 'c']]), [['early'], ['mid'], ['late']]);
});

test('ringTiers: groups that use each other share a ring, inside the groups that use them', () => {
  const groups = [group('base', 'a'), group('p', 'b', 'b2'), group('q', 'c'), group('top', 'd')];
  const edges = [['a', 'b'], ['b', 'c'], ['c', 'b2'], ['c', 'd']];
  assert.deepEqual(rings(groups, edges), [['base'], ['p', 'q'], ['top']]);
});

test('ringTiers: groups of one ring keep their order, and links inside a group do not count', () => {
  const groups = [group('z', 'a', 'a2'), group('y', 'b'), group('x', 'c')];
  assert.deepEqual(rings(groups, [['a', 'a2'], ['b', 'c']]), [['z', 'y'], ['x']]);
});

test('ringTiers: an edge to a div that is not drawn is left out', () => {
  assert.deepEqual(rings([group('one', 'a')], [['gone', 'a'], ['a', 'gone']]), [['one']]);
});

const KEYS = ['other/page#e', 'fx/two#c', 'fx/one#a', 'fx/one#b', 'fx/extra#d'];
const GRAPH = {
  site: 'fx',
  pages: '',
  modules: [
    { title: 'First', pages: [{ page: 'one', title: 'Page one' }, { page: 'unused', title: 'Unused' }] },
    { title: 'Second', pages: [{ page: 'two', title: 'Page two' }] },
    { title: 'Empty', pages: [{ page: 'none', title: 'None' }] },
  ],
};
const groups = (mode, more) => run('hierarchy', mode, KEYS, nodesOf(KEYS), { ...GRAPH, ...more })
  .map((band) => [band.title, band.leaves.map((leaf) => [leaf.title, leaf.keys])]);

test('hierarchy: modules hold their pages in order, and unlisted pages come last', () => {
  assert.deepEqual(groups('module'), [
    ['First', [['Page one', ['fx/one#a', 'fx/one#b']]]],
    ['Second', [['Page two', ['fx/two#c']]]],
    ['Other pages', [['extra', ['fx/extra#d']], ['page', ['other/page#e']]]],
  ]);
});

test('hierarchy: by page, one band holds the same pages in the same order', () => {
  const pages = groups('module').flatMap(([, leaves]) => leaves);
  assert.deepEqual(groups('page'), [['All pages', pages]]);
});

test('hierarchy: by site, sites follow siteOrder and a site with no div is left out', () => {
  const fx = ['fx', [['fx', KEYS.slice(1)]]];
  const other = ['other', [['other', ['other/page#e']]]];
  assert.deepEqual(groups('repo'), [other, fx]);
  assert.deepEqual(groups('repo', { siteOrder: ['fx', 'absent', 'other'] }), [fx, other]);
});

test('hierarchy: with no grouping, one group holds every div', () => {
  assert.deepEqual(groups('none'), [['', [['', KEYS]]]]);
});

test('every grouping holds each div exactly once', () => {
  for (const mode of ['module', 'page', 'repo', 'none']) {
    const drawn = groups(mode).flatMap(([, leaves]) => leaves.flatMap(([, keys]) => keys));
    assert.deepEqual(drawn.sort(), [...KEYS].sort(), mode);
  }
});

test('prerequisitesFirst: a site follows the sites it uses, also when two use each other', () => {
  const ids = ['x/p#a', 'y/p#b', 'z/p#c'];
  const order = (edges) => run('prerequisitesFirst', ['x', 'y', 'z'], nodesOf(ids), edges);
  // Here an edge is [user, used], as in dependency-graph.json.
  assert.deepEqual(order([['x/p#a', 'z/p#c'], ['z/p#c', 'y/p#b']]), ['y', 'z', 'x']);
  assert.deepEqual(order([]), ['x', 'y', 'z']);
  assert.deepEqual(order([['x/p#a', 'y/p#b'], ['y/p#b', 'x/p#a'], ['x/p#a', 'z/p#c']]), ['z', 'x', 'y']);
  // With no site free of the others, the one that still needs the fewest goes first.
  const cycles = [['x/p#a', 'y/p#b'], ['x/p#a', 'z/p#c'], ['y/p#b', 'x/p#a'], ['z/p#c', 'x/p#a']];
  assert.deepEqual(order(cycles), ['y', 'x', 'z']);
});

test('focusKeys: a site keeps its own divs and what they use, also through a chain', () => {
  // x uses y, y uses z, and w uses x.
  const [W, X, Y, Z] = ['w/p#w', 'x/p#x', 'y/p#y', 'z/p#z'];
  const keys = [W, X, Y, Z], uses = { [W]: [X], [X]: [Y], [Y]: [Z, 'gone/p#g'] };
  assert.deepEqual(run('focusKeys', 'x', keys, nodesOf(keys), uses), [X, Y, Z]);
  assert.deepEqual(run('focusKeys', 'z', keys, nodesOf(keys), uses), [Z]);
  // A cycle ends.
  assert.deepEqual(run('focusKeys', 'z', keys, nodesOf(keys), { ...uses, [Z]: [Y] }), [Y, Z]);
});

test('focusKeys: with no div from the site itself, nothing is kept apart', () => {
  const [X, Y] = ['x/p#x', 'y/p#y'];
  const nodes = nodesOf([X, Y]);
  assert.equal(run('focusKeys', 'absent', [X, Y], nodes, {}), null);
  assert.equal(run('focusKeys', null, [X, Y], nodes, {}), null);
  // x's own graph did not load, and y's graph links to one of its divs.
  nodes[X].external = true;
  assert.equal(run('focusKeys', 'x', [X, Y], nodes, { [Y]: [X] }), null);
});

test('namedGroups: a graph with a groupNoun names its sections by it, and one without keeps "module"', () => {
  const caption = 'Each wedge is a module. Module and page.';
  assert.equal(context.layouts.namedGroups(caption, { groupNoun: 'chapter' }), 'Each wedge is a chapter. Chapter and page.');
  assert.equal(context.layouts.namedGroups(caption, {}), caption);
  // Only the whole word changes, so "modules" in a key name or "submodule" stays.
  assert.equal(context.layouts.namedGroups('submodules', { groupNoun: 'chapter' }), 'submodules');
});
