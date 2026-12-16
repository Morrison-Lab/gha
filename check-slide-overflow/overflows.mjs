// Whether a measured slide is taller than its frame by more than `tolerance`
// pixels.
export function overflows(slide, tolerance = 2) {
  return slide.height > slide.limit + tolerance;
}
