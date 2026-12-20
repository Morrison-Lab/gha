// The accessibility violations of `current` that the baseline does not have.
// Each argument maps a page path to that page's list of violations, one per
// theme and axe rule: { theme, rule, impact, help, helpUrl, targets }, where
// `targets` lists the CSS selectors of the failing elements.
//
// A violation is reported when its page is missing from the baseline (a new
// page), when the baseline page has no violation of that rule in that theme,
// or when more elements fail it than before. A baseline of null reports every
// violation. Each finding carries `previousCount` (null when the rule did not
// fail before) and `newTargets`, the failing elements the baseline did not
// list, so a reader sees which elements the pull request added.
export function newViolations(current, baseline) {
  const found = [];
  for (const [page, violations] of Object.entries(current)) {
    const basePage = baseline?.[page];
    const before = new Map();
    for (const v of basePage ?? []) before.set(`${v.theme}\u0000${v.rule}`, v);
    for (const v of violations) {
      const old = before.get(`${v.theme}\u0000${v.rule}`);
      if (basePage && old && v.targets.length <= old.targets.length) continue;
      const oldTargets = new Set(old?.targets ?? []);
      found.push({
        page,
        ...v,
        previousCount: old ? old.targets.length : null,
        newTargets: v.targets.filter((t) => !oldTargets.has(t)),
      });
    }
  }
  return found;
}
