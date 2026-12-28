#!/usr/bin/env bash
# Gate uploads of the personal Terminals image on explicit package visibility.
set -euo pipefail

package="${GITHUB_REPOSITORY,,}-machines"
api="users/${package%/*}/packages/container/${package#*/}"
visibility() {
  gh api "$api" --jq '.visibility'
}

if [[ ${1:-} == --init ]] && ! visibility >/dev/null 2>&1; then
  # GHCR creates a package on first push. Bootstrap it with no application files.
  dir=$(mktemp -d)
  trap 'rm -rf -- "$dir"' EXIT
  printf 'FROM scratch\nCOPY marker /marker\n' > "$dir/Containerfile"
  touch "$dir/marker"
  marker="ghcr.io/$package:visibility-check"
  podman build --label "org.opencontainers.image.source=https://github.com/$GITHUB_REPOSITORY" \
    -t "$marker" "$dir"
  podman push "$marker"
  for attempt in {1..6}; do
    if visibility >/dev/null 2>&1; then break; fi
    sleep 3
  done
fi

if [[ $(visibility) != private ]]; then
  echo "::error::Cannot confirm private visibility for $package"
  exit 1
fi
status=$(curl -sS --max-time 20 -o /dev/null -w '%{http_code}' \
  "https://ghcr.io/token?service=ghcr.io&scope=repository:$package:pull")
if [[ "$status" != 403 ]]; then
  echo "::error::Expected GHCR to reject anonymous access to $package (HTTP $status)"
  exit 1
fi
echo "$package is private and rejects anonymous pulls."
