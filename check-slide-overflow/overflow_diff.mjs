// Pure helpers for check-slide-overflow, kept apart from the browser code so
// node:test can exercise them without Chromium.

// A slide is matched between two renders of the same deck by its title and
// by how many earlier slides of the deck share that title, not by its index:
// adding one slide near the top of a deck shifts every index after it.
export function slideKeys(slides) {
  const seen = new Map();
  return slides.map((slide) => {
    const title = slide.title ?? '';
    const n = seen.get(title) ?? 0;
    seen.set(title, n + 1);
    return `${title}\u0000${n}`;
  });
}

// The slides of `current` that overflow and did not overflow, or overflowed
// at least `growth` pixels less, in `baseline`. A deck missing from the
// baseline (a new page) reports every overflowing slide. Each argument maps a
// deck path to the list of that deck's measured slides, in deck order; a
// slide is { h, v, title, height, limit, tallest }.
export function newOverflows(current, baseline, { tolerance = 2, growth = 50 } = {}) {
  const found = [];
  for (const [deck, slides] of Object.entries(current)) {
    const keys = slideKeys(slides);
    const before = new Map();
    const baseSlides = baseline?.[deck];
    if (baseSlides) {
      const baseKeys = slideKeys(baseSlides);
      baseSlides.forEach((slide, i) => before.set(baseKeys[i], slide));
    }
    slides.forEach((slide, i) => {
      if (!overflows(slide, tolerance)) return;
      const old = before.get(keys[i]);
      const wasOver = old !== undefined && overflows(old, tolerance);
      if (baseSlides && wasOver && slide.height < old.height + growth) return;
      found.push({ deck, ...slide, previousHeight: old?.height ?? null });
    });
  }
  return found;
}

export function overflows(slide, tolerance = 2) {
  return slide.height > slide.limit + tolerance;
}

export function formatFinding(f) {
  const where = `${f.deck}#/${f.h}${f.v ? `/${f.v}` : ''}`;
  const title = f.title ? ` "${f.title}"` : '';
  const was = f.previousHeight === null ? '' : ` (was ${f.previousHeight}px)`;
  const block = f.tallestBlock
    ? `; its tallest block, ${f.tallestBlock}, is ${f.tallest}px`
    : '';
  return `Slide ${where}${title} is ${f.height}px tall${was}, taller than the ${f.limit}px frame${block}. ` +
    'Put a slidebreak between two of its blocks, or split a long box.';
}
