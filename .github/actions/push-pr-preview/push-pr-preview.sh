#!/usr/bin/env bash
# Deploy or remove one pull request's preview on the preview branch.
#
# pr-preview-action's deploy checks out the whole gh-pages tree.
# With 21 open previews that is about 37,000 files, and on a slow
# runner disk the checkout alone took about 9 minutes, so every deploy
# hit the 10-minute step limit (lds runs 46254761347 and 46256124538,
# 2026-11-29, gha#2226).
# This script fetches the branch with no history and no file contents
# (a partial clone), and checks out only `pr-preview/pr-<N>/`,
# so its cost follows the size of one preview, not of the site.
# Against lds's gh-pages it took 26 s.
# It commits on the fetched tip and pushes without force; when another
# deploy pushed in between, the push is rejected, and it fetches again
# and redoes the copy, up to 5 times.
# Each phase prints its name and the time before it starts, so the last
# line of a hung step's log names the phase that hung (gha#2554).
#
# Environment: ACTION (deploy or remove), PR_NUMBER, SOURCE_DIR (deploy only),
# GH_TOKEN, BRANCH, and the runner's RUNNER_TEMP, GITHUB_ACTOR,
# GITHUB_SERVER_URL and GITHUB_REPOSITORY.
set -euo pipefail

: "${ACTION:?ACTION must be deploy or remove}"
: "${PR_NUMBER:?PR_NUMBER is required}"
: "${BRANCH:?BRANCH is required}"
case "$ACTION" in
  deploy) : "${SOURCE_DIR:?SOURCE_DIR is required to deploy}" ;;
  remove) ;;
  *) echo "::error::ACTION must be deploy or remove, not '${ACTION}'."; exit 1 ;;
esac

# The script changes directory into the clone, so a relative SOURCE_DIR
# (altdoc passes `./docs`) must be resolved first.
if [ "$ACTION" = deploy ]; then
  SOURCE_DIR=$(realpath -- "$SOURCE_DIR")
fi

phase() { echo "[$(date -u +%H:%M:%SZ)] $*"; }
target="pr-preview/pr-${PR_NUMBER}"
work="${RUNNER_TEMP}/preview-branch-sparse"
rm -rf "$work"
git init -q "$work"
cd "$work"
git config user.name "$GITHUB_ACTOR"
git config user.email "${GITHUB_ACTOR}@users.noreply.github.com"
auth=$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)
echo "::add-mask::${auth}"
git config "http.${GITHUB_SERVER_URL}/.extraheader" "AUTHORIZATION: basic ${auth}"
git remote add origin "${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}.git"
git sparse-checkout set --no-cone "/${target}/"
if [ "$ACTION" = deploy ]; then
  message="Deploy preview for PR ${PR_NUMBER} 🛫"
else
  message="Remove preview for PR ${PR_NUMBER} 🛬"
fi
push_log="${RUNNER_TEMP}/preview-branch-push.log"
for attempt in 1 2 3 4 5; do
  phase "Looking for the ${BRANCH} branch"
  if git ls-remote --exit-code --heads origin "$BRANCH" > /dev/null; then
    phase "Fetching ${BRANCH}"
    git fetch -q --depth=1 --filter=blob:none origin "$BRANCH"
    # The tree is clean here: the first pass has no HEAD yet,
    # and a retry follows the commit of the pass before.
    phase "Checking out ${target}"
    git checkout -q -B "$BRANCH" FETCH_HEAD
  elif [ "$ACTION" = remove ]; then
    echo "There is no ${BRANCH} branch, so there is no preview to remove."
    exit 0
  else
    # The repository's first preview: start the branch here.
    git checkout -q --orphan "$BRANCH"
  fi
  if [ "$ACTION" = deploy ]; then
    phase "Copying the new preview into ${target}"
  else
    phase "Removing the old ${target}"
  fi
  rm -rf "$target"
  if [ "$ACTION" = deploy ]; then
    mkdir -p "$target"
    # The artifact is untrusted, so leave out anything git would
    # read as repository metadata, as pr-preview-action did.
    cp -a "${SOURCE_DIR}/." "$target/"
    chmod -R u+w "$target"
    find "$target" \( -name .git -o -name .github -o -name .gitignore \) \
      -prune -exec rm -rf {} +
  fi
  # A remove of a preview that is already gone has nothing to stage,
  # and `git add` on a pathspec that matches nothing fails.
  phase "Staging ${target}"
  if [ -e "$target" ] || [ -n "$(git ls-files -- "$target")" ]; then
    # Git's warnings print file names. The artifact is untrusted, and
    # a name can hold a workflow command, so GitHub ignores commands
    # here (gha#2945).
    status=0
    stop_token=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
    echo "::stop-commands::${stop_token:?no random token}"
    git add -A -- "$target" 2>&1 || status=$?
    printf '\n::%s::\n' "$stop_token"
    [ "$status" = 0 ] || exit "$status"
  fi
  if git diff --cached --quiet; then
    echo "${BRANCH} already holds this ${target}; nothing to push."
    exit 0
  fi
  phase "Committing"
  git commit -q -m "$message"
  phase "Pushing to ${BRANCH} (attempt ${attempt} of 5)"
  # tee, so what the push prints shows up while it still runs. When
  # GitHub refuses a large file it names the file, so commands are
  # ignored here too (gha#2948).
  pushed=true
  stop_token=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  echo "::stop-commands::${stop_token:?no random token}"
  git push -q origin "HEAD:refs/heads/${BRANCH}" 2>&1 | tee "$push_log" || pushed=false
  printf '\n::%s::\n' "$stop_token"
  if [ "$pushed" = true ]; then
    echo "Pushed $(git rev-parse --short HEAD) to ${BRANCH} (attempt ${attempt})."
    exit 0
  fi
  # Retry only when another deploy moved the branch; any other
  # rejection (permissions, protection, file size) fails now.
  if ! grep -qE 'non-fast-forward|fetch first|cannot lock ref' "$push_log"; then
    echo "::error::Push of ${target} to ${BRANCH} was rejected; see the git output above."
    exit 1
  fi
  if [ "$attempt" -lt 5 ]; then
    echo "Push rejected because ${BRANCH} moved; fetching again (attempt ${attempt}/5)."
    sleep $(( attempt * 5 ))
  fi
done
echo "::error::Could not push ${target} to ${BRANCH} after 5 attempts."
exit 1
