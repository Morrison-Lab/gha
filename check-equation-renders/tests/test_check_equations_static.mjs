// Tests for check_equations_static.mjs (gha#2108). Run with
// `node --test check-equation-renders/tests/test_check_equations_static.mjs`
// (Node 22 runs no cases from a bare directory path) after `npm ci` in
// check-equation-renders/.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { checkPage, checkSite, readPage, stripDelimiters } from '../check_equations_static.mjs';
import { stripComments } from '../math_comments.mjs';

const page = (body) => `<!DOCTYPE html><html><head><title>t</title></head><body>${body}</body></html>`;
const inline = (tex) => `<span class="math inline">\\(${tex}\\)</span>`;
const display = (tex) => `<span class="math display">\\[${tex}\\]</span>`;

function errorsOn(body) {
  return checkPage(readPage(page(body)));
}

test('strips inline and display delimiters', () => {
  assert.deepEqual(stripDelimiters('\\(x^2\\)'), { tex: 'x^2', display: false });
  assert.deepEqual(stripDelimiters(' \\[a = b\\] '), { tex: 'a = b', display: true });
});

test('well-formed formulas pass', () => {
  assert.deepEqual(errorsOn(`<p>${inline('\\frac{a}{b} + \\alpha')}</p>${display('\\sum_{i=1}^n x_i')}`), []);
});

test('a missing close brace is reported with its anchor', () => {
  const errors = errorsOn(`<div id="eq-a">${display('\\frac{a}{b')}</div>`);
  assert.equal(errors.length, 1);
  assert.equal(errors[0].anchorId, 'eq-a');
  assert.match(errors[0].message, /brace/i);
});

test('an undefined macro is reported, not rendered as text', () => {
  const errors = errorsOn(`<p>${inline('\\foo{x}')}</p>`);
  assert.equal(errors.length, 1);
  assert.match(errors[0].message, /Undefined control sequence \\foo/);
});

test('a macro defined earlier on the page is known to later formulas', () => {
  const macros = `<div class="hidden">${display('\\newcommand{\\outvar}{Y}')}</div>`;
  assert.deepEqual(errorsOn(`${macros}<p>${inline('\\outvar')}</p>`), []);
});

test('a macro used before it is defined is reported', () => {
  const macros = `<div class="hidden">${display('\\newcommand{\\outvar}{Y}')}</div>`;
  assert.equal(errorsOn(`<p>${inline('\\outvar')}</p>${macros}`).length, 1);
});

test('HTML entities inside a formula are decoded before parsing', () => {
  assert.deepEqual(errorsOn(`<p>${inline('a &lt; b')}</p>`), []);
  assert.equal(errorsOn(`<p>${inline('\\frac{a &lt; b')}</p>`).length, 1);
});

// Pandoc escapes the < and > of a formula.
const allow = '% &lt;!-- check-index-parens: allow: an order statistic --&gt;';

test('a comment between two arguments is reported', () => {
  // The formula of Morrison-Lab/rme#2055.
  const errors = errorsOn(`<div id="eq-w">${display(`W = \\frac{a^2} ${allow}\n{b},`)}</div>`);
  assert.equal(errors.length, 1);
  assert.equal(errors[0].anchorId, 'eq-w');
  assert.match(errors[0].message, /% comment shows .*order statistic/);
});

test('a comment that MathJax drops passes', () => {
  assert.deepEqual(errorsOn(display(`a &= b ${allow}\n\\\\ {c} &= d`).replaceAll('&', '')), []);
  assert.deepEqual(errorsOn(display(`\\frac{a}{b} ${allow}\n+ c`)), []);
  assert.deepEqual(errorsOn(display(`\\frac{a}{b} ${allow}\n{c}`)), []);
  assert.deepEqual(errorsOn(display(`\\label{eq-x} x ${allow}\n+ y`)), []);
});

test('a percent sign is not a comment', () => {
  assert.equal(stripComments('50\\% {x} \\\\% note\ny'), '50\\% {x} \\\\\ny');
  assert.deepEqual(errorsOn(display('\\frac{50\\%}{x}')), []);
});

test('a formula with a comment and an error is reported once', () => {
  assert.equal(errorsOn(display(`\\foo ${allow}\n{x}`)).length, 1);
});

test('math outside span.math is not read', () => {
  assert.deepEqual(errorsOn('<p>\\(\\foo\\)</p><code>\\(\\bar\\)</code>'), []);
});

// The errors on a page whose head holds `script` and whose body holds
// one formula.
function errorsWithScript(script, formula = '\\RR', attributes = '') {
  const html = `<!DOCTYPE html><html><head><script${attributes}>${script}</script></head>`
    + `<body><p>${inline(formula)}</p></body></html>`;
  return checkPage(readPage(html)).map((error) => error.message);
}

const configuredMacros = {
  // What the lab's tools/build_math_macros.py writes.
  'a generated header': 'window.MathJax = window.MathJax || {};\nwindow.MathJax.tex = window.MathJax.tex || {};\n'
    + 'window.MathJax.tex.macros = Object.assign({}, window.MathJax.tex.macros || {},\n  {"RR": "\\\\mathbb{R}"});',
  'one config object': "window.MathJax = { loader: { load: ['[tex]/ams'] }, tex: { macros: { RR: '\\\\mathbb{R}', }, }, };",
  'a bare MathJax': 'MathJax = { tex: { macros: { RR: "\\\\mathbb{R}" } } };',
  'one macro at a time': 'window.MathJax.tex.macros.RR = "\\\\mathbb{R}";',
  'a string key': 'window["MathJax"] = { "tex": { "macros": { "RR": "\\\\mathbb{R}" } } };',
  'a named object': 'const macros = { RR: "\\\\mathbb" + "{R}" }; window.MathJax = { tex: { macros } };',
  'a spread': 'const base = { RR: `\\\\mathbb{R}` }; window.MathJax = { tex: { macros: { ...base } } };',
  'a function called at once': '(function () { window.MathJax = { tex: { macros: { RR: "\\\\mathbb{R}" } } }; })();',
  'a bare Object.assign': 'window.MathJax = { tex: {} }; Object.assign(window.MathJax.tex, { macros: { RR: "\\\\mathbb{R}" } });',
  'an unknown source beside a known one': 'MathJax = { tex: { macros: Object.assign({}, load(), { RR: "\\\\mathbb{R}" }) } };',
  'an unknown value set later': 'MathJax = { tex: { macros: { RR: "\\\\mathbb{R}" } } }; MathJax.tex.macros = load();',
};
for (const [name, script] of Object.entries(configuredMacros)) {
  test(`a macro set for MathJax in ${name} is known`, () => {
    assert.deepEqual(errorsWithScript(script), []);
    assert.match(errorsWithScript(script, '\\foo')[0], /Undefined control sequence \\foo/);
  });
}

test('a configured macro takes its arguments and its default', () => {
  const script = 'MathJax = { tex: { macros: { pair: ["(#1, #2)", 2], pow: ["#2^{#1}", 2, "2"] } } };';
  assert.deepEqual(errorsWithScript(script, '\\pair{a}{b} \\pow{x} \\pow[3]{x}'), []);
  assert.equal(errorsWithScript(script, '\\pair{a}').length, 1);
});

test('a configured macro with delimiters around its arguments is known', () => {
  const script = 'MathJax = { tex: { macros: { f: ["[#1]", 1, ["(", ")"]], g: ["#1/#2", 2, ["(", ",", ")"]] } } };';
  assert.deepEqual(errorsWithScript(script, '\\f(x) \\g(a,b)'), []);
  assert.match(errorsWithScript(script, '\\f[x]')[0], /doesn't match its definition/);
});

test('a configured macro may give its argument count as text', () => {
  const script = 'MathJax = { tex: { macros: { half: ["#1/2", "1"] } } };';
  assert.deepEqual(errorsWithScript(script, '\\half{x}'), []);
});

const unsetMacros = {
  'a comment': '// MathJax = { tex: { macros: { RR: "x" } } };',
  'a string': 'const note = \'MathJax = { tex: { macros: { RR: "x" } } }\';',
  'another object': 'window.MathJax = {}; const other = { tex: { macros: { RR: "x" } } };',
  'a script that does not parse': 'MathJax = { tex: { macros: { RR: "x" } } }; if (',
  'a value that needs the page to run': 'MathJax = { tex: { macros: { RR: load() } } };',
  'a macro object replaced later': 'MathJax = { tex: { macros: { RR: "x" } } }; MathJax.tex.macros = {};',
  'a value that is not a macro': 'MathJax = { tex: { macros: { RR: 3, SS: [], TT: ["x", "one"], UU: ["x", 1, [load()]] } } };',
};
for (const [name, script] of Object.entries(unsetMacros)) {
  test(`a macro named only in ${name} is still reported`, () => {
    assert.match(errorsWithScript(script)[0], /Undefined control sequence \\RR/);
  });
}

test('a script that is data, or loaded from a file, sets no macro', () => {
  const script = 'MathJax = { tex: { macros: { RR: "x" } } };';
  assert.equal(errorsWithScript(script, '\\RR', ' type="application/json"').length, 1);
  assert.equal(errorsWithScript(script, '\\RR', ' src="a.js"').length, 1);
  assert.deepEqual(errorsWithScript(script, '\\RR', ' type="module"'), []);
});

test('page scripts are read, never run', () => {
  const script = 'globalThis.pageScriptRan = true; MathJax = { tex: { macros: { RR: "x", "__proto__": "y" } } };';
  assert.deepEqual(errorsWithScript(script), []);
  assert.equal(globalThis.pageScriptRan, undefined);
  assert.equal({}.RR, undefined);
});

test('checkSite keeps one page\'s macros out of the next page and counts formulas', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'cer-static-'));
  await mkdir(join(dir, 'sub'));
  await writeFile(join(dir, 'a.html'), page(`${display('\\newcommand{\\outvar}{Y}')}${inline('\\outvar')}`));
  await writeFile(join(dir, 'sub', 'b.html'), page(inline('\\outvar')));
  const { pageCount, formulaCount, results } = await checkSite(dir);
  assert.equal(pageCount, 2);
  assert.equal(formulaCount, 3);
  assert.deepEqual(results.map((r) => [r.relPath, r.errors.length]), [['a.html', 0], [join('sub', 'b.html'), 1]]);
});
