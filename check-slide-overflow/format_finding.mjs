// The message for one overflowing slide, as the step summary and the PR
// comment print it.
export function formatFinding(f) {
  const where = `${f.deck}#/${f.h}${f.v ? `/${f.v}` : ''}`;
  const title = f.title ? ` "${f.title}"` : '';
  if (f.kind === 'width') {
    const before = f.previousPastRight ? ` (was ${f.previousPastRight}px)` : '';
    return `Slide ${where}${title} runs ${f.pastRight}px past the right edge of ${f.pastBox || 'the slide'}${before}, at ${f.widestBlock}. ` +
      'Break the formula or code over several lines, or narrow the table or image.';
  }
  const was = f.previousHeight === null ? '' : ` (was ${f.previousHeight}px)`;
  const block = f.tallestBlock
    ? `; its tallest block, ${f.tallestBlock}, is ${f.tallest}px`
    : '';
  return `Slide ${where}${title} is ${f.height}px tall${was}, taller than the ${f.limit}px frame${block}. ` +
    'Put a slidebreak between two of its blocks, or split a long box.';
}
