#!/usr/bin/env node
// check-one-function-per-file: allow-multiple
// Load each page of a built site in a headless browser and run axe-core on it,
// once per theme, reporting the WCAG violations axe finds.
//
// A contrast failure or a missing name shows only in a laid-out page: the
// source, the build log and the static HTML look the same either way. axe-core
// is the engine the lab's accessibility audit used (Morrison-Lab/csci201#203),
// so the check reports what that audit would.
//
// With `--theme-key` and `--themes`, each page is checked once per theme: the
// theme is written to localStorage under that key before the page loads, as
// the sites' theme picker does, so a dark-theme contrast failure is caught.
// With `--baseline-dir`, each page is also checked in that directory (the
// published site), and only violations the baseline does not have, or that
// fail on more elements than before, are reported, so a pull request answers
// for what it changed and not for the backlog.

import { chromium } from 'playwright';
import { AxeBuilder } from '@axe-core/playwright';
import { appendFile, readdir, stat, writeFile } from 'node:fs/promises';
import { join, relative } from 'node:path';
import { escapeCell } from '../check-common/escape_cell.mjs';
import { startStaticServer } from '../check-common/static_server.mjs';
import { newViolations } from './new_violations.mjs';
import { escapeProperty } from "../check-common/annotations.mjs";

const PAGE_LOAD_TIMEOUT_MS = 30_000;
const SETTLE_MS = 1_000;
const VIEWPORT = { width: 1280, height: 900 };

// Markup that gha's preview adds to a pull request's preview and the published
// site never has (preview/highlight-html-changes.py, gha#2545). The banners
// are removed. The change highlights are unwrapped rather than removed, so the
// page's own text inside them is still checked, in the page's own colors.
// Without this, every violation on that markup reads as new on every PR.
// `.preview-changes-banner` and `.preview-page-formats-banner` are the two
// banners that the qwt-based sites add with their own
// .github/scripts/add-page-banners.py (gha#2827, gha#2843).
const DEFAULT_REMOVE_SELECTORS = '.preview-page-changes-banner, .preview-home-changes-banner, .preview-changes-banner, .preview-page-formats-banner';
const DEFAULT_UNWRAP_SELECTORS = 'mark.preview-text-changed, mark.preview-text-added, mark.preview-element-added';

function parseArgs(argv) {
  const args = {
    siteDir: '.',
    baselineDir: '',
    fail: false,
    tags: 'wcag2a,wcag2aa,wcag21a,wcag21aa',
    disableRules: '',
    themeKey: '',
    themes: '',
    exclude: '-slides.html',
    removeSelectors: DEFAULT_REMOVE_SELECTORS,
    unwrapSelectors: DEFAULT_UNWRAP_SELECTORS,
    report: '',
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = argv[++i] ?? '';
    if (arg === '--site-dir') args.siteDir = value;
    else if (arg === '--baseline-dir') args.baselineDir = value;
    else if (arg === '--fail') args.fail = value === 'true';
    else if (arg === '--tags') args.tags = value;
    else if (arg === '--disable-rules') args.disableRules = value;
    else if (arg === '--theme-key') args.themeKey = value;
    else if (arg === '--themes') args.themes = value;
    else if (arg === '--exclude-suffixes') args.exclude = value;
    else if (arg === '--remove-selectors') args.removeSelectors = value;
    else if (arg === '--unwrap-selectors') args.unwrapSelectors = value;
    else if (arg === '--report') args.report = value;
    else throw new Error(`Unrecognized argument: ${arg}`);
  }
  return args;
}

function list(text) {
  return text.split(/[\s,]+/).filter(Boolean);
}

// Every .html page under `dir`, except those in Quarto's site_libs or a git
// directory, and the files whose names end in one of `exclude` (reveal.js
// decks by default, since axe reads a deck's hidden slides as one long page).
const SKIPPED_DIRS = new Set(['site_libs', '.git']);

async function findPages(dir, exclude, root = dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!SKIPPED_DIRS.has(entry.name)) files.push(...(await findPages(full, exclude, root)));
    } else if (entry.isFile() && entry.name.endsWith('.html') && !exclude.some((s) => entry.name.endsWith(s))) {
      files.push(relative(root, full));
    }
  }
  return files.sort();
}

// Removes the elements matching `remove` and replaces each element matching
// `unwrap` with its children. Each is a CSS selector list; an empty one does
// nothing. An invalid selector throws, so the page reads as not checked.
async function stripPreviewMarkup(page, remove, unwrap) {
  await page.evaluate(([removeList, unwrapList]) => {
    if (removeList.trim()) {
      for (const el of document.querySelectorAll(removeList)) el.remove();
    }
    if (unwrapList.trim()) {
      for (const el of document.querySelectorAll(unwrapList)) el.replaceWith(...el.childNodes);
    }
  }, [remove, unwrap]);
}

// Runs axe on one page in one theme. Returns { violations } or { error }.
async function checkPage(browser, baseUrl, relPath, theme, args) {
  const context = await browser.newContext({ viewport: VIEWPORT });
  if (args.themeKey && theme) {
    await context.addInitScript(([key, value]) => window.localStorage.setItem(key, value), [args.themeKey, theme]);
  }
  const page = await context.newPage();
  try {
    await page.goto(`${baseUrl}/${relPath}`, { waitUntil: 'load', timeout: PAGE_LOAD_TIMEOUT_MS });
    await page.waitForTimeout(SETTLE_MS);
    await stripPreviewMarkup(page, args.removeSelectors, args.unwrapSelectors);
    let builder = new AxeBuilder({ page }).withTags(list(args.tags));
    const disabled = list(args.disableRules);
    if (disabled.length > 0) builder = builder.disableRules(disabled);
    const result = await builder.analyze();
    const violations = result.violations.map((v) => ({
      theme,
      rule: v.id,
      impact: v.impact ?? '',
      help: v.help,
      helpUrl: v.helpUrl,
      targets: v.nodes.map((n) => [n.target].flat(2).join(' > ')),
    }));
    return { violations };
  } catch (err) {
    return { error: `page failed to load or be checked: ${err.message.split('\n')[0]}` };
  } finally {
    await context.close();
  }
}

async function checkSite(browser, siteDir, pages, args) {
  const server = await startStaticServer(siteDir);
  const baseUrl = `http://127.0.0.1:${server.address().port}`;
  const themes = list(args.themes);
  const checked = {};
  const errors = [];
  try {
    for (const page of pages) {
      const found = [];
      let error = '';
      for (const theme of themes.length > 0 ? themes : ['']) {
        const result = await checkPage(browser, baseUrl, page, theme, args);
        if (result.error) {
          error = result.error;
          break;
        }
        found.push(...result.violations);
      }
      if (error) errors.push({ page, message: error });
      else checked[page] = found;
    }
  } finally {
    server.close();
  }
  return { checked, errors };
}

function formatFinding(f) {
  const theme = f.theme ? ` in the ${f.theme} theme` : '';
  const was = f.previousCount === null ? '' : ` (was ${f.previousCount})`;
  const shown = f.newTargets.slice(0, 3).join('; ');
  return `${f.rule} (${f.impact}): ${f.help}${theme}; ${f.targets.length} element(s)${was}, ` +
    `new: ${shown}${f.newTargets.length > 3 ? '; ...' : ''}. See ${f.helpUrl}`;
}

async function writeSummary(findings, pageCount, baselineDir) {
  const path = process.env.GITHUB_STEP_SUMMARY;
  if (!path) return;
  const scope = baselineDir ? ' that the published site does not have' : '';
  const lines = ['## Accessibility', '', `Checked ${pageCount} page(s); ${findings.length} violation(s)${scope}.`, ''];
  if (findings.length > 0) {
    lines.push('| Page | Theme | Rule | Impact | Elements | Was |', '| --- | --- | --- | --- | --- | --- |');
    for (const f of findings) {
      const was = f.previousCount === null ? 'new' : String(f.previousCount);
      lines.push(
        `| ${escapeCell(f.page)} | ${escapeCell(f.theme)} | ${escapeCell(f.rule)} | ${escapeCell(f.impact)} | ` +
          `${f.targets.length} | ${was} |`,
      );
    }
  }
  await appendFile(path, `${lines.join('\n')}\n`);
}

async function isDirectory(path) {
  const s = await stat(path).catch(() => null);
  return Boolean(s?.isDirectory());
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!(await isDirectory(args.siteDir))) {
    console.log(`::error::check-accessibility: site-dir "${args.siteDir}" is not a directory`);
    process.exitCode = 2;
    return;
  }
  const exclude = list(args.exclude);
  const pages = await findPages(args.siteDir, exclude);
  console.log(`check-accessibility: found ${pages.length} page(s) under ${args.siteDir}`);
  if (pages.length === 0) {
    console.log(`::error::check-accessibility: no .html page under "${args.siteDir}", so nothing was checked`);
    process.exitCode = 2;
    return;
  }
  if (Boolean(args.themeKey) !== Boolean(args.themes)) {
    console.log('::error::check-accessibility: theme-key and themes must be given together');
    process.exitCode = 2;
    return;
  }

  let baselinePages = [];
  if (args.baselineDir) {
    if (!(await isDirectory(args.baselineDir))) {
      console.log(`::error::check-accessibility: baseline-dir "${args.baselineDir}" is not a directory`);
      process.exitCode = 2;
      return;
    }
    const inBaseline = new Set(await findPages(args.baselineDir, exclude));
    baselinePages = pages.filter((page) => inBaseline.has(page));
  }

  // CA11Y_CHROMIUM points at a Chromium build other than the one Playwright
  // installed, for a local run where that download is not possible.
  const executablePath = process.env.CA11Y_CHROMIUM || undefined;
  const browser = await chromium.launch({ executablePath });
  let current;
  let baseline = null;
  try {
    current = await checkSite(browser, args.siteDir, pages, args);
    if (args.baselineDir) baseline = await checkSite(browser, args.baselineDir, baselinePages, args);
  } finally {
    await browser.close();
  }

  const level = args.fail ? 'error' : 'warning';
  for (const { page, message } of current.errors) {
    console.log(`::${level} file=${escapeProperty(page)}::check-accessibility could not check ${page}: ${message}`);
  }

  // A baseline page that could not be loaded has nothing to compare against;
  // left in, every violation on it would read as new. Skip it instead.
  const compared = { ...current.checked };
  for (const { page, message } of baseline?.errors ?? []) {
    delete compared[page];
    console.log(`::notice file=${escapeProperty(page)}::check-accessibility skipped ${page}: its baseline could not be loaded (${message})`);
  }
  const findings = newViolations(compared, baseline?.checked ?? null);
  for (const f of findings) {
    console.log(`::${level} file=${escapeProperty(f.page)},title=Accessibility violation::${formatFinding(f)}`);
  }

  const pageCount = Object.keys(current.checked).length;
  console.log(
    `check-accessibility: checked ${pageCount} page(s); ` +
      `${findings.length} violation(s)${args.baselineDir ? ' that the baseline does not have' : ''}.`,
  );
  await writeSummary(findings, pageCount, args.baselineDir);
  if (args.report) {
    const skipped = (baseline?.errors ?? []).map(({ page }) => page);
    await writeFile(args.report, JSON.stringify({ findings, errors: current.errors, skipped, baseline: Boolean(args.baselineDir) }, null, 2));
  }
  if (process.env.GITHUB_OUTPUT) {
    await appendFile(process.env.GITHUB_OUTPUT, `count=${findings.length}\n`);
  }

  // A page that could not be loaded was not checked, so it never reads as clean.
  if (pageCount === 0) {
    process.exitCode = 2;
  } else if (args.fail && (findings.length > 0 || current.errors.length > 0)) {
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.log(`::error::check-accessibility failed: ${err.stack || err.message}`);
  process.exitCode = 2;
});
