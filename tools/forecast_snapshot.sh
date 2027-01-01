# Trusted main only. Keep the read token out of every forecast process.
set -euo pipefail

capture() {
  local pulls="repos/$GITHUB_REPOSITORY/pulls?state=open&per_page=100&sort=created&direction=asc"
  local next
  gh api "$pulls" \
    --paginate --jq 'if type == "array" then map([.number, .head.repo.full_name, .head.ref, .head.sha, .base.ref])
                    else error("Invalid API response") end' |
    jq -sc '.' > "$RUNNER_TEMP/pages" || return 1
  # A full final page alone cannot establish that pagination finished.
  next="$(jq -er 'if (.[-1]|length) == 100 then length+1 else 0 end' "$RUNNER_TEMP/pages")" || return 1
  if ((next)); then
    gh api "$pulls&page=$next" |
      jq -sec --slurpfile pages "$RUNNER_TEMP/pages" \
        'if . == [[]] then $pages[0]+[[]] else error("Incomplete queue capture") end' \
        > "$RUNNER_TEMP/probed" || return 1
    mv "$RUNNER_TEMP/probed" "$RUNNER_TEMP/pages" || return 1
  fi
  gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha > "$RUNNER_TEMP/main" || return 1
  env -i PATH=/usr/bin:/bin python3 -I -B tools/forecast_freshness.py "$RUNNER_TEMP" "$EXPECTED" "$@"
}

scan_capture() {
  local first live
  first="$(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha)" || return 1
  [[ "$first" =~ ^[0-9a-f]{40}$ && ! "$first" =~ ^0{40}$ ]] || return 1
  live="$(capture "$@")" || return 1
  [[ "$live" == discarded || "$live" =~ ^[0-9a-f]{64}$ ]] || return 1
  if [[ "$first" != "$EXPECTED" ]]; then live=discarded; fi
  printf '%s\n' "$live"
}

discard() {
  echo "::notice::FIFO forecast discarded. Main or the open queue changed. No report published."
  exit 0
}

acquire() {
  # A branch may have changed since checkout. Refresh tracking refs
  # between two complete observations before consulting local objects.
  local observe="$1" checked
  pin="$("$observe")"
  if [[ "$pin" == discarded ]]; then discard; fi
  [[ "$pin" =~ ^[0-9a-f]{64}$ ]]
  env -i PATH="$PATH" GIT_ALLOW_PROTOCOL=https GIT_TERMINAL_PROMPT=0 \
    GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
    git -c credential.helper= -c core.hooksPath=/dev/null fetch \
      --atomic --prune --no-tags --no-recurse-submodules --no-write-fetch-head \
      origin '+refs/heads/*:refs/remotes/origin/*' > /dev/null 2>&1 || {
    echo "Unable to refresh queue refs. No forecast published." >&2
    return 1
  }
  checkout="$(git rev-parse HEAD)"
  test "$checkout" = "$EXPECTED"
  checked="$("$observe" "$pin")"
  if [[ "$checked" == discarded ]]; then discard; fi
  test "$checked" = "$pin"
}

checkout="$(git rev-parse HEAD)"
test "$checkout" = "$EXPECTED"
case "$1" in
  scan)
    acquire scan_capture
    env -i PATH=/usr/bin:/bin LINURA_QUEUE_TURN="${GITHUB_RUN_NUMBER:-1}" timeout 210s python3 -I -B tools/queue_overlap.py \
      --prepare --budgeted "$GITHUB_REPOSITORY" "$EXPECTED" \
      < "$RUNNER_TEMP/before" > "$RUNNER_TEMP/report"
    report="$(cat "$RUNNER_TEMP/report")"
    test -n "$report"
    after="$(scan_capture "$pin")"
    if [[ "$after" == discarded ]]; then discard; fi
    test "$after" = "$pin"
    marker="$(cat /proc/sys/kernel/random/uuid)"
    echo "::stop-commands::$marker"
    printf '%s\n' "$report"
    echo "::$marker::"
    ;;
  prepare)
    acquire capture
    env -i PATH=/usr/bin:/bin python3 -I -B tools/forecast_queue.py \
      "$EXPECTED" "$GITHUB_REPOSITORY" < "$RUNNER_TEMP/before" > "$RUNNER_TEMP/report"
    test -s "$RUNNER_TEMP/report"
    digest="$(sha256sum < "$RUNNER_TEMP/report")"
    after="$(capture "$pin")"
    if [[ "$after" == discarded ]]; then discard; fi
    test "$after" = "$pin"
    echo "pin=$pin" >> "$GITHUB_OUTPUT"
    echo "report_pin=${digest%% *}" >> "$GITHUB_OUTPUT"
    ;;
  publish)
    [[ "$PIN" =~ ^[0-9a-f]{64}$ ]]
    # Read both files before publishing either one or classifying a stale capture.
    reports="$(env -i PATH=/usr/bin:/bin python3 -I -B tools/forecast_freshness.py \
      --reports "$RUNNER_TEMP" "$REPORT_PIN" "$BUILD_PIN")"
    final="$(capture "$PIN")"
    if [[ "$final" == discarded ]]; then discard; fi
    test "$final" = "$PIN"
    printf '%s\n' "$reports"
    ;;
  *) exit 1 ;;
esac
