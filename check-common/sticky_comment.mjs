// check-one-function-per-file: allow-multiple
// Keeps one comment, found by a hidden marker, on a pull request up to date.
// A workflow_run job's annotations land on the default branch, not on the pull
// request, so this comment is how a check run that way reaches the author.
// With nothing to report and no earlier comment, nothing is posted; an earlier
// comment is always edited, so a fixed problem never leaves a stale report.
// Shared by check-slide-overflow, check-pdf-margins and check-accessibility.
//
// Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_API_URL.

function apiRequest(method, path, body) {
  const api = process.env.GITHUB_API_URL || 'https://api.github.com';
  const headers = {
    Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
  };
  return fetch(`${api}${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined })
    .then(async (res) => {
      if (!res.ok) throw new Error(`${method} ${path}: HTTP ${res.status} ${await res.text()}`);
      return res.status === 204 ? null : res.json();
    });
}

async function findComment(repo, prNumber, marker) {
  for (let page = 1; ; page++) {
    const batch = await apiRequest('GET', `/repos/${repo}/issues/${prNumber}/comments?per_page=100&page=${page}`);
    const hit = batch.find((c) => c.body?.includes(marker));
    if (hit) return hit;
    if (batch.length < 100) return null;
  }
}

// label names the check in log lines; render() is called only when a comment
// is written, so it may assume there is something to say or an old comment.
export async function upsertStickyComment({ prNumber, marker, quiet, render, label }) {
  if (!/^\d+$/.test(prNumber ?? '')) throw new Error(`PR number must be digits, got '${prNumber}'`);
  const repo = process.env.GITHUB_REPOSITORY;
  const existing = await findComment(repo, prNumber, marker);
  if (quiet && !existing) {
    console.log(`${label}: nothing to report and no earlier comment.`);
    return;
  }
  const body = render();
  if (existing) {
    await apiRequest('PATCH', `/repos/${repo}/issues/comments/${existing.id}`, { body });
    console.log(`${label}: updated comment ${existing.html_url}`);
  } else {
    const made = await apiRequest('POST', `/repos/${repo}/issues/${prNumber}/comments`, { body });
    console.log(`${label}: posted comment ${made.html_url}`);
  }
}
