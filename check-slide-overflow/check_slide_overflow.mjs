#!/usr/bin/env node
// check-one-function-per-file: allow-multiple
// Open each reveal.js deck of a built Quarto site in a headless browser, show
// each slide, and report the slides whose content is taller than the frame or
// runs past the slide's right edge.
//
// A deck with `scrollable: true` lets such a slide scroll, so nothing in the
// build or in the static HTML shows that it runs past the screen: only a
// layout in a browser does. The audience sees one screen at a time, so psw
// asks for each slide to fit on one (Morrison-Lab/psw "Structure slides for
// the reader").
//
// A slide's height is the bottom of its lowest child block minus the top of
// the slide, divided by reveal.js's scale, so it is in the same units as the
// deck's configured `height`. The reference list that Quarto generates
// (`div#refs`) is left out: it grows with each citation, and an author cannot put
// a slide break inside it (gha#3194).
//
// A formula wider than the slide sits in a block only as wide as the slide, so
// the right edge is read from the elements inside each formula and code block,
// and from each table and image (gha#2879). A formula, table, or image in a box
// that scrolls sideways, such as a Quarto column, is measured against that box,
// because the audience does not see the rest of it.
//
// With `--baseline-dir`, a deck is also measured in that directory (the
// published site), and only slides that newly run past an edge, or run at least
// `--growth` pixels farther past it, are reported, so a pull request is
// answerable for what it changed and not for the backlog.

import { chromium } from 'playwright';
import { appendFile, readdir, stat, writeFile } from 'node:fs/promises';
import { join, relative } from 'node:path';
import { escapeCell } from '../check-common/escape_cell.mjs';
import { startStaticServer } from '../check-common/static_server.mjs';
import { formatFinding } from './format_finding.mjs';
import { newOverflows } from './new_overflows.mjs';
import { escapeProperty } from "../check-common/annotations.mjs";

const READY_TIMEOUT_MS = 20_000;
const PAGE_LOAD_TIMEOUT_MS = 30_000;
const MATH_TIMEOUT_MS = 20_000;
const SETTLE_MS = 500;
const VIEWPORT = { width: 1280, height: 720 };

function parseArgs(argv) {
  const args = {
    siteDir: '.',
    baselineDir: '',
    fail: false,
    tolerance: 2,
    growth: 50,
    suffix: '-slides.html',
    report: '',
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = argv[++i];
    if (arg === '--site-dir') args.siteDir = value;
    else if (arg === '--baseline-dir') args.baselineDir = value ?? '';
    else if (arg === '--fail') args.fail = value === 'true';
    else if (arg === '--tolerance') args.tolerance = positiveNumber(arg, value);
    else if (arg === '--growth') args.growth = positiveNumber(arg, value);
    else if (arg === '--suffix') args.suffix = value;
    else if (arg === '--report') args.report = value ?? '';
    else throw new Error(`Unrecognized argument: ${arg}`);
  }
  return args;
}

function positiveNumber(name, value) {
  const n = Number(value);
  if (!Number.isFinite(n) || n < 0) throw new Error(`${name} must be a number >= 0, got '${value}'`);
  return n;
}

async function findDecks(dir, suffix, root = dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) files.push(...(await findDecks(full, suffix, root)));
    else if (entry.isFile() && entry.name.endsWith(suffix)) files.push(relative(root, full));
  }
  return files.sort();
}

// Measures every slide of one deck. Returns { slides, untypeset } or { error },
// where `untypeset` holds the counts from waitForMath.
async function measureDeck(browser, baseUrl, relPath) {
  const page = await browser.newPage({ viewport: VIEWPORT });
  try {
    await page.goto(`${baseUrl}/${relPath}`, { waitUntil: 'load', timeout: PAGE_LOAD_TIMEOUT_MS });
    const ready = await page
      .waitForFunction(() => window.Reveal?.isReady?.(), null, { timeout: READY_TIMEOUT_MS })
      .then(() => true)
      .catch(() => false);
    if (!ready) return { error: 'reveal.js never became ready, so the slides could not be measured' };
    const untypeset = await waitForMath(page);
    if (untypeset.stuck) return { error: 'MathJax did not finish typesetting in time, so the slides could not be measured' };
    if (untypeset.left > 0 && untypeset.left === untypeset.total) {
      return { error: `none of its ${untypeset.total} formula(s) was typeset, so the slides could not be measured` };
    }
    await page.waitForTimeout(SETTLE_MS);
    const slides = await page.evaluate(measureAllSlides);
    return { slides, untypeset };
  } catch (err) {
    return { error: `deck failed to load: ${err.message.split('\n')[0]}` };
  } finally {
    await page.close();
  }
}

// reveal.js is ready before its math plugin has loaded MathJax or KaTeX, and a
// formula that is not typeset yet has no width to measure. Pandoc puts each
// formula in a `span.math`, and either library changes what is inside, also for
// a formula it cannot read. So a formula that still reads as it does in the
// deck's file is not typeset, whichever library the deck uses. A deck that
// loads neither has nothing to wait for. MathJax 2 changes a formula before it
// typesets it, so wait for its queue too.
// Returns how many formulas the deck has, how many are left as TeX, and whether
// MathJax 2's queue is still running.
async function waitForMath(page) {
  const deadline = Date.now() + MATH_TIMEOUT_MS;
  const source = await page.evaluate(async () => {
    const file = new DOMParser().parseFromString(await (await fetch(location.href)).text(), 'text/html');
    const loadsMath = [...file.scripts].some((script) => /\b(mathjax|katex)\b/i.test(`${script.src} ${script.text}`));
    return loadsMath ? [...file.querySelectorAll('span.math:is(.inline, .display)')].map((f) => f.innerHTML) : [];
  });
  if (source.length === 0) return { total: 0, left: 0, stuck: false };
  const count = (raw) => {
    const formulas = [...document.querySelectorAll('.slides span.math:is(.inline, .display)')];
    return { total: formulas.length, left: formulas.filter((f) => raw.includes(f.innerHTML)).length };
  };
  await page
    .waitForFunction(`(${count})(${JSON.stringify(source)}).left === 0`, null, { timeout: MATH_TIMEOUT_MS })
    .catch(() => {});
  const stuck = await page.evaluate((timeout) => {
    const hub = window.MathJax?.Hub;
    if (!hub) return false;
    return Promise.race([
      new Promise((resolve) => hub.Queue(() => resolve(false))),
      new Promise((resolve) => setTimeout(resolve, timeout, true)),
    ]);
  }, Math.max(deadline - Date.now(), 1000));
  return { ...(await page.evaluate(count, source)), stuck };
}

// Runs in the page.
async function measureAllSlides() {
  const describe = (el) => {
    const id = el.id ? `#${el.id}` : '';
    const cls = [...el.classList].slice(0, 2).map((c) => `.${c}`).join('');
    return `${el.tagName.toLowerCase()}${cls}${id}`;
  };
  const limit = Reveal.getConfig().height;
  // reveal.js holds these fragments aside, or shrinks them, until they are
  // shown, so lay them out as the audience sees them. Also take out the
  // generated reference list, so the rest of its slide is still measured.
  const still = document.createElement('style');
  still.textContent = '.fragment:is(.fade-up, .fade-down, .fade-left, .fade-right, .zoom-in) { transform: none !important; transition: none !important; } div#refs.references { display: none !important; }';
  document.head.append(still);
  // MathJax 3 and 4, MathJax 2 (Quarto's default for reveal.js), and KaTeX.
  const math = 'mjx-container, .MathJax, .katex';
  const wideParts = 'mjx-container *, .MathJax *, .katex *, pre, pre *, table, img, svg';
  // Copies for screen readers are laid out, but never shown.
  const unseen = '.notes, mjx-assistive-mml, .MJX_Assistive_MathML, .katex-mathml';
  const out = [];
  for (const slide of Reveal.getSlides()) {
    const { h, v } = Reveal.getIndices(slide);
    Reveal.slide(h, v);
    await new Promise((resolve) => setTimeout(resolve, 60));
    const scale = Reveal.getScale() || 1;
    const top = slide.getBoundingClientRect().top;
    let bottom = top;
    let tallest = 0;
    let tallestBlock = '';
    for (const child of slide.children) {
      if (child.matches('aside.notes, .notes')) continue;
      const rect = child.getBoundingClientRect();
      if (rect.height <= 0) continue;
      bottom = Math.max(bottom, rect.bottom);
      if (rect.height > tallest) {
        tallest = rect.height;
        tallestBlock = describe(child);
      }
    }
    const edge = slide.getBoundingClientRect().right;
    let pastRight = 0;
    let widestBlock = '';
    let pastBox = '';
    for (const el of slide.querySelectorAll(`${math}, ${wideParts}`)) {
      if (el.closest(unseen)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) continue;
      const block = el.closest(`${math}, pre`) ?? el;
      let right = rect.right;
      let past = 0;
      let pastEdgeOf = '';
      for (let box = el.parentElement; box && box !== slide; box = box.parentElement) {
        const overflow = getComputedStyle(box).overflowX;
        if (overflow === 'visible') continue;
        const boxRight = box.getBoundingClientRect().right;
        // Code that scrolls is left alone, and so is what a box hides on
        // purpose, such as a cropped image or the inside of a formula.
        const scrolls = overflow === 'auto' || overflow === 'scroll';
        if (scrolls && !block.matches('pre') && !block.contains(box) && right - boxRight > past) {
          past = right - boxRight;
          pastEdgeOf = describe(box);
        }
        right = Math.min(right, boxRight);
      }
      if (right - edge > past) {
        past = right - edge;
        pastEdgeOf = '';
      }
      if (past > pastRight) {
        pastRight = past;
        widestBlock = describe(block);
        pastBox = pastEdgeOf;
      }
    }
    // A continuation slide has no heading, so it is named by the first block
    // with an id (a div's label), else by the start of its text; the name is
    // what matches a slide between the pull request's render and the baseline.
    const clean = (text) => (text ?? '').trim().replace(/\s+/g, ' ').slice(0, 80);
    const heading = slide.querySelector('h1, h2, h3');
    const labelled = slide.querySelector('[id]:not(section)');
    const title = clean(heading?.textContent) || (labelled ? `#${labelled.id}` : clean(slide.textContent));
    out.push({
      h,
      v,
      title,
      height: Math.round((bottom - top) / scale),
      limit,
      tallest: Math.round(tallest / scale),
      tallestBlock,
      pastRight: Math.round(pastRight / scale),
      widestBlock,
      pastBox,
    });
  }
  return out;
}

async function measureSite(browser, siteDir, decks) {
  const server = await startStaticServer(siteDir);
  const baseUrl = `http://127.0.0.1:${server.address().port}`;
  const measured = {};
  const errors = [];
  const partial = [];
  try {
    for (const deck of decks) {
      const result = await measureDeck(browser, baseUrl, deck);
      if (result.error) errors.push({ deck, message: result.error });
      else {
        measured[deck] = result.slides;
        const { left, total } = result.untypeset;
        if (left > 0) partial.push({ deck, left, total });
      }
    }
  } finally {
    server.close();
  }
  return { measured, errors, partial };
}

async function writeSummary(findings, { errors, partial }, deckCount, slideCount, baselineDir) {
  const path = process.env.GITHUB_STEP_SUMMARY;
  if (!path) return;
  const scope = baselineDir ? ' new or larger than on the published site' : '';
  const lines = [
    '## Slide overflow',
    '',
    `Measured ${slideCount} slide(s) in ${deckCount} deck(s); ${findings.length} finding(s)${scope}.`,
    '',
  ];
  if (findings.length > 0) {
    lines.push('| Slide | Title | Size | Was | Largest block |', '| --- | --- | --- | --- | --- |');
    for (const f of findings) {
      const where = escapeCell(`${f.deck}#/${f.h}${f.v ? `/${f.v}` : ''}`);
      const title = escapeCell(f.title ?? '');
      if (f.kind === 'width') {
        const before = f.previousPastRight === null ? '' : `${f.previousPastRight}px`;
        lines.push(`| ${where} | ${title} | ${f.pastRight}px past the right edge${f.pastBox ? ` of ${escapeCell(f.pastBox)}` : ''} | ${before} | ${escapeCell(f.widestBlock)} |`);
        continue;
      }
      const was = f.previousHeight === null ? '' : `${f.previousHeight}px`;
      const block = escapeCell(f.tallestBlock ?? '');
      lines.push(`| ${where} | ${title} | ${f.height}px / ${f.limit}px | ${was} | ${block} ${f.tallest}px |`);
    }
  }
  if (findings.length > 0) lines.push('');
  for (const { deck, message } of errors) lines.push(`- Not checked: ${escapeCell(deck)}: ${escapeCell(message, 300)}`);
  for (const { deck, left, total } of partial) {
    lines.push(`- Partly checked: ${escapeCell(deck)}: ${left} of ${total} formula(s) not typeset`);
  }
  await appendFile(path, `${lines.join('\n')}\n`);
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const siteStat = await stat(args.siteDir).catch(() => null);
  if (!siteStat?.isDirectory()) {
    console.log(`::error::check-slide-overflow: site-dir "${args.siteDir}" is not a directory`);
    process.exitCode = 2;
    return;
  }
  const decks = await findDecks(args.siteDir, args.suffix);
  console.log(`check-slide-overflow: found ${decks.length} deck(s) ending in ${args.suffix} under ${args.siteDir}`);

  let baselineDecks = [];
  if (args.baselineDir) {
    const baseStat = await stat(args.baselineDir).catch(() => null);
    if (!baseStat?.isDirectory()) {
      console.log(`::error::check-slide-overflow: baseline-dir "${args.baselineDir}" is not a directory`);
      process.exitCode = 2;
      return;
    }
    const inBaseline = new Set(await findDecks(args.baselineDir, args.suffix));
    baselineDecks = decks.filter((deck) => inBaseline.has(deck));
  }

  // CSO_CHROMIUM points at a Chromium build other than the one Playwright
  // installed, for a local run where that download is not possible.
  const executablePath = process.env.CSO_CHROMIUM || undefined;
  const browser = await chromium.launch({ executablePath });
  let current;
  let baseline = null;
  try {
    current = await measureSite(browser, args.siteDir, decks);
    if (args.baselineDir) baseline = await measureSite(browser, args.baselineDir, baselineDecks);
  } finally {
    await browser.close();
  }

  const level = args.fail ? 'error' : 'warning';
  for (const { deck, message } of current.errors) {
    console.log(`::${level} file=${escapeProperty(deck)}::check-slide-overflow could not measure ${deck}: ${message}`);
  }

  for (const { deck, left, total } of current.partial) {
    console.log(`check-slide-overflow: ${left} of ${total} formula(s) in ${deck} were not typeset, so their width was not checked`);
  }
  for (const { deck, left, total } of baseline?.partial ?? []) {
    console.log(`check-slide-overflow: ${left} of ${total} formula(s) in the baseline of ${deck} were not typeset, so an old overflow can be reported as new`);
  }

  // A baseline deck that could not be measured has nothing to compare against;
  // left in, every overflowing slide of it would read as new. Skip it instead.
  const compared = { ...current.measured };
  for (const { deck, message } of baseline?.errors ?? []) {
    delete compared[deck];
    console.log(`::notice file=${escapeProperty(deck)}::check-slide-overflow skipped ${deck}: its baseline could not be measured (${message})`);
  }
  const findings = newOverflows(compared, baseline?.measured ?? null, {
    tolerance: args.tolerance,
    growth: args.growth,
  });
  for (const f of findings) {
    console.log(`::${level} file=${escapeProperty(f.deck)},title=Slide ${f.kind === 'width' ? 'content past the right edge' : 'taller than the screen'}::${formatFinding(f)}`);
  }

  const slideCount = Object.values(current.measured).reduce((n, s) => n + s.length, 0);
  console.log(
    `check-slide-overflow: measured ${slideCount} slide(s) in ${Object.keys(current.measured).length} deck(s); ` +
      `${findings.length} finding(s)${args.baselineDir ? ' newly or by more than before' : ''}.`,
  );
  await writeSummary(findings, current, Object.keys(current.measured).length, slideCount, args.baselineDir);
  if (args.report) {
    const skipped = (baseline?.errors ?? []).map(({ deck }) => deck);
    await writeFile(args.report, JSON.stringify({ findings, errors: current.errors, partial: current.partial, skipped, growth: args.growth, baseline: Boolean(args.baselineDir) }, null, 2));
  }
  if (process.env.GITHUB_OUTPUT) {
    await appendFile(process.env.GITHUB_OUTPUT, `count=${findings.length}\n`);
  }

  // A deck that could not be measured was not checked, so it never reads as clean.
  if (current.errors.length > 0 && decks.length > 0 && Object.keys(current.measured).length === 0) {
    process.exitCode = 2;
  } else if (args.fail && (findings.length > 0 || current.errors.length > 0)) {
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.log(`::error::check-slide-overflow failed: ${err.stack || err.message}`);
  process.exitCode = 2;
});

