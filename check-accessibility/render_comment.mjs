// check-one-function-per-file: allow-multiple
// The body of check-accessibility's pull request comment: a table of the
// axe-core violations the pull request added, then the pages that could not
// be checked or compared. The all-clear line is written only when there is
// none of these, and says only what the check compared: new violations when
// there was a baseline, and every violation when there was not.
import { escapeCell } from '../check-common/escape_cell.mjs';

export const MARKER = '<!-- check-accessibility -->';

const SHOWN_TARGETS = 3;

// A page path comes from the preview artifact, which a pull request controls,
// so every character that could end the Markdown link target or start a
// mention is percent-encoded, not only what encodeURI encodes.
function pageLink(page, root, theme) {
  const label = `${escapeCell(page)}${theme ? ` (${escapeCell(theme)})` : ''}`;
  if (!root) return label;
  const path = encodeURI(page).replace(/[()@<>[\]|`]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
  return `[${label}](${root}/${path})`;
}

// axe's own help page for the rule, when its URL is an https link on
// dequeuniversity.com; anything else is shown as text.
function ruleCell(f) {
  const rule = escapeCell(f.rule);
  const safe = /^https:\/\/dequeuniversity\.com\/rules\/axe\/[\w./-]+(\?[\w=&.-]*)?$/.test(f.helpUrl ?? '');
  return safe ? `[${rule}](${f.helpUrl})` : rule;
}

function elementsCell(f) {
  const shown = f.newTargets.slice(0, SHOWN_TARGETS).map((t) => escapeCell(t, 80));
  const more = f.newTargets.length - shown.length;
  return `${shown.join('; ')}${more > 0 ? `; and ${more} more` : ''}`;
}

export function renderComment({ findings = [], errors = [], skipped = [], baseline = true }, base = '') {
  const root = base.replace(/\/$/, '');
  const lines = [MARKER];
  if (findings.length === 0 && errors.length === 0 && skipped.length === 0) {
    lines.push(
      baseline
        ? '**Accessibility:** axe-core found no violation that the published site does not already have.'
        : '**Accessibility:** axe-core found no violation.',
    );
  }
  if (findings.length > 0) {
    lines.push(
      baseline
        ? `**Accessibility:** axe-core found ${findings.length} violation(s) that the published site does not have, ` +
            'or that fail on more elements than before.'
        : `**Accessibility:** axe-core found ${findings.length} violation(s).`,
      'Each rule links to axe\'s explanation of how to fix it.',
      '',
      '| Page | Rule | Impact | Elements | Was |',
      '| --- | --- | --- | --- | --- |',
    );
  }
  for (const f of findings) {
    const was = f.previousCount === null ? 'new' : `${f.previousCount} element(s)`;
    lines.push(
      `| ${pageLink(f.page, root, f.theme)} | ${ruleCell(f)} | ${escapeCell(f.impact ?? '')} | ${elementsCell(f)} | ${was} |`,
    );
  }
  if (errors.length > 0) {
    lines.push('', `**Not checked:** ${errors.length} page(s) could not be loaded, so they were not checked.`, '');
    for (const { page, message } of errors) lines.push(`- ${escapeCell(page)}: ${escapeCell(message, 300)}`);
  }
  if (skipped.length > 0) {
    lines.push('', `**Not compared:** ${skipped.length} page(s) could not be loaded on the published site, so there was nothing to compare against.`, '');
    for (const page of skipped) lines.push(`- ${escapeCell(page)}`);
  }
  lines.push('', '---', '_Posted by the `check-accessibility` workflow ([Morrison-Lab/gha](https://github.com/Morrison-Lab/gha))._');
  return `${lines.join('\n')}\n`;
}
