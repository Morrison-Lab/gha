// Run with: node --test check-slide-overflow/tests/test_overflow_diff.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { escapeCell } from '../../check-common/escape_cell.mjs';
import { formatFinding } from '../format_finding.mjs';
import { newOverflows } from '../new_overflows.mjs';
import { overflows } from '../overflows.mjs';
import { overflowsRight } from '../overflows_right.mjs';
import { renderComment } from '../render_comment.mjs';
import { slideKeys } from '../slide_keys.mjs';

const slide = (title, height, extra = {}) => ({
  h: 0, v: 0, title, height, limit: 700, tallest: height, tallestBlock: 'div.remark#rem-x', ...extra,
});

test('a slide within the tolerance does not overflow', () => {
  assert.equal(overflows(slide('a', 702)), false);
  assert.equal(overflows(slide('a', 703)), true);
});

test('repeated titles get distinct keys in deck order', () => {
  assert.deepEqual(slideKeys([slide('A', 1), slide('B', 1), slide('A', 1)]), ['A\u00000', 'B\u00000', 'A\u00001']);
});

test('with no baseline every overflowing slide is reported', () => {
  const found = newOverflows({ 'a-slides.html': [slide('A', 900), slide('B', 300)] }, null);
  assert.deepEqual(found.map((f) => f.title), ['A']);
  assert.equal(found[0].previousHeight, null);
});

test('a slide that already overflowed by about as much is not reported', () => {
  const current = { 'a-slides.html': [slide('A', 920)] };
  const baseline = { 'a-slides.html': [slide('A', 900)] };
  assert.deepEqual(newOverflows(current, baseline), []);
});

test('a slide that grew by the growth threshold or more is reported', () => {
  const current = { 'a-slides.html': [slide('A', 950)] };
  const baseline = { 'a-slides.html': [slide('A', 900)] };
  const found = newOverflows(current, baseline);
  assert.equal(found.length, 1);
  assert.equal(found[0].previousHeight, 900);
});

test('a slide that newly overflows is reported, matched by title not index', () => {
  // A new slide at the top shifts every index; "B" was short and is now long.
  const current = { 'a-slides.html': [slide('New', 200), slide('A', 900), slide('B', 800)] };
  const baseline = { 'a-slides.html': [slide('A', 900), slide('B', 400)] };
  assert.deepEqual(newOverflows(current, baseline).map((f) => f.title), ['B']);
});

test('a deck missing from the baseline reports every overflowing slide', () => {
  const current = { 'new-slides.html': [slide('A', 900)] };
  const baseline = { 'old-slides.html': [slide('A', 900)] };
  assert.equal(newOverflows(current, baseline).length, 1);
});

test('a slide past the right edge is its own finding, compared by how far past it runs', () => {
  const wide = (pastRight) => ({ 'a-slides.html': [slide('A', 300, { pastRight, widestBlock: 'mjx-container' })] });
  assert.equal(overflowsRight(slide('a', 300, { pastRight: 2 })), false);
  assert.equal(overflowsRight(slide('a', 300)), false);
  assert.deepEqual(newOverflows(wide(300), null).map((f) => [f.kind, f.previousPastRight]), [['width', null]]);
  assert.deepEqual(newOverflows(wide(300), wide(0)).map((f) => f.previousPastRight), [0]);
  assert.deepEqual(newOverflows(wide(320), wide(300)), []);
  assert.equal(newOverflows(wide(350), wide(300)).length, 1);
});

test('the comment says what the right-edge findings were compared with', () => {
  const f = { kind: 'width', deck: 'a-slides.html', ...slide('A', 300, { pastRight: 60, widestBlock: 'table' }), previousPastRight: 0 };
  assert.match(renderComment({ findings: [f] }), /1 slide\(s\) newly run past the right edge of the slide or of a column, or run at least 50px farther/);
  assert.match(renderComment({ findings: [f], baseline: false }), /1 slide\(s\) run past the right edge of the slide or of a column\./);
  assert.match(renderComment({ findings: [f] }), /\| 60px \|/);
  assert.match(renderComment({ findings: [{ ...f, pastBox: 'div.column' }] }), /\| 60px \(of div\.column\) \|/);
});

test('a slide past both edges is reported once for each', () => {
  const both = { 'a-slides.html': [slide('A', 900, { pastRight: 40, widestBlock: 'pre' })] };
  const found = newOverflows(both, null);
  assert.deepEqual(found.map((f) => f.kind), ['height', 'width']);
  assert.match(formatFinding(found[1]), /runs 40px past the right edge of the slide, at pre\./);
  assert.match(formatFinding({ ...found[1], pastBox: 'div.column' }), /runs 40px past the right edge of div\.column, at pre\./);
  const body = renderComment({ findings: found, baseline: false });
  assert.ok(body.includes('| a-slides.html#/0 (A) | 900px of 700px | new |'), body);
  assert.ok(body.includes('| a-slides.html#/0 (A) | 40px | new | pre |'), body);
  const onlyWide = renderComment({ findings: [found[1]] });
  assert.ok(!onlyWide.includes('Tallest block') && !onlyWide.includes('no slide newly'), onlyWide);
});

test('the finding names the slide, its height and the block to split', () => {
  const text = formatFinding({ deck: 'c/x-slides.html', ...slide('Intro', 900, { h: 2, v: 1 }), previousHeight: null });
  assert.match(text, /c\/x-slides\.html#\/2\/1 "Intro" is 900px tall, taller than the 700px frame/);
  assert.match(text, /div\.remark#rem-x/);
});

test('a table cell escapes backslashes before pipes', () => {
  assert.equal(escapeCell('a | b'), 'a \\| b');
  // A trailing backslash must not swallow the escape of the pipe after it.
  assert.equal(escapeCell('a\\|b'), 'a\\\\\\|b');
});

test('a table cell cannot link, tag, close a code span or mention anyone', () => {
  assert.equal(escapeCell('[x](y) <b> `c` @me'), '\\[x\\](y) \\<b\\> \\`c\\` @​me');
  assert.equal(escapeCell('a\nb'), 'a b');
});

test('a long table cell is cut', () => {
  assert.equal(escapeCell('x'.repeat(130)), `${'x'.repeat(120)}...`);
  assert.equal(escapeCell('abcdef', 3), 'abc...');
});

test('a deck path cannot end the link target or start a mention', () => {
  const finding = { ...slide('t', 900), deck: 'x).html)@user', previousHeight: null };
  const body = renderComment({ findings: [finding] }, 'https://example.org/pr/');
  assert.ok(body.includes('(https://example.org/pr/x%29.html%29%40user#/0)'));
  assert.ok(!body.includes(')@user'));
});

test('the all-clear names what was compared', () => {
  assert.match(renderComment({ baseline: true }), /newly runs past/);
  const noBase = renderComment({ baseline: false });
  assert.ok(noBase.includes('no slide runs past its bottom or right edge.'));
  assert.ok(!noBase.includes('already ran past'));
});

test('a deck with formulas left as TeX withholds the all-clear', () => {
  const body = renderComment({ partial: [{ deck: 'a.html', left: 1, total: 3 }] });
  assert.match(body, /Partly checked:\*\* 1 deck/);
  assert.match(body, /- a\.html: 1 of 3 formula/);
  assert.ok(!body.includes('no slide'));
});

test('errors and skipped decks withhold the all-clear', () => {
  const body = renderComment({ errors: [{ deck: 'a.html', message: 'boom' }], skipped: ['b.html'] });
  assert.match(body, /Not checked/);
  assert.match(body, /Not compared/);
  assert.ok(!body.includes('no slide'));
});
