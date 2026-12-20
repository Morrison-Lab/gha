// Run with: node --test check-accessibility/tests/test_new_violations.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { newViolations } from '../new_violations.mjs';
import { MARKER, renderComment } from '../render_comment.mjs';

const violation = (rule, targets, extra = {}) => ({
  theme: '',
  rule,
  impact: 'serious',
  help: `help for ${rule}`,
  helpUrl: `https://dequeuniversity.com/rules/axe/4.14/${rule}?application=axeAPI`,
  targets,
  ...extra,
});

test('with no baseline every violation is reported', () => {
  const found = newViolations({ 'a.html': [violation('image-alt', ['img'])] }, null);
  assert.equal(found.length, 1);
  assert.equal(found[0].page, 'a.html');
  assert.equal(found[0].previousCount, null);
  assert.deepEqual(found[0].newTargets, ['img']);
});

test('a violation the baseline already has on as many elements is not reported', () => {
  const current = { 'a.html': [violation('color-contrast', ['p:nth-child(2)', 'p:nth-child(3)'])] };
  const baseline = { 'a.html': [violation('color-contrast', ['p:nth-child(1)', 'p:nth-child(2)'])] };
  assert.deepEqual(newViolations(current, baseline), []);
});

test('a violation that fails on more elements than before is reported with the new ones', () => {
  const current = { 'a.html': [violation('color-contrast', ['p.a', 'p.b'])] };
  const baseline = { 'a.html': [violation('color-contrast', ['p.a'])] };
  const found = newViolations(current, baseline);
  assert.equal(found.length, 1);
  assert.equal(found[0].previousCount, 1);
  assert.deepEqual(found[0].newTargets, ['p.b']);
});

test('a rule the baseline page does not fail is reported', () => {
  const current = { 'a.html': [violation('image-alt', ['img'])] };
  const baseline = { 'a.html': [violation('color-contrast', ['p'])] };
  const found = newViolations(current, baseline);
  assert.deepEqual(found.map((f) => f.rule), ['image-alt']);
  assert.equal(found[0].previousCount, null);
});

test('a page the baseline lacks reports every violation', () => {
  const current = { 'new.html': [violation('image-alt', ['img'])] };
  const baseline = { 'a.html': [violation('image-alt', ['img'])] };
  assert.equal(newViolations(current, baseline).length, 1);
});

test('the same rule in another theme is compared separately', () => {
  const current = { 'a.html': [violation('color-contrast', ['p'], { theme: 'dark' })] };
  const baseline = { 'a.html': [violation('color-contrast', ['p'], { theme: 'light' })] };
  const found = newViolations(current, baseline);
  assert.equal(found.length, 1);
  assert.equal(found[0].theme, 'dark');
});

test('a clean comment with a baseline names what was compared', () => {
  const body = renderComment({ findings: [], errors: [], skipped: [], baseline: true });
  assert.ok(body.startsWith(MARKER));
  assert.match(body, /no violation that the published site does not already have/);
});

test('a clean comment without a baseline does not claim a comparison', () => {
  const body = renderComment({ findings: [], errors: [], skipped: [], baseline: false });
  assert.match(body, /axe-core found no violation\./);
  assert.doesNotMatch(body, /published site/);
});

test('a finding row links the page and axe help, and lists the new elements', () => {
  const findings = newViolations({ 'chapters/a.html': [violation('image-alt', ['img.a', 'img.b', 'img.c', 'img.d'])] }, null);
  const body = renderComment({ findings, errors: [], skipped: [], baseline: false }, 'https://example.org/pr-preview/pr-1/');
  assert.match(body, /\| \[chapters\/a\.html\]\(https:\/\/example\.org\/pr-preview\/pr-1\/chapters\/a\.html\) \|/);
  assert.match(body, /\[image-alt\]\(https:\/\/dequeuniversity\.com\/rules\/axe\/4\.14\/image-alt\?application=axeAPI\)/);
  assert.match(body, /img\.a; img\.b; img\.c; and 1 more \| new \|/);
  assert.doesNotMatch(body, /no violation/);
});

test('a help URL off dequeuniversity.com is shown as text, not a link', () => {
  const findings = newViolations({ 'a.html': [violation('x', ['p'], { helpUrl: 'https://evil.example/x' })] }, null);
  const body = renderComment({ findings, errors: [], skipped: [], baseline: false });
  assert.doesNotMatch(body, /evil\.example/);
  assert.match(body, /\| x \|/);
});

test('a page path cannot end the link target or start a mention', () => {
  const findings = newViolations({ 'a) @b.html': [violation('image-alt', ['img'])] }, null);
  const body = renderComment({ findings, errors: [], skipped: [], baseline: false }, 'https://example.org');
  assert.match(body, /\(https:\/\/example\.org\/a%29%20%40b\.html\)/);
});

test('the theme shows beside the page', () => {
  const findings = newViolations({ 'a.html': [violation('color-contrast', ['p'], { theme: 'dark' })] }, null);
  const body = renderComment({ findings, errors: [], skipped: [], baseline: false });
  assert.match(body, /\| a\.html \(dark\) \|/);
});

test('pages that could not be checked or compared are listed and suppress the all-clear', () => {
  const body = renderComment({
    findings: [],
    errors: [{ page: 'b.html', message: 'page failed to load' }],
    skipped: ['c.html'],
    baseline: true,
  });
  assert.match(body, /\*\*Not checked:\*\* 1 page/);
  assert.match(body, /- b\.html: page failed to load/);
  assert.match(body, /\*\*Not compared:\*\* 1 page/);
  assert.match(body, /- c\.html/);
  assert.doesNotMatch(body, /no violation/);
});
