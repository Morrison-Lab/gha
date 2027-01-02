// Browser test of dependency-graph.js on the graph data that each site publishes (gha#3009).
//
// A site's own build does not run the script, so a script that builds but misbehaves on real data
// would pass every site's checks and reach all of them through the shared-file sync.
// This test draws every published graph every way the menus offer.
//
// Run: node --test build-dependency-graph/tests/test_published_graphs.mjs
// It needs playwright or playwright-core on NODE_PATH, a Chromium, and the network.
// DG_BROWSER_CHANNEL=chrome uses the installed Google Chrome.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { after, before, test } from 'node:test';

const require = createRequire(import.meta.url);
const SCRIPT = readFileSync(new URL('../dependency-graph.js', import.meta.url), 'utf8');
const URLS = readFileSync(new URL('../published-graphs.txt', import.meta.url), 'utf8').split('\n').filter(Boolean);

/** A graph as its site publishes it.  Pages can drop a request, so try three times. */
async function download(url, tries = 3) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(30000) });
    assert.equal(response.status, 200, `${url} answered ${response.status}`);
    return await response.json();
  } catch (error) {
    if (tries === 1) throw error;
    await new Promise((resolve) => setTimeout(resolve, 5000));
    return download(url, tries - 1);
  }
}

/** The page of a site with the most divs that use, or are used by, another: the hardest one to draw. */
function busiestPage(graph) {
  const linked = new Set(graph.edges.flat());
  const count = {};
  for (const n of graph.nodes) if (n.site === graph.site && linked.has(n.id)) count[n.page] = (count[n.page] ?? 0) + 1;
  return Object.keys(count).reduce((a, b) => (count[b] > count[a] ? b : a));
}

/** Every key reachable from `start`, by a search written apart from the script's own. */
function reachable(pairs, start) {
  const found = new Set([start]);
  for (let size = 0; size < found.size;) {
    size = found.size;
    for (const [from, to] of pairs) if (found.has(from)) found.add(to);
  }
  found.delete(start);
  return [...found].sort();
}

const graphs = {};
const siteOf = {};
const server = createServer((request, response) => {
  const [, site, file] = new URL(request.url, 'http://localhost').pathname.split('/');
  // Chrome also asks for /favicon.ico.
  if (site !== 'all' && !graphs[site]) return response.writeHead(404).end();
  const send = (type, body) => response.writeHead(200, { 'Content-Type': type }).end(body);
  if (file === 'dependency-graph.js') return send('text/javascript', SCRIPT);
  if (file === 'dependency-graph.json') return send('application/json', JSON.stringify(graphs[site]));
  const page = file.replace(/\.html$/, '');
  const all = Object.keys(graphs).map((s) => `/${s}/dependency-graph.json`).join(',');
  const divs = site === 'all' ? '' : graphs[site].nodes
    .filter((n) => n.site === site && n.page === page).map((n) => `<div id="${n.div}">${n.div}</div>`).join('\n');
  const hosts = site === 'all' ? `<div id="dependency-graph-all" data-json="${all}"></div>` :
    ['site', 'page', 'prereqs'].map((h) => `<div id="dependency-graph-${h}"></div>`).join('') + divs;
  return send('text/html', `<!doctype html><body>${hosts}<script src="dependency-graph.js"></script></body>`);
});

let origin;
let browser;
before(async () => {
  await Promise.all(URLS.map(async (url) => {
    const graph = await download(url);
    graphs[graph.site] = graph;
    siteOf[url] = graph.site;
  }));
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
  let playwright;
  try {
    playwright = require('playwright');
  } catch {
    playwright = require('playwright-core');
  }
  browser = await playwright.chromium.launch({ channel: process.env.DG_BROWSER_CHANNEL || undefined });
});
after(async () => {
  await browser?.close();
  server.close();
});

/** Open `path`, run `body` on it, and fail on any error the script throws. */
async function withPage(path, body) {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  try {
    await page.goto(`${origin}/${path}`);
    assert.equal((await page.request.get(`${origin}/favicon.ico`)).status(), 404);
    await page.locator('.dg-frame .dg-node').first().waitFor();
    await body(page);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
}

/** Numbers a drawing holds that are not numbers, such as the NaN of a division by zero. */
const badNumbers = (page) => page.evaluate(() => [...document.querySelectorAll('svg, svg *')]
  .flatMap((x) => [...x.attributes].filter((a) => ['d', 'x', 'y', 'cx', 'cy', 'r', 'width', 'height', 'viewBox', 'transform'].includes(a.name)))
  .filter((a) => /NaN|Infinity|undefined/.test(a.value)).length);

/** Draw the large tree every way its menus offer: the same `keys` must be there each time. */
async function checkLayouts(page, keys) {
  const expected = [...keys].sort();
  for (const layout of ['radial', 'rings', 'layered']) {
    await page.locator('.dg-frame select').first().selectOption(layout);
    const groups = await page.locator('.dg-frame select').nth(1).locator('option').evaluateAll((all) => all.map((o) => o.value));
    for (const group of groups) {
      await page.locator('.dg-frame select').nth(1).selectOption(group);
      const drawn = await page.locator('.dg-frame .dg-node').evaluateAll((all) => all.map((a) => a.getAttribute('data-k')).sort());
      assert.deepEqual(drawn, expected, `${layout}, grouped by ${group}`);
      assert.equal(await badNumbers(page), 0, `${layout}, grouped by ${group}: a coordinate is not a number`);
    }
  }
}

/** Point at `key` in the large tree, and read which nodes the script outlines. */
const outlinedFrom = (page, key) => page.evaluate((k) => {
  const nodes = [...document.querySelectorAll('.dg-frame .dg-node')];
  nodes.find((a) => a.getAttribute('data-k') === k)
    .dispatchEvent(new PointerEvent('pointerover', { bubbles: true, pointerType: 'mouse' }));
  const list = (c) => nodes.filter((a) => a.classList.contains(c)).map((a) => a.getAttribute('data-k')).sort();
  return { above: list('dg-anc'), below: list('dg-desc') };
}, key);

for (const url of URLS) {
  test(`${url}: every layout, outline and folded graph works`, async () => {
    const site = siteOf[url];
    const graph = graphs[site];
    const own = new Set(graph.nodes.filter((n) => n.site === site && !n.external).map((n) => n.id));
    const edges = graph.edges.filter(([a, b]) => own.has(a) && own.has(b));
    await withPage(`${site}/${busiestPage(graph)}.html`, async (page) => {
      await checkLayouts(page, own);

      const degree = {};
      for (const k of edges.flat()) degree[k] = (degree[k] ?? 0) + 1;
      const hub = Object.keys(degree).reduce((a, b) => (degree[b] > degree[a] ? b : a));
      const users = edges.map(([a, b]) => [b, a]);
      const above = reachable(edges, hub);
      // In a cycle a node is on both sides, and the script shows it as an ancestor.
      const below = reachable(users, hub).filter((k) => !above.includes(k));
      assert.deepEqual(await outlinedFrom(page, hub), { above, below }, `the outline of ${hub}`);
      await page.locator('.dg-frame').getByLabel('Only direct parents and children').check();
      const near = (pairs) => [...new Set(pairs.filter(([a, b]) => a === hub && b !== hub).map(([, b]) => b))].sort();
      assert.deepEqual(await outlinedFrom(page, hub),
        { above: near(edges), below: near(users).filter((k) => !near(edges).includes(k)) }, `the direct outline of ${hub}`);

      const folded = page.locator('details.dependency-graph');
      assert.ok(await folded.count() > 0, 'the page has folded graphs');
      await folded.evaluateAll((all) => all.forEach((d) => { d.open = true; }));
      await page.waitForFunction(() => [...document.querySelectorAll('details.dependency-graph')].every((d) => d.querySelector('svg .dg-node')));
      assert.equal(await badNumbers(page), 0, 'a folded graph: a coordinate is not a number');
    });
  });
}

test('the tree of all the sites together draws every way', async () => {
  const keys = new Set(Object.values(graphs).flatMap((g) => g.nodes.map((n) => n.id)));
  await withPage('all/index.html', (page) => checkLayouts(page, keys));
});
