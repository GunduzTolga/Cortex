#!/usr/bin/env bash
# Runs ./gradlew in mobile/android for CI (mobile.yml), with up to three tries. Maven Central now and then answers a
# shared runner with 429 Too Many Requests (or a 5xx, or a timeout) while Gradle fetches its dependencies; a later try
# gets through. Any other failure (a compile error, a missing artifact) ends the step at once, as plain gradlew would.
# Maven Central itself is fetched through Google's mirror of it (scripts/maven-mirror.gradle, an init script).
# Usage: scripts/gradle-ci.sh <gradle arguments>   (from mobile/android; GRADLE_CI_WAIT sets the first wait, 60 s)
set -uo pipefail

mirror="$(cd "$(dirname "$0")" && pwd)/maven-mirror.gradle"

log="$(mktemp)"
trap 'rm -f "$log"' EXIT
wait_seconds="${GRADLE_CI_WAIT:-60}"

for attempt in 1 2 3; do
  if ./gradlew --no-daemon --init-script "$mirror" "$@" 2>&1 | tee "$log"; then
    exit 0
  fi
  if ! grep -qE 'status code (429|5[0-9][0-9])|Read timed out|Connect(ion)? timed out|Connection reset' "$log"; then
    exit 1
  fi
  if [ "$attempt" -lt 3 ]; then
    echo "gradle-ci: the repository refused or timed out (try $attempt of 3); trying again in $((attempt * wait_seconds)) s" >&2
    sleep $((attempt * wait_seconds))
  fi
done
exit 1
