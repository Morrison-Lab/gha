// Whether a measured slide has content past its right edge by more than
// `tolerance` pixels.
export function overflowsRight(slide, tolerance = 2) {
  return (slide.pastRight ?? 0) > tolerance;
}
