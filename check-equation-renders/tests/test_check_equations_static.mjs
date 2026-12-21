// Tests for check_equations_static.mjs (gha#2108). Run with
// `node --test check-equation-renders/tests/test_check_equations_static.mjs`
// (Node 22 runs no cases from a bare directory path) after `npm ci` in
// check-equation-renders/.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { checkFormulas, checkSite, mathSpans, stripDelimiters } from '../check_equations_static.mjs';

const page = (body) => `<!DOCTYPE html><html><head><title>t</title></head><body>${body}</body></html>`;
const inline = (tex) => `<span class="math inline">\\(${tex}\\)</span>`;
const display = (tex) => `<span class="math display">\\[${tex}\\]</span>`;

function errorsOn(body) {
  return checkFormulas(mathSpans(page(body)));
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

test('math outside span.math is not read', () => {
  assert.deepEqual(errorsOn('<p>\\(\\foo\\)</p><code>\\(\\bar\\)</code>'), []);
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
