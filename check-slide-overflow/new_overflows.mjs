import { overflows } from './overflows.mjs';
import { overflowsRight } from './overflows_right.mjs';
import { slideKeys } from './slide_keys.mjs';

// The slides of `current` that overflow and did not overflow, or overflowed
// at least `growth` pixels less, in `baseline`. A deck missing from the
// baseline (a new page) reports every overflowing slide. Each argument maps a
// deck path to the list of that deck's measured slides, in deck order; a
// slide is { h, v, title, height, limit, tallest, pastRight }.
// A slide can be reported twice: once with `kind: 'height'`, past the bottom
// edge, and once with `kind: 'width'`, past the right edge.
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
      const old = before.get(keys[i]);
      const isNew = (over, size) =>
        over(slide, tolerance) && !(old && over(old, tolerance) && slide[size] < old[size] + growth);
      if (isNew(overflows, 'height')) {
        found.push({ kind: 'height', deck, ...slide, previousHeight: old?.height ?? null });
      }
      if (isNew(overflowsRight, 'pastRight')) {
        found.push({ kind: 'width', deck, ...slide, previousPastRight: old?.pastRight ?? null });
      }
    });
  }
  return found;
}
