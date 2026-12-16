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
