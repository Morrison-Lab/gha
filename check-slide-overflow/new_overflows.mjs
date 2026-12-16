import { overflows } from './overflows.mjs';
import { slideKeys } from './slide_keys.mjs';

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
