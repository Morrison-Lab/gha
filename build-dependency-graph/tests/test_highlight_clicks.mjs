// Browser tests of how a node of a dependency tree answers clicks, taps, hovering and the keyboard
// (highlight() in dependency-graph.js, gha#2472), of how a wide graph under a div fits its page,
// and of the Show menu.
//
// Run: node --test build-dependency-graph/tests/test_highlight_clicks.mjs
// It needs playwright or playwright-core on NODE_PATH, and a Chromium.  DG_BROWSER_CHANNEL=chrome
// uses the installed Google Chrome.  A missing browser fails the run instead of skipping it.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { after, before, test } from 'node:test';

const require = createRequire(import.meta.url);
const SCRIPT = readFileSync(new URL('../dependency-graph.js', import.meta.url), 'utf8');

// a <- b <- c, and d apart.  c is on another site whose address is unknown, so it has no link.
const div = (page, id, more) => ({ id: `fx/${page}#${id}`, site: 'fx', page, div: id, kind: 'def', title: id, ...more });
const NODES = [
  div('one', 'def-a'),
  div('one', 'def-b'),
  div('two', 'def-d'),
  { ...div('three', 'def-c'), id: 'other/three#def-c', site: 'other', external: true },
];
const [A, B, D, C] = NODES.map((n) => n.id);
// e uses f and g, and f uses g.
const TRIANGLE = ['def-e', 'def-f', 'def-g'].map((id) => div('one', id));
const [E, F, G] = TRIANGLE.map((n) => n.id);
const TRIANGLE_GRAPH = { site: 'fx', pages: '', nodes: TRIANGLE, edges: [[E, F], [E, G], [F, G]] };
const GRAPH = { site: 'fx', pages: '', nodes: NODES, edges: [[B, A], [C, B]] };

function pageHtml(id, json = 'dependency-graph.json', more = '') {
  return `<!doctype html><meta name="viewport" content="width=device-width"><body>
<div id="${id}" data-json="${json}"${more}></div>
<script src="dependency-graph.js"></script></body>`;
}

// h uses five others, so its graph is four boxes wide.
const USED = ['def-i', 'def-j', 'def-k', 'def-l', 'def-m'].map((id) => div('wide', id));
const H = div('wide', 'def-h');
const WIDE_GRAPH = { site: 'fx', pages: '', nodes: [H, ...USED], edges: USED.map((n) => [H.id, n.id]) };

// A div inside a Quarto callout that has no title, whose body is a flex box, in a 600px column.
const CALLOUT_HTML = `<!doctype html><body><main style="width:600px">
<div class="callout-body" style="display:flex"><div class="callout-body-container">
<div id="def-h" class="theorem definition"><p>A definition.</p></div></div></div></main>
<script src="dependency-graph.js"></script></body>`;

// A real server, not Playwright's request interception: Chrome's own headless mode does not
// intercept the requests of a tab that a Ctrl-click opens.
const server = createServer((request, response) => {
  const path = new URL(request.url, ORIGIN).pathname;
  const [type, body] = {
    '/dependency-graph.js': ['text/javascript', SCRIPT],
    '/dependency-graph.json': ['application/json', JSON.stringify({ ...GRAPH, base: ORIGIN })],
    '/tree.html': ['text/html', pageHtml('dependency-graph-all')],
    '/focus.html': ['text/html', pageHtml('dependency-graph-all', undefined, ' data-focus="fx"')],
    '/triangle.json': ['application/json', JSON.stringify({ ...TRIANGLE_GRAPH, base: ORIGIN })],
    '/triangle.html': ['text/html', pageHtml('dependency-graph-all', 'triangle.json')],
    '/wide/dependency-graph.js': ['text/javascript', SCRIPT],
    '/wide/dependency-graph.json': ['application/json', JSON.stringify({ ...WIDE_GRAPH, base: ORIGIN })],
    '/wide/wide.html': ['text/html', CALLOUT_HTML],
    '/site.html': ['text/html', pageHtml('dependency-graph-site')],
    '/some-lost.html': ['text/html', pageHtml('dependency-graph-all', 'dependency-graph.json,lost/chapters/dependency-graph.json')],
    '/all-lost.html': ['text/html', pageHtml('dependency-graph-all', 'lost/chapters/dependency-graph.json')],
    // Here the script has no graph beside it: the address answers with a web page, as some hosts do.
    '/bare/dependency-graph.js': ['text/javascript', SCRIPT],
    '/bare/site.html': ['text/html', pageHtml('dependency-graph-site')],
    '/bare/plain.html': ['text/html', pageHtml('dependency-graph-page')],
    '/empty/dependency-graph.js': ['text/javascript', SCRIPT],
    '/empty/dependency-graph.json': ['application/json', JSON.stringify({ ...GRAPH, nodes: [], edges: [], base: ORIGIN })],
    '/empty/site.html': ['text/html', pageHtml('dependency-graph-site')],
  }[path] ?? ['text/html', '<p>a page</p>'];
  response.writeHead(path.startsWith('/lost/') ? 404 : 200, { 'Content-Type': type }).end(body);
});

let ORIGIN;
let browser;
before(async () => {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  ORIGIN = `http://127.0.0.1:${server.address().port}/`;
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

/** Open a page with one tree (every node of the fixture, c included) and run `body` on it. */
async function withTree(body, options = {}, path = 'tree.html') {
  const context = await browser.newContext(options);
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(`${ORIGIN}${path}`);
  await page.locator('.dg-node').first().waitFor();
  const dot = (k) => page.locator(`.dg-node[data-k="${k}"] circle`);
  const outlined = () => page.evaluate(() => document.querySelector('.dg-on')?.getAttribute('data-k') ?? null);
  const away = () => page.mouse.move(1, 1);
  try {
    await body({ page, context, dot, outlined, away });
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

/** A point of the drawing that lies on no node. */
async function background(page) {
  const box = await page.locator('.dg-scroll svg').boundingBox();
  return { x: box.x + 3, y: box.y + 3 };
}

test('a click pins the outline, and a second click clears it', () =>
  withTree(async ({ page, dot, outlined, away }) => {
    await dot(B).click();
    assert.equal(page.url(), `${ORIGIN}tree.html`, 'a click must not follow the link');
    await away();
    assert.equal(await outlined(), B);
    const classes = (k) => page.locator(`.dg-node[data-k="${k}"]`).getAttribute('class');
    assert.match(await classes(A), /dg-anc/);
    assert.match(await classes(C), /dg-desc/);
    await page.waitForTimeout(600); // a new click, not the second half of a double-click
    await dot(B).click();
    assert.equal(await outlined(), null, 'the outline goes at once, with the pointer still on the node');
    await away();
    assert.equal(await outlined(), null, 'focus from the click must not keep it on');
    await dot(B).hover();
    assert.equal(await outlined(), B, 'hovering outlines again');
  }));

test('a click on another node moves the pin, even right after the first click', () =>
  withTree(async ({ dot, outlined, away }) => {
    await dot(A).click();
    await dot(D).click();
    await away();
    assert.equal(await outlined(), D);
  }));

test('hovering outlines with no pin, and does not move a pin', () =>
  withTree(async ({ dot, outlined, away }) => {
    await dot(A).hover();
    assert.equal(await outlined(), A);
    await away();
    assert.equal(await outlined(), null);
    await dot(B).click();
    await dot(D).hover();
    assert.equal(await outlined(), B);
  }));

test('a click on the background clears the pin', () =>
  withTree(async ({ page, dot, outlined }) => {
    await dot(B).click();
    const p = await background(page);
    await page.mouse.click(p.x, p.y);
    assert.equal(await outlined(), null);
    assert.equal(page.url(), `${ORIGIN}tree.html`);
  }));

test('a click on a shaded wedge clears a pin first, and follows its link when nothing is pinned', () =>
  withTree(async ({ page, dot, outlined }) => {
    await page.evaluate(() => {
      const a = document.createElementNS('http://www.w3.org/2000/svg', 'a');
      a.setAttribute('href', 'wedge.html');
      a.innerHTML = '<path id="wedge" d="M0 0H20V20H0Z"/>';
      document.querySelector('.dg-scroll svg').appendChild(a);
    });
    await dot(B).click();
    await page.locator('#wedge').click();
    assert.equal(await outlined(), null);
    assert.equal(page.url(), `${ORIGIN}tree.html`);
    await page.waitForTimeout(600);
    await page.locator('#wedge').click();
    await page.waitForURL(`${ORIGIN}wedge.html`);
  }));

test('a double-click opens the definition, pinned or not', async () => {
  for (const pinFirst of [false, true]) {
    await withTree(async ({ page, dot }) => {
      if (pinFirst) {
        await dot(D).click();
        await page.waitForTimeout(600);
      }
      await dot(D).dblclick();
      await page.waitForURL(`${ORIGIN}two.html#def-d`);
    });
  }
});

test('a node with no link pins on a click and stays put on a double-click', () =>
  withTree(async ({ page, dot, outlined, away }) => {
    assert.equal(await page.locator(`.dg-node[data-k="${C}"]`).getAttribute('href'), null);
    await dot(C).click();
    await away();
    assert.equal(await outlined(), C);
    await page.waitForTimeout(600);
    await dot(C).dblclick();
    await page.waitForTimeout(200);
    assert.equal(page.url(), `${ORIGIN}tree.html`);
    assert.equal(await outlined(), null, 'a double-click counts as one click for the pin');
  }));

test('a Ctrl-click and a middle-click open a new tab and pin nothing', async () => {
  for (const options of [{ modifiers: ['ControlOrMeta'] }, { button: 'middle' }]) {
    await withTree(async ({ page, context, dot, outlined, away }) => {
      const [tab] = await Promise.all([context.waitForEvent('page'), dot(D).click(options)]);
      await tab.waitForURL(`${ORIGIN}two.html#def-d`);
      assert.equal(page.url(), `${ORIGIN}tree.html`);
      await away();
      assert.equal(await outlined(), null);
    });
  }
});

test('tabbing to a node outlines it, over a pin too, and Enter opens it', () =>
  withTree(async ({ page, dot, outlined, away }) => {
    await dot(C).click();
    await away();
    const target = page.locator(`.dg-node[data-k="${D}"]`);
    for (let i = 0; i < 30 && !(await target.evaluate((x) => x === document.activeElement)); i++) {
      await page.keyboard.press('Shift+Tab');
    }
    assert.equal(await outlined(), D);
    await page.keyboard.press('Enter');
    await page.waitForURL(`${ORIGIN}two.html#def-d`);
  }));

test('the pin shows again when keyboard focus leaves the tree', () =>
  withTree(async ({ page, outlined, dot, away }) => {
    await dot(C).click();
    await away();
    for (let i = 0; i < 30 && (await outlined()) === C; i++) await page.keyboard.press('Shift+Tab');
    assert.notEqual(await outlined(), C);
    await page.evaluate(() => document.activeElement.blur());
    assert.equal(await outlined(), C);
  }));

test('on a touch screen the first tap outlines, a tap off the nodes clears, and a second tap opens', () =>
  withTree(async ({ page, dot, outlined }) => {
    await dot(D).tap();
    assert.equal(await outlined(), D);
    assert.equal(page.url(), `${ORIGIN}tree.html`);
    const p = await background(page);
    await page.touchscreen.tap(p.x, p.y);
    assert.equal(await outlined(), null);
    await dot(D).tap();
    await dot(D).tap();
    await page.waitForURL(`${ORIGIN}two.html#def-d`);
  }, { hasTouch: true, isMobile: true, viewport: { width: 800, height: 900 } }));

// The fixture's chain is a <- b <- c, so c reaches a only through b (gha#2802).
const role = (page, k) => page.locator(`.dg-node[data-k="${k}"]`).evaluate(
  (x) => ['dg-anc', 'dg-desc'].find((c) => x.classList.contains(c)) ?? null);
const marked = (page) => page.locator('.dg-edge.dg-anc, .dg-edge.dg-desc').count();

test('the checkbox limits the outline to direct parents and children', () =>
  withTree(async ({ page, dot, away }) => {
    const box = page.getByLabel('Only direct parents and children');
    assert.equal(await box.isChecked(), false, 'off by default');
    await dot(A).hover();
    assert.deepEqual([await role(page, B), await role(page, C), await marked(page)], ['dg-desc', 'dg-desc', 2]);
    await away();
    await box.check();
    await dot(A).hover();
    assert.deepEqual([await role(page, B), await role(page, C), await marked(page)], ['dg-desc', null, 1]);
    await dot(C).hover();
    assert.deepEqual([await role(page, B), await role(page, A), await marked(page)], ['dg-anc', null, 1]);
    await dot(B).hover();
    assert.deepEqual([await role(page, A), await role(page, C), await marked(page)], ['dg-anc', 'dg-desc', 2]);
  }));

test('the checkbox changes a pinned outline at once, and outlives a change of layout', () =>
  withTree(async ({ page, dot, outlined, away }) => {
    const box = page.getByLabel('Only direct parents and children');
    await dot(A).click();
    await away();
    await box.check();
    assert.equal(await outlined(), A, 'the pin stays');
    assert.equal(await role(page, C), null);
    await box.uncheck();
    assert.equal(await role(page, C), 'dg-desc');
    await box.check();
    await page.getByLabel('Layout').selectOption('rings');
    await dot(A).hover();
    assert.deepEqual([await role(page, B), await role(page, C)], ['dg-desc', null]);
  }));

test('an arrow between two direct parents is not outlined with the checkbox on', () =>
  withTree(async ({ page, dot, away }) => {
    await dot(E).hover();
    assert.equal(await marked(page), 3);
    await away();
    await page.getByLabel('Only direct parents and children').check();
    await dot(E).hover();
    assert.deepEqual([await role(page, F), await role(page, G), await marked(page)], ['dg-anc', 'dg-anc', 2]);
  }, {}, 'triangle.html'));

test('the legend names the gestures', () =>
  withTree(async ({ page }) => {
    const text = await page.locator('.dg-frame').innerText();
    assert.match(text, /Click it to keep the outline on/);
    assert.match(text, /Double-click it, or click it with Ctrl or Cmd held down, to open it/);
    assert.doesNotMatch(text, /click it to open the page/);
    assert.match(text, /checked, the outline stops one arrow away/);
  }));

test('a graph wider than the text scrolls inside an untitled callout', async () => {
  const page = await browser.newPage();
  try {
    await page.goto(`${ORIGIN}wide/wide.html`);
    await page.locator('details.dependency-graph summary').click();
    await page.locator('details.dependency-graph svg').waitFor();
    const { drawing, callout, box } = await page.evaluate(() => {
      const right = (q) => document.querySelector(q).getBoundingClientRect().right;
      const svg = document.querySelector('details.dependency-graph svg');
      return {
        drawing: svg.getBoundingClientRect().width,
        callout: right('main'),
        box: svg.parentElement.getBoundingClientRect().right,
      };
    });
    assert.ok(drawing > 600, 'the fixture must be wider than its column');
    assert.ok(box <= callout, `the box ends at ${box}, past the column's ${callout}`);
  } finally {
    await page.close();
  }
});

test('no layout marks a drawing that holds links as one image', () =>
  withTree(async ({ page }) => {
    const svg = page.locator('.dg-scroll svg');
    const inImage = page.locator('[role="img"] a[href]');
    const values = (label) => page.getByLabel(label).evaluate((x) => [...x.options].map((o) => o.value));
    const layouts = await values('Layout');
    const groups = await values('Group by');
    assert.ok(layouts.length >= 3 && groups.includes('none'), 'the menus reach all three drawings');
    for (const [layout, group] of layouts.flatMap((l) => groups.map((g) => [l, g]))) {
      await page.getByLabel('Layout').selectOption(layout);
      await page.getByLabel('Group by').selectOption(group);
      assert.ok(await svg.locator('a[href]').count() >= 3, 'the fixture has three nodes with a link');
      assert.equal(await inImage.count(), 0, `${layout}, grouped by ${group}`);
      assert.ok(await svg.getAttribute('aria-label'), 'the drawing keeps its name');
    }
  }));

const drawn = (page) => page.locator('.dg-scroll .dg-node').evaluateAll((all) => all.map((n) => n.getAttribute('data-k')).sort());

test('with data-focus the tree opens on that site, and the Show menu brings in the rest', () =>
  withTree(async ({ page }) => {
    const [own, all] = [[A, B, D].sort(), [A, B, C, D].sort()];
    assert.deepEqual(await drawn(page), own, 'c is on another site, and no div of fx uses it');
    assert.match(await page.locator('body').innerText(), /3 definitions and results/);
    await page.getByLabel('Show').selectOption('all');
    assert.deepEqual(await drawn(page), all);
    assert.match(await page.locator('body').innerText(), /4 definitions and results/);
    await page.getByLabel('Layout').selectOption('layered');
    assert.deepEqual(await drawn(page), all, 'a change of layout keeps the choice');
    await page.getByLabel('Show').selectOption('focus');
    assert.deepEqual(await drawn(page), own);
  }, {}, 'focus.html'));

test('without data-focus the tree draws every site and has no Show menu', () =>
  withTree(async ({ page }) => {
    assert.equal(await page.getByLabel('Show').count(), 0);
    assert.equal((await drawn(page)).length, 4);
  }));

/** The sentences a page shows in place of a graph, or beside one. */
async function notes(path) {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  try {
    await page.goto(`${ORIGIN}${path}`, { waitUntil: 'networkidle' });
    assert.deepEqual(errors, []);
    return { text: await page.locator('.dg-note').allInnerTexts(), nodes: await page.locator('.dg-node').count() };
  } finally {
    await page.close();
  }
}

test('a tree whose data cannot be loaded says so', async () => {
  const unavailable = 'The dependency graph could not be shown. Reload the page to try again.';
  assert.deepEqual(await notes('bare/site.html'), { text: [unavailable], nodes: 0 });
  assert.deepEqual(await notes('all-lost.html'), { text: [unavailable], nodes: 0 });
});

test('a tree of several sites names the sites it leaves out', async () => {
  const { text, nodes } = await notes('some-lost.html');
  assert.deepEqual(text, ['This graph leaves out the sites whose data could not be loaded: lost.']);
  assert.equal(nodes, 4);
});

test('a site with no definitions yet says so', async () => {
  assert.deepEqual(await notes('empty/site.html'),
    { text: ['This dependency graph has no definitions or results yet.'], nodes: 0 });
});

test('a page that loads its tree, or that has no tree, shows no such sentence', async () => {
  assert.deepEqual(await notes('site.html'), { text: [], nodes: 3 });
  assert.deepEqual(await notes('bare/plain.html'), { text: [], nodes: 0 });
});
