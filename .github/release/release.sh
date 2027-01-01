#!/usr/bin/env bash
# The steps of release.yml that need more than one command. Those with the Cloudflare key
# (upload, live, back) run wrangler, read what it answers, and nothing else of this repository.
#
#   release.sh turn            wait for a trial to end; a trial does not wait, and stops
#   release.sh upload          put dist/site at the test address, as a new version
#   release.sh tests           wait for the tests of this commit
#   release.sh live            make that version the one of sensisat.org
#   release.sh back            make the version before it the one of sensisat.org again
#
# VERSION is the version that was uploaded and tried, LIVE the one that sensisat.org had at that
# moment, BEFORE the one that it had until VERSION went live.
# tests/test_release_workflow.py runs all of this with an invented wrangler and an invented gh.
# shellcheck disable=SC2153  # VERSION, LIVE and BEFORE come from release.yml
set -euo pipefail

say() { echo "$1" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"; }
stop() { say "$1"; exit 1; }
is_version() { [[ $1 =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]]; }

# Run wrangler, and give its answer only to whoever asked. The log of a run is public, and next to an
# error wrangler prints the name of the account, which holds an email address. So of an error only the
# lines that say what Cloudflare refused are shown, without addresses and account numbers.
quietly() {
  local answer log
  answer=$(mktemp)
  log=$(mktemp)
  if wrangler "$@" > "$answer" 2> "$log"; then cat "$answer"; return; fi
  {
    echo "wrangler $1 $2 failed. Its whole answer is not shown here: run it by hand to read it."
    cat "$log" "$answer" | grep -E 'request to the Cloudflare API|\[code: [0-9]+\]' \
      | sed -E 's/[^[:space:]]+@[^[:space:]]+/(address)/g; s/[0-9a-f]{32}/(number)/g' || true
  } >&2
  return 1
}

REPEATED='main has a newer commit, so this run is not repeated. Look whether the release of that commit was cancelled: then start "Run workflow" on main.'

# Ask GitHub, more than once: one answer that does not come must not cost a merge its release.
github() {
  local answer
  for _ in 1 2 3 4 5; do
    if answer=$(gh api "$@"); then echo "$answer"; return; fi
    sleep "${PAUSE:-30}"
  done
  echo "GitHub does not answer. Start this run again later." >&2
  return 1
}
newest_on_main() { github "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha; }

# The version that all visitors get.
now_live() {
  local version
  version=$(quietly deployments status --json | jq -r 'if (.versions | length) == 1 then .versions[0].version_id else "more than one" end')
  is_version "$version" || { echo "wrangler does not name one live version: $version" >&2; return 1; }
  echo "$version"
}

# How many other runs of this workflow have not ended: all, or only the trials.
others() {
  github "repos/$GITHUB_REPOSITORY/actions/workflows/release.yml/runs?branch=main&per_page=100" \
    | jq --argjson me "$GITHUB_RUN_ID" --arg start "${1:-}" \
      '[.workflow_runs[] | select(.id != $me and .status != "completed" and (.display_title | startswith($start)))] | length'
}

is_trial() { [[ -n ${TRIAL:-} && $TRIAL != "nothing is wrong" ]]; }

# "Re-run failed jobs" does not run the job "turn" again. So a repeated job that changes something at
# Cloudflare looks by itself, and does not wait: somebody is there to start it again.
alone_if_repeated() {
  local other
  (( ${GITHUB_RUN_ATTEMPT:-1} > 1 )) || return 0
  if is_trial; then other=$(others); else other=$(others "trial:"); fi
  (( other == 0 )) && return
  local again='start "Run workflow" on main' what="Another run"
  if is_trial; then again+=", and choose the trial \"$TRIAL\" there"
  else what="A trial"; again+=". A trial that changes sensisat.org brings the version before back by itself: do not go back by hand meanwhile"; fi
  stop "$what has not ended, so this job changed nothing. When that run has ended, $again."
}

case "${1:-}" in
  turn)
    if is_trial; then
      other=$(others)
      (( other == 0 )) || stop "Another release or trial runs or waits. Start this trial again when it has ended."
      exit 0
    fi
    # A repeated run of an old commit has nothing to publish. If a newer merge waited meanwhile, GitHub
    # may have cancelled its release for this one, so this must not end in green.
    newest=$(newest_on_main)
    if (( ${GITHUB_RUN_ATTEMPT:-1} > 1 )) && [[ $newest != "$GITHUB_SHA" ]]; then stop "$REPEATED"; fi
    for _ in $(seq "${TRIES:-100}"); do
      other=$(others "trial:")
      (( other > 0 )) || exit 0
      echo "A trial has the test address. Waiting."
      sleep "${PAUSE:-30}"
    done
    stop "A trial has not ended. When it has, start \"Run workflow\" on main."
    ;;

  upload)
    alone_if_repeated
    before=$(now_live)
    WRANGLER_OUTPUT_FILE_PATH=$(mktemp)
    export WRANGLER_OUTPUT_FILE_PATH
    quietly versions upload --preview-alias test --message "$GITHUB_SHA" > /dev/null
    version=$(jq -r 'select(.type == "version-upload") | .version_id' "$WRANGLER_OUTPUT_FILE_PATH")
    is_version "$version" || stop "wrangler does not say which version it uploaded: $version"
    { echo "version=$version"; echo "live=$before"; } >> "$GITHUB_OUTPUT"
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
    newest=$(newest_on_main)
    if [[ $newest != "$GITHUB_SHA" ]]; then
      (( ${GITHUB_RUN_ATTEMPT:-1} == 1 )) || stop "$REPEATED"
      say "main has a newer commit, $newest. Its own release holds this change too, so this one ends here."
      exit 0
    fi
    before=$(now_live)
    if [[ $before != "$LIVE" ]]; then
      look="look at the site, and go back by hand if it is wrong."
      # This release's own version failed its check before, so nobody must wait. Another one can be a trial's.
      if [[ $before == "$VERSION" ]]; then look="It is this release's own version, whose check did not pass before. Do not wait for a trial: $look"
      else look="If the trial \"a failed check of sensisat.org\" runs, wait for its end: it brings the version before back by itself. If not: $look"; fi
      stop "sensisat.org has version $before, and had $LIVE when this release started. $look"
    fi
    # A repeated run, after one that could not go back: the version now live can be a wrong one of this
    # very commit, and it must not become the one to go back to. The trial of the way back is made
    # with the commit that is live, after somebody has seen that it is right.
    commit=$(quietly deployments status --json | jq -r '.annotations["workers/message"] // ""')
    if [[ $commit == "$GITHUB_SHA" && ${TRIAL:-} != "a failed check of sensisat.org" ]]; then
      already="This commit is live already, as version $before, and nothing was changed."
      (( ${GITHUB_RUN_ATTEMPT:-1} == 1 )) || stop "$already If the run before could not go back, sensisat.org is still wrong: go back by hand."
      say "$already Nothing to do."
      exit 0
    fi
    # After the questions above, which only read: "go back by hand" is more urgent than "try again later".
    alone_if_repeated
    # Written first: if the next command fails halfway, the way back is known.
    echo "before=$before" >> "$GITHUB_OUTPUT"
    quietly versions deploy "$VERSION@100%" --yes --message "$GITHUB_SHA" > /dev/null
    say "Version $VERSION is live. Before it: $before."
    ;;

  back)
    is_version "$BEFORE" || stop "no version to go back to: $BEFORE"
    # More than once: until this works, visitors have a version that failed its check.
    told=""
    for try in 1 2 3 4 5 6 last; do
      now=$(now_live) || now="a version that Cloudflare does not name"
      # Nothing was changed here, so Cloudflare may still be putting the failed version online. One more
      # look, after one pause. If that one gets no clear answer, the one before it stands.
      if [[ $now == "$BEFORE" && -z $told ]]; then
        sleep "${PAUSE:-20}"
        if later=$(now_live); then now=$later; fi
      fi
      if [[ $now == "$BEFORE" ]]; then
        if [[ $told ]]; then say "Went back: sensisat.org has version $BEFORE again."
        else say "sensisat.org has the version before, $BEFORE. Nothing to do."; fi
        exit 0
      elif is_version "$now" && [[ $now != "$VERSION" ]]; then
        stop "sensisat.org has version $now, which this release did not put there. Somebody has to look."
      elif [[ $try == last ]]; then
        break                                      # it was only one more look, after the sixth try
      elif [[ $now == "$VERSION" ]]; then
        told=yes                                   # also if the answer is an error: it can have worked
        # Not `wrangler rollback`: this is the command that has just worked with this key.
        quietly versions deploy "$BEFORE@100%" --yes --message "back from $GITHUB_SHA" > /dev/null || true
      fi
      # Also after a try that worked: Cloudflare may need a moment to say so.
      sleep "${PAUSE:-20}"
    done
    stop "COULD NOT GO BACK. sensisat.org has $now; the version that failed is $VERSION. Go back by hand: npx wrangler versions deploy $BEFORE@100% --yes"
    ;;

  *) stop "release.sh turn | upload | tests | live | back" ;;
esac
