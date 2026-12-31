#!/usr/bin/env bash
# The steps of release.yml that need more than one command. Those with the Cloudflare key
# (upload, live, back) run wrangler, read what it answers, and nothing else of this repository.
#
#   release.sh upload          put dist/site at the test address, as a new version
#   release.sh tests           wait for the tests of this commit
#   release.sh live            make that version the one of sensisat.org
#   release.sh back            make the version before it the one of sensisat.org again
#   release.sh newest          start a release of main if the waiting one of a merge was lost
#
# VERSION is the version that was uploaded and tried, BEFORE the one that was live until then.
# tests/test_release_workflow.py runs all of this with an invented wrangler and an invented gh.
# shellcheck disable=SC2153  # VERSION and BEFORE come from release.yml
set -euo pipefail

say() { echo "$1" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"; }
stop() { say "$1"; exit 1; }
is_version() { [[ $1 =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]]; }

# The version that all visitors get.
now_live() {
  local version
  version=$(wrangler deployments status --json | jq -r 'if (.versions | length) == 1 then .versions[0].version_id else "more than one" end')
  is_version "$version" || { echo "wrangler does not name one live version: $version" >&2; return 1; }
  echo "$version"
}

case "${1:-}" in
  upload)
    before=$(now_live)
    WRANGLER_OUTPUT_FILE_PATH=$(mktemp)
    export WRANGLER_OUTPUT_FILE_PATH
    wrangler versions upload --preview-alias test --message "$GITHUB_SHA"
    version=$(jq -r 'select(.type == "version-upload") | .version_id' "$WRANGLER_OUTPUT_FILE_PATH")
    is_version "$version" || stop "wrangler does not say which version it uploaded: $version"
    echo "version=$version" >> "$GITHUB_OUTPUT"
    after=$(now_live) || stop "Version $version is uploaded, but Cloudflare does not say which one is live. Look at sensisat.org."
    [[ $after == "$before" ]] || stop "sensisat.org changed while this version was uploaded, and it must not"
    say "Version $version is at the test address. sensisat.org still has $before."
    ;;

  tests)
    # They started with the same merge, and take longer than the rest of the release.
    for _ in $(seq "${TRIES:-100}"); do
      result=$(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/check-runs?check_name=tests" \
        --jq '.check_runs[0] | "\(.status) \(.conclusion)"' || true)
      case "$result" in
        "completed success") say "The tests of this commit passed."; exit 0 ;;
        completed*) stop "The tests of this commit did not pass ($result), so it does not go live." ;;
      esac
      sleep "${PAUSE:-30}"
    done
    stop "The tests of this commit have not ended, so it does not go live."
    ;;

  live)
    is_version "$VERSION" || stop "no version to put live: $VERSION"
    newest=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)
    if [[ $newest != "$GITHUB_SHA" ]]; then
      say "main has a newer commit, $newest. Its own release holds this change too, so this one ends here."
      exit 0
    fi
    before=$(now_live)
    # A repeated job, after one that stopped halfway: the version before is not known any more.
    [[ $before != "$VERSION" ]] || stop "version $VERSION is live already. Look at the site, and go back by hand if it is wrong."
    # Written first: if the next command fails halfway, the way back is known.
    echo "before=$before" >> "$GITHUB_OUTPUT"
    wrangler versions deploy "$VERSION@100%" --yes --message "$GITHUB_SHA"
    say "Version $VERSION is live. Before it: $before."
    ;;

  back)
    is_version "$BEFORE" || stop "no version to go back to: $BEFORE"
    now=$(now_live)
    if [[ $now == "$BEFORE" ]]; then
      say "sensisat.org has the version before, $BEFORE. Nothing to do."
    elif [[ $now == "$VERSION" ]]; then
      # Not `wrangler rollback`: this is the command that has just worked with this key.
      wrangler versions deploy "$BEFORE@100%" --yes --message "back from $GITHUB_SHA"
      say "Went back: sensisat.org has version $BEFORE again."
    else
      stop "sensisat.org has version $now, which this release did not put there. Somebody has to look."
    fi
    ;;

  newest)
    # GitHub keeps one waiting run. A trial, or an old run that is repeated, takes the place of the
    # release of a merge that waited, and that merge would never go live, with nothing in red.
    newest=$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)
    runs=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/release.yml/runs?branch=main&per_page=100")
    others=$(jq --argjson me "$GITHUB_RUN_ID" '[.workflow_runs[] | select(.id != $me and .status != "completed")] | length' <<< "$runs")
    # This run counts too, if it is one. A release that failed is red, and somebody looks at it.
    releases=$(jq --arg sha "$newest" '[.workflow_runs[] | select(.head_sha == $sha and .conclusion != "cancelled"
      and (.display_title | startswith("trial:") | not))] | length' <<< "$runs")
    if (( others > 0 )); then
      say "Another run waits, and looks after the newest commit at its end."
    elif (( releases == 0 )); then
      gh workflow run release.yml --repo "$GITHUB_REPOSITORY" --ref main
      say "The release of the newest commit, $newest, was lost while it waited. Started it again."
    fi
    ;;

  *) stop "release.sh upload | tests | live | back | newest" ;;
esac
