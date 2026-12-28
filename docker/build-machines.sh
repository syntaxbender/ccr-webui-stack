#!/usr/bin/env bash
set -euo pipefail

engine=${1:-docker}
revision=9708c31dc4b554dbd1e157af13f8219436ea4c13
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
git init --quiet "$dir"
git -C "$dir" fetch --quiet --depth=1 https://github.com/syntaxbender/terminals.git "$revision"
git -C "$dir" checkout --quiet --detach FETCH_HEAD
"$engine" build --label org.opencontainers.image.revision="$revision" \
  -f "$dir/Dockerfile.stack" -t localhost/ccr-machines:9708c31 "$dir"
