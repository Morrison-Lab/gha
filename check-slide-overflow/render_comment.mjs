// The body of check-slide-overflow's pull request comment: a table of
// findings, then the decks that could not be measured, in full or in part, or
// compared. The all-clear line is written only when there is none of these, and
// says only what the check compared: newly overflowing slides when there was a
// baseline, and every overflowing slide when there was not.
import { escapeCell } from '../check-common/escape_cell.mjs';

export const MARKER = '<!-- check-slide-overflow -->';

// `base` is the deployed preview's root; without it, slides are not linked.
// The deck path comes from the preview artifact, which a pull request
// controls, so every character that could end the Markdown link target or
// start a mention is percent-encoded, not only what encodeURI encodes.
export function renderComment({ findings: all = [], errors = [], partial = [], skipped = [], growth = 50, baseline = true }, base = '') {
  const root = base.replace(/\/$/, '');
  const findings = all.filter((f) => f.kind !== 'width');
  const wide = all.filter((f) => f.kind === 'width');
  const slideCell = (f) => {
    const anchor = `#/${f.h}${f.v ? `/${f.v}` : ''}`;
    const label = `${escapeCell(f.deck)}${anchor}${f.title ? ` (${escapeCell(f.title)})` : ''}`;
    const path = encodeURI(f.deck).replace(/[()@<>[\]|`]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
    return root ? `[${label}](${root}/${path}${anchor})` : label;
  };
  const lines = [MARKER];
  if (all.length === 0 && errors.length === 0 && partial.length === 0 && skipped.length === 0) {
    lines.push(
      baseline
        ? `**Slide overflow:** no slide newly runs past its bottom or right edge or grew by ${growth}px or more. ` +
            'Slides that already ran past it are not listed.'
        : '**Slide overflow:** no slide runs past its bottom or right edge.',
    );
  }
  if (findings.length > 0) {
    lines.push(
      baseline
        ? `**Slide overflow:** ${findings.length} slide(s) run past the bottom of the screen ` +
            `that did not before, or grew by ${growth}px or more `
        : `**Slide overflow:** ${findings.length} slide(s) run past the bottom of the screen `,
    );
    lines[lines.length - 1] +=
      '([psw: fit each slide on one screen](https://morrison-lab.github.io/psw/chapters/teaching-layout.html#structure-slides-for-the-reader)).';
    lines.push(
      'Put a `{{< slidebreak >}}` between two blocks of each slide, or split its tallest box.',
      '',
      '| Slide | Height | Was | Tallest block |',
      '| --- | --- | --- | --- |',
    );
  }
  for (const f of findings) {
    const was = f.previousHeight === null ? 'new' : `${f.previousHeight}px`;
    const block = f.tallestBlock ? `${escapeCell(f.tallestBlock)} (${f.tallest}px)` : '';
    lines.push(`| ${slideCell(f)} | ${f.height}px of ${f.limit}px | ${was} | ${block} |`);
  }
  if (wide.length > 0) {
    lines.push(
      ...(findings.length > 0 ? [''] : []),
      `**Slide overflow:** ${wide.length} slide(s) ` +
        (baseline
          ? `newly run past the right edge of the slide or of a column, or run at least ${growth}px farther past it than before.`
          : 'run past the right edge of the slide or of a column.'),
      'Break the formula or code over several lines, or narrow the table or image.',
      '',
      '| Slide | Past the right edge | Was | Widest block |',
      '| --- | --- | --- | --- |',
    );
  }
  for (const f of wide) {
    const was = f.previousPastRight === null ? 'new' : `${f.previousPastRight}px`;
    lines.push(`| ${slideCell(f)} | ${f.pastRight}px${f.pastBox ? ` (of ${escapeCell(f.pastBox)})` : ''} | ${was} | ${escapeCell(f.widestBlock ?? '')} |`);
  }
  if (errors.length > 0) {
    lines.push('', `**Not checked:** ${errors.length} deck(s) could not be measured, so their slides were not checked.`, '');
    for (const { deck, message } of errors) lines.push(`- ${escapeCell(deck)}: ${escapeCell(message, 300)}`);
  }
  if (partial.length > 0) {
    lines.push('', `**Partly checked:** ${partial.length} deck(s) have formulas that were not typeset, so the width of those formulas was not checked.`, '');
    for (const { deck, left, total } of partial) lines.push(`- ${escapeCell(deck)}: ${left} of ${total} formula(s)`);
  }
  if (skipped.length > 0) {
    lines.push('', `**Not compared:** ${skipped.length} deck(s) could not be measured on the published site, so there was nothing to compare against.`, '');
    for (const deck of skipped) lines.push(`- ${escapeCell(deck)}`);
  }
  lines.push('', '---', '_Posted by the `check-slide-overflow` workflow ([Morrison-Lab/gha](https://github.com/Morrison-Lab/gha))._');
  return `${lines.join('\n')}\n`;
}
