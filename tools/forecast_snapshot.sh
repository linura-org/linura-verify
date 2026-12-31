# Trusted main only. Keep the read token out of every forecast process.
set -euo pipefail

capture() {
  gh api "repos/$GITHUB_REPOSITORY/pulls?state=open&per_page=100&sort=created&direction=asc" \
    --paginate --jq 'if type == "array" then map([.number, .head.repo.full_name, .head.ref, .head.sha, .base.ref])
                    else error("Invalid API response") end' |
    jq -sc '.' > "$RUNNER_TEMP/pages" || return 1
  gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha > "$RUNNER_TEMP/main" || return 1
  env -i PATH=/usr/bin:/bin python3 -I -B tools/forecast_freshness.py "$RUNNER_TEMP" "$EXPECTED" "$@"
}

discard() {
  echo "::notice::FIFO forecast discarded. Main or the open queue changed. No report published."
  exit 0
}

checkout="$(git rev-parse HEAD)"
test "$checkout" = "$EXPECTED"
case "$1" in
  prepare)
    pin="$(capture)"
    if [[ "$pin" == discarded ]]; then discard; fi
    [[ "$pin" =~ ^[0-9a-f]{64}$ ]]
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
