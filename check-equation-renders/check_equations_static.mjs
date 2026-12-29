#!/usr/bin/env node
// check-one-function-per-file: allow-multiple
// Browser-free equation check (gha#2108): parse every formula of a built
// Quarto/HTML site with MathJax's own TeX input processor in Node, and report
// each formula MathJax cannot typeset.
//
// check_equations.mjs runs the same MathJax in headless Chromium, which is CI
// rendering and is banned on the self-hosted runners (Ezra, 2026-11-17). This
// script starts no browser: it reads each page's `span.math` elements, which
// Pandoc and Quarto emit for every formula, and feeds their TeX to MathJax's
// TeX input jax, one page at a time and in document order, so a
// `\newcommand` earlier on the page (the lab's macros include) defines the
// macro for every later formula, as it does in the browser. The macros a page
// sets in `MathJax.tex.macros` are read from its scripts (page_macros.mjs).
//
// It reports what the browser crawl reports:
//   - a parse error (a missing brace, a wrong argument count, ...);
//   - an undefined macro, which the browser renders as red literal text: the
//     `noundefined` and `noerrors` packages are left out, so MathJax raises
//     "Undefined control sequence" instead;
//   - a `%` comment that MathJax typesets (math_comments.mjs).
// It cannot see a page whose MathJax failed to load from the CDN, since it
// loads none; that failure belongs to the browser and is not about the TeX.

import { realpathSync } from 'node:fs';
import { readdir, readFile, stat } from 'node:fs/promises';
import { extname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { mathjax } from 'mathjax-full/js/mathjax.js';
import { TeX } from 'mathjax-full/js/input/tex.js';
import { liteAdaptor } from 'mathjax-full/js/adaptors/liteAdaptor.js';
import { RegisterHTMLHandler } from 'mathjax-full/js/handlers/html.js';
import { AllPackages } from 'mathjax-full/js/input/tex/AllPackages.js';
import { STATE } from 'mathjax-full/js/core/MathItem.js';
import { SerializedMmlVisitor } from 'mathjax-full/js/core/MmlTree/SerializedMmlVisitor.js';
import { escapeProperty } from "../check-common/annotations.mjs";
import { commentMessage, differ, versions } from './math_comments.mjs';
import { pageMacros } from './page_macros.mjs';

// Left out so that MathJax raises an error rather than hiding it, as the
// browser crawl's DOM scan would otherwise have to find it.
// `bussproofs` is left out too, because it needs an output jax to measure
// boxes and this script has none, so a `prooftree` reads as undefined here.
const LEFT_OUT_PACKAGES = new Set(['noundefined', 'noerrors', 'bussproofs']);
const PACKAGES = AllPackages.filter((name) => !LEFT_OUT_PACKAGES.has(name));

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

function parseArgs(argv) {
  const args = { siteDir: '.', fail: true };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--site-dir') args.siteDir = argv[++i];
    else if (arg === '--fail') args.fail = argv[++i] !== 'false';
    else throw new Error(`Unrecognized argument: ${arg}`);
  }
  return args;
}

async function findHtmlFiles(dir, root = dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      files.push(...(await findHtmlFiles(full, root)));
    } else if (entry.isFile() && extname(entry.name) === '.html') {
      files.push(relative(root, full));
    }
  }
  return files.sort();
}

// Pandoc writes inline math as `\(...\)` and display math as `\[...\]`
// inside the span; anything else is left as it is.
export function stripDelimiters(text) {
  const t = text.trim();
  const inline = t.match(/^\\\(([\s\S]*)\\\)$/);
  if (inline) return { tex: inline[1], display: false };
  const display = t.match(/^\\\[([\s\S]*)\\\]$/);
  if (display) return { tex: display[1], display: true };
  return { tex: t, display: false };
}

// The nearest enclosing element with an id, as the browser crawl reports.
function anchorIdOf(node) {
  for (let n = node; n && n.attributes; n = adaptor.parent(n)) {
    const id = adaptor.getAttribute(n, 'id');
    if (id) return id;
  }
  return null;
}

// The macros the page's inline scripts set for MathJax.
function macrosOf(doc) {
  const scripts = adaptor
    .tags(adaptor.root(doc), 'script')
    .filter((node) => !adaptor.getAttribute(node, 'src'))
    .map((node) => ({
      type: (adaptor.getAttribute(node, 'type') || '').trim().toLowerCase(),
      text: adaptor.textContent(node),
    }));
  return pageMacros(scripts);
}

export function readPage(html) {
  const doc = adaptor.parse(html, 'text/html');
  return { formulas: mathSpans(doc), macros: macrosOf(doc) };
}

function mathSpans(doc) {
  return adaptor
    .tags(adaptor.body(doc), 'span')
    .filter((node) => adaptor.hasClass(node, 'math'))
    .map((node) => ({
      ...stripDelimiters(adaptor.textContent(node)),
      displayClass: adaptor.hasClass(node, 'display'),
      anchorId: anchorIdOf(node),
    }));
}

// Typeset one page's formulas in order with a fresh TeX jax, so macros a
// page defines do not leak into the next page. Returns one entry per formula
// MathJax could not typeset.
export function checkPage({ formulas, macros }) {
  const errors = [];
  let current = null;
  const tex = new TeX({
    packages: PACKAGES,
    macros,
    formatError(jax, err) {
      errors.push({ anchorId: current.anchorId, message: `${err.message}: ${current.tex.trim().slice(0, 120)}` });
      return jax.formatError(err);
    },
  });
  const document = mathjax.document('', { InputJax: tex });
  const visitor = new SerializedMmlVisitor();
  const convert = (source) => document.convert(source, {
    display: current.display || current.displayClass, end: STATE.CONVERT,
  });
  for (const formula of formulas) {
    current = formula;
    const before = errors.length;
    try {
      convert(formula.tex);
      const sources = errors.length > before ? null : versions(formula.tex);
      if (!sources) continue;
      const shows = differ(...sources.map((source) => visitor.visitTree(convert(source))));
      errors.length = before; // Drop the errors of the two comparison runs.
      if (shows) errors.push({ anchorId: formula.anchorId, message: commentMessage(formula.tex) });
    } catch (err) {
      errors.push({ anchorId: formula.anchorId, message: `${err.message}: ${formula.tex.trim().slice(0, 120)}` });
    }
  }
  return errors;
}

export async function checkSite(siteDir) {
  const htmlFiles = await findHtmlFiles(siteDir);
  const results = [];
  let formulaCount = 0;
  for (const relPath of htmlFiles) {
    const page = readPage(await readFile(join(siteDir, relPath), 'utf8'));
    formulaCount += page.formulas.length;
    results.push({ relPath, errors: checkPage(page) });
  }
  return { pageCount: htmlFiles.length, formulaCount, results };
}

async function main() {
  const { siteDir, fail } = parseArgs(process.argv.slice(2));
  const siteStat = await stat(siteDir).catch(() => null);
  if (!siteStat?.isDirectory()) {
    console.error(`::error::check-equation-renders: site-dir "${siteDir}" is not a directory`);
    process.exitCode = 1;
    return;
  }

  const { pageCount, formulaCount, results } = await checkSite(siteDir);
  console.log(`check-equation-renders (static): examined ${formulaCount} formula(s) on ${pageCount} HTML page(s) under ${siteDir}`);
  if (formulaCount === 0) {
    // A site with no span.math (KaTeX, or math left untypeset by a filter)
    // would otherwise pass silently.
    console.log(`::warning::check-equation-renders (static): found no span.math formulas under ${siteDir}; nothing was checked`);
  }
  const level = fail ? 'error' : 'warning';
  let totalErrors = 0;
  for (const { relPath, errors } of results) {
    for (const { anchorId, message } of errors) {
      totalErrors += 1;
      const location = anchorId ? `${relPath}#${anchorId}` : relPath;
      console.log(`::${level} file=${escapeProperty(relPath)}::Equation render error at ${location}: ${message}`);
    }
  }
  if (totalErrors > 0) {
    console.log(`check-equation-renders (static): found ${totalErrors} equation render error(s).`);
    if (fail) process.exitCode = 1;
  } else {
    console.log('check-equation-renders (static): no equation render errors found.');
  }
}

// Compare real paths, so a symlinked or URL-encoded path still runs main()
// rather than exiting 0 with no output, which would read as a pass.
const isMain = process.argv[1]
  && realpathSync(fileURLToPath(import.meta.url)) === realpathSync(process.argv[1]);
if (isMain) {
  main().catch((err) => {
    console.error(`::error::check-equation-renders failed: ${err.stack || err.message}`);
    process.exitCode = 1;
  });
}
